# Expense Comparator AI Coder

This SWE 119 project is a multi-agent AI Coder. A user submits the Expense Comparator description
and requirements through a GUI. The system generates runnable application code and corresponding
tests, executes and reviews the result, and returns the code, test results, MCP collaboration log,
and genuine model usage report.

## Fang-owned infrastructure

- Official MCP Python SDK v2 server and client
- Path-restricted generated-file tools and MCP call audit
- Requirements Analyst and Reviewer agents
- Orchestrator for generation, tests, one repair, same-test retest, and final review
- Shared model client with real per-model API-call and token accounting
- Success/failure simulator agents for independent workflow acceptance
- Shared contracts and handoff examples for Stella's and Kexin's modules

Production Code Generator/repair logic belongs to Stella. The GUI, production Test Generator, and
test-running script belong to Kexin. See [HANDOFF.md](HANDOFF.md) for their integration contract.

## Architecture

```text
GUI -> Requirements Analyst -> Code Generator -> Test Generator
                                                  |
                         structured failure ------+
                                |
                                v
                         one Code Generator repair
                                |
                                v
                         same tests rerun -> Reviewer -> GUI

All artifact, audit, and evidence operations use WorkspaceMCPClient -> MCP server.
All production model calls use TrackedModelClient -> append-only usage log.
```

## Clean installation

Requirements:

- Python 3.11 or newer
- Internet access for the first dependency installation

From a fresh clone:

```bash
git clone https://github.com/EMQ24/SWE119-Project.git
cd SWE119-Project
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
pytest -q
```

Windows PowerShell uses `.venv\Scripts\Activate.ps1` instead of the `source` command.

## Configure real model calls

Copy `.env.example` values into your shell or a local uncommitted `.env` file:

```bash
export OPENAI_API_KEY="your-key"
export OPENAI_MODEL="your-approved-model-name"
```

Do not commit the API key. All three production agents must use `TrackedModelClient`; direct model
SDK calls will be missing from the required report.

## Run automated infrastructure tests

```bash
pytest --cov --cov-report=term-missing
```

The suite covers path safety, MCP file tools, call/handoff auditing, requirements parsing, both
Reviewer branches, one repair with the same tests, failure after the repair limit, and real usage
aggregation through a fake provider response.

## Independently demonstrate Fang's two workflow paths

Passing on the first test run:

```bash
expense-coder-simulate --output /tmp/swe119-success
```

One known end-date failure, one repair, and one same-test retest:

```bash
expense-coder-simulate --introduce-bug --output /tmp/swe119-repair
```

The second output must preserve a 9/10 initial report and a 10/10 retest report with
`reused_existing_tests: true`. These simulators validate orchestration; they do not produce fake
model usage and must not be presented as the final real-model demo.

## Run the MCP server

Local stdio transport:

```bash
expense-coder-mcp --transport stdio
```

Streamable HTTP transport:

```bash
expense-coder-mcp --transport streamable-http
```

Tests connect to the server object in memory for speed while still using the official MCP client
and server boundary.

## MCP tools

| Tool | Purpose |
| --- | --- |
| `save_generated_file` | Atomically save an artifact inside `generated/` |
| `read_generated_file` | Read a generated text artifact by returned path |
| `list_generated_files` | Inventory artifacts for later agents |
| `validate_python` | Check syntax without importing code |
| `run_generated_python` | Run a generated entry point with a bounded timeout |
| `record_handoff` / `get_handoffs` | Persist and display semantic agent transitions |
| `get_mcp_call_log` | Display real MCP tool invocations for a workflow |
| `get_usage_report` | Aggregate real model calls and tokens by model |
| `export_usage_report` | Save the required JSON report into generated artifacts |
