"""Use case: one daily scrape of one developer's site, from listing to price observations."""

import logging
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime
from uuid import UUID, uuid4

from sobreplano.application.record_price_observation import (
    BOGOTA,
    RecordPriceObservation,
    RecordResult,
)
from sobreplano.domain.catalog import Developer, GeoPoint, Project, SaleStatus, UnitType
from sobreplano.domain.errors import (
    DomainValidationError,
    ExtractionError,
    FetchError,
    PageParseError,
)
from sobreplano.domain.media import ProjectMedia, allowed_media
from sobreplano.domain.ports import (
    CatalogRepository,
    DeveloperSite,
    MapLinkResolver,
    PageFetcher,
    ProjectPageExtractor,
    ProjectPriceRepository,
    RawPageStore,
    ScrapeRunRepository,
)
from sobreplano.domain.pricing import ObservationSource, ProjectPriceObservation
from sobreplano.domain.scraping import (
    MAX_NEIGHBORHOOD_LENGTH,
    MAX_PROJECT_NAME_LENGTH,
    ExtractionResult,
    FetchedPage,
    ParsedProjectPage,
    ScrapedPage,
    ScrapeRunStatus,
    SoldUnitType,
    ValidUnitType,
    content_sha256,
    normalize_unit_type_name,
    screen_unit_types,
    stored_unit_type_of,
    text_sha256,
    unit_type_named,
    unit_types_with_same_area,
    validate_text,
)

logger = logging.getLogger(__name__)

# What makes one page fail without stopping the run; anything else is a bug and propagates.
PAGE_ERRORS = (FetchError, PageParseError, ExtractionError, DomainValidationError)
# A guard against a pagination that never ends; Londoño Gómez had 4 pages on 2026-11-30.
MAX_LISTING_PAGES = 10
NO_PROJECT_LINKS = "listing has no project links; did the site change?"


@dataclass
class ScrapeReport:
    """Counters of one run, for the CLI summary; tokens only count new extractions."""

    status: ScrapeRunStatus = ScrapeRunStatus.RUNNING
    error: str | None = None  # why the run failed, or why it was skipped
    pages_listed: int = 0
    pages_fetched: int = 0
    pages_out_of_scope: int = 0
    pages_failed: int = 0
    projects_added: int = 0
    unit_types_added: int = 0
    unit_types_valid: int = 0
    unit_types_rejected: int = 0
    observations_recorded: int = 0
    observations_already_recorded: int = 0
    extractions_new: int = 0
    extractions_reused: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    pages_with_price: int = 0
    media_saved: int = 0  # media URLs stored (never the files)
    media_unassigned: int = 0  # unit type plans and tours with no single unit type
    project_prices_recorded: int = 0  # projects' own "Desde"
    unit_types_sold: int = 0  # stored unit types newly marked as sold
    failures: list[str] = field(default_factory=list[str])


