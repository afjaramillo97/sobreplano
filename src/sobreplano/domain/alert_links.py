"""The signed link that stops the emails of an account without signing in (SPEC 17b).

The token carries the account's id and what it stops, never the email. It does not expire: the
link of an old email must still work. All it can do is stop emails.
"""

import base64
import binascii
import hashlib
import hmac
from uuid import UUID

from sobreplano.domain.consent import ALERTS

_ID_BYTES = 16
_TOKEN_LENGTH = 64  # 16 bytes of id and 32 of signature, in base64url without padding


def unsubscribe_token(key: bytes, user_id: UUID) -> str:
    """The token of an account's link, always the same one."""
    raw = user_id.bytes + _signature(key, user_id.bytes)
    return base64.urlsafe_b64encode(raw).decode()


def read_unsubscribe_token(key: bytes, token: str) -> UUID | None:
    """The account of a token, or None if it was not signed with this key."""
    if len(token) != _TOKEN_LENGTH or not token.isascii():
        return None
    try:
        raw = base64.b64decode(token, altchars=b"-_", validate=True)
    except binascii.Error:
        return None
    user_id, signature = raw[:_ID_BYTES], raw[_ID_BYTES:]
    if not hmac.compare_digest(signature, _signature(key, user_id)):
        return None
    return UUID(bytes=user_id)


def _signature(key: bytes, user_id: bytes) -> bytes:
    # The purpose is signed too: a link of another kind of email could not be used here.
    return hmac.new(
        key, b"unsubscribe:" + ALERTS.encode() + b":" + user_id, hashlib.sha256
    ).digest()
