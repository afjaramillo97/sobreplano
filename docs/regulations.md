# Regulations corpus

The advisor answers questions about VIS and VIP caps, housing subsidies, credit and buyer protection only from this corpus (SPEC 15a). The list lives in [`corpus/manifest.yaml`](../corpus/manifest.yaml), the text of every official passage version in [`corpus/texts/`](../corpus/texts/) and our own explanations in [`corpus/fichas/`](../corpus/fichas/). This page records where every text comes from, how it was verified, and what is still open.

Everything below was checked by hand on **2026-12-08**.

## Source and licence policy

- **Official texts** (laws, decrees, resolutions, circulars) are free to reproduce under article 41 of Ley 23 de 1982. They are taken only from the issuing authority or an official gazette: `minvivienda.gov.co`, `funcionpublica.gov.co`, `sedeelectronica.sic.gov.co`, and `alcaldiabogota.gov.co` (the district's official compilation) for dates and the 2026 minimum wage.
- **Never compilations with their own notes**: the Cancillería normograma declares its notes, concordances and presentation protected. Croma may be used to discover amendments, not to take text.
- **Everything else is cited, not copied**: cajas, the FNA, banks, the press, and also the Ministry's own press releases, which are not administrative acts. They enter through a ficha written in our words that links to them.
- **Amounts stay in SMMLV**, as in the norm. No ficha carries pesos; the advisor converts with `smmlv_to_cop` and the `minimum_wages` table.

## Documents

| Slug | What | Status (verified) | Source |
| --- | --- | --- | --- |
| `ley-2294-2023` | Art. 293: VIS 135 SMMLV, VIP 90, 150 where already set, 175/110 in urban renewal | in force | [Función Pública](https://www.funcionpublica.gov.co/eva/gestornormativo/norma.php?i=209510) |
| `decreto-1077-2015` | Arts. 2.1.9.1, 2.1.11.1, 2.1.1.1.1.1.8 (num. 2), 2.1.1.4.1.2.1, 2.1.1.4.1.3.1, 2.1.1.4.1.4.2, 2.1.1.4.2.3 | in force, versions below | each version from its own decree |
| `circular-fonvivienda-0012-2024` | Coverage quotas exhausted; VIP pre-assignment closed; new Mi Casa Ya applications suspended | in force | [MinVivienda](https://www.minvivienda.gov.co/sites/default/files/normativa/circular-0012-16-12-2024.pdf) |
| `circular-fonvivienda-0005-2026` | Last dates for the 2026 pre-assigned households (15 Oct, 22 Oct, 23 Nov 2026) | in force, its dates have passed | [MinVivienda](https://minvivienda.gov.co/sites/default/files/normativa/circular-0005-2026.pdf) |
| `proyecto-decreto-tope-vis-2026` | Draft: 135 SMMLV nationwide, price fixed in pesos from the reservation, repeal of the 150 SMMLV lists | draft, not issued | [MinVivienda (.doc)](https://www.minvivienda.gov.co/system/files/consultasp/decreto-tope-general-valor-vis-9-01-2026-limpio-5-pm-8-articulos.doc) |
| `ley-546-1999` | Arts. 17 (loan conditions, prepayment without penalty; numeral 3 as modified by Ley 2079 de 2021) and 21 (duty to inform). Art. 3 (UVR) is out: part of it was struck down (C-955 de 2000) and the compilation does not mark which | in force | [Función Pública](https://www.funcionpublica.gov.co/eva/gestornormativo/norma.php?i=180) |
| `ley-1796-2016` | Arts. 6 (occupancy certificate), 8 and 9 (cover for the buyer's patrimonial damages) | in force | [Función Pública](https://www.funcionpublica.gov.co/eva/gestornormativo/norma.php?i=78234) |
| `circular-externa-sic-004-2024` | Num. 2.16.1 and 2.16.2: what housing advertising and sales must disclose; price in pesos | in force since 2025-02-12 | [SIC](https://sedeelectronica.sic.gov.co/sites/default/files/normativa/Circular%20Externa%20No.%20004%20del%2012%20de%20noviembre%20de%202024%20%281%29.pdf) |
| 6 fichas | VIS and VIP, caja subsidy, credit and FNA, cesantías, special conditions, Mi Casa Milagro | see each ficha | `corpus/fichas/` |

### Versions of Decreto 1077 de 2015

Each version takes its text from the decree that wrote it, because Función Pública's compiled 1077 does not include the 2025 changes (Decretos 0583, 0584 and 0775) and drops content: its article 2.1.9.1 lists eight municipalities for "Medellín (9 municipios)" and leaves out Medellín itself, and the caja tables of 2.1.1.1.1.1.8 are missing.

| Article | Version | In force | Written by |
| --- | --- | --- | --- |
| 2.1.9.1 (150 SMMLV municipalities) | 1 | 2022-08-05 to 2025-05-29 | Decreto 1607 de 2022 |
| | 2 | from 2025-05-30 | Decreto 0584 de 2025, art. 1 (same nine municipalities, adds San Andrés rural VIS at 280 SMMLV) |
| 2.1.11.1 (financing share, first payment) | 1 | 2021-03-09 to 2025-05-29 | Decreto 257 de 2021 (first payment 40 % for VIS, 30 % otherwise) |
| | 2 | from 2025-05-30 | Decreto 0583 de 2025, art. 1 (40 % for all) |
| 2.1.1.1.1.1.8, num. 2 (caja subsidy caps) | 1 | from 2019-08-26 | Decreto 1533 de 2019; Decreto 0775 de 2025, art. 3, restated it unchanged (30 and 20 SMMLV for new homes). `amended_by` and the ficha name both decrees |
| 2.1.1.4.1.2.1 (Mi Casa Ya amount) | 1 | 2023-04-04 to 2025-07-08 | Decreto 490 de 2023, art. 1 |
| | 2 | from 2025-07-09 | Decreto 0775 de 2025, art. 8 (adds used homes for special groups) |
| 2.1.1.4.1.3.1 (beneficiaries) | 1 | 2023-04-04 to 2025-07-08 | Decreto 490 de 2023, art. 3 |
| | 2 | from 2025-07-09 | Decreto 0775 de 2025, art. 11 (adds parágrafos 3 and 4) |
| 2.1.1.4.1.4.2 (home value) | 1 | 2023-04-04 to 2025-07-08 | Decreto 490 de 2023, art. 5 |
| | 2 | from 2025-07-09 | Decreto 0775 de 2025, art. 15 (drops the definition of a new home) |
| 2.1.1.4.2.3 (coverage subject to availability) | 1 | from 2025-07-09 | Decreto 0775 de 2025, art. 19 |

Decreto 0775 de 2025 was published in Diario Oficial 53.175 on 2025-07-08 and applies from the next day; Decretos 0583 and 0584 de 2025 in Diario Oficial 53.132 on 2025-05-29, also from the next day.

Barbosa was on the 150 SMMLV list of Decreto 1467 de 2019 and left it with Decreto 1607 de 2022; the 2019 version is not in the corpus.

## Minimum wages

| Year | SMMLV | Decree | Source |
| --- | --- | --- | --- |
| 2024 | 1.300.000 | Decreto 2292 de 2023 | [Función Pública](https://www.funcionpublica.gov.co/eva/gestornormativo/norma.php?i=227530) |
| 2025 | 1.423.500 | Decreto 1572 de 2024 (Diario Oficial 52.980, 2024-12-24) | [Función Pública](https://www.funcionpublica.gov.co/eva/gestornormativo/norma.php?i=257156) |
| 2026 | 1.750.905 | Decreto 1469 de 2025 (Diario Oficial 53.350, 2025-12-29) | [Alcaldía de Bogotá](https://www.alcaldiabogota.gov.co/sisjur/normas/Norma1.jsp?i=191925) |

**Links (SPEC 15c, step 10).** The build reads `GET /minimum-wages`, so the host of every wage's
`source_url` is among the advisor's allowed links. The decree in an answer ("Decreto 1469 de
2025 (fuente)") is now a link; the backlog point of 2026-12-10 is closed. Función Pública has no
page for the 2026 decree, so its row keeps the Alcaldía de Bogotá's compilation. New rows from the
watch point at the Diario Oficial PDF in the SIDN.

The 2026 decree was suspended by the Consejo de Estado on 2026-02-12. The transitory Decreto 0159 de 2026 (2026-02-19) kept the same amount "hasta que se dicte sentencia", and the Consejo de Estado's sentencia of 2026-07-09 lifted the suspension, so Decreto 1469 de 2025 governs again. The amount was the same throughout the year. Checked again on 2026-12-20 (SPEC 15c, step 1): see [Which decree governs the 2026 wage](#which-decree-governs-the-2026-wage).

## Caja subsidy brackets (SPEC 15b)

`subsidy_brackets:` in `corpus/manifest.yaml`, in SMMLV, each row with the document and heading
of the passage behind it (Decreto 1077 de 2015, art. 2.1.1.1.1.1.8, numeral 2):

| Bracket | Household income | Maximum caja subsidy | Share of the price |
| --- | --- | --- | --- |
| `up_to_2` | up to 2 SMMLV | 30 SMMLV | at most 90 % (art. 2.1.1.1.1.1.9) |
| `over_2_up_to_4` | more than 2 and up to 4 SMMLV | 20 SMMLV | at most 90 % |

`ingest_regulations` loads them like the minimum wages (dry run by default, `--apply` to write)
and stops with a problem when the cited passage is not in the corpus for the bracket's whole
validity. Over 4 SMMLV there is no row: `caja_subsidy_bracket` says so.

## What changed from the spec's initial list

- **2026 minimum wage decree:** it is Decreto 1469 de 2025, not 0159 de 2026 (that one was transitory).
- **VIS cap:** article 293 of Ley 2294 already sets 135 SMMLV as the general rule; 150 SMMLV survives only where it had been set before (parágrafo primero). The January 2026 draft would have removed the 150 SMMLV exception. It is **not** among the decrees the Ministry issued in 2026 (its decree list, read on 2026-12-08, runs to Decreto 1493 of 2026-10-06), so it stays a `draft`.
- **150 SMMLV list:** the current version is Decreto 0584 de 2025, art. 1, not 1607 de 2022 (which now gives version 1).
- **Mi Casa Ya in 2025:** Decreto 0775 de 2025 rewrote almost every Mi Casa Ya and coverage article; it is the source of the current versions. The program is now called "Programa de Promoción de Acceso a la Vivienda de Interés Social (antes Mi Casa Ya)".
- **Circulars of 2025 and 2026:** Circular 0005 de 2026 closed the 2026 pre-assignments (last date 2026-11-23). No 2025 circular on the closing was found; Circular 0016 de 2025 (a call for new VIS and VIP projects, modified by Circular 0004 de 2026) is pending review.
- **Decreto 1379 de 2026 is out:** it creates the Fondo Milagro for the reconstruction after the 2026-08-10 earthquake (Caldas, Chocó, Quindío, Risaralda, Valle del Cauca), and does not mention housing subsidies. Mi Casa Milagro enters as an `announcement` ficha written in our words: the official announcement gives no amounts, no requirements and no regulation, and says it depends on the 2026-2030 development plan. The "30 SMMLV" figure comes from the press only.
- **FRECH coverage:** Resolutions 0695, 0696, 0927 and 0928 de 2026 only adjust the coverages of 2012-2022 cohorts. No new coverage is open; Circular 0012 de 2024 states the Mi Casa Ya coverages ran out. No FRECH resolution enters the corpus.
- **Ley 546 de 1999 has no leasing article:** leasing habitacional comes from Ley 795 de 2003 and Decreto 2555 de 2010. The corpus covers leasing through article 2.1.11.1 (its paragraph applies the 40 % cap to leasing); Ley 795 is left out.

## How texts enter (decided in step 4)

- **Reviewed transcriptions.** Several official PDFs are scans with bad OCR (Decreto 0583 de 2025 loses whole words, Decreto 0775 de 2025 damages article numbers, the SIC circular drops accents), and Función Pública's compiled texts drop words too (its Decreto 490 de 2023 reads "Para todos los el valor la vivienda el establecido…"). So the text of every version is a file in `corpus/texts/<document>/<heading>.v<version>.txt`, transcribed from the cleanest copy available (the Diario Oficial pages hosted by the Rama Judicial, the Alcaldía de Bogotá's compilation, the born-digital PDFs) and reviewed against the official source. Notes of the compilations (vigencias, "Ver…", "Declarado EXEQUIBLE…") and footnotes are left out.
- **Word check.** The ingestion downloads each official source, keeps its fingerprint and fails if fewer than 90 % of a transcription's words (three letters or more, without accents) appear in its source plus the sources of the article's earlier versions. Two sources cannot be compared and are listed on every dry run, so their transcriptions are reviewed by eye: the ministry's PDF of Decreto 490 de 2023 (a scan without a text layer) and the VIS draft (a Word file).
- **Passage validation.** `validate_passage` keeps the SPEC 10 rules (no markup, links or e-mails) but matches injection by phrase, because legal text says "sistema" and "instrucciones" plainly.
- **TLS.** `www.minvivienda.gov.co` does not send the GlobalSign GCC R46 AlphaSSL CA 2025 intermediate, and `www.funcionpublica.gov.co` sends a Sectigo intermediate for a Let's Encrypt certificate. Both public intermediates are in `src/sobreplano/infrastructure/regulations/intermediates.pem` (with their origin, fingerprint and expiry) and are added to certifi for the ingestion only. When a host renews its certificate under another intermediate, the ingestion fails with `CERTIFICATE_VERIFY_FAILED` and the bundle needs that intermediate.
- **Full text.** `tsv` weighs the heading (A) above the text (B): `ts_rank` has no IDF, so without the weight a ficha that repeats "Decreto 1077" outranks the article whose heading is the number asked for (step 9).
- **Parts.** A version longer than about 400 tokens is stored in parts (`part` 1, 2, …) cut between paragraphs, each opening with the last sentence of the one before.

## Open points

- **Dates to confirm against the Diario Oficial:** Decreto 1607 de 2022 (assumed 2022-08-05) and Decreto 1533 de 2019 (assumed 2019-08-26); both apply from their publication.
- **Circular 0016 de 2025** (a call for subsidies in new VIS and VIP projects, modified by Circular 0004 de 2026) is not in the corpus yet.

## Ingesting

```bash
uv run --env-file .env python -m sobreplano.interface.cli.ingest_regulations            # dry run
uv run --env-file .env python -m sobreplano.interface.cli.ingest_regulations --apply    # write
uv run --env-file .env python -m sobreplano.interface.cli.ingest_regulations --check    # sources and reviews
```

For the cloud database use `--env-file .env --env-file .env.cloud`: `.env.cloud` sets the database and `.env` the `OPENAI_API_KEY` that `--apply` needs (the later file wins). The cloud corpus was first loaded on 2026-12-09 (85 passages, 23,476 tokens). The dry run downloads every official source
(user agent `SobreplanoBot/0.1`, `robots.txt`, 2 s between requests), checks every transcription
against its source, lists the sources it cannot compare word by word, and prints the plan: new
passages, passages whose text changes, passages whose dates or origin change, passages that get
`valid_to`, and what is deleted. It writes nothing and embeds nothing. `--apply` writes the same
plan and embeds only new or changed text (title and heading included), so a second `--apply`
embeds nothing. `--check` exits 1 when a source's fingerprint changed since the last ingestion or
a document reached its `review_by`.

### Adding a document

1. Find the official source (the issuing authority or the Diario Oficial) and check its status,
   number, date and amendments (SUIN-Juriscol; Croma only to discover amendments).
2. Add the document to `corpus/manifest.yaml` with the articles that enter.
3. Write each version's transcription in `corpus/texts/<slug>/<heading>.v<version>.txt`: the
   article as published, without the compilations' notes or footnotes, compared by eye with the
   official text. Amounts stay in SMMLV.
4. Run the dry run; fix whatever it reports; read the plan; then `--apply`.

### A new version of an article

Add the version to the passage in the manifest with its `valid_from`, `amended_by` and the
`source_url` of the amending norm (its text comes from that norm: "el artículo X quedará así"),
give the previous version a `valid_to` equal to the new `valid_from`, and write the new
transcription. The dry run shows the old version under "gets valid_to".

### A ficha

Write it in `corpus/fichas/` with its front matter (sources with their consultation date) and
list it in the manifest. Our own words, amounts in SMMLV, never in pesos; each `## ` section is a
passage.

### January: the new minimum wage

As soon as the decree of the year's minimum wage is published (usually in the last days of
December), add its row to `minimum_wages` in the manifest (year, amount, decree, official
`source_url`). Until then `smmlv_to_cop` answers that the year's wage is not loaded, and the
advisor gives no peso amounts for the new year.

Since SPEC 15c the watch looks for the decree every day from 15 December to 20 January:
- when it finds the decree and both readings agree, it opens the PR with the row;
- otherwise it opens an issue.
Merging the PR runs the ingestion in the cloud after an approval (see
[The corpus watch](#the-corpus-watch-spec-15c)).

## Watch sources (SPEC 15c)

What `watch_regulations` reads, checked by hand on **2026-12-20** (step 1 of SPEC 15c).

### Which decree governs the 2026 wage

**Decreto 1469 de 2025. `minimum_wages` does not change.**

- The spec quoted Cancillería as noting Decreto 1469 de 2025 "derogado con la publicación del
  Decreto 159 de 2026". The note it shows today (its "Resumen de Notas de Vigencia", loaded by
  [`js/decreto_1469_2025.js`](https://cancilleria.gov.co/normograma/compilacion/docs/js/decreto_1469_2025.js))
  says something else. The suspension was **lifted** by the Consejo de Estado, Sección Segunda,
  expediente 11001-03-25-000-2026-00004-00 (0004-26) acumulado, in its **sentencia of
  2026-07-09**. Decreto 0159 de 2026 is mentioned only as the decree issued in compliance with the
  auto of 2026-02-12. A web search summary still repeats the "derogado" wording; that is an
  older note.
- [Decreto 0159 de 2026](https://cancilleria.gov.co/normograma/compilacion/docs/decreto_0159_2026.htm)
  "fija transitoriamente" the same $1.750.905 (art. 1) and was in force "hasta que se dicte
  sentencia" in that case (art. 2). Its note reads "Decreto cumplió su objeto al levantarse la
  medida de suspensión del Decreto 1469" (the note says "de 2026", a typo).
- Neither decree derogates the other; the amount was $1.750.905 all year. The row keeps Decreto
  1469 de 2025.
- **Link host.** Función Pública's Gestor Normativo has Decretos 2613 de 2022, 2292 de 2023 and
  1572 de 2024, but **not** 1469 de 2025 nor 0159 de 2026. Its own search
  (`dafpIndexerBGN/norma/index`, type Decreto, number 1469 or 159) lists only other years, and
  Croma finds neither. The 2026 row keeps the Alcaldía de Bogotá's compilation, and step 10
  allows the hosts of `minimum_wages`.

### Fixed pages

Fetched with `SobreplanoBot/0.1`. Each page is fingerprinted by the normalized text of its main
container, without the parts that change on every visit.

| Page | URL | robots.txt | Main text | Left out (changes on every visit) |
| --- | --- | --- | --- | --- |
| Comfenalco Antioquia, housing subsidy | [`/personas/servicios/subsidios/subsidio+de+vivienda`](https://www.comfenalcoantioquia.com.co/personas/servicios/subsidios/subsidio+de+vivienda) (literal `+`) | none: `/robots.txt` redirects to the portal's home page, so no rule applies | `main` (IBM WCM) | Portlet ids (`Z7_…`), "Web Content Viewer", `?MOD=AJPERES&CVID=…` tokens of the PDF links |
| FNA, housing credit | [`/personas/vivienda/credito-hipotecario`](https://www.fna.gov.co/personas/vivienda/credito-hipotecario) | `Allow: /`; only `/api/`, `/dashboard/`, `/_next/`, `/admin/`, `/private/` disallowed | `#main-content` | "Última actualización …" |
| MinVivienda, public consultations of drafts | [`/participa/consulta-ciudadana`](https://www.minvivienda.gov.co/participa/consulta-ciudadana) (`/tramites-y-servicios/consultas-publicas` redirects here) | allowed; facets (`?f[`) and `/search/` disallowed | read as rows, not fingerprinted (see below) | "Modificado el …" |
| MinVivienda, press room | [`/comunicaciones`](https://www.minvivienda.gov.co/comunicaciones) (`/sala-de-prensa` redirects here) | allowed | `.region-content .views-row` (topic, title, place, date) | facet counters, pager |

- **Comfama is not a fixed page.** `www.comfama.com` answers any request from the bot with a 302 to
  a Radware challenge (`validate.perfdrive.com`), although its `robots.txt` allows `/`. Solving
  the challenge would be bypassing bot detection, so Comfama is watched only through Tavily
  (`comfama.com` among its domains). Owner's decision, 2026-12-20.
- **The consultations are read as rows** (`MinViviendaConsultasSource`, step 5), not as a page:
  - its first table keeps every draft with its publication and unpublication dates;
  - the pager is `?page=0,,N`, because the page holds three views;
  - so each draft is an item with its own date, and a backtest can read past drafts.
- None of the four hosts sets a `Crawl-delay`. The watcher uses the ingestion's 2 s between
  requests to one host.

### MinVivienda's list of norms

[`/normativa`](https://www.minvivienda.gov.co/normativa) is a server-rendered Drupal view with no RSS
(`/rss.xml` and `/normativa/rss.xml` are 404) and no JSON.

- **Filters.** `?tipo=Decreto`, `?tipo=Circular` and `?tipo=Resolución` are allowed, and so is
  `?page=N` (zero-based, 20 per page, newest "Fecha de Norma" first). The year, entity and
  `f[0]=…` facets are disallowed by `robots.txt` ("cross-facet crawling overloaded the old
  server"), so they are not used. On 2026-12-20 the list held 19,732 resolutions, 325 decrees and
  235 circulars. The newest were Resolución 1058 and Circular 0015 (2026-12-18) and Decreto 1493
  (2026-10-06).
- **An item** is a `.views-row` with:
  - `.listing-title a`: "Resolución 1058 - 2026", "Circular 0015 - 2026", "DECRETO 1422 - 2026",
    "Circular Externa 028 - 2026", "Circular 2026EE0055159". The type is only in this title.
  - `.views-field-field-legal-regulation-date time[datetime]`: the date of the norm, in UTC.
  - `.views-field-created time[datetime]`: the publication date.
  - `.views-field-field-topic`: "Fonvivienda", a Viceministerio, or nothing.
  - `.views-field-field-summary`: the epígrafe.
  - `.views-field-field-legal-regulation-file a`: the PDF under `/sites/default/files/normativa/`.
  - For decrees, a "Ver en el SUIN" link.
- **Walking it.** Each type is read page by page until an item older than the last run. With
  about 20 resolutions a week, that is 1 to 2 pages of resolutions plus one of each other type.

### Croma

Croma's dataset of Función Pública's Gestor Normativo, used to discover norms and amendments
(never their text).

- **Plan.** Free: 1,500 credits a month, no card; a dataset request costs 1 and a failed or
  cached one costs nothing ([pricing](https://usecroma.com/es/pricing), read 2026-12-20). When
  credits run out the API answers 402 until the monthly reset; there is no overage.
- **Search.** `POST https://api.croma.run/co/funcion-publica/norms-search/v1`, with
  `Authorization: Bearer $CROMA_API_KEY`. The JSON body takes `query`, `document_type` (`decreto`,
  `resolucion`, `circular-externa`, `ley`, …), `entity` (matched from the start of its key),
  `issued_from` and `issued_to` (`yyyy-mm-dd`), `page` and `per_page` (up to 50).
  - The answer is `data.as_of` and `data.results[]`, each with `id`, `title`, `document_type_key`,
    `number`, `year`, `entity`, `entity_key`, `summary`, `issued_at`, `amendments[]`,
    `official_url` and `document_url`.
  - Paging fields: `total`, `total_is_exact`, `total_pages`.
- **One norm.** `POST /co/funcion-publica/norm/v1` with `{"norm_id": …}` returns
  `data.found` and `data.norm`, which holds its `amendments[]`, each with a `description`
  ("Modificado por Decreto 1693 de 2016") and a `norm_id`. Decreto 1077 de 2015 (`77216`) has 97.
- **Up to date, but incomplete.** On 2026-12-20 its `as_of` was 2026-12-20T10:41Z: no lag at
  all. Coverage is another matter, because Croma copies Función Pública and Función Pública
  does not load most housing decrees.
  - Missing: Decretos 0775 de 2025, 1493 de 2026, 1469 de 2025 and 0159 de 2026.
  - From 2026-06-01 it lists 24 decrees, none of them issued by MinVivienda.
  - Entity keys seen: `presidencia-de-la-republica`, `ministerio-del-trabajo`, `nivel-nacional`,
    `departamento-administrativo-de-la-funcion-publica`. MinVivienda's decrees are filed under
    `sector-vivienda-ciudad-y-territorio` (Decreto 1077 de 2015 is there), which holds a single
    decree from 2025 on (Decreto 960 de 2025).
  - The `amendments[]` of Decreto 1077 do reach 2025 ("Modificado por art. 1 de Decreto 406 de
    2025"), so the monthly comparison of amendments is useful even though the search is not.
- **Decision (the step 1 rule).** The spec says that if Croma lags more than 7 days, MinVivienda's
  list becomes the main source of decrees. A gap in coverage has the same effect, so:
  - MinVivienda's list is the main source of decrees, resolutions and circulars;
  - Croma searches decrees of Presidencia and MinTrabajo since the last run, cheap and possibly
    useful;
  - Croma reads the `amendments[]` of the laws and decrees of the manifest in the monthly run.

### The minimum wage decree (owner's decision, 2026-12-20)

The spec wanted the amount read from Función Pública and from an official source, with Función
Pública as `source_url`. Función Pública never loaded the 2026 decree, so that PR would never
open. Instead:

- **Finding the decree.** The number comes from Croma (if Función Pública has it) or from Tavily.
  Tavily runs a news search for "decreto salario mínimo {year}"; on 2026-12-20 it found the
  Cuatrecasas note naming Decreto 1469 de 2025.
- **The official text.** It is the Diario Oficial page hosted by the SIDN of the Rama Judicial:
  `sidn.ramajudicial.gov.co/SIDN/NORMATIVA/TEXTOS_COMPLETOS/5_DECRETOS/DECRETOS {year}/Decreto
  {number} de {year}.pdf`.
  - The number has four digits ("Decreto 0159 de 2026.pdf") and the server ignores case. It
    worked for 2613 de 2022, 1469 de 2025 and 0159 de 2026.
  - It gave 404 for 2292 de 2023 and 1572 de 2024, and the folder cannot be listed (403).
  - When the name does not match, a Tavily search restricted to `sidn.ramajudicial.gov.co` finds
    the PDF (tested with 1469 and 0159).
  - `robots.txt` is a 404 there: no rules.
- **The check.** The second reading is Cancillería's normograma, at
  `cancilleria.gov.co/normograma/compilacion/docs/decreto_{number:04}_{year}.htm`. Only its amount
  is read, never its text, following the licence policy above.
- **The PR.** If both amounts agree, the PR adds the row with the SIDN PDF as `source_url`, and
  step 10 allows that host. Otherwise, or when either cannot be read, an issue.
- **Hosts left out:**
  - `dapre.presidencia.gov.co`: answers with an F5 bot challenge that needs JavaScript;
  - `www.mintrabajo.gov.co`: its list of decrees by year is a 404;
  - the Alcaldía de Bogotá: it took more than 40 s on one request.

### Tavily

Search API, the fallback for what has no list: Mi Casa Milagro, the cajas and news of a decree.

- **Plan.** Free ("Researcher"): 1,000 credits a month, no card; a `basic` search costs 1.
- **Request.** `POST https://api.tavily.com/search`, with `Authorization: Bearer $TAVILY_API_KEY`.
  The body is `query`, `topic: "news"`, `time_range: "week"`, `search_depth: "basic"`,
  `max_results` and `include_domains`. There is no `days` parameter.
- **Answer.** `results[]` with `title`, `url`, `content`, `score` and `published_date` (an RFC
  1123 string, present with `topic: "news"`); `usage.credits` with `include_usage`.

## The corpus watch (SPEC 15c)

`watch_regulations` looks for what may change the corpus and opens an issue per candidate, or a
PR for the minimum wage. It runs in GitHub Actions (`regulation-watch.yml`) and never touches the
database or AWS. Its state is `state.json` on the `regulation-watch` branch.

### When it runs

| Run | When (Bogotá) | What it reads |
| --- | --- | --- |
| Weekly | Mondays 6:17 | Croma (decrees of Presidencia, MinTrabajo, the housing sector and Fonvivienda, and a wage search) · MinVivienda's list of decrees, circulars and resolutions · its consultations · the fixed pages (Comfenalco, FNA, press room) · Tavily's four searches · the corpus's own sources and `review_by` (the old `--check`) · the wage decree |
| Monthly | the first Monday, with the weekly run | Croma's `amendments[]` of the laws and decrees of the manifest that Función Pública has |
| Daily | 15 December to 20 January, 6:17 | Croma's wage search, Comfenalco's page and the wage decree; skipped on Mondays (the weekly run covers it) and once the year's wage is in the manifest or in a PR |

A run can also be started by hand (Actions → regulation-watch → Run workflow), with a mode, dates
and a dry run.

### Its steps

1. **Collect.** Every source runs on its own. A failure goes in the report, and the third failure
   in a row opens one issue "Normas: fuente caída — {source}". MinVivienda's list raises the same
   alert after three runs in a row without items.
2. **Filter.** `is_noise` drops resolutions and circulars about named households and internal
   acts: subsidy assignments, waivers, revocations, legalizations, cancelled property limits,
   staff, budget and payments. In doubt, an item is not noise.
3. **Deduplicate by norm.** Every source gives the same key to the same norm ("decreto-159-2026",
   `watch_key`). A key seen in an earlier run, or in an issue or PR with the label
   `corpus-watch`, is skipped.
4. **Read the PDF** of each resolution or circular about to be classified (added 2026-12-21,
   issues #73 and #74). The list's summary is the epígrafe, which does not say whom the act is
   for.
   - It is fetched by the ingestion's fetcher: SobreplanoBot, `robots.txt`, 2 s between requests
     and the same timeout.
   - The run takes the first page and, if there is one, the operative part from «RESUELVE», up to
     3,000 characters each.
   - The excerpt becomes the first page, or half of it and half of the operative part, within
     the same 2,000 characters.
   - `is_noise` runs again over all that text. It also drops an act that names a person
     ("identificada con cédula de ciudadanía nro.") or a household ("el hogar con ID"), so their
     data never reach the model.
   - A PDF that cannot be read (network, `robots.txt`, not a PDF, a scan without text) leaves the
     item with the list's summary. It is listed in the report as "PDF sin leer".
5. **Classify** with `openai:gpt-6-luna`.
   - The model reads only the title, kind, number, date, entity and an excerpt of at most 2,000
     characters, plus the corpus index.
   - It answers a closed schema (`relevant`, `affects`, `change`, `summary`, `confidence`).
   - `unsure` counts as relevant, and an item the model could not read still goes on.
6. **Act.** One issue per candidate (below). The wage decree has its own check (below).

### Answering a `corpus-watch` issue

The issue has the official link, the date, the sources that found the item, the model's reading
(which may be wrong), the corpus documents it touches and what to do. Its last line is the marker
`<!-- watch-key: … -->`; leave it, or the next run may open the issue again.

- **Not for the corpus** (most of them): close the issue with a line saying why.
- **A new norm, call or closing:** follow [Adding a document](#adding-a-document), or add it to the
  ficha it belongs to.
- **An amendment:** follow [A new version of an article](#a-new-version-of-an-article). An
  amendment or repeal whose only affected document is `new` (a norm the corpus does not have)
  gets the steps of a new norm instead.
- **A page that changed** (a caja, the FNA, the press room): compare the diff with the ficha that
  cites the page, and update the ficha and its consultation date.
- **A source down:** check its HTML, its `robots.txt` or its API against [Watch
  sources](#watch-sources-spec-15c), and fix the source in `infrastructure/watch/`.
- **A corpus source that changed, or a due `review_by`:** compare the official text with the
  transcription, then run the dry run.

The issue never copies the source's excerpt, which may name people. Text from a source loses its
`@` (no mentions) and HTML comments.

### The minimum wage PR

Every daily and weekly run looks for the decree of the year it watches: next year's in December,
this year's otherwise.

1. **Its number.** It comes from what the run found (a decree "salario mínimo" from Croma, or a
   page whose title names a decree) and from a Tavily news search "decreto salario mínimo
   {year}". The press writes "Decreto 1469 del 29 de diciembre de 2025", and the reader
   understands that.
2. **Two readings.** The amount is read from the Diario Oficial PDF in the SIDN and from
   Cancillería's normograma (`read_minimum_wage`: only the clause that fixes the year's wage, not
   the transport allowance; nothing when there are two amounts).
3. **What happens:**
   - **A PR** on its own branch `watch-salario-{year}`: when both readings agree and the
     manifest has no row for the year. It adds the row, with the SIDN PDF as `source_url`. CI
     runs on it because the bot's token opened it, and the repository's tests load the real
     manifest. Review the PDF, run the dry run, merge. **It never merges by itself.**
   - **An issue:** when the readings disagree or one is missing, when the decree in the manifest
     differs but the amount is the same (as Decreto 0159 de 2026 did), or when the PR fails.
   - **Nothing:** when the manifest already has that decree and amount.

### After the merge

`deploy-api.yml` builds the maintenance image with the merged `corpus/`.
`regulations-ingest.yml` then:
1. runs the dry run in the maintenance Lambda and writes the plan to the job summary;
2. waits for the approval of the `corpus` environment;
3. runs `--apply` there;
4. starts `deploy-web.yml`, so `/normas/` and the advisor's links follow.

The dry run took 59 s in the maintenance image (2026-12-20), under its 300 s timeout.

### By hand

```bash
# A dry run of the weekly run, with its report (keys in .env: OpenAI, Croma, Tavily)
uv run --env-file .env python -m sobreplano.interface.cli.watch_regulations --mode weekly \
  --dry-run --state /tmp/watch/state.json --report /tmp/watch/report.json
# A backtest: --until makes it a dry run; fixed pages and --check do not run (they have no past)
uv run --env-file .env python -m sobreplano.interface.cli.watch_regulations --mode weekly \
  --since 2025-12-01 --until 2026-08-31 --max-classified 400 --state /tmp/watch/backtest.json
```

A **replay** (`--today`, or the workflow's `today` input) runs as of a past day: it reads up to
that day and acts for real (issues, the wage PR) but keeps no state, so the next scheduled run is
not thrown years back. The wage PR test of the acceptance criteria uses it:

```bash
# Actions → regulation-watch → Run workflow: mode daily, since 2022-12-26, today 2023-01-05
gh workflow run regulation-watch.yml -f mode=daily -f since=2022-12-26 -f today=2023-01-05
```

It looks for the decree of the 2023 wage (Decreto 2613 de 2022, missing from the manifest), reads
it from the SIDN and Cancillería and, if they agree, opens the PR with the row.

### First runs (2026-12-20)

- **Weekly dry run.**
  - 25 items, 21 of them noise, 4 classified (0.0010 USD), 2 candidates. Both are doubtful and
    reasonable: Circular 0015 de 2026, which modifies the Fondo Milagro call without naming it,
    and Resolución 1048 de 2026, a partial revocation without detail.
  - The fixed pages and the corpus sources kept their baselines.
  - Croma spent 5 credits and Tavily 4.
- **Backtest from 2025-12-01 to 2026-08-31.** The spec's range ended on 2026-02-28, but Circular
  0005 de 2026 is dated 2026-08-25. The owner extended it (2026-12-20).
  - **Volume:** 1,232 items (1,172 from MinVivienda's lists, 73 pages of resolutions); 967 of
    them noise and 234 classified (0.0541 USD); 51 candidates, 4.1 per 100 items, within the
    5 of step 4.
  - **The four expected:**
    - **Decreto 1469 de 2025:** found by the wage check; the SIDN and Cancillería both read
      1,750,905, and the manifest already has it.
    - **The VIS cap draft:** from the consultations, dated 2026-01-10.
    - **Circular 0005 de 2026:** classified relevant.
    - **Decreto 0159 de 2026:** a Tavily result from the Alcaldía de Bogotá, classified
      `minimum_wage`.
  - **The doubtful ones:** most are Fonvivienda resolutions such as "corrige un error formal en la
    Resolución …" or "modifica la Resolución …" whose epígrafe does not say what they touch. They
    stay candidates: in doubt, not noise (see `docs/backlog.md`).
- **Backtest again, reading the PDFs (2026-12-21),** same range.
  - **Volume:** 1,232 items, 989 of them noise (22 only by their PDF). 158 PDFs read and 6 not
    read: 3 scans without text and 3 connection resets, which were classified from the summary.
    212 classified (0.0559 USD); 34 candidates, 2.8 per 100 items (51 before).
  - **The four expected:** all four are still there: the wage check (Decreto 1469 de 2025,
    already in the manifest), the VIS cap draft, Circular 0005 de 2026 and Decreto 0159 de 2026.
  - **Time:** 1 h 24 min on a laptop, most of it likely the PDFs (about 23 s each, with the 2 s
    pause). A weekly run reads a handful. A backtest of months does not fit the workflow's 30
    minutes: run it by hand.

## Stack checks

- **Embeddings:** `text-embedding-3-small` remains OpenAI's cheapest embedding model, at 0,02 USD per million tokens (0,01 with the Batch API), 1.536 dimensions.
- **pgvector:** the local Supabase image (Postgres 17.11) ships `vector` 0.8.2 and `unaccent` 1.1. The cloud project is checked before the migration (step 11).

## robots.txt

`minvivienda.gov.co` allows `/sites/default/files/` and `/normativa`; `funcionpublica.gov.co` allows everything; `sedeelectronica.sic.gov.co` allows `/sites/default/files/normativa/`.
