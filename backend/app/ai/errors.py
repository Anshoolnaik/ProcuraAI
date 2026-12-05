"""AI error types. Providers translate their own exceptions into these, so the retry policy and the
API layer only ever deal with one vocabulary.

`retryable` errors are worth trying again (possibly on the fallback model); the rest are not.
`public_message` is safe to show users; it never contains prompt or document content."""


class AIError(Exception):
    retryable = False
    error_type = "ai_error"
    http_status = 502
    public_message = "The AI service could not complete this request."

    def __init__(self, detail: str = "", *, retry_after: float | None = None):
        super().__init__(detail or self.error_type)
        self.detail = detail[:300]  # metadata only (status codes, class names), never content
        self.retry_after = retry_after


class AITimeout(AIError):
    retryable = True
    error_type = "timeout"
    http_status = 504
    public_message = "The AI service took too long to respond. Please try again."


class AIRateLimited(AIError):
    """Provider quota exceeded (HTTP 429). Retryable after a delay."""
    retryable = True
    error_type = "rate_limited"
    http_status = 429
    public_message = "The AI service is busy. Please try again in a minute."


class AIProviderUnavailable(AIError):
    """5xx / overloaded / network failure."""
    retryable = True
    error_type = "provider_unavailable"
    http_status = 503
    public_message = "The AI service is temporarily unavailable. Please try again shortly."


class AIModelNotFound(AIError):
    """The configured model does not exist (retired). Not retryable on the same model, but the
    client moves on to the fallback model."""
    error_type = "model_not_found"
    http_status = 503


class AIInvalidOutput(AIError):
    """The model answered, but not with JSON matching the required schema."""
    retryable = True  # one repair attempt is allowed
    error_type = "invalid_output"
    http_status = 502
    public_message = "The AI returned an answer that failed validation, so it was not used."


class AIBadRequest(AIError):
    error_type = "bad_request"
    http_status = 400


class AIQuotaExceeded(AIError):
    """Our own per-organization limit (not the provider's). Not retried: the caller must wait."""
    error_type = "org_rate_limited"
    http_status = 429
    public_message = "Your organization has reached its AI request limit for this minute."
