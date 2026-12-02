# Member 1 handoff: MCP and orchestration

## Completed

- Official MCP Python SDK v2 server and client integration
- Path-restricted generated artifact workspace
- MCP tools for saving, reading, listing, validating, and running generated files
- Append-only agent handoff log exposed as both a tool and MCP resource
- Shared agent/request/result/workflow contracts
- Requirements Analyst and Reviewer agents
- Four-stage orchestrator with bounded agent retries
- Reviewer-to-generator repair loop
- Automated infrastructure tests and GitHub Actions configuration

## Member 2 integration points

Implement `Agent` for `AgentRole.CODE_GENERATOR`. The agent receives an `AgentRequest`,
reads structured requirements from `request.context["requirements_analyst"]`, and must save
every generated file with `tools.save_generated_file(...)`. Return the relative file paths in
`AgentResult.artifacts`.

The GUI should construct the MCP server and client, enter the client context, then pass that
client to `WorkflowOrchestrator`. Display `WorkflowResult.to_dict()` and the value returned by
`tools.get_handoffs(workflow_id)`.

## Member 3 integration points

Implement `Agent` for `AgentRole.TEST_GENERATOR`. It should read the code-generator result from
`request.context["code_generator"]`, save at least ten generated tests through MCP, and return
their paths in `AgentResult.artifacts`.

Add test-runner and genuine model-usage MCP tools next to the existing tools in
`src/expense_coder/mcp/server.py`. Do not replace real usage data with sample numbers.

## Before submission

Replace `TODO - replace before submission` in every Python file with the correct student ID.
The current author label uses the connected GitHub account, `EMQ24`, because no local Git name
was configured.

