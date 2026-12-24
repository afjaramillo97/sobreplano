"""The signed unsubscribe link (SPEC 17b)."""

from uuid import uuid4

import pytest

from sobreplano.domain.alert_links import read_unsubscribe_token, unsubscribe_token

KEY = b"a key only for the tests"


def test_a_token_says_whose_it_is_and_nothing_else() -> None:
    user = uuid4()
    token = unsubscribe_token(KEY, user)
    assert read_unsubscribe_token(KEY, token) == user
    assert unsubscribe_token(KEY, user) == token
    assert token.replace("-", "").replace("_", "").isalnum()  # goes in a URL as it is


def test_a_token_that_was_touched_is_refused() -> None:
    token = unsubscribe_token(KEY, uuid4())
    for position in (0, 10, 30, 63):
        other = "A" if token[position] != "A" else "B"
        assert read_unsubscribe_token(KEY, token[:position] + other + token[position + 1 :]) is None


@pytest.mark.parametrize("token", ["", "x", "=" * 64, "ñ" * 64, "A" * 64, "!" * 64, "A" * 65])
def test_anything_else_is_refused(token: str) -> None:
    assert read_unsubscribe_token(KEY, token) is None


def test_another_key_signs_nothing_here() -> None:
    assert read_unsubscribe_token(KEY, unsubscribe_token(b"another", uuid4())) is None
