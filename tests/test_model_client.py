# Author: Fang Qu | Student ID: TODO - replace before submission.
"""Tests proving model call counts and token totals come from provider replies."""

from __future__ import annotations

from pathlib import Path

import pytest

from expense_coder.model_client import ModelReply, TrackedModelClient, UsageTracker


class FakeProvider:
    """Returns controlled provider usage without making or fabricating a live call."""

    def __init__(self, replies: list[ModelReply | Exception]) -> None:
        """Store the ordered responses and attempted model names."""

        self.replies = list(replies)
        self.models: list[str] = []

    async def generate(self, model: str, instructions: str, user_input: str) -> ModelReply:
        """Return or raise the next configured provider outcome."""

        self.models.append(model)
        outcome = self.replies.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


@pytest.mark.asyncio
async def test_tracked_client_records_actual_model_and_tokens(tmp_path: Path) -> None:
    """The aggregate uses the provider-returned model name and token total."""

    tracker = UsageTracker(tmp_path / "usage.jsonl")
    provider = FakeProvider([ModelReply("code", "gpt-test-actual", 123, "req-1")])
    client = TrackedModelClient(provider, tracker, "gpt-test-requested")

    text = await client.generate("code_generation", "Generate code.", "Expense app")

    assert text == "code"
    assert tracker.report() == {
        "gpt-test-actual": {"numApiCalls": 1, "totalTokens": 123}
    }
    assert tracker.events()[0].request_id == "req-1"


@pytest.mark.asyncio
async def test_repair_call_is_included_in_usage(tmp_path: Path) -> None:
    """Generation and repair calls both contribute to the model aggregate."""

    tracker = UsageTracker(tmp_path / "usage.jsonl")
    provider = FakeProvider(
        [
            ModelReply("initial", "gpt-test", 100),
            ModelReply("fixed", "gpt-test", 40),
        ]
    )
    client = TrackedModelClient(provider, tracker, "gpt-test")

    await client.generate("code_generation", "Generate.", "Requirements")
    await client.generate("code_repair", "Repair.", "Failure details")

    assert tracker.report()["gpt-test"] == {"numApiCalls": 2, "totalTokens": 140}
    assert [event.purpose for event in tracker.events()] == ["code_generation", "code_repair"]


@pytest.mark.asyncio
async def test_failed_api_attempt_counts_with_zero_tokens(tmp_path: Path) -> None:
    """A failed request remains visible without inventing token usage."""

    tracker = UsageTracker(tmp_path / "usage.jsonl")
    client = TrackedModelClient(FakeProvider([RuntimeError("offline")]), tracker, "gpt-test")

    with pytest.raises(RuntimeError, match="offline"):
        await client.generate("test_generation", "Generate tests.", "Code")

    assert tracker.report()["gpt-test"] == {"numApiCalls": 1, "totalTokens": 0}
    assert tracker.events()[0].success is False


def test_usage_report_separates_models_and_exports_json(tmp_path: Path) -> None:
    """The exported rubric JSON is derived from the append-only call log."""

    tracker = UsageTracker(tmp_path / "usage.jsonl")
    tracker.record("model-a", "requirements", 10, True)
    tracker.record("model-b", "review", 20, True)
    tracker.record("model-a", "repair", 5, True)

    output = tmp_path / "usage_report.json"
    report = tracker.export(output)

    assert report == {
        "model-a": {"numApiCalls": 2, "totalTokens": 15},
        "model-b": {"numApiCalls": 1, "totalTokens": 20},
    }
    assert '"numApiCalls": 2' in output.read_text(encoding="utf-8")


def test_usage_tracker_rejects_negative_tokens(tmp_path: Path) -> None:
    """Invalid negative usage cannot enter the audit evidence."""

    tracker = UsageTracker(tmp_path / "usage.jsonl")
    with pytest.raises(ValueError, match="negative"):
        tracker.record("model-a", "review", -1, True)

