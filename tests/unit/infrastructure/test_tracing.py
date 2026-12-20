"""Unit tests for Langfuse tracing: off without keys, so nothing is sent and nothing fails."""

from typing import Any

import pytest
from langchain_core.messages import HumanMessage
from pydantic import SecretStr

from sobreplano.domain.subsidy import CajaOption, IncomeBracket, SubsidyProfile, profile_context
from sobreplano.infrastructure.advisor.tracing import (
    flush_tracing,
    langfuse_callbacks,
    langfuse_client,
    mask_trace_data,
    score_trace,
    shutdown_tracing,
    traced_span,
    tracing_enabled,
)
from sobreplano.infrastructure.settings import Settings


def settings(**overrides: Any) -> Settings:
    return Settings(database_url="postgresql+psycopg://x", **overrides)


@pytest.mark.parametrize(
    "keys",
    [
        {},
        {"langfuse_public_key": "pk-lf-test"},
        {"langfuse_secret_key": SecretStr("sk-lf-test")},
        {"langfuse_public_key": "pk-lf-test", "langfuse_secret_key": SecretStr("")},
    ],
)
def test_without_both_keys_there_are_no_callbacks(keys: dict[str, Any]) -> None:
    off = settings(**keys)
    assert not tracing_enabled(off)
    assert langfuse_callbacks(off) == []
    assert langfuse_client(off) is None


def test_without_keys_spans_scores_and_flush_do_nothing() -> None:
    off = settings()
    with traced_span(off, "eval S1 r1 t1", input="Hola", session_id="t", tags=["eval"]) as trace_id:
        assert trace_id is None
    score_trace(off, "trace", "check.grounded", True)
    flush_tracing(off)
    shutdown_tracing(off)


def test_both_keys_enable_tracing() -> None:
    on = settings(langfuse_public_key="pk-lf-test", langfuse_secret_key=SecretStr("sk-lf-test"))
    assert tracing_enabled(on)
    assert on.langfuse_base_url == "https://us.cloud.langfuse.com"


# --- SPEC 15b: what Langfuse may keep ---

PROFILE_TEXT = profile_context(SubsidyProfile(IncomeBracket.UP_TO_2, CajaOption.COMFAMA))


def test_the_profile_message_never_reaches_langfuse() -> None:
    data = [
        {"role": "system", "content": "Eres el asesor."},
        {"role": "system", "content": PROFILE_TEXT},
        {"role": "user", "content": "¿Cuánto subsidio?"},
    ]
    masked = mask_trace_data(data=data)
    assert masked[1] == {"role": "system", "content": "[perfil de subsidio]"}
    assert masked[0] == data[0] and masked[2] == data[2]
    assert "up_to_2" not in str(masked) and "comfama" not in str(masked)


def test_sensitive_sentences_are_masked_everywhere() -> None:
    data = {
        "messages": [HumanMessage("Tengo VIH. ¿Qué proyectos hay en Bello?")],
        "output": ("Mi hijo tiene autismo.", 3),
        "metadata": {"tags": ["api"]},
    }
    masked = mask_trace_data(data=data)
    assert masked["messages"][0].content == "[dato sensible] ¿Qué proyectos hay en Bello?"
    assert masked["output"] == ["[dato sensible]", 3]
    assert masked["metadata"] == {"tags": ["api"]}


def test_text_without_sensitive_data_is_kept() -> None:
    assert mask_trace_data(data="Apartamentos para personas con discapacidad") == (
        "Apartamentos para personas con discapacidad"
    )


def test_the_client_is_built_with_the_mask() -> None:
    client = langfuse_client(
        settings(langfuse_public_key="pk-lf-mask", langfuse_secret_key=SecretStr("sk-lf-mask"))
    )
    assert client is not None
    assert client._mask is mask_trace_data  # pyright: ignore[reportPrivateUsage]


def test_bracket_codes_in_tool_calls_are_masked() -> None:
    data = {"name": "caja_subsidy_bracket", "args": {"bracket": "over_2_up_to_4"}}
    masked = mask_trace_data(data=[data, '{"bracket":"up_to_2","max_subsidy_smmlv":30.0}'])
    assert masked == [
        {"name": "caja_subsidy_bracket", "args": {"bracket": "[perfil de subsidio]"}},
        '{"bracket":"[perfil de subsidio]","max_subsidy_smmlv":30.0}',
    ]
