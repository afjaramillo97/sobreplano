"""Integration tests for consent_events: append-only, with the purge switch, and its checks."""

from collections.abc import Iterator
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

pytestmark = pytest.mark.integration

ES_HASH = "74dbf30eefc2c20a4824e3968b7311f6f6b082858d3e504c0f37a6e6adfc1c2b"
INSERT = text(
    """
    INSERT INTO consent_events (id, subject_kind, subject_ref, purpose_code, purpose_version,
        granted, age_confirmed, notice_version, notice_hash, policy_version, channel, locale)
    VALUES (:id, 'anon', :subject, 'advisor_profile', 1, :granted, :age, 1, :hash, 1, 'web',
        'es')
    """
)


def insert_event(
    session: Session, *, granted: bool = True, age: bool = True, digest: str = ES_HASH
) -> UUID:
    event_id = uuid4()
    session.execute(
        INSERT,
        {"id": event_id, "subject": uuid4(), "granted": granted, "age": age, "hash": digest},
    )
    return event_id


@pytest.fixture
def event_id(session: Session) -> Iterator[UUID]:
    yield insert_event(session)


def test_the_advisor_profile_purpose_is_seeded(session: Session) -> None:
    rows = session.execute(
        text(
            "SELECT version, status, notice_hashes FROM consent_purposes"
            " WHERE code = 'advisor_profile' ORDER BY version"
        )
    ).all()
    # The v1 stays, retired: its events are the proof of who accepted it (SPEC 17b).
    assert [(row.version, row.status) for row in rows] == [(1, "retired"), (2, "active")]
    assert rows[0].notice_hashes["es"] == ES_HASH


def test_update_is_rejected(session: Session, event_id: UUID) -> None:
    with pytest.raises(DBAPIError, match="append-only"):
        session.execute(
            text("UPDATE consent_events SET granted = false WHERE id = :id"), {"id": event_id}
        )


def test_delete_is_rejected(session: Session, event_id: UUID) -> None:
    with pytest.raises(DBAPIError, match="append-only"):
        session.execute(text("DELETE FROM consent_events WHERE id = :id"), {"id": event_id})


def test_truncate_is_rejected(session: Session, event_id: UUID) -> None:
    with pytest.raises(DBAPIError, match="append-only"):
        session.execute(text("TRUNCATE consent_events"))


def test_the_purge_switch_allows_delete(session: Session, event_id: UUID) -> None:
    session.execute(text("SET LOCAL sobreplano.consent_purge = 'on'"))
    session.execute(text("DELETE FROM consent_events WHERE id = :id"), {"id": event_id})
    remaining = session.execute(
        text("SELECT count(*) FROM consent_events WHERE id = :id"), {"id": event_id}
    ).scalar_one()
    assert remaining == 0


def test_granted_without_age_is_rejected(session: Session) -> None:
    with pytest.raises(IntegrityError, match="granted_needs_age"), session.begin_nested():
        insert_event(session, granted=True, age=False)


def test_a_withdrawal_needs_no_age(session: Session) -> None:
    insert_event(session, granted=False, age=False)


def test_unknown_purpose_is_rejected(session: Session) -> None:
    with pytest.raises(IntegrityError, match="fk_consent_events"), session.begin_nested():
        session.execute(
            text(
                """
                INSERT INTO consent_events (id, subject_kind, subject_ref, purpose_code,
                    purpose_version, granted, age_confirmed, notice_version, notice_hash,
                    policy_version, channel, locale)
                VALUES (:id, 'anon', :id, 'advisor_profile', 9, true, true, 9, :hash, 1, 'web',
                    'es')
                """
            ),
            {"id": uuid4(), "hash": ES_HASH},
        )


def test_a_hash_that_is_not_sha256_is_rejected(session: Session) -> None:
    with pytest.raises(IntegrityError, match="notice_hash_sha256"), session.begin_nested():
        insert_event(session, digest="Z" * 64)
