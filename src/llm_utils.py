import logging
import time
from typing import Any, Optional, Sequence

import llm
from llm.errors import NeedsKeyException
from llm.models import Attachment, Model
from llm_ollama import Ollama

from src.config import DEFAULT_RATE_LIMIT_DELAY_SECONDS
from src.deepseek_llm import DeepSeekChat, register_deepseek
from src.errors import ModelError

logger = logging.getLogger(__name__)

register_deepseek()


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


def call_llm_with_retry(
    model: Model,
    prompt: str,
    attachments: Optional[Sequence[Attachment]] = None,
    schema: Optional[dict[str, Any]] = None,
    max_retries: int = 2,
    retry_delay: int = 45,
) -> str:
    """Call the model, retrying transient failures."""
    for attempt in range(max_retries + 1):
        try:
            if schema:
                response = model.prompt(prompt, schema=schema)
            elif attachments:
                response = model.prompt(prompt, attachments=list(attachments))
            else:
                response = model.prompt(prompt)
            return str(response.text())
        except NeedsKeyException:
            raise
        except Exception as e:
            if attempt < max_retries:
                logger.warning(
                    "LLM call failed (attempt %s), retrying in %ss: %s",
                    attempt + 1,
                    retry_delay,
                    e,
                )
                time.sleep(retry_delay)
                continue
            raise

    raise ModelError("LLM call failed after all retry attempts.")


def extract_text_from_image(
    model_id: str,
    image_path: str,
    prompt: str = "extract text from the handwriting and only return the text",
) -> str:
    """Extract text from an image with the given model."""
    model = get_llm_model(model_id)
    attachments = [Attachment(path=image_path)]

    return call_llm_with_retry(model=model, prompt=prompt, attachments=attachments)
