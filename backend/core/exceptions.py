"""Domain exceptions for Prewise lead automation."""


class PrewiseError(Exception):
    """Base domain error."""


class InvalidStateTransitionError(PrewiseError):
    """Raised when a lead status transition violates the state machine."""


class PayloadValidationError(PrewiseError):
    """Raised when an external payload fails normalization or validation."""


class LLMServiceError(PrewiseError):
    """Raised when an LLM provider times out, fails, or produces invalid output."""


class DeliveryError(PrewiseError):
    """Raised when outbound communication delivery fails."""


class SafetyGateBlockedError(PrewiseError):
    """Raised when a safety rule blocks an automated outbound message."""


class RateLimitExceededError(PrewiseError):
    """Raised when an inbound or per-lead rate limit is exceeded."""
