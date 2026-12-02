# Fang report section: architecture, MCP, workflow, and error handling

## System architecture and data flow

The AI Coder uses a staged multi-agent architecture. The GUI provides the Expense Comparator
description and requirements to the Requirements Analyst. That agent normalizes the input and
saves a structured requirements artifact through MCP. The orchestrator then passes the structured
result to the Code Generator. The generator saves source code, dependencies, and run instructions
through the same MCP workspace rather than writing directly to arbitrary paths. The Test Generator
receives the generator's returned file paths, creates tests, executes them, and returns a structured
report containing the total, passed count, failure details, and test paths. Finally, the Reviewer
checks that Python artifacts are syntactically valid and that the most recent application test run
passed before the GUI receives the final result.

The workflow stores both the latest result for each role and the complete stage history. This is
important for the repair demonstration because the final JSON preserves the original failing test
report and the successful retest instead of overwriting the failure evidence.

## MCP design

The project uses the official Python MCP SDK. `WorkspaceMCPClient` is the agent-facing client and
the MCP server exposes typed tools for saving, reading, listing, validating, and executing generated
files. It also exposes tools and resources for semantic handoff records, actual MCP invocation
records, and model usage. Tests connect to the server in memory, which avoids network flakiness but
still crosses the real MCP client/server protocol boundary. The deployable server supports stdio
and Streamable HTTP.

Generated file paths are resolved relative to one controlled output directory. Absolute paths and
parent-directory traversal are rejected. Writes use a temporary file followed by an atomic replace,
so an interrupted request cannot leave a partially written artifact. Execution accepts only an
existing generated `.py` file, captures output, and uses a bounded timeout.

Every semantic transition is persisted as an append-only JSON Lines event containing workflow ID,
sender, recipient, summary, payload, and timestamp. A second append-only log records actual MCP tool
calls without recording full generated source content. The GUI can therefore demonstrate both the
logical collaboration pattern and concrete MCP use for the same workflow ID.

## Test failure, repair, and Reviewer behavior

The group permits at most one automatic application repair. If the first generated application test
run passes, the workflow goes directly to Reviewer. If it fails and includes the agreed structured
failure report, the workflow sets repair mode, sends the original context and failure details to the
Code Generator, and requests one repair. It then sets `reuse_existing_tests` and calls the Test
Generator again. The Test Generator must run the initially generated tests rather than generating a
new easier suite. If the retest fails, the workflow does not start a second repair; Reviewer preserves
the real failure and the GUI receives a failed final result.

Agent/provider exceptions are converted into structured results and ordinary generation stages may
be retried a bounded number of times. Application test failures are not hidden by infrastructure
retries. Invalid GUI input, unsafe paths, syntax errors, execution timeouts, missing test reports,
and evidence-collection errors each produce explicit messages.

## Model usage tracking

All agents share `TrackedModelClient`. The production provider uses the asynchronous Responses API
and copies `response.model`, `response.usage.total_tokens`, and the request ID from the real response.
SDK retries are disabled so one wrapper invocation corresponds to one attempted API request. Each
attempt is appended to the usage log with model, purpose, tokens, success flag, request ID, and
timestamp. A failed API attempt counts as one call and zero tokens rather than inventing an estimate.

The report is derived from the append-only events and grouped by actual model name using the required
`numApiCalls` and `totalTokens` fields. Generation, test generation, review, and repair calls must all
use this shared client, so the repair path is included automatically. The report is exposed through
MCP for the GUI and can also be exported as `usage_report.json` for the demo.

## Limitations and reflection

The current isolation restricts paths and time but is not a complete operating-system sandbox;
generated code should be demonstrated in a disposable course-development environment without
sensitive credentials. In-process MCP is reliable for automated testing, while the stdio or HTTP
transport should also be shown during the demo so viewers can see the same separation used in a
deployed system. The deterministic simulator validates Fang's workflow independently, but final
acceptance must use Stella's real generator, Kexin's real tests, and real model responses. This
separation made parallel work possible while keeping the final integration contract explicit.

