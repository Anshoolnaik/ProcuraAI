"""LLM providers behind one small interface.

A provider makes exactly one attempt and translates failures into app.ai.errors. Retries,
fallback, validation and usage recording live in app.ai.client, so they behave identically for
Gemini and for the mock."""
import hashlib
import json
import math
import re
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol

import httpx

from app.ai.errors import (
    AIBadRequest, AIError, AIInvalidOutput, AIModelNotFound, AIProviderUnavailable,
    AIRateLimited, AITimeout,
)


@dataclass
class GenerationRequest:
    model: str
    system: str
    prompt: str
    json_schema: dict
    operation: str
    timeout_s: float
    thinking: str = "low"  # minimal | low | medium | high


@dataclass
class GenerationResult:
    text: str  # raw JSON text from the model
    input_tokens: int
    output_tokens: int  # includes "thinking" tokens, which are billed as output


@dataclass
class EmbeddingResult:
    vectors: list[list[float]]
    input_tokens: int


class Provider(Protocol):
    name: str

    def generate(self, req: GenerationRequest) -> GenerationResult: ...

    def embed(self, model: str, texts: list[str], dim: int, task: str,
              timeout_s: float) -> EmbeddingResult: ...


def estimate_tokens(text: str) -> int:
    return max(1, math.ceil(len(text) / 4))


# --- Gemini ---------------------------------------------------------------------------------

class GeminiProvider:
    name = "gemini"

    def __init__(self, api_key: str):
        from google import genai  # imported lazily so tests without the SDK configured still run
        from google.genai import types

        if not api_key:
            raise AIBadRequest("GEMINI_API_KEY is not set")
        self._types = types
        # The SDK's own retry is disabled (1 attempt): retries are our policy, in AIClient.
        self._client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(retry_options=types.HttpRetryOptions(attempts=1)),
        )

    def generate(self, req: GenerationRequest) -> GenerationResult:
        t = self._types
        config = t.GenerateContentConfig(
            system_instruction=req.system,
            temperature=0,
            response_mime_type="application/json",
            response_json_schema=req.json_schema,
            thinking_config=t.ThinkingConfig(thinking_level=req.thinking.upper()),
            http_options=t.HttpOptions(timeout=int(req.timeout_s * 1000)),
        )
        try:
            res = self._client.models.generate_content(
                model=req.model, contents=req.prompt, config=config
            )
        except Exception as e:  # noqa: BLE001 - translated below
            raise _translate(e) from e
        usage = res.usage_metadata
        text = res.text or ""
        if not text.strip():
            reason = getattr(res.candidates[0], "finish_reason", None) if res.candidates else None
            raise AIInvalidOutput(f"empty response (finish_reason={reason})")
        return GenerationResult(
            text=text,
            input_tokens=(usage.prompt_token_count or 0) if usage else estimate_tokens(req.prompt),
            output_tokens=((usage.candidates_token_count or 0) + (usage.thoughts_token_count or 0))
            if usage else estimate_tokens(text),
        )

    def embed(self, model, texts, dim, task, timeout_s) -> EmbeddingResult:
        t = self._types
        try:
            # One Content per text: gemini-embedding-2 is multimodal and merges a plain list of
            # strings into a single embedding; separate Content objects give one vector each.
            res = self._client.models.embed_content(
                model=model, contents=[t.Content(parts=[t.Part(text=x)]) for x in texts],
                config=t.EmbedContentConfig(
                    output_dimensionality=dim, task_type=task,
                    http_options=t.HttpOptions(timeout=int(timeout_s * 1000)),
                ),
            )
        except Exception as e:  # noqa: BLE001
            raise _translate(e) from e
        return EmbeddingResult(
            vectors=[list(e.values) for e in res.embeddings],
            input_tokens=sum(estimate_tokens(x) for x in texts),  # API returns no token count
        )


