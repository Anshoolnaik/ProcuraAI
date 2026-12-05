"""The single entry point for every AI call in the application.

    result = get_ai_client().generate_structured(ctx, schema=MySchema, system=..., prompt=...)

Policy, in order:
1. Per-organization rate limit (our own budget, so one tenant cannot exhaust the shared quota).
2. Try the primary model; on retryable errors (timeout, 429, 5xx) back off exponentially with
   jitter (honouring the provider's retry-after hint) up to `llm_max_retries` attempts.
3. If the model answers with JSON that fails schema validation, ask once more with the validation
   errors (a "repair" attempt). Never accept unvalidated output.
4. If the primary model is exhausted or does not exist, repeat on the fallback model.
5. A total deadline bounds the whole call.
6. Exactly one usage row is written per call, success or failure, in its own transaction, with
   metadata only (tokens, cost, latency, attempts, model, error type), never content.
"""
import hashlib
import json
import logging
import random
import threading
import time
import uuid
from collections import defaultdict, deque
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from typing import Generic, TypeVar

from pydantic import BaseModel, ValidationError

from app.ai.errors import (
    AIError, AIInvalidOutput, AIModelNotFound, AIQuotaExceeded, AITimeout,
)
from app.ai.pricing import estimate_cost
from app.ai.providers import GeminiProvider, GenerationRequest, MockProvider, Provider
from app.core.config import Settings, get_settings
from app.db.session import SessionLocal
from app.models.ai_request import AIRequest

log = logging.getLogger("procura.ai")
T = TypeVar("T", bound=BaseModel)


@dataclass(frozen=True)
class AICallContext:
    """Who the call is for. org_id scopes usage records (and rate limits) to the tenant."""
    org_id: uuid.UUID | None
    user_id: uuid.UUID | None
    operation: str  # e.g. "document_extraction", "policy_answer", "health_check"
    workflow_run_id: uuid.UUID | None = None


@dataclass
class CallStats:
    attempts: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost: Decimal = Decimal("0")
    model: str = ""
    fallback_used: bool = False
    started: float = 0.0


@dataclass
class StructuredResult(Generic[T]):
    data: T
    model: str
    fallback_used: bool
    attempts: int
    input_tokens: int
    output_tokens: int
    latency_ms: int
    request_id: uuid.UUID | None


@dataclass
class EmbeddingCallResult:
    vectors: list[list[float]]
    model: str
    input_tokens: int


