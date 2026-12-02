# Author: Fang Qu | Student ID: TODO - replace before submission.
"""Reviewer agent that checks generated artifacts before GUI delivery."""

from __future__ import annotations

import json

from expense_coder.agents.base import Agent
from expense_coder.contracts import AgentRequest, AgentResult, AgentRole, TestRunReport
from expense_coder.mcp.client import WorkspaceMCPClient
from expense_coder.model_client import TrackedModelClient


class ReviewerAgent(Agent):
    """Checks artifact presence and Python syntax using MCP tools."""

    role = AgentRole.REVIEWER

    def __init__(self, model_client: TrackedModelClient | None = None) -> None:
        """Use deterministic checks alone or add a tracked production model review."""

        self.model_client = model_client

    async def run(
        self,
        request: AgentRequest,
        tools: WorkspaceMCPClient,
    ) -> AgentResult:
        """Return actionable feedback that can be handed back to generators."""

        files = await tools.list_generated_files(request.workflow_id)
        python_files = [path for path in files if path.endswith(".py")]
        issues: list[str] = []
        validations: list[dict[str, object]] = []
        test_payload = request.context.get(AgentRole.TEST_GENERATOR.value, {})
        test_report = TestRunReport.from_payload(test_payload)

        if not python_files:
            issues.append("No generated Python application or test files were found.")

        if test_report is None:
            issues.append("The Test Generator did not provide the agreed test_report payload.")
        elif not test_report.passed_all:
            issues.append(
                f"Generated application tests still fail: {test_report.passed}/{test_report.total} passed."
            )

        for path in python_files:
            validation = await tools.validate_python(path, request.workflow_id)
            validations.append(validation)
            if not validation.get("valid", False):
                issues.append(
                    f"{path} has a syntax error on line {validation.get('line')}: "
                    f"{validation.get('error')}"
                )

        model_review: dict[str, object] | None = None
        if self.model_client is not None:
            source_sections: list[str] = []
            for path in python_files:
                source = await tools.read_generated_file(path, request.workflow_id)
                source_sections.append(f"--- {path} ---\n{source}")
            response = await self.model_client.generate(
                purpose="final_review",
                instructions=(
                    "Review the generated Python application and tests against the Expense "
                    "Comparator requirements. Return JSON only with approved (boolean) and issues "
                    "(array of strings). Do not invent test results."
                ),
                user_input=json.dumps(
                    {
                        "requirements": request.context.get(AgentRole.REQUIREMENTS.value, {}),
                        "test_report": test_report.to_dict() if test_report else None,
                        "deterministic_issues": issues,
                        "source": "\n\n".join(source_sections)[:20000],
                    }
                ),
            )
            model_review = self._parse_model_review(response)
            if not bool(model_review["approved"]):
                issues.extend(str(issue) for issue in model_review["issues"])

        success = not issues
        return AgentResult(
            role=self.role,
            success=success,
            message="Generated artifacts passed review." if success else "Review found blocking issues.",
            payload={
                "issues": issues,
                "validations": validations,
                "files": files,
                "test_report": test_report.to_dict() if test_report else None,
                "model_review": model_review,
            },
            artifacts=[],
        )

    @staticmethod
    def _parse_model_review(text: str) -> dict[str, object]:
        """Validate the model review shape before it can affect workflow approval."""

        cleaned = text.strip()
        if cleaned.startswith("```"):
            lines = cleaned.splitlines()
            cleaned = "\n".join(lines[1:-1] if lines[-1].strip() == "```" else lines[1:])
        try:
            payload = json.loads(cleaned)
        except json.JSONDecodeError as exc:
            raise ValueError("Reviewer model returned invalid JSON.") from exc
        if not isinstance(payload, dict) or not isinstance(payload.get("approved"), bool):
            raise ValueError("Reviewer model response is missing boolean approved.")
        issues = payload.get("issues", [])
        if not isinstance(issues, list) or not all(isinstance(issue, str) for issue in issues):
            raise ValueError("Reviewer model response has invalid issues.")
        return {"approved": payload["approved"], "issues": issues}

