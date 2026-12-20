import logging
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Optional, Sequence

import llm
from llm.errors import NeedsKeyException
from llm.models import Attachment, Model
from llm_ollama import Ollama
from openai import APIConnectionError, APIStatusError

from meganote.config import DEFAULT_RATE_LIMIT_DELAY_SECONDS, EXTRACTION_PROMPT
from meganote.deepseek_llm import DeepSeekChat, register_deepseek
from meganote.errors import ModelError

logger = logging.getLogger(__name__)

register_deepseek()


@dataclass(frozen=True)
class LLMResult:
    text: str
    input_tokens: int = 0
    output_tokens: int = 0


class ProviderRateLimiter:
    """Spaces calls per provider key so concurrent workers respect a minimum interval."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._next_allowed: dict[str, float] = {}

    def wait(self, key: str, interval: float) -> None:
        if interval <= 0:
            return
        with self._lock:
            now = time.monotonic()
            wait_until = max(now, self._next_allowed.get(key, now))
            self._next_allowed[key] = wait_until + interval
        delay = wait_until - time.monotonic()
        if delay > 0:
            time.sleep(delay)


def model_rate_limit_delay(model: Model) -> int:
    """Seconds to wait before each image call for this model's provider."""
    if isinstance(model, (Ollama, DeepSeekChat)):
        return 0
    return DEFAULT_RATE_LIMIT_DELAY_SECONDS


def get_llm_model(model_id: str) -> Model:
    """Return the LLM model registered under model_id."""
    try:
        return llm.get_model(model_id)
    except Exception as e:
        raise ModelError(f"Failed to load model '{model_id}': {e}") from e


def _is_retryable(error: Exception) -> bool:
    if isinstance(error, NeedsKeyException):
        return False
    if isinstance(error, APIConnectionError):
        return True
    if isinstance(error, APIStatusError):
        return error.status_code in (408, 409, 429) or error.status_code >= 500
    return True


def _retry_delay_seconds(error: Exception, default_delay: float) -> float:
    response = getattr(error, "response", None)
    headers = getattr(response, "headers", None)
    if headers:
        raw = headers.get("retry-after") or headers.get("Retry-After")
        if raw:
            try:
                return max(0.0, float(raw))
            except (TypeError, ValueError):
                try:
                    retry_at = parsedate_to_datetime(str(raw))
                    if retry_at.tzinfo is None:
                        retry_at = retry_at.replace(tzinfo=timezone.utc)
                    return max(
                        0.0,
                        (retry_at - datetime.now(timezone.utc)).total_seconds(),
                    )
                except (TypeError, ValueError):
                    pass
    return default_delay


def call_llm_with_usage(
    model: Model,
    prompt: str,
    attachments: Optional[Sequence[Attachment]] = None,
    schema: Optional[dict[str, Any]] = None,
    max_retries: int = 2,
    retry_delay: float = 45,
) -> LLMResult:
    """Call the model, retrying transient failures, and return text plus token usage."""
    for attempt in range(max_retries + 1):
        try:
            call_kwargs: dict[str, Any] = {}
            if schema:
                call_kwargs["schema"] = schema
            if attachments:
                call_kwargs["attachments"] = list(attachments)
            response = model.prompt(prompt, **call_kwargs)
            text = str(response.text())
            input_tokens = 0
            output_tokens = 0
            try:
                usage = response.usage()
                input_tokens = int(usage.input or 0)
                output_tokens = int(usage.output or 0)
            except Exception:
                pass
            return LLMResult(
                text=text,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
            )
        except Exception as e:
            if attempt >= max_retries or not _is_retryable(e):
                raise
            delay = _retry_delay_seconds(e, retry_delay)
            logger.warning(
                "LLM call failed (attempt %s), retrying in %ss: %s",
                attempt + 1,
                delay,
                e,
            )
            time.sleep(delay)

    raise ModelError("LLM call failed after all retry attempts.")


def call_llm_with_retry(
    model: Model,
    prompt: str,
    attachments: Optional[Sequence[Attachment]] = None,
    schema: Optional[dict[str, Any]] = None,
    max_retries: int = 2,
    retry_delay: int = 45,
) -> str:
    return call_llm_with_usage(
        model,
        prompt,
        attachments=attachments,
        schema=schema,
        max_retries=max_retries,
        retry_delay=retry_delay,
    ).text


def extract_text_with_usage(
    model: Model,
    image_path: str,
    prompt: str = EXTRACTION_PROMPT,
) -> LLMResult:
    attachments = [Attachment(path=image_path)]
    return call_llm_with_usage(model=model, prompt=prompt, attachments=attachments)


def extract_text_from_image(
    model_id: str,
    image_path: str,
    prompt: str = EXTRACTION_PROMPT,
) -> str:
    """Extract text from an image with the given model."""
    model = get_llm_model(model_id)
    return extract_text_with_usage(model, image_path, prompt=prompt).text
