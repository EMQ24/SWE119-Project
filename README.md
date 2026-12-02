# Expense Comparator AI Coder

This repository implements a multi-agent AI Coder for the SWE 119 final project. Users submit
the Expense Comparator description and functional requirements through a GUI. Specialized agents
then generate application code and tests, review the artifacts, and return the results. Agent
tools and collaboration events travel through the Model Context Protocol (MCP).

## Current implementation

The Member 1 infrastructure is complete:

- Requirements Analyst, Code Generator, Test Generator, and Reviewer contracts
- Official MCP Python SDK v2 server and client
- Safe generated-file tools and Python validation/execution tools
- Persistent, visible agent-to-agent handoff records
- Retry handling and reviewer feedback cycles
- Infrastructure unit and MCP integration tests

The GUI, model-backed Code Generator, model-backed Test Generator, automatic generated-test
runner, and model usage tracker are the remaining teammate integration areas.

## Architecture

```text
GUI
 |
 v
WorkflowOrchestrator
 |
 +--> Requirements Analyst
 +--> Code Generator
 +--> Test Generator
 +--> Reviewer --feedback--> Code Generator
               |
               v
              GUI

Every agent uses WorkspaceMCPClient
               |
               v
MCP server: files, validation, execution, handoff log
```

## Requirements

- Python 3.11 or newer
- Internet access during the first dependency installation

## Installation

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

## Run the automated infrastructure tests

```bash
pytest --cov --cov-report=term-missing
```

## Run the MCP server

For a local stdio client:

```bash
expense-coder-mcp --transport stdio
```

For Streamable HTTP:

```bash
expense-coder-mcp --transport streamable-http
```

The HTTP endpoint uses the SDK default address and `/mcp` path. The local orchestrator and tests
connect directly to the server object in memory, while still crossing the real MCP protocol
client/server boundary.

## MCP tools

| Tool | Purpose |
| --- | --- |
| `save_generated_file` | Atomically saves an artifact inside `generated/` |
| `read_generated_file` | Reads a generated text artifact |
| `list_generated_files` | Inventories artifacts for later agents |
| `validate_python` | Checks syntax without importing code |
| `run_generated_python` | Runs a generated entry point with a bounded timeout |
| `record_handoff` | Persists a real agent collaboration event |
| `get_handoffs` | Returns events for GUI/demo display |

## Safety and error handling

- Absolute paths and `..` traversal are rejected.
- File writes are atomic.
- Python execution is limited to generated `.py` files and a maximum 30-second timeout.
- Agent attempts and review cycles are bounded.
- Agent exceptions become structured failures rather than crashing the GUI.
- Collaboration events are append-only JSON Lines records under `logs/`.

Generated programs are still untrusted code. Run the final demo in an isolated course-development
environment, not on a machine containing sensitive files or credentials.

## Team integration

See [MEMBER1_HANDOFF.md](MEMBER1_HANDOFF.md) for the exact Code Generator, Test Generator, GUI,
test runner, and usage-tracker extension points.

## Authorship reminder

The assignment requires an author name and student ID at the top of each code file. The current
files use the connected GitHub account `EMQ24` and an explicit student-ID placeholder. Replace
that placeholder with the correct student ID before submission.
