# Author: Fang Qu | Student ID: TODO - replace before submission.
"""Shared model client with non-fabricated per-call token accounting."""

from __future__ import annotations

import json
import os
import threading
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol


@dataclass(slots=True)
class ModelReply:
    """Normalizes provider output and the usage returned by the model API."""

    text: str
    model: str
    total_tokens: int
    request_id: str | None = None


class ModelProvider(Protocol):
    """Allows tests and agents to use any provider that returns real usage data."""

    async def generate(self, model: str, instructions: str, user_input: str) -> ModelReply:
        """Make one model request and return its provider-reported token count."""


@dataclass(slots=True)
class ModelUsageEvent:
    """Stores auditable evidence for one attempted model API call."""

    model: str
    purpose: str
    total_tokens: int
    success: bool
    request_id: str | None
    created_at: str


class UsageTracker:
    """Persists model call evidence and aggregates the required JSON report."""

    def __init__(self, log_path: Path) -> None:
        """Create the usage-log directory and a process-local write lock."""

        self.log_path = log_path.expanduser().resolve()
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def record(
        self,
        model: str,
        purpose: str,
        total_tokens: int,
        success: bool,
        request_id: str | None = None,
    ) -> ModelUsageEvent:
        """Append one real call; failed calls count once and contribute zero tokens."""

        if not model.strip():
            raise ValueError("A model name is required for usage tracking.")
        if total_tokens < 0:
            raise ValueError("Token usage cannot be negative.")
        event = ModelUsageEvent(
            model=model,
            purpose=purpose,
            total_tokens=total_tokens,
            success=success,
            request_id=request_id,
            created_at=datetime.now(UTC).isoformat(),
        )
        with self._lock, self.log_path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(asdict(event), sort_keys=True) + "\n")
        return event

    def events(self) -> list[ModelUsageEvent]:
        """Load the append-only evidence used to derive the aggregate report."""

        if not self.log_path.exists():
            return []
        return [
            ModelUsageEvent(**json.loads(line))
            for line in self.log_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]

    def report(self) -> dict[str, dict[str, int]]:
        """Aggregate calls and tokens by actual model name in the rubric format."""

        report: dict[str, dict[str, int]] = {}
        for event in self.events():
            totals = report.setdefault(event.model, {"numApiCalls": 0, "totalTokens": 0})
            totals["numApiCalls"] += 1
            totals["totalTokens"] += event.total_tokens
        return report

    def export(self, output_path: Path) -> dict[str, dict[str, int]]:
        """Write a deterministic JSON report derived only from recorded events."""

        report = self.report()
        target = output_path.expanduser().resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_suffix(target.suffix + ".tmp")
        temporary.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        temporary.replace(target)
        return report


class OpenAIResponsesProvider:
    """Uses the official asynchronous Responses API and its returned usage object."""

    def __init__(self, api_key: str | None = None) -> None:
        """Disable SDK retries so one wrapper call equals one counted API attempt."""

        from openai import AsyncOpenAI

        self._client = AsyncOpenAI(api_key=api_key or os.getenv("OPENAI_API_KEY"), max_retries=0)

    async def generate(self, model: str, instructions: str, user_input: str) -> ModelReply:
        """Request text and copy token totals exactly from the provider response."""

        response = await self._client.responses.create(
            model=model,
            instructions=instructions,
            input=user_input,
        )
        total_tokens = response.usage.total_tokens if response.usage is not None else 0
        return ModelReply(
            text=response.output_text,
            model=response.model or model,
            total_tokens=total_tokens,
            request_id=getattr(response, "_request_id", None),
        )


class TrackedModelClient:
    """Single model-call path shared by every agent so no usage is omitted."""

    def __init__(self, provider: ModelProvider, tracker: UsageTracker, default_model: str) -> None:
        """Require an explicit model name rather than silently selecting one."""

        if not default_model.strip():
            raise ValueError("Set OPENAI_MODEL or pass a non-empty default_model.")
        self.provider = provider
        self.tracker = tracker
        self.default_model = default_model

    @classmethod
    def from_environment(cls, usage_log: Path) -> TrackedModelClient:
        """Construct the production client from OPENAI_API_KEY and OPENAI_MODEL."""

        return cls(
            provider=OpenAIResponsesProvider(),
            tracker=UsageTracker(usage_log),
            default_model=os.getenv("OPENAI_MODEL", ""),
        )

    async def generate(
        self,
        purpose: str,
        instructions: str,
        user_input: str,
        model: str | None = None,
    ) -> str:
        """Call the provider once and record success, failure, tokens, and request ID."""

        requested_model = model or self.default_model
        try:
            reply = await self.provider.generate(requested_model, instructions, user_input)
        except Exception:
            self.tracker.record(
                model=requested_model,
                purpose=purpose,
                total_tokens=0,
                success=False,
            )
            raise
        self.tracker.record(
            model=reply.model,
            purpose=purpose,
            total_tokens=reply.total_tokens,
            success=True,
            request_id=reply.request_id,
        )
        return reply.text

