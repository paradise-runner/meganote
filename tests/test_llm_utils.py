from typing import Any, cast

import pytest
from llm.errors import NeedsKeyException
from llm.models import Model

from meganote.errors import ModelError
from meganote.llm_utils import (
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


def test_call_llm_with_usage_returns_tokens() -> None:
    from types import SimpleNamespace

    from meganote.llm_utils import call_llm_with_usage

    class UsageResponse(FakeResponse):
        def usage(self) -> Any:
            return SimpleNamespace(input=10, output=5)

    class UsageModel:
        def prompt(self, prompt: str, **kwargs: Any) -> UsageResponse:
            return UsageResponse()

    result = call_llm_with_usage(cast(Model, UsageModel()), "hi")
    assert result.text == "ok"
    assert result.input_tokens == 10
    assert result.output_tokens == 5


def test_provider_rate_limiter_spaces_calls_by_interval(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from meganote import llm_utils

    clock = {"now": 0.0}
    sleeps: list[float] = []

    def fake_monotonic() -> float:
        return clock["now"]

    def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)
        clock["now"] += seconds

    monkeypatch.setattr(llm_utils.time, "monotonic", fake_monotonic)
    monkeypatch.setattr(llm_utils.time, "sleep", fake_sleep)
    limiter = llm_utils.ProviderRateLimiter()
    limiter.wait("provider", 30)
    limiter.wait("provider", 30)
    limiter.wait("provider", 30)
    assert sleeps == [30, 30]


def test_retry_delay_honors_retry_after_header() -> None:
    from types import SimpleNamespace

    from meganote.llm_utils import _retry_delay_seconds

    error = SimpleNamespace(response=SimpleNamespace(headers={"retry-after": "2"}))
    assert _retry_delay_seconds(cast(Exception, error), 45) == 2.0
