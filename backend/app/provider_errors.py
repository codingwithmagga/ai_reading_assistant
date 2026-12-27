"""Errors of a model provider that the extraction handles in its own way."""

from datetime import datetime


class ExtractionConfigurationError(RuntimeError):
    pass


class UsageLimitError(RuntimeError):
    """The provider refuses requests until its usage limit resets."""

    def __init__(self, message: str, *, resets_at: datetime | None = None) -> None:
        super().__init__(message)
        # None when the provider did not say when the limit resets.
        self.resets_at = resets_at
