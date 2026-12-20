from typing import Any, cast

import pytest
from llm.errors import NeedsKeyException
from llm.models import Model

from src.errors import ModelError
from src.llm_utils import (
    call_llm_with_retry,
    get_llm_model,
    model_rate_limit_delay,
)


def test_deepseek_model_is_registered_with_vision() -> None:
    model = get_llm_model("deepseek-flash")
    assert model.model_id == "deepseek-flash"
    assert "image/png" in model.attachment_types
    assert model_rate_limit_delay(model) == 0


def test_unknown_model_raises_model_error() -> None:
    with pytest.raises(ModelError):
        get_llm_model("does-not-exist-model")


class FakeResponse:
    def text(self) -> str:
        return "ok"


class FlakyModel:
    def __init__(self, fail_times: int) -> None:
        self.fail_times = fail_times
        self.calls = 0

    def prompt(self, prompt: str, **kwargs: Any) -> FakeResponse:
        self.calls += 1
        if self.calls <= self.fail_times:
            raise RuntimeError("transient failure")
        return FakeResponse()


def test_call_llm_with_retry_retries_transient_failure() -> None:
    fake = FlakyModel(fail_times=1)
    result = call_llm_with_retry(cast(Model, fake), "hi", max_retries=2, retry_delay=0)
    assert result == "ok"
    assert fake.calls == 2


def test_call_llm_with_retry_does_not_retry_missing_key() -> None:
    class MissingKeyModel:
        calls = 0

        def prompt(self, prompt: str, **kwargs: Any) -> FakeResponse:
            self.calls += 1
            raise NeedsKeyException("no key")

    fake = MissingKeyModel()
    with pytest.raises(NeedsKeyException):
        call_llm_with_retry(cast(Model, fake), "hi", max_retries=2, retry_delay=0)
    assert fake.calls == 1


def test_call_llm_with_retry_passes_schema_and_attachments(tmp_path: Any) -> None:
    from pathlib import Path

    from llm.models import Attachment

    class RecordingModel:
        def __init__(self) -> None:
            self.kwargs: dict[str, Any] = {}

        def prompt(self, prompt: str, **kwargs: Any) -> FakeResponse:
            self.kwargs = kwargs
            return FakeResponse()

    image = Path(str(tmp_path)) / "img.png"
    image.write_bytes(b"png")
    attachment = Attachment(path=str(image))
    schema: dict[str, Any] = {"type": "object"}
    fake = RecordingModel()

    result = call_llm_with_retry(
        cast(Model, fake),
        "hi",
        attachments=[attachment],
        schema=schema,
    )
    assert result == "ok"
    assert fake.kwargs["schema"] == schema
    assert fake.kwargs["attachments"] == [attachment]
