"""SQL query of the accounts that asked for the alerts, with their address (SPEC 17b)."""

from sqlalchemy import text
from sqlalchemy.orm import Session

from sobreplano.domain.alerts import AlertFrequency, AlertPreferences, AlertRecipient

# The last answer of each account, only if it was a yes to the version of the notice in force:
# what GET /me/alerts calls "granted". The address is the verified one of Supabase Auth.
_RECIPIENTS = text("""
    SELECT a.user_id, u.email, answer.created_at AS granted_at,
           coalesce(p.projects, true) AS projects, coalesce(p.searches, true) AS searches,
           coalesce(p.subsidy, false) AS subsidy, coalesce(p.wage, false) AS wage,
           coalesce(p.frequency, 'daily') AS frequency, p.resumed_at
    FROM public.accounts a
    JOIN auth.users u ON u.id = a.user_id
    JOIN LATERAL (
        SELECT e.granted, e.purpose_version, e.created_at
        FROM public.consent_events e
        WHERE e.subject_kind = 'user' AND e.subject_ref = a.user_id AND e.purpose_code = 'alerts'
        ORDER BY e.created_at DESC
        LIMIT 1
    ) answer ON answer.granted
    LEFT JOIN public.alert_preferences p ON p.user_id = a.user_id
    WHERE p.paused_reason IS NULL
      AND u.email IS NOT NULL
      AND answer.purpose_version = (
          SELECT max(version) FROM public.consent_purposes
          WHERE code = 'alerts' AND status = 'active'
      )
    ORDER BY a.user_id
""")


class SqlAlertRecipientQuery:
    """AlertRecipientQuery over the accounts, their consent events and their preferences."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def recipients(self) -> list[AlertRecipient]:
        """Every account with the permission in force and its emails not paused."""
        return [
            AlertRecipient(
                user_id=row.user_id,
                email=row.email,
                granted_at=row.granted_at,
                preferences=AlertPreferences(
                    projects=row.projects,
                    searches=row.searches,
                    subsidy=row.subsidy,
                    wage=row.wage,
                    frequency=AlertFrequency(row.frequency),
                    resumed_at=row.resumed_at,
                ),
            )
            for row in self._session.execute(_RECIPIENTS)
        ]
