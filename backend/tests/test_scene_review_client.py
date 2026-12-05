import asyncio
import base64
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from dronesec.vision.scene_review_client import SceneReviewClient, SceneReviewUnavailable


@pytest.fixture
def reviewer(make_rt):
    # The simulator does not need the optional provider installed or configured.
    make_rt()
    return SceneReviewClient("vision-model", timeout_s=2)


def test_review_without_key_is_unavailable(reviewer, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(SceneReviewUnavailable, match="OPENAI_API_KEY"):
        asyncio.run(reviewer.classify(b"local-only"))


@pytest.mark.parametrize("labels", [[], ["badge", "bubble_gun", "badge"]])
def test_sends_one_scoped_frame_and_validates_objects(reviewer, monkeypatch, labels):
    jpeg = b"camera-frame"

    async def parse(**request):
        assert request["store"] is False and request["model"] == "vision-model"
        assert request["service_tier"] == "default"
        assert request["max_output_tokens"] <= 512
        assert len(request["input"]) == 1
        image, = request["input"][0]["content"]
        assert image["type"] == "input_image"
        assert base64.b64decode(image["image_url"].removeprefix("data:image/jpeg;base64,")) == jpeg
        data = request["text_format"](labels=labels)
        return SimpleNamespace(status="completed", output=[], output_parsed=data)

    monkeypatch.setattr(reviewer, "_get_client", lambda: SimpleNamespace(responses=SimpleNamespace(parse=parse)))
    assert asyncio.run(reviewer.classify(jpeg)) == list(dict.fromkeys(labels))


@pytest.mark.parametrize("status,content,expected", [
    ("incomplete", [], "incomplete"),
    ("completed", [SimpleNamespace(type="refusal")], "declined"),
])
def test_unreviewed_frame_is_distinct_from_empty_scene(reviewer, monkeypatch, status, content, expected):
    response = SimpleNamespace(status=status, output=[SimpleNamespace(type="message", content=content)],
                               output_parsed=None)
    sdk = SimpleNamespace(responses=SimpleNamespace(parse=AsyncMock(return_value=response)))
    monkeypatch.setattr(reviewer, "_get_client", lambda: sdk)
    with pytest.raises(SceneReviewUnavailable, match=expected):
        asyncio.run(reviewer.classify(b"scene"))


def test_provider_error_hides_frame_and_key(reviewer, monkeypatch):
    sdk = SimpleNamespace(responses=SimpleNamespace(parse=AsyncMock(side_effect=RuntimeError("private-data"))))
    monkeypatch.setattr(reviewer, "_get_client", lambda: sdk)
    with pytest.raises(SceneReviewUnavailable) as exc:
        asyncio.run(reviewer.classify(b"private-data"))
    assert "private-data" not in str(exc.value)


def test_pulse_uses_priority_and_recovers_from_rejected_tier(reviewer, monkeypatch):
    response = SimpleNamespace(status="completed", output=[], output_parsed=SimpleNamespace(labels=["bubble_gun"]))
    rejected = RuntimeError("unsupported option")
    rejected.status_code, rejected.param = 400, "service_tier"
    parse = AsyncMock(side_effect=[response, rejected, response, response])
    monkeypatch.setattr(reviewer, "_get_client", lambda: SimpleNamespace(responses=SimpleNamespace(parse=parse)))
    for _ in range(3):
        assert asyncio.run(reviewer.classify(b"test", pulse=True)) == ["bubble_gun"]
    assert [call.kwargs["service_tier"] for call in parse.await_args_list] == ["priority", "priority", "default", "default"]
