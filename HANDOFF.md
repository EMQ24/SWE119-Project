# Team integration contract

This document is the shared boundary between Fang's orchestration infrastructure, Stella's Code
Generator, and Kexin's GUI/Test Generator. The workflow permits exactly one automatic application
repair and requires the same generated tests to be reused for the retest.

## Start the MCP tools

Every local integration can create an in-process server for testing:

```python
server = create_mcp_server()
async with WorkspaceMCPClient(server) as tools:
    ...
```

The deployable stdio server is started with:

```bash
expense-coder-mcp --transport stdio
```

## Shared model client

All production model requests from all three members must go through `TrackedModelClient` so the
report does not omit calls or fabricate tokens:

```python
client = TrackedModelClient.from_environment(Path("logs/model_usage.jsonl"))
text = await client.generate(
    purpose="code_generation",  # use code_repair for the repair call
    instructions="Generate the requested application.",
    user_input=json.dumps(request.context["requirements_analyst"]),
)
```

Set `OPENAI_API_KEY` and `OPENAI_MODEL`. The client records the model name and `total_tokens`
returned by the provider. A failed request counts as one API call with zero tokens. SDK retries
are disabled so a wrapper call is not silently multiplied. The report format is:

```json
{
  "actual-model-name": {
    "numApiCalls": 2,
    "totalTokens": 1450
  }
}
```

Use `tools.get_usage_report()` for display and `tools.export_usage_report()` to save
`generated/usage_report.json`.

## Requirements Analyst output

Stella reads `request.context["requirements_analyst"]`:

```json
{
  "project_name": "Expense Comparator",
  "source": "gui_input",
  "requirements": [
    "Record an amount, date, and category for each expense.",
    "Compare two inclusive custom date ranges.",
    "Display category totals in charts."
  ]
}
```

A complete example is in `docs/examples/expense_comparator_requirements.json`.

## Code Generator contract

The generator implements `AgentRole.CODE_GENERATOR` and has two modes:

- Generate: `request.context["repair_mode"]` is false. Save application code, dependencies, and
  run instructions with `tools.save_generated_file(...)` and return their paths in
  `AgentResult.artifacts`.
- Repair: `request.context["repair_mode"]` is true. Read
  `request.context["repair_request"]`, update only application files, and return the updated
  paths. The model purpose must be `code_repair` so repair usage is included.

Pass `workflow_id=request.workflow_id` to MCP file tools so the GUI can filter the audit to the
same run.

## Test Generator contract

Kexin reads `request.context["code_generator"]`, saves tests through MCP, and returns this
payload:

```json
{
  "test_report": {
    "total": 10,
    "passed": 9,
    "failures": [
      {
        "test_name": "test_end_date_is_inclusive",
        "expected": 30.0,
        "actual": 10.0,
        "error": "Expense on the selected end date was excluded."
      }
    ],
    "test_artifacts": ["tests/test_expense_comparator.py"]
  },
  "reused_existing_tests": false
}
```

If `request.context["reuse_existing_tests"]` is true, do not regenerate tests. Run the same test
files and return the new real report. The Test Generator compares the files' SHA-256 hashes against
the initial test run before retesting. Examples are under `docs/examples/`.

`TestGeneratorAgent` accepts the shared `TrackedModelClient`, saves `tests/test_expense_comparator.py`,
and calls `tools.run_generated_tests(...)`. It reads the application paths from the Code Generator's
payload (`files` or `artifacts`), or from the orchestrator's combined artifacts list if paths are
only returned in `AgentResult.artifacts`. The Test Generator sets `repairable: false` for runner and
collection errors so those diagnostics are preserved without asking the Code Generator to rewrite
the application. For equality failures, use `assert actual == expected` for structured diagnostics.

## Workflow and Reviewer behavior

```text
GUI -> Requirements -> Code Generator -> Test Generator
                                           |
                  failure + report --------+
                         |
                         v
                  Code Generator repair
                         |
                         v
                  same tests rerun -> Reviewer -> GUI
```

- Passing first test run: no repair; Reviewer verifies artifacts and the report, then returns.
- Failed first test run with a structured report: one repair, one retest using the same tests.
- Failed retest: no second repair. Reviewer preserves the real failure and the workflow fails.
- `WorkflowResult.to_dict()` includes stage history, repair status, handoffs, MCP calls, and the
  same-run usage report for the GUI.

## Independent acceptance

Run the passing and repair paths without Stella's or Kexin's production modules:

```bash
expense-coder-simulate --output /tmp/swe119-success
expense-coder-simulate --introduce-bug --output /tmp/swe119-repair
```

The second command must show 9/10, one repair, the same tests reused, then 10/10.

