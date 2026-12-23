"""SQL storage of the consent purposes and the append-only consent events (SPEC 15b)."""

from typing import cast
from uuid import UUID, uuid4

from sqlalchemy import insert, select
from sqlalchemy.orm import Session

from sobreplano.domain.consent import (
    ConsentEvent,
    ConsentPurpose,
    PurposeStatus,
    SubjectKind,
)
from sobreplano.domain.language import Language
from sobreplano.infrastructure.db.models import ConsentEventRow, ConsentPurposeRow


class SqlConsentRepository:
    """Reads purposes and writes events in the caller's session. Flushes, never commits.

    Events are only inserted: the table's trigger refuses any update or delete.
    """

    def __init__(self, session: Session) -> None:
        self._session = session

    def active_purpose(self, code: str) -> ConsentPurpose | None:
        """The active version of a purpose (the newest if, by mistake, there were two)."""
        row = self._session.scalars(
            select(ConsentPurposeRow)
            .where(ConsentPurposeRow.code == code, ConsentPurposeRow.status == PurposeStatus.ACTIVE)
            .order_by(ConsentPurposeRow.version.desc())
            .limit(1)
        ).first()
        if row is None:
            return None
        return ConsentPurpose(
            code=row.code,
            version=row.version,
            status=row.status,
            notice_hashes=cast(dict[Language, str], row.notice_hashes),
            created_on=row.created_on,
        )

    def add(self, event: ConsentEvent) -> ConsentEvent:
        """Insert the event with a new id; return it with the id and the server's time."""
        event_id = event.id or uuid4()
        created_at = self._session.execute(
            insert(ConsentEventRow)
            .values(
                id=event_id,
                subject_kind=event.subject_kind,
                subject_ref=event.subject_ref,
                purpose_code=event.purpose_code,
                purpose_version=event.purpose_version,
                granted=event.granted,
                age_confirmed=event.age_confirmed,
                notice_version=event.notice_version,
                notice_hash=event.notice_hash,
                policy_version=event.policy_version,
                channel=event.channel,
                locale=event.locale,
            )
            .returning(ConsentEventRow.created_at)
        ).scalar_one()
        return ConsentEvent(
            subject_ref=event.subject_ref,
            purpose_code=event.purpose_code,
            purpose_version=event.purpose_version,
            granted=event.granted,
            age_confirmed=event.age_confirmed,
            notice_version=event.notice_version,
            notice_hash=event.notice_hash,
            policy_version=event.policy_version,
            channel=event.channel,
            locale=event.locale,
            subject_kind=event.subject_kind,
            id=event_id,
            created_at=created_at,
        )

    def latest(
        self, subject_kind: SubjectKind, subject_ref: UUID, purpose_code: str
    ) -> ConsentEvent | None:
        """The newest event of a subject for a purpose, or None if it has none.

        The kind is part of the subject: an anonymous event that carries the id of an account
        says nothing about that account.
        """
        row = self._session.scalars(
            select(ConsentEventRow)
            .where(
                ConsentEventRow.subject_kind == subject_kind,
                ConsentEventRow.subject_ref == subject_ref,
                ConsentEventRow.purpose_code == purpose_code,
            )
            .order_by(ConsentEventRow.created_at.desc())
            .limit(1)
        ).first()
        return None if row is None else _event(row)

    def events_of(self, subject_kind: SubjectKind, subject_ref: UUID) -> list[ConsentEvent]:
        """Every event of a subject, oldest first."""
        rows = self._session.scalars(
            select(ConsentEventRow)
            .where(
                ConsentEventRow.subject_kind == subject_kind,
                ConsentEventRow.subject_ref == subject_ref,
            )
            .order_by(ConsentEventRow.created_at)
        )
        return [_event(row) for row in rows]


def _event(row: ConsentEventRow) -> ConsentEvent:
    return ConsentEvent(
        subject_ref=row.subject_ref,
        purpose_code=row.purpose_code,
        purpose_version=row.purpose_version,
        granted=row.granted,
        age_confirmed=row.age_confirmed,
        notice_version=row.notice_version,
        notice_hash=row.notice_hash,
        policy_version=row.policy_version,
        channel=row.channel,
        locale=cast(Language, row.locale),
        subject_kind=row.subject_kind,
        id=row.id,
        created_at=row.created_at,
    )
