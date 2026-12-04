<!-- Author: Stella Jiang -->
# Stella report section: code generation and repair

## Code Generator role

The Code Generator is responsible for converting the Requirements Analyst's structured result into
a complete Expense Comparator project. It implements `AgentRole.CODE_GENERATOR` and receives the
same tracked model client used by the other production agents. The initial generation call uses the
`code_generation` purpose, which allows its actual API call and provider-reported token total to
appear in the shared usage report.

The generation prompt requests a strict JSON envelope containing each relative file path and its
complete UTF-8 content. It asks for import-safe Python business logic, a user interface with a chart
or graph, `requirements.txt`, and a README with exact setup and startup commands. The required
application behavior includes positive amount and ISO-date validation, built-in and custom expense
categories, two inclusive custom date ranges, total and per-category comparisons, and persistence
when the submitted requirements request it. Separating business logic from the user interface lets
the Test Generator import and exercise real application behavior without opening a browser during
pytest.

## Artifact validation and MCP handoff

The model response is parsed before any file is saved. The generator rejects malformed JSON,
duplicate names, unsupported file types, hidden paths, absolute paths, parent-directory traversal,
reserved test and requirement directories, excessive response size, and invalid Python syntax. The
initial bundle must contain at least one Python application file, `README.md`, and
`requirements.txt`. These checks prevent an incomplete or unsafe bundle from becoming the input to
the next agent.

Every accepted file is saved with `WorkspaceMCPClient.save_generated_file`; the generator does not
write model output directly to an arbitrary filesystem location. Each call includes the workflow ID
and `code_generator` agent name, so the GUI can display the actual MCP calls from the same run. The
canonical relative paths returned by MCP are copied into both `AgentResult.artifacts` and the
generator payload. Kexin's Test Generator uses those paths to read the application files through
MCP and create the corresponding test suite.

## Failure-guided repair

The group workflow permits one application repair. When the first pytest run reports a repairable
failure, the generator reads its original file paths from `request.context["code_generator"]`, reads
the persisted content through MCP, and receives the structured failure report from
`request.context["repair_request"]`. The repair model call uses the distinct `code_repair` purpose,
so it is included in usage tracking.

The repair response may replace only an existing application source file such as Python, HTML,
CSS, JavaScript, or application JSON. It cannot create a new path or change tests, requirements,
dependencies, documentation, logs, or credentials. The generator saves only the validated changed
files while returning the complete application artifact list for the next handoff. The Test
Generator then verifies the original test hashes and reruns the same suite. This design ensures that
a repair fixes the application rather than weakening the acceptance criteria.

## Validation and reflection

The Code Generator tests use controlled provider replies but pass through the real tracked model
client and in-process MCP client/server boundary. They verify successful multi-file generation,
model-purpose usage records, complete handoff paths, failure-report input, unchanged test content,
and the production GUI's default factory import. Negative cases confirm that unsafe paths, reserved
test paths, unsupported files, malformed Python, missing delivery files, and documentation changes
during repair are rejected before model output can overwrite the workspace.

Strict JSON makes agent integration deterministic, although a live provider can still return an
invalid response and require the orchestrator's bounded retry. Path restrictions and syntax checks
reduce risk but are not a complete operating-system sandbox; generated applications should still be
run in the course's disposable development environment without sensitive credentials. The final
demo must use an actual approved model, enter the four shared acceptance expenses, verify totals of
$65 and $5 for the custom periods and $30 and $50 for the full months, run at least ten generated
tests, and show the real MCP and model-usage evidence from that same workflow.