class OrgRateLimiter:
    """Sliding one-minute window per organization, in process memory. Good enough for a single API
    instance; a multi-instance deployment would move this to Redis."""

    def __init__(self, per_minute: int, clock: Callable[[], float] = time.monotonic):
        self.per_minute = per_minute
        self.clock = clock
        self._hits: dict[object, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def acquire(self, org_id) -> None:
        now = self.clock()
        with self._lock:
            hits = self._hits[org_id]
            while hits and now - hits[0] >= 60:
                hits.popleft()
            if len(hits) >= self.per_minute:
                raise AIQuotaExceeded(f"limit {self.per_minute}/min")
            hits.append(now)


def record_usage(ctx: AICallContext, *, provider: str, stats: CallStats, status: str,
                 latency_ms: int, prompt: str, error: AIError | None) -> uuid.UUID | None:
    """Write the usage row in its own session, so it survives even if the caller's transaction is
    rolled back. Failures to record are logged, never raised: observability must not break the
    business operation."""
    row_id = uuid.uuid4()
    try:
        with SessionLocal() as db:
            db.add(AIRequest(
                id=row_id, org_id=ctx.org_id, user_id=ctx.user_id,
                workflow_run_id=ctx.workflow_run_id, operation=ctx.operation, provider=provider,
                model=stats.model, status=status, fallback_used=stats.fallback_used,
                attempts=stats.attempts, input_tokens=stats.input_tokens,
                output_tokens=stats.output_tokens,
                total_tokens=stats.input_tokens + stats.output_tokens,
                estimated_cost_usd=stats.cost, latency_ms=latency_ms,
                error_type=error.error_type if error else None,
                error_detail=error.detail if error else None,
                input_chars=len(prompt),
                input_sha256=hashlib.sha256(prompt.encode()).hexdigest(),
            ))
            db.commit()
    except Exception:  # noqa: BLE001
        log.exception("ai_usage_record_failed op=%s", ctx.operation)
        return None
    return row_id


class AIClient:
    def __init__(self, provider: Provider, settings: Settings | None = None, *,
                 sleep: Callable[[float], None] = time.sleep,
                 clock: Callable[[], float] = time.monotonic,
                 recorder: Callable[..., uuid.UUID | None] = record_usage,
                 limiter: OrgRateLimiter | None = None):
        self.provider = provider
        self.settings = settings or get_settings()
        self.sleep = sleep
        self.clock = clock
        self.recorder = recorder
        self.limiter = limiter or OrgRateLimiter(self.settings.ai_requests_per_minute_per_org, clock)
        # model -> clock time until which it is skipped (its quota window is closed)
        self._cooldown: dict[str, float] = {}
        self._cooldown_lock = threading.Lock()

    @property
    def models(self) -> list[str]:
        s = self.settings
        if isinstance(self.provider, MockProvider) and s.llm_provider == "mock":
            primary, fallback = "mock", "mock-fallback"
        else:
            primary, fallback = s.llm_model, s.llm_fallback_model
        return [primary] + ([fallback] if fallback and fallback != primary else [])

    # --- structured generation --------------------------------------------------------------

    def generate_structured(self, ctx: AICallContext, *, schema: type[T], system: str,
                            prompt: str, thinking: str | None = None) -> StructuredResult[T]:
        s = self.settings
        stats = CallStats(started=self.clock())
        json_schema = provider_schema(schema)  # constraints are validated locally instead
        repair_note = ""
        repaired = False
        last_error: AIError | None = None

        try:
            self.limiter.acquire(ctx.org_id)
            models = self._available_models()
            for index, model in enumerate(models):
                stats.fallback_used = model != self.models[0]
                for attempt in range(1, s.llm_max_retries + 1):
                    remaining = s.llm_total_deadline_seconds - (self.clock() - stats.started)
                    if remaining <= 0:
                        raise AITimeout("total deadline exceeded")
                    stats.attempts += 1
                    stats.model = model
                    try:
                        res = self.provider.generate(GenerationRequest(
                            model=model, system=system, prompt=prompt + repair_note,
                            json_schema=json_schema, operation=ctx.operation,
                            timeout_s=min(s.llm_timeout_seconds, remaining),
                            thinking=thinking or s.llm_thinking_level,
                        ))
                        stats.input_tokens += res.input_tokens
                        stats.output_tokens += res.output_tokens
                        stats.cost += estimate_cost(model, res.input_tokens, res.output_tokens)
                        data = parse_structured(res.text, schema)
                        return self._success(ctx, stats, prompt, data)
                    except AIInvalidOutput as e:
                        last_error = e
                        if repaired:
                            break  # one repair per call; then let the fallback model try
                        repaired = True
                        repair_note = (
                            "\n\nYour previous reply was rejected by the validator: "
                            f"{e.detail}. Reply again with only JSON matching the schema."
                        )
                    except AIModelNotFound as e:
                        last_error = e
                        break  # this model is gone; go straight to the fallback
                    except AIError as e:
                        last_error = e
                        if not e.retryable:
                            raise
                        if attempt == s.llm_max_retries:
                            break
                        wait = self._backoff(attempt, e.retry_after)
                        if wait is None:
                            # The provider says this model's quota reopens later than we are
                            # willing to wait: rest it and move to the fallback now.
                            self._rest(model, e.retry_after)
                            break
                        remaining = s.llm_total_deadline_seconds - (self.clock() - stats.started)
                        if wait >= remaining:
                            raise AITimeout("total deadline would be exceeded while backing off")
                        self.sleep(wait)
            raise last_error or AIError("no model attempted")
        except AIError as e:
            self._failure(ctx, stats, prompt, e)
            raise

    # --- embeddings -------------------------------------------------------------------------

    def embed(self, ctx: AICallContext, texts: list[str], *, task: str = "RETRIEVAL_DOCUMENT",
              batch_size: int = 50) -> EmbeddingCallResult:
        s = self.settings
        model = "mock" if isinstance(self.provider, MockProvider) and s.llm_provider == "mock" \
            else s.embedding_model
        stats = CallStats(started=self.clock(), model=model)
        joined = "\n".join(texts)
        vectors: list[list[float]] = []
        try:
            self.limiter.acquire(ctx.org_id)
            for i in range(0, len(texts), batch_size):
                batch = texts[i:i + batch_size]
                for attempt in range(1, s.llm_max_retries + 1):
                    stats.attempts += 1
                    try:
                        res = self.provider.embed(model, batch, s.embedding_dim, task,
                                                  s.llm_timeout_seconds)
                        break
                    except AIError as e:
                        if not e.retryable or attempt == s.llm_max_retries:
                            raise
                        wait = self._backoff(attempt, e.retry_after)
                        if wait is None:
                            raise  # no fallback embedding model: fail fast and clearly
                        self.sleep(wait)
                if any(len(v) != s.embedding_dim for v in res.vectors):
                    raise AIInvalidOutput("embedding has wrong dimension")
                vectors.extend(res.vectors)
                stats.input_tokens += res.input_tokens
            stats.cost = estimate_cost(model, stats.input_tokens, 0)
            self._success(ctx, stats, joined, None)
            return EmbeddingCallResult(vectors=vectors, model=model, input_tokens=stats.input_tokens)
        except AIError as e:
            self._failure(ctx, stats, joined, e)
            raise

    # --- internals --------------------------------------------------------------------------

    def _backoff(self, attempt: int, retry_after: float | None) -> float | None:
        """Exponential backoff with jitter, capped at llm_backoff_max_seconds. Returns None when the
        provider asks us to wait longer than that cap (e.g. a quota window), meaning: don't wait,
        try the fallback model instead."""
        s = self.settings
        if retry_after and retry_after > s.llm_backoff_max_seconds:
            return None
        delay = min(s.llm_backoff_max_seconds,
                    max(s.llm_backoff_base_seconds * (2 ** (attempt - 1)), retry_after or 0))
        return delay + random.uniform(0, 0.25 * delay)  # jitter on the capped delay

    def _rest(self, model: str, seconds: float | None) -> None:
        with self._cooldown_lock:
            self._cooldown[model] = self.clock() + min(seconds or 60, 3600)

    def _available_models(self) -> list[str]:
        """Models not resting after a quota error. If every model is resting, try them anyway:
        the provider may have reopened early, and the call will fail cleanly if not."""
        now = self.clock()
        with self._cooldown_lock:
            ready = [m for m in self.models if self._cooldown.get(m, 0) <= now]
        return ready or self.models

    def _latency_ms(self, stats: CallStats) -> int:
        return int((self.clock() - stats.started) * 1000)

    def _success(self, ctx, stats: CallStats, prompt: str, data):
        latency = self._latency_ms(stats)
        request_id = self.recorder(ctx, provider=self.provider.name, stats=stats, status="success",
                                   latency_ms=latency, prompt=prompt, error=None)
        log.info("ai_call op=%s model=%s status=success attempts=%d fallback=%s tokens=%d "
                 "latency_ms=%d", ctx.operation, stats.model, stats.attempts, stats.fallback_used,
                 stats.input_tokens + stats.output_tokens, latency)
        if data is None:
            return request_id
        return StructuredResult(
            data=data, model=stats.model, fallback_used=stats.fallback_used,
            attempts=stats.attempts, input_tokens=stats.input_tokens,
            output_tokens=stats.output_tokens, latency_ms=latency, request_id=request_id,
        )

    def _failure(self, ctx, stats: CallStats, prompt: str, error: AIError) -> None:
        latency = self._latency_ms(stats)
        self.recorder(ctx, provider=self.provider.name, stats=stats, status="failed",
                      latency_ms=latency, prompt=prompt, error=error)
        log.warning("ai_call op=%s model=%s status=failed attempts=%d error=%s latency_ms=%d",
                    ctx.operation, stats.model or "-", stats.attempts, error.error_type, latency)


# Constraint keywords removed from the schema sent to the provider. Gemini compiles the response
# schema into a decoding state machine and rejects schemas whose bounds make it too large
# ("too many states for serving"). The full constraints are still enforced by our own
# Pydantic validation of the answer, which is the check that matters.
_PROVIDER_DROP = {
    "maxLength", "minLength", "maximum", "minimum", "exclusiveMaximum", "exclusiveMinimum",
    "maxItems", "minItems", "pattern", "format", "title", "default",
}


def provider_schema(schema: type[BaseModel]) -> dict:
    def strip(node):
        if isinstance(node, dict):
            return {k: strip(v) for k, v in node.items() if k not in _PROVIDER_DROP}
        if isinstance(node, list):
            return [strip(v) for v in node]
        return node
    return strip(schema.model_json_schema())


def parse_structured(text: str, schema: type[T]) -> T:
    """JSON-decode and validate against the schema. Error messages name fields and error kinds
    only (include_input=False), so model output never leaks into logs or repair prompts' metadata."""
    try:
        raw = json.loads(text)
    except json.JSONDecodeError as e:
        raise AIInvalidOutput(f"not valid JSON (line {e.lineno}, column {e.colno})") from e
    try:
        return schema.model_validate(raw)
    except ValidationError as e:
        problems = "; ".join(
            f"{'.'.join(str(p) for p in err['loc']) or 'root'}: {err['type']}"
            for err in e.errors(include_input=False, include_url=False)[:8]
        )
        raise AIInvalidOutput(f"schema validation failed: {problems}") from e


# --- singleton ------------------------------------------------------------------------------

_client: AIClient | None = None
_client_lock = threading.Lock()


def get_ai_client() -> AIClient:
    global _client
    with _client_lock:
        if _client is None:
            s = get_settings()
            provider: Provider = (
                GeminiProvider(s.gemini_api_key) if s.llm_provider == "gemini" else MockProvider()
            )
            _client = AIClient(provider, s)
        return _client


def set_ai_client(client: AIClient | None) -> None:
    """Tests swap in a client with a scripted MockProvider."""
    global _client
    with _client_lock:
        _client = client
