class MeganoteError(Exception):
    """Base error for MegaNote operations."""


class SupernoteError(MeganoteError):
    """Supernote device request or response error."""


class DownloadError(SupernoteError):
    """Failed to download a note from the Supernote device."""


class ConversionError(MeganoteError):
    """Failed to convert a note file."""


class ModelError(MeganoteError):
    """Failed to load or call an LLM model."""


class CostLimitExceeded(MeganoteError):
    """Estimated run cost exceeded the configured --max-cost limit."""
