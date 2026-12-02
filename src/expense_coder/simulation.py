# Author: Fang Qu | Student ID: TODO - replace before submission.
"""Command-line acceptance demo for Fang's independent workflow responsibilities."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import anyio

from expense_coder.agents.requirements import RequirementsAgent
from expense_coder.agents.reviewer import ReviewerAgent
from expense_coder.agents.simulated import SimulatedCodeGenerator, SimulatedTestGenerator
from expense_coder.contracts import AgentRole
from expense_coder.mcp.client import WorkspaceMCPClient
from expense_coder.mcp.server import create_mcp_server
from expense_coder.orchestrator import WorkflowOrchestrator


DEFAULT_REQUIREMENTS = """Expense Comparator must let users enter amount, date, and category.
It must compare expenses across two custom inclusive date ranges.
It must chart totals by groceries, transportation, entertainment, and other categories.
It must provide runnable application code, instructions, and at least ten automated tests."""


async def run_simulation(output_root: Path, introduce_bug: bool) -> dict[str, object]:
    """Run the deterministic agents through real in-process MCP communication."""

    server = create_mcp_server(
        generated_root=output_root / "generated",
        handoff_log=output_root / "logs" / "handoffs.jsonl",
        mcp_call_log=output_root / "logs" / "mcp_calls.jsonl",
        usage_log=output_root / "logs" / "model_usage.jsonl",
    )
    agents = {
        AgentRole.REQUIREMENTS: RequirementsAgent(),
        AgentRole.CODE_GENERATOR: SimulatedCodeGenerator(introduce_bug),
        AgentRole.TEST_GENERATOR: SimulatedTestGenerator(),
        AgentRole.REVIEWER: ReviewerAgent(),
    }
    async with WorkspaceMCPClient(server) as tools:
        result = await WorkflowOrchestrator(agents, tools).run(DEFAULT_REQUIREMENTS)
        serialized = result.to_dict()
        await tools.save_generated_file(
            "final_result.json",
            json.dumps(serialized, indent=2, sort_keys=True) + "\n",
            "orchestrator",
            workflow_id=result.workflow_id,
        )
        await tools.export_usage_report()
        return serialized


def main() -> None:
    """Parse CLI arguments and print the final workflow result as JSON."""

    parser = argparse.ArgumentParser(description="Run Fang's MCP workflow acceptance simulation")
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("generated/simulation"),
        help="Directory for generated artifacts and audit logs.",
    )
    parser.add_argument(
        "--introduce-bug",
        action="store_true",
        help="Demonstrate one failed test, one repair, and one retest.",
    )
    args = parser.parse_args()
    result = anyio.run(run_simulation, args.output, args.introduce_bug)
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()

