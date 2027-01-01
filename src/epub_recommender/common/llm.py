"""Asks an AI model for structured data (ADR-006). Prompts, prices and budgets belong to the app.

The model gets no tools, and its answer is untrusted: it must match the schema, and even then it's only data.
Errors never carry the prompt or the answer, so they are safe to log.
"""
from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol

import jsonschema

TIMEOUT = 60  # seconds for each try
TRIES = 3  # when the service is busy or the connection drops; the libraries wait longer each time
# Fixed here, because both libraries would follow an environment variable, and then another program could decide where the key goes.
OPENAI = "https://api.openai.com/v1"
GEMINI = "https://generativelanguage.googleapis.com/"
ANSWERS = 2  # how often `ask` asks for an answer that fits
MOST_CALLS = TRIES * ANSWERS  # that one question can lead to


@dataclass(frozen=True)
class Usage:
    """Tokens to pay for, whether or not the answer was usable."""
    tokens_in: int = 0
    tokens_out: int = 0

    def __add__(self, other: Usage) -> Usage:
        return Usage(self.tokens_in + other.tokens_in, self.tokens_out + other.tokens_out)


@dataclass(frozen=True)
class Reply:
    text: str
    usage: Usage


@dataclass(frozen=True)
class Answer:
    data: dict[str, Any]
    usage: Usage


class LLMError(Exception):
    """No usable answer. The message is safe to show. `usage` still has to be paid for and logged.

    `may_be_billed`: the connection failed after the question was sent, so nobody knows what it cost.
    """

    def __init__(self, message: str, usage: Usage | None = None, may_be_billed: bool = False) -> None:
        super().__init__(message)
        self.usage = usage or Usage()
        self.may_be_billed = may_be_billed


class Provider(Protocol):
    def complete(self, system: str, user: str, schema: Mapping[str, Any]) -> Reply:
        """Ask once for JSON that follows `schema`. Raises LLMError if the service can't answer."""


class OpenAIProvider:
    def __init__(self, api_key: str, model: str, base_url: str = OPENAI, **options: Any) -> None:
        from openai import DefaultHttpxClient, OpenAI  # here, because it's slow to import and often not needed
        self.model = model
        self.options = options  # such as a limit on the answer; models differ in what they accept
        self.client = OpenAI(api_key=api_key, base_url=base_url, timeout=TIMEOUT, max_retries=TRIES - 1,
                             http_client=DefaultHttpxClient(timeout=TIMEOUT, trust_env=False))  # no proxy from the environment either

    def complete(self, system: str, user: str, schema: Mapping[str, Any]) -> Reply:
        try:
            reply = self.client.chat.completions.create(
                model=self.model, **self.options,
                messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                response_format={"type": "json_schema",
                                 "json_schema": {"name": "answer", "strict": True, "schema": dict(schema)}})
        except Exception as error:  # noqa: BLE001 - whatever the library or network raises
            raise _unavailable(error, getattr(error, "status_code", None)) from None
        used = reply.usage
        return Reply(reply.choices[0].message.content or "",
                     Usage(used.prompt_tokens, used.completion_tokens) if used else Usage())


class GeminiProvider:
    def __init__(self, api_key: str, model: str, base_url: str = GEMINI) -> None:
        from google import genai
        from google.genai import types
        self.model = model
        self.client = genai.Client(api_key=api_key, vertexai=False, http_options=types.HttpOptions(
            base_url=base_url, client_args={"trust_env": False}, timeout=TIMEOUT * 1000, retry_options=types.HttpRetryOptions(attempts=TRIES)))

    def complete(self, system: str, user: str, schema: Mapping[str, Any]) -> Reply:
        try:
            reply = self.client.models.generate_content(model=self.model, contents=user, config={
                "system_instruction": system, "temperature": 0,
                "response_mime_type": "application/json", "response_json_schema": dict(schema)})
            text = reply.text or ""
        except Exception as error:  # noqa: BLE001 - whatever the library or network raises
            raise _unavailable(error, getattr(error, "code", None)) from None
        used = reply.usage_metadata
        # Thinking tokens are billed as output but counted separately.
        return Reply(text, Usage(used.prompt_token_count or 0,
                                 (used.candidates_token_count or 0) + (used.thoughts_token_count or 0))
                     if used else Usage())


class NullProvider:
    """Stands in when AI is off, so callers use their offline path."""

    def __init__(self, api_key: str = "", model: str = "") -> None:
        pass

    def complete(self, system: str, user: str, schema: Mapping[str, Any]) -> Reply:
        raise LLMError("AI is turned off.")


PROVIDERS = {"openai": OpenAIProvider, "gemini": GeminiProvider, "none": NullProvider}


def connect(provider: str, api_key: str, model: str, **options: Any) -> Provider:
    """`options` go to the service with every question. Only OpenAI's are supported."""
    return PROVIDERS[provider](api_key, model, **options)


def ask(provider: Provider, system: str, user: str, schema: Mapping[str, Any]) -> Answer:
    """An answer that matches `schema`. An answer that doesn't is asked for once more, then refused."""
    usage = Usage()
    for _ in range(ANSWERS):
        try:
            reply = provider.complete(system, user, schema)
        except LLMError as error:
            raise LLMError(str(error), usage + error.usage, error.may_be_billed) from None
        usage += reply.usage
        try:
            data = json.loads(reply.text)
            jsonschema.validate(data, schema)
        except (ValueError, RecursionError, jsonschema.ValidationError):
            continue
        return Answer(data, usage)
    raise LLMError("The AI service gave an answer the app couldn't use.", usage)


def _unavailable(error: Exception, status: int | None) -> LLMError:
    if status in (401, 403):
        return LLMError("The AI service refused the API key.")
    if status == 404:
        return LLMError("The AI service doesn't have this model. It may have been retired.")
    if status == 429:
        return LLMError("The AI service says the limit was reached. Wait a while, or check your plan with the provider.")
    return LLMError(f"The AI service couldn't be reached or had a problem ({type(error).__name__}).",
                    may_be_billed=status is None)