def _translate(e: Exception) -> AIError:
    from google.genai import errors as genai_errors

    if isinstance(e, AIError):
        return e
    if isinstance(e, (httpx.TimeoutException, TimeoutError)):
        return AITimeout(type(e).__name__)
    if isinstance(e, (httpx.TransportError, ConnectionError)):
        return AIProviderUnavailable(type(e).__name__)
    if isinstance(e, genai_errors.APIError):
        code = e.code or 0
        status = getattr(e, "status", "") or ""
        if code == 429:
            return AIRateLimited(f"HTTP 429 {status}", retry_after=_retry_after(e))
        if code == 404:
            return AIModelNotFound(f"HTTP 404 {status}")
        if code in (408, 504):
            return AITimeout(f"HTTP {code} {status}")
        if code >= 500:
            return AIProviderUnavailable(f"HTTP {code} {status}")
        return AIBadRequest(f"HTTP {code} {status}")
    return AIProviderUnavailable(type(e).__name__)


def _retry_after(e) -> float | None:
    """Gemini puts a retryDelay like '17s' in the error details."""
    m = re.search(r"retryDelay['\"]?\s*[:=]\s*['\"]?(\d+(?:\.\d+)?)s", str(getattr(e, "details", "")) + str(e))
    return float(m.group(1)) if m else None


# --- Mock -----------------------------------------------------------------------------------

MockHandler = Callable[[GenerationRequest], dict]
MOCK_HANDLERS: dict[str, MockHandler] = {}


def mock_handler(operation: str):
    """Register a deterministic mock implementation for an operation (used by tests, offline
    demos and evaluations without an API key)."""
    def register(fn: MockHandler) -> MockHandler:
        MOCK_HANDLERS[operation] = fn
        return fn
    return register


@mock_handler("health_check")
def _mock_health(req: GenerationRequest) -> dict:
    return {"status": "ok", "message": "Mock provider is responding."}


@dataclass
class MockProvider:
    """Deterministic, offline provider.

    `faults` lets tests script failures: each call pops the next entry ("timeout", "rate_limit",
    "quota_exhausted", "server_error", "not_found", "invalid_json", "schema_violation", or None for
    success)."""

    name: str = "mock"
    faults: deque = field(default_factory=deque)
    calls: list[str] = field(default_factory=list)  # models called, in order (for tests)

    def _fault(self, model: str) -> str | None:
        self.calls.append(model)
        return self.faults.popleft() if self.faults else None

    def generate(self, req: GenerationRequest) -> GenerationResult:
        fault = self._fault(req.model)
        if fault == "timeout":
            raise AITimeout("mock timeout")
        if fault == "rate_limit":
            raise AIRateLimited("mock 429", retry_after=0.01)
        if fault == "quota_exhausted":  # like Gemini's daily free-tier quota error
            raise AIRateLimited("mock 429 quota", retry_after=42696)
        if fault == "server_error":
            raise AIProviderUnavailable("mock 503")
        if fault == "not_found":
            raise AIModelNotFound("mock 404")
        handler = MOCK_HANDLERS.get(req.operation)
        if handler is None:
            raise AIBadRequest(f"no mock handler for operation '{req.operation}'")
        data = handler(req)
        if fault == "schema_violation":
            data = {"unexpected": "shape"}
        text = "{not valid json" if fault == "invalid_json" else json.dumps(data)
        return GenerationResult(text=text, input_tokens=estimate_tokens(req.system + req.prompt),
                                output_tokens=estimate_tokens(text))

    def embed(self, model, texts, dim, task, timeout_s) -> EmbeddingResult:
        fault = self._fault(model)
        if fault == "timeout":
            raise AITimeout("mock timeout")
        if fault == "server_error":
            raise AIProviderUnavailable("mock 503")
        return EmbeddingResult(vectors=[hashed_embedding(t, dim) for t in texts],
                               input_tokens=sum(estimate_tokens(t) for t in texts))


_WORD = re.compile(r"[a-z0-9]+")


def hashed_embedding(text: str, dim: int) -> list[float]:
    """Deterministic bag-of-words vector (feature hashing over words and word pairs), L2-normalised.
    Texts sharing vocabulary get high cosine similarity, which is enough to exercise retrieval
    offline. It is not semantic like a real embedding model."""
    words = _WORD.findall(text.lower())
    vec = [0.0] * dim
    for token in words + [f"{a}_{b}" for a, b in zip(words, words[1:])]:
        h = int.from_bytes(hashlib.blake2b(token.encode(), digest_size=8).digest(), "big")
        vec[h % dim] += 1.0 if (h >> 63) & 1 else -1.0
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]
