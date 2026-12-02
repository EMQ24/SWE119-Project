# Author: Fang Qu | Student ID: TODO - replace before submission.
"""Requirements analyst agent used as the first workflow stage."""

from __future__ import annotations

import json
import re

from expense_coder.agents.base import Agent
from expense_coder.contracts import AgentRequest, AgentResult, AgentRole
from expense_coder.mcp.client import WorkspaceMCPClient
from expense_coder.model_client import TrackedModelClient


class RequirementsAgent(Agent):
    """Turns free-form GUI input into a stable requirements artifact."""

    role = AgentRole.REQUIREMENTS

    def __init__(self, model_client: TrackedModelClient | None = None) -> None:
        """Use a tracked production model when provided, otherwise parse deterministically."""

        self.model_client = model_client

    async def run(
        self,
        request: AgentRequest,
        tools: WorkspaceMCPClient,
    ) -> AgentResult:
        """Normalize bullets and sentences without inventing new requirements."""

        if self.model_client is None:
            requirements = self._extract_requirements(request.raw_requirements)
        else:
            requirements = await self._extract_with_model(request.raw_requirements)
        if not requirements:
            return AgentResult(
                role=self.role,
                success=False,
                message="No usable requirements were found in the GUI input.",
            )

        document = {
            "project_name": "Expense Comparator",
            "source": "gui_input",
            "requirements": requirements,
        }
        artifact = "requirements/requirements.json"
        await tools.save_generated_file(
            artifact,
            json.dumps(document, indent=2, sort_keys=True) + "\n",
            agent_name=self.role.value,
            workflow_id=request.workflow_id,
        )
        return AgentResult(
            role=self.role,
            success=True,
            message=f"Structured {len(requirements)} requirements from the GUI input.",
            payload=document,
            artifacts=[artifact],
        )

    async def _extract_with_model(self, raw_text: str) -> list[str]:
        """Ask the shared model client for JSON and reject malformed responses."""

        response = await self.model_client.generate(
            purpose="requirements_analysis",
            instructions=(
                "Convert the user's Expense Comparator description into an exhaustive JSON object "
                "with one key named requirements containing an array of concise strings. Cover "
                "expense entry, categories, two inclusive custom date ranges, and chart comparison. "
                "Return JSON only."
            ),
            user_input=raw_text,
        )
        cleaned = self._strip_json_fence(response)
        try:
            payload = json.loads(cleaned)
        except json.JSONDecodeError as exc:
            raise ValueError("Requirements model returned invalid JSON.") from exc
        raw_requirements = payload.get("requirements") if isinstance(payload, dict) else None
        if not isinstance(raw_requirements, list) or not all(
            isinstance(item, str) and item.strip() for item in raw_requirements
        ):
            raise ValueError("Requirements model did not return a non-empty string list.")
        return [item.strip() for item in raw_requirements]

    @staticmethod
    def _strip_json_fence(text: str) -> str:
        """Remove an optional Markdown JSON fence without changing JSON content."""

        cleaned = text.strip()
        if cleaned.startswith("```"):
            lines = cleaned.splitlines()
            if lines and lines[-1].strip() == "```":
                lines = lines[1:-1]
            else:
                lines = lines[1:]
            cleaned = "\n".join(lines)
        return cleaned

    @staticmethod
    def _extract_requirements(raw_text: str) -> list[str]:
        """Split common bullet, newline, and sentence formats into unique entries."""

        normalized = raw_text.replace("\r\n", "\n").strip()
        if not normalized:
            return []
        fragments = re.split(r"(?:\n+|(?<=[.!?])\s+)", normalized)
        requirements: list[str] = []
        seen: set[str] = set()
        for fragment in fragments:
            cleaned = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s*", "", fragment).strip()
            if cleaned and cleaned.casefold() not in seen:
                requirements.append(cleaned)
                seen.add(cleaned.casefold())
        return requirements