@dataclass(frozen=True)
class ScrapeDeveloper:
    """Scrapes one developer: listing, project pages, extraction and one price per unit type.

    Does not commit: the caller owns the transaction (and rolls back on a dry run).
    """

    site: DeveloperSite
    fetcher: PageFetcher
    store: RawPageStore
    extractor: ProjectPageExtractor
    runs: ScrapeRunRepository
    catalog: CatalogRepository
    record: RecordPriceObservation
    project_prices: ProjectPriceRepository
    map_links: MapLinkResolver
    now: Callable[[], datetime] = lambda: datetime.now(UTC)

    def execute(self, limit: int | None = None, *, force: bool = False) -> ScrapeReport:
        """Run the scrape over at most `limit` project pages (all of them when None).

        Before any request the run ends SKIPPED if another run of this developer holds
        the lock, or if one already succeeded today (Bogotá); force skips only the
        second check. A page that fails is counted and logged, and the run goes on. The
        run ends SUCCEEDED if at least one page has a price for today, of a unit type or of
        the project, recorded now or earlier the same day; otherwise FAILED, with the reason
        in scrape_runs.error.
        """
        report = ScrapeReport()
        developer = self._developer()
        today = self.now().astimezone(BOGOTA).date()
        skip_reason = self._skip_reason(developer.id, today, force=force)
        run = self.runs.start(developer.id, today)

        if skip_reason is not None:
            report.status, report.error = ScrapeRunStatus.SKIPPED, skip_reason
            logger.info("run skipped: %s", skip_reason)
        else:
            self._scrape(developer, run.id, limit, today, report)

        self.runs.finish(
            replace(
                run,
                status=report.status,
                finished_at=self.now(),
                pages_fetched=report.pages_fetched,
                pages_failed=report.pages_failed,
                observations_recorded=report.observations_recorded,
                error=report.error,
            )
        )
        return report

    def _skip_reason(self, developer_id: UUID, today: date, *, force: bool) -> str | None:
        # The lock comes first, so the "succeeded today" check cannot race another run.
        if not self.runs.try_lock(developer_id):
            return "another run of this developer is in progress"
        if not force and self.runs.has_succeeded(developer_id, today):
            return f"a run already succeeded on {today.isoformat()}"
        return None

    def _scrape(
        self,
        developer: Developer,
        run_id: UUID,
        limit: int | None,
        today: date,
        report: ScrapeReport,
    ) -> None:
        try:
            urls = self._listing_urls()
        except FetchError as error:
            report.status, report.error = ScrapeRunStatus.FAILED, str(error)
        else:
            if not urls:
                # A 200 listing with no links is a redesign, not a quiet day.
                report.status, report.error = ScrapeRunStatus.FAILED, NO_PROJECT_LINKS
                return
            # The whole listing, before the limit: a project whose page fails is still listed.
            self.catalog.mark_projects_listed(developer.id, urls, today)
            urls = urls if limit is None else urls[:limit]
            report.pages_listed = len(urls)
            seen: set[str] = set()
            for url in urls:
                try:
                    self._scrape_page(url, developer, run_id, today, seen, report)
                except PAGE_ERRORS as error:
                    report.pages_failed += 1
                    report.failures.append(f"{url}: {error}")
                    logger.warning("page failed: %s: %s", url, error)
            if report.pages_with_price > 0:
                report.status = ScrapeRunStatus.SUCCEEDED
            else:
                report.status = ScrapeRunStatus.FAILED
                report.error = f"no page recorded a price ({report.pages_failed} failed)"

    def _listing_urls(self) -> list[str]:
        """Project URLs of every listing page, in order and without repeats.

        Raises:
            FetchError: if a listing page fails or answers non-200, if the pagination
                points back to a page already read, or if it goes past MAX_LISTING_PAGES.
        """
        urls: list[str] = []
        read: set[str] = set()
        next_url: str | None = self.site.listing_url
        while next_url is not None:
            if next_url in read:
                raise FetchError(f"listing pagination loops back to {next_url}")
            if len(read) == MAX_LISTING_PAGES:
                raise FetchError(f"listing has more than {MAX_LISTING_PAGES} pages")
            read.add(next_url)
            listing = self.fetcher.fetch(next_url)
            if listing.status != 200:
                raise FetchError(f"listing {next_url} answered {listing.status}")
            urls.extend(u for u in self.site.project_urls(listing.html) if u not in urls)
            next_url = self.site.next_listing_url(listing.html)
        return urls

    def _developer(self) -> Developer:
        developer = self.catalog.get_developer_by_slug(self.site.slug)
        if developer is None:
            developer = Developer(
                id=uuid4(),
                name=self.site.name,
                slug=self.site.slug,
                website_url=self.site.website_url,
            )
            self.catalog.add_developer(developer)
        return developer

    def _scrape_page(
        self,
        url: str,
        developer: Developer,
        run_id: UUID,
        today: date,
        seen: set[str],
        report: ScrapeReport,
    ) -> None:
        page = self.fetcher.fetch(url)
        if page.status != 200:
            raise FetchError(f"answered {page.status}")
        parsed = self.site.parse_project(page)
        # Out of scope, or a second /node/N with the same canonical page: never stored or
        # extracted, only counted.
        if parsed is None or parsed.canonical_url in seen:
            report.pages_out_of_scope += 1
            return
        seen.add(parsed.canonical_url)
        if parsed.sale_status is SaleStatus.NOT_HOUSING:
            self._leave_the_catalog(parsed, developer, today)
            report.pages_out_of_scope += 1
            return

        text_hash = text_sha256(parsed.text)
        self.runs.record_page(
            run_id,
            ScrapedPage(
                url=parsed.canonical_url,
                http_status=page.status,
                content_sha256=content_sha256(page.html),
                text_sha256=text_hash,
                storage_key=self.store.save(self.site.slug, page),
                fetched_at=page.fetched_at,
            ),
        )
        report.pages_fetched += 1

        extraction = self._extraction(text_hash, parsed.text, report)
        project = self._project(developer, parsed, extraction, report)
        self._update_page(project, parsed, today)
        priced = self._record_prices(project, page, parsed, extraction, report)
        project_priced = self._record_project_price(project, page, parsed, today, report)
        if priced or project_priced:
            report.pages_with_price += 1
        # After the prices, so the page's unit types are already stored.
        self._save_media(project, parsed, report)

    def _leave_the_catalog(
        self, parsed: ParsedProjectPage, developer: Developer, today: date
    ) -> None:
        """Mark a stored project whose page is not about housing; a new one is never added."""
        logger.info("not housing: %s", parsed.canonical_url)
        project = self.catalog.get_project_by_slug(parsed.slug)
        if project is not None and project.developer_id == developer.id:
            self._update_page(project, parsed, today)

    def _update_page(self, project: Project, parsed: ParsedProjectPage, today: date) -> None:
        if project.sale_status is not parsed.sale_status:
            logger.info(
                "sale status of %s: %s -> %s", project.slug, project.sale_status, parsed.sale_status
            )
        self.catalog.update_project_page(
            project.id,
            sale_status=parsed.sale_status,
            housing_class=parsed.housing_class,
            whatsapp_number=parsed.whatsapp_number,
            listed_on=today,
        )

    def _record_project_price(
        self,
        project: Project,
        page: FetchedPage,
        parsed: ParsedProjectPage,
        today: date,
        report: ScrapeReport,
    ) -> bool:
        """Record the project's own "Desde", if the page has one; True if it does."""
        if parsed.from_price_cop is None:
            return False
        observation = ProjectPriceObservation(
            id=uuid4(),
            project_id=project.id,
            price_cop=parsed.from_price_cop,
            observed_at=page.fetched_at,
            observed_on=page.fetched_at.astimezone(BOGOTA).date(),
            source_url=parsed.canonical_url,
        )
        if self.project_prices.add(observation):
            report.project_prices_recorded += 1
        return True

    def _extraction(self, text_hash: str, text: str, report: ScrapeReport) -> ExtractionResult:
        # Same clean text, model and prompt: reuse, so an unchanged page costs no tokens.
        stored = self.runs.find_extraction(
            text_hash, self.extractor.model, self.extractor.prompt_version
        )
        if stored is not None:
            report.extractions_reused += 1
            return stored
        extraction = self.extractor.extract(text)
        self.runs.save_extraction(text_hash, extraction)
        report.extractions_new += 1
        report.input_tokens += extraction.input_tokens
        report.output_tokens += extraction.output_tokens
        return extraction

    def _project(
        self,
        developer: Developer,
        parsed: ParsedProjectPage,
        extraction: ExtractionResult,
        report: ScrapeReport,
    ) -> Project:
        project = self.catalog.get_project_by_slug(parsed.slug)
        if project is None:
            # A hand-loaded seed project has its own slug but the page's URL.
            project = self.catalog.get_project_by_source_url(parsed.canonical_url)
        if project is None:
            name = validate_text(extraction.project.name, MAX_PROJECT_NAME_LENGTH)
            if name is None:
                # The name is required: the page fails, and the run goes on with the others.
                raise DomainValidationError(f"project name not accepted: {parsed.canonical_url}")
            neighborhood = extraction.project.neighborhood
            if neighborhood is not None:
                neighborhood = validate_text(neighborhood, MAX_NEIGHBORHOOD_LENGTH)
                if neighborhood is None:
                    logger.warning("neighborhood not accepted for %s", parsed.canonical_url)
            project = Project(
                id=uuid4(),
                developer_id=developer.id,
                name=name,
                slug=parsed.slug,
                municipality=parsed.municipality,
                neighborhood=neighborhood,
                location=self._location(parsed),
                source_url=parsed.canonical_url,
                sale_status=parsed.sale_status,
                housing_class=parsed.housing_class,
                whatsapp_number=parsed.whatsapp_number,
            )
            self.catalog.add_project(project)
            report.projects_added += 1
        elif project.developer_id != developer.id:
            # Project slugs are global; another developer's project must not get these prices.
            raise DomainValidationError(f"slug {parsed.slug} belongs to another developer")
        else:
            project = self._refresh_source_url(project, parsed.canonical_url)
            # A stored location needs no extra request for a short map link.
            found = self._location(parsed) if project.location is None else parsed.location
            project = self._refresh_location(project, found, parsed.canonical_url)
        if project.location is None:
            logger.warning("no location for %s: no map link nor manual entry", parsed.canonical_url)
        return project

    def _location(self, parsed: ParsedProjectPage) -> GeoPoint | None:
        if parsed.location is None and parsed.map_link is not None:
            return self.map_links.resolve(parsed.map_link)
        return parsed.location

    def _refresh_source_url(self, project: Project, url: str) -> Project:
        """Point the project at the page's current canonical URL, when the site moved it."""
        if project.source_url == url:
            return project
        self.catalog.update_project_source_url(project.id, url)
        logger.info("source_url of %s moved: %s -> %s", project.slug, project.source_url, url)
        return replace(project, source_url=url)

    def _refresh_location(self, project: Project, found: GeoPoint | None, url: str) -> Project:
        """Store a location the page now publishes; a changed one is only logged."""
        if found is None or found == project.location:
            return project
        if project.location is None:
            self.catalog.update_project_location(project.id, found)
            logger.info("location published for %s: %s", url, found)
            return replace(project, location=found)
        # Like unit type areas (SPEC 04): a stored location is never overwritten.
        logger.info("location of %s changed: stored %s, page %s", url, project.location, found)
        return project

    def _record_prices(
        self,
        project: Project,
        page: FetchedPage,
        parsed: ParsedProjectPage,
        extraction: ExtractionResult,
        report: ScrapeReport,
    ) -> bool:
        """Record one price per valid unit type; True if the page has any price for today."""
        screening = screen_unit_types(extraction.project.unit_types)
        for rejected in screening.rejected:
            report.unit_types_rejected += 1
            logger.info(
                "unit type rejected: %s %r: %s",
                parsed.canonical_url,
                rejected.name,
                rejected.reason,
            )
        if screening.merged_duplicates:
            logger.info(
                "%s: %d unit types listed twice, kept once",
                parsed.canonical_url,
                screening.merged_duplicates,
            )
        deduped = screening.accepted

        unit_types = self._unit_types(project, deduped, parsed.canonical_url, report)
        priced = False
        for valid, unit_type in zip(deduped, unit_types, strict=True):
            report.unit_types_valid += 1
            for warning in valid.warnings:
                logger.info("unit type %r at %s: %s", valid.name, parsed.canonical_url, warning)

            result = self.record.execute(
                unit_type_id=unit_type.id,
                price_cop=valid.price_cop,
                observed_at=page.fetched_at,
                source=ObservationSource.SCRAPER,
                source_url=parsed.canonical_url,
            )
            if result is RecordResult.RECORDED:
                report.observations_recorded += 1
            else:
                report.observations_already_recorded += 1
            priced = True
        self._mark_sold(project, screening.sold, unit_types, page, report)
        return priced

    def _mark_sold(
        self,
        project: Project,
        sold: list[SoldUnitType],
        on_sale: list[UnitType],
        page: FetchedPage,
        report: ScrapeReport,
    ) -> None:
        """Mark the stored unit types the page now calls sold; one never stored is not added."""
        taken = {unit_type.id for unit_type in on_sale}
        day = page.fetched_at.astimezone(BOGOTA).date()
        for item in sold:
            stored = [u for u in self.catalog.list_unit_types(project.id) if u.id not in taken]
            areas = (item.built_area_m2, item.private_area_m2)
            unit_type = unit_type_named(item.name, areas, stored)
            if unit_type is None:
                same_area = unit_types_with_same_area(item, stored)
                unit_type = same_area[0] if len(same_area) == 1 else None
            if unit_type is None:
                logger.info("sold unit type %r of %s is not stored", item.name, project.slug)
                continue
            taken.add(unit_type.id)
            self._fill_rooms(unit_type, item)
            if unit_type.sold_on is None:
                self.catalog.update_unit_type_sold_on(unit_type.id, day)
                report.unit_types_sold += 1
                logger.info("unit type %r of %s is sold", unit_type.name, project.slug)

    def _fill_rooms(self, unit_type: UnitType, page: ValidUnitType | SoldUnitType) -> None:
        """Store a room count the page did not give before; a stored one is never changed."""
        bedrooms = unit_type.bedrooms if unit_type.bedrooms is not None else page.bedrooms
        bathrooms = unit_type.bathrooms if unit_type.bathrooms is not None else page.bathrooms
        if (bedrooms, bathrooms) != (unit_type.bedrooms, unit_type.bathrooms):
            self.catalog.update_unit_type_rooms(
                unit_type.id, bedrooms=bedrooms, bathrooms=bathrooms
            )
            logger.info("rooms of %r filled in: %s, %s", unit_type.name, bedrooms, bathrooms)

    def _save_media(
        self, project: Project, parsed: ParsedProjectPage, report: ScrapeReport
    ) -> None:
        """Replace the project's media with the page's: URLs only, never a file.

        Images robots.txt forbids are dropped. A floor plan or tour goes to the one stored
        unit type with its block's name, else with its area; with none or several, or when two
        blocks land on the same unit type, it is dropped and logged: no plan beats another
        unit type's.
        """
        url = parsed.canonical_url
        media = allowed_media(parsed.media, self._robots_allows)
        # A sold unit type keeps its plan, so every stored one is a candidate.
        stored = self.catalog.list_unit_types(project.id)
        resolved: list[ProjectMedia] = []
        for item in media:
            if item.unit_areas is None:
                resolved.append(item)
                continue
            unit_type = stored_unit_type_of(item, stored)
            if unit_type is None:
                report.media_unassigned += 1
                logger.info(
                    "%s %s at %s: no single unit type for %r with areas %s",
                    item.kind,
                    item.url,
                    url,
                    item.unit_name,
                    item.unit_areas,
                )
                continue
            resolved.append(replace(item, unit_type_id=unit_type.id))
        claims = Counter((m.unit_type_id, m.kind) for m in resolved if m.unit_type_id is not None)
        kept: list[ProjectMedia] = []
        for item in resolved:
            if item.unit_type_id is not None and claims[(item.unit_type_id, item.kind)] > 1:
                report.media_unassigned += 1
                logger.info(
                    "%s %s at %s: its unit type has another block", item.kind, item.url, url
                )
                continue
            kept.append(item)
        removed = self.catalog.replace_project_media(project.id, kept)
        report.media_saved += len(kept)
        if removed and not kept:
            # A redesign that the selectors no longer match looks like this.
            logger.warning("%s had %d media and now has none: did the site change?", url, removed)

    def _robots_allows(self, url: str) -> bool:
        # An image whose robots.txt cannot be read is not stored, and the page goes on.
        try:
            return self.fetcher.allows(url)
        except FetchError as error:
            logger.warning("robots.txt for %s unreadable, media dropped: %s", url, error)
            return False

    def _unit_types(
        self, project: Project, page: list[ValidUnitType], url: str, report: ScrapeReport
    ) -> list[UnitType]:
        """The stored unit type of each page unit type: by name, else by area, else new.

        Names are matched for the whole page first, so an area match never takes a row
        that another unit type of the same page matches by name.
        """
        stored = self.catalog.list_unit_types(project.id)
        by_name = {normalize_unit_type_name(unit_type.name): unit_type for unit_type in stored}
        named = [by_name.get(normalize_unit_type_name(valid.name)) for valid in page]
        claimed = {unit_type.id for unit_type in named if unit_type is not None}

        result: list[UnitType] = []
        for valid, unit_type in zip(page, named, strict=True):
            if unit_type is not None:
                _log_area_change(unit_type, valid, url)
            else:
                free = [u for u in stored if u.id not in claimed]
                unit_type = self._by_area(valid, free, url) or self._new_unit_type(
                    project, valid, has_others=bool(stored), url=url, report=report
                )
                claimed.add(unit_type.id)
            self._fill_rooms(unit_type, valid)
            if unit_type.sold_on is not None:
                self.catalog.update_unit_type_sold_on(unit_type.id, None)
                logger.info("unit type %r at %s is on sale again", unit_type.name, url)
            result.append(unit_type)
        return result

    def _by_area(self, valid: ValidUnitType, free: list[UnitType], url: str) -> UnitType | None:
        candidates = unit_types_with_same_area(valid, free)
        if len(candidates) == 1:
            # Every match by area is logged so a wrong one can be found and undone.
            logger.info(
                "unit type %r at %s matched %r by area", valid.name, url, candidates[0].name
            )
            return candidates[0]
        if candidates:
            logger.warning(
                "unit type %r at %s has the area of %d unit types (%s): created a new one",
                valid.name,
                url,
                len(candidates),
                ", ".join(repr(u.name) for u in candidates),
            )
        return None

    def _new_unit_type(
        self,
        project: Project,
        valid: ValidUnitType,
        *,
        has_others: bool,
        url: str,
        report: ScrapeReport,
    ) -> UnitType:
        unit_type = UnitType(
            id=uuid4(),
            project_id=project.id,
            name=valid.name,
            private_area_m2=valid.private_area_m2,
            built_area_m2=valid.built_area_m2,
            bedrooms=valid.bedrooms,
            bathrooms=valid.bathrooms,
        )
        self.catalog.add_unit_type(unit_type)
        report.unit_types_added += 1
        if has_others:
            # A renamed unit type ("Tipo 4" for "Tipo 04") lands here; the log lets it be found.
            logger.info("new unit type %r at %s, in a project that had others", valid.name, url)
        return unit_type


def _log_area_change(unit_type: UnitType, valid: ValidUnitType, url: str) -> None:
    if (unit_type.built_area_m2, unit_type.private_area_m2) != (
        valid.built_area_m2,
        valid.private_area_m2,
    ):
        # v1 creates unit types once; changes are only logged (SPEC 04).
        logger.info(
            "unit type %r at %s changed area: stored %s/%s, page %s/%s",
            valid.name,
            url,
            unit_type.built_area_m2,
            unit_type.private_area_m2,
            valid.built_area_m2,
            valid.private_area_m2,
        )
