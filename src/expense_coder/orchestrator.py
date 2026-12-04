# Author: Fang Qu | Student ID: 84458442
"""Coordinates generation, one repair, retesting, and review through MCP."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from expense_coder.agents.base import Agent
from expense_coder.contracts import (
    AgentRequest,
    AgentResult,
    AgentRole,
    TestRunReport,
    WorkflowResult,
    WorkflowStatus,
)
from expense_coder.mcp.client import WorkspaceMCPClient


class WorkflowConfigurationError(ValueError):
    """Raised when the orchestrator does not receive every required agent role."""


class WorkflowOrchestrator:
    """Runs the agreed pipeline with retries and at most one application repair."""

    REQUIRED_ROLES = (
        AgentRole.REQUIREMENTS,
        AgentRole.CODE_GENERATOR,
        AgentRole.TEST_GENERATOR,
        AgentRole.REVIEWER,
    )

    def __init__(
        self,
        agents: Mapping[AgentRole, Agent],
        tools: WorkspaceMCPClient,
        max_agent_attempts: int = 2,
        max_repair_cycles: int = 1,
    ) -> None:
        """Validate collaborators and enforce the group's one-repair limit."""

        missing = [role.value for role in self.REQUIRED_ROLES if role not in agents]
        if missing:
            raise WorkflowConfigurationError(f"Missing required agents: {', '.join(missing)}")
        self.agents = dict(agents)
        self.tools = tools
        self.max_agent_attempts = max(1, max_agent_attempts)
        self.max_repair_cycles = min(1, max(0, max_repair_cycles))

    async def run(self, raw_requirements: str) -> WorkflowResult:
        """Run requirements, generation, tests, optional repair/retest, and review."""

        workflow = WorkflowResult(status=WorkflowStatus.RUNNING)
        context: dict[str, Any] = {
            "artifacts": [],
            "agent_statuses": {},
            "repair_mode": False,
            "reuse_existing_tests": False,
        }

        await self.tools.record_handoff(
            workflow.workflow_id,
            "gui",
            AgentRole.REQUIREMENTS.value,
            "User submitted software requirements through the GUI.",
        )

        requirements = await self._execute_agent(
            AgentRole.REQUIREMENTS,
            workflow.workflow_id,
            raw_requirements,
            context,
        )
        self._remember_result(workflow, context, requirements)
        if not requirements.success:
            return await self._fail(workflow, requirements.message)

        await self._handoff(workflow, requirements, AgentRole.CODE_GENERATOR)
        code = await self._execute_agent(
            AgentRole.CODE_GENERATOR,
            workflow.workflow_id,
            raw_requirements,
            context,
        )
        self._remember_result(workflow, context, code)
        if not code.success:
            return await self._fail(workflow, code.message)

        await self._handoff(workflow, code, AgentRole.TEST_GENERATOR)
        tests = await self._execute_agent(
            AgentRole.TEST_GENERATOR,
            workflow.workflow_id,
            raw_requirements,
            context,
            retry_unsuccessful=False,
        )
        self._remember_result(workflow, context, tests)

        test_report = TestRunReport.from_payload(tests.payload)
        # Kexin Chen (Student ID: 44411532): Honor the test runner's repair eligibility decision.
        if (
            not tests.success
            and test_report is not None
            and tests.payload.get("repairable", True)
            and self.max_repair_cycles == 1
        ):
            workflow.repair_attempted = True
            context["repair_mode"] = True
            context["reuse_existing_tests"] = True
            context["repair_request"] = test_report.to_dict()
            await self.tools.record_handoff(
                workflow.workflow_id,
                AgentRole.TEST_GENERATOR.value,
                AgentRole.CODE_GENERATOR.value,
                "Application tests failed; repair the application once using this failure report.",
                {"test_report": test_report.to_dict()},
            )

            repaired_code = await self._execute_agent(
                AgentRole.CODE_GENERATOR,
                workflow.workflow_id,
                raw_requirements,
                context,
            )
            self._remember_result(workflow, context, repaired_code)
            if not repaired_code.success:
                return await self._fail(workflow, repaired_code.message)

            await self.tools.record_handoff(
                workflow.workflow_id,
                AgentRole.CODE_GENERATOR.value,
                AgentRole.TEST_GENERATOR.value,
                "Application repair completed; rerun the unchanged generated test suite.",
                {"artifacts": repaired_code.artifacts, "reuse_existing_tests": True},
            )
            tests = await self._execute_agent(
                AgentRole.TEST_GENERATOR,
                workflow.workflow_id,
                raw_requirements,
                context,
                retry_unsuccessful=False,
            )
            self._remember_result(workflow, context, tests)

        await self._handoff(workflow, tests, AgentRole.REVIEWER)
        review = await self._execute_agent(
            AgentRole.REVIEWER,
            workflow.workflow_id,
            raw_requirements,
            context,
            retry_unsuccessful=False,
        )
        self._remember_result(workflow, context, review)

        if tests.success and review.success:
            workflow.status = WorkflowStatus.SUCCEEDED
            await self.tools.record_handoff(
                workflow.workflow_id,
                AgentRole.REVIEWER.value,
                "gui",
                "Tests and review passed; generated artifacts are ready for the user.",
                {"artifacts": context["artifacts"]},
            )
            await self._attach_evidence(workflow)
            return workflow

        error = review.message if not review.success else tests.message
        return await self._fail(workflow, error)

    async def _execute_agent(
        self,
        role: AgentRole,
        workflow_id: str,
        raw_requirements: str,
        context: dict[str, Any],
        retry_unsuccessful: bool = True,
    ) -> AgentResult:
        """Run one agent with bounded retries for provider or infrastructure errors."""

        agent = self.agents[role]
        last_result: AgentResult | None = None
        for attempt in range(1, self.max_agent_attempts + 1):
            try:
                last_result = await agent.run(
                    AgentRequest(
                        workflow_id=workflow_id,
                        raw_requirements=raw_requirements,
                        context=context,
                        attempt=attempt,
                    ),
                    self.tools,
                )
            except Exception as exc:  # noqa: BLE001 - converts provider failures to workflow data.
                last_result = AgentResult(
                    role=role,
                    success=False,
                    message=f"{role.value} failed on attempt {attempt}: {exc}",
                )
            if last_result.success or not retry_unsuccessful:
                return last_result
            if attempt < self.max_agent_attempts:
                await self.tools.record_handoff(
                    workflow_id,
                    "orchestrator",
                    role.value,
                    f"Retrying agent after unsuccessful attempt {attempt}.",
                    {"error": last_result.message},
                )
        assert last_result is not None
        return last_result

    @staticmethod
    def _remember_result(
        workflow: WorkflowResult,
        context: dict[str, Any],
        result: AgentResult,
    ) -> None:
        """Preserve both the latest result and every generate/retest history entry."""

        workflow.stage_results[result.role.value] = result
        workflow.stage_history.setdefault(result.role.value, []).append(result)
        context[result.role.value] = result.payload
        context.setdefault("agent_statuses", {})[result.role.value] = result.success
        existing = context.setdefault("artifacts", [])
        for artifact in result.artifacts:
            if artifact not in existing:
                existing.append(artifact)

    async def _handoff(
        self,
        workflow: WorkflowResult,
        result: AgentResult,
        recipient: AgentRole,
    ) -> None:
        """Log one semantic agent transition through a real MCP call."""

        await self.tools.record_handoff(
            workflow.workflow_id,
            result.role.value,
            recipient.value,
            result.message,
            {"payload": result.payload, "artifacts": result.artifacts},
        )

    async def _attach_evidence(self, workflow: WorkflowResult) -> None:
        """Attach handoffs, MCP calls, and real usage totals to the final GUI result."""

        try:
            workflow.handoffs = await self.tools.get_handoffs(workflow.workflow_id)
            workflow.mcp_calls = await self.tools.get_mcp_call_log(workflow.workflow_id)
            workflow.usage_report = await self.tools.get_usage_report()
        except Exception as exc:  # noqa: BLE001 - evidence failure must not hide workflow outcome.
            workflow.error = f"Workflow finished, but evidence collection failed: {exc}"

    async def _fail(self, workflow: WorkflowResult, error: str) -> WorkflowResult:
        """Mark failure, record it, and still return available audit evidence."""

        workflow.status = WorkflowStatus.FAILED
        workflow.error = error
        await self.tools.record_handoff(
            workflow.workflow_id,
            "orchestrator",
            "gui",
            "Workflow stopped after a non-recoverable failure.",
            {"error": error},
        )
        await self._attach_evidence(workflow)
        return workflow

