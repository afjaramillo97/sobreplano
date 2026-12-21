"""Classifier of watched items over Chat Completions with a closed schema (SPEC 15c).

The model sees only bounded fields of the item (title, kind, number, date, entity and an
excerpt of at most 2,000 characters) and the corpus index; its answer is a closed schema whose
slugs and summary are checked again in the domain. Nothing it says runs anything: at most an
issue is opened.
"""

import json
from collections.abc import Mapping, Sequence
from decimal import Decimal
from typing import Literal

import openai
from openai import OpenAI
from pydantic import BaseModel, ConfigDict

from sobreplano.domain.advisor import LlmCall
from sobreplano.domain.errors import ClassificationError
from sobreplano.domain.watch import (
    ChangeKind,
    Classification,
    CorpusEntry,
    Relevance,
    WatchItem,
    classification,
)
from sobreplano.infrastructure.llm.prompt_store import APP_PROMPTS, load_prompt
from sobreplano.infrastructure.llm.providers import PROVIDERS, estimate_cost_usd

PROMPT = load_prompt(APP_PROMPTS, "watch_classifier")
MAX_COMPLETION_TOKENS = 600
REQUEST_TIMEOUT_SECONDS = 60.0
DEFAULT_MODEL = "openai:gpt-6-luna"
_TAGS = ("<item>", "</item>", "<corpus>", "</corpus>")


class ClassifierAnswer(BaseModel):
    """The closed schema the model must answer with."""

    model_config = ConfigDict(extra="forbid")

    relevant: Literal["yes", "no", "unsure"]
    affects: list[str]
    change: Literal[
        "new_norm", "amendment", "repeal", "minimum_wage", "program", "page_update", "draft"
    ]
    summary: str  # cut and cleaned by the domain
    confidence: float


class OpenAIClassifier:
    """Classifier with `chat.completions.parse`, no temperature (reasoning models reject it)."""

    def __init__(
        self, client: OpenAI, *, model: str, api_model: str, extra: Mapping[str, object]
    ) -> None:
        self._client = client
        self._model = model
        self._api_model = api_model
        self._extra = dict(extra)

    @property
    def model(self) -> str:
        """The configured "provider:model"."""
        return self._model

    def classify(self, item: WatchItem, corpus: Sequence[CorpusEntry]) -> Classification:
        """Ask the model about one item.

        Raises:
            ClassificationError: if the API fails, or the answer is cut off, refused or empty.
        """
        try:
            completion = self._client.chat.completions.parse(
                model=self._api_model,
                messages=[
                    {"role": "system", "content": PROMPT.text},
                    {"role": "user", "content": user_message(item, corpus)},
                ],
                response_format=ClassifierAnswer,
                max_completion_tokens=MAX_COMPLETION_TOKENS,
                **self._extra,  # pyright: ignore[reportArgumentType]
            )
        except (openai.LengthFinishReasonError, openai.ContentFilterFinishReasonError) as error:
            raise ClassificationError(f"{self._model}: answer cut off or filtered") from error
        except openai.APIError as error:
            raise ClassificationError(
                f"{self._model}: API error: {type(error).__name__}"
            ) from error
        choice = completion.choices[0]
        if choice.message.refusal:
            raise ClassificationError(f"{self._model} refused the item")
        parsed = choice.message.parsed
        usage = completion.usage
        if parsed is None or usage is None:
            raise ClassificationError(f"{self._model}: empty answer")
        cost = estimate_cost_usd(self._model, usage.prompt_tokens, usage.completion_tokens)
        call = LlmCall(
            model=self._model,
            input_tokens=usage.prompt_tokens,
            output_tokens=usage.completion_tokens,
            cost_usd=Decimal(str(cost)) if cost is not None else None,
            prompt_version=PROMPT.version,
        )
        return classification(
            relevant=Relevance(parsed.relevant),
            affects=parsed.affects,
            change=ChangeKind(parsed.change),
            summary=parsed.summary,
            confidence=parsed.confidence,
            known_slugs=[entry.slug for entry in corpus],
            call=call,
        )


def user_message(item: WatchItem, corpus: Sequence[CorpusEntry]) -> str:
    """The item's bounded fields and the corpus index, each in its own tagged block.

    The tags are removed from the item's text, so a page cannot close its block early.
    """
    fields = {
        "title": item.title,
        "kind": item.kind.value,
        "number": item.number,
        "date": item.issued_on.isoformat() if item.issued_on else None,
        "entity": item.entity,
        "excerpt": item.excerpt,
    }
    data = json.dumps(fields, ensure_ascii=False, indent=1)
    for tag in _TAGS:
        data = data.replace(tag, "")
    index = "\n".join(
        f"- {entry.slug}: {entry.title}"
        + (f" ({'; '.join(entry.headings)})" if entry.headings else "")
        for entry in corpus
    )
    return f"<corpus>\n{index}\n</corpus>\n<item>\n{data}\n</item>"


def build_classifier(api_key: str | None, model: str = DEFAULT_MODEL) -> OpenAIClassifier:
    """The classifier for "provider:model" with the provider's API key.

    Raises:
        ClassificationError: if the key is missing, or the model is not "provider:model" of a
            known provider.
    """
    provider_name, _, api_model = model.partition(":")
    provider = PROVIDERS.get(provider_name)
    if provider is None or not api_model:
        raise ClassificationError(f"unknown model {model!r}; known providers: {sorted(PROVIDERS)}")
    if not api_key:
        raise ClassificationError(f"{provider.api_key_variable} is not set")
    client = OpenAI(api_key=api_key, base_url=provider.base_url, timeout=REQUEST_TIMEOUT_SECONDS)
    return OpenAIClassifier(client, model=model, api_model=api_model, extra=provider.extra)
