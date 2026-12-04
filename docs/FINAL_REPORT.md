# Expense Comparator AI Coder

## SWE 119 Final Project Report - Group 8

Team members: Fang Qu, Stella Jiang, and Kexin Chen

Date: December 3, 2026

## Introduction and project purpose

Expense Comparator AI Coder is a multi-agent software development system. Its purpose is to accept
functional requirements through a graphical user interface and turn those requirements into a
runnable Expense Comparator application and a corresponding automated test suite. The system also
executes the tests, permits one evidence-based repair when the application fails, reviews the final
artifacts, and presents the complete result to the user.

The selected application topic is an Expense Comparator. The application requirements include
recording an amount, date, and category for each expense; supporting groceries, transportation,
entertainment, and custom categories; comparing two inclusive date ranges; calculating total and
per-category spending; and displaying the comparison through charts or graphs. The AI Coder is the
course project itself, while the Expense Comparator description is the input used to demonstrate
that the system can create software and tests from user requirements.

The project emphasizes traceability. Every generated artifact has a responsible agent, every agent
transition can be displayed, model usage comes from provider responses rather than estimates, and
test failures remain visible even when the application is repaired. This structure makes the final
result easier to evaluate and prevents a successful final screen from hiding earlier failures.

## System design and data flow

The architecture uses four specialized agents coordinated by a workflow orchestrator. The browser
GUI first sends the user's text to the Requirements Analyst. That agent produces a structured
requirements document and saves it through Model Context Protocol (MCP). The orchestrator then
passes the structured result to the Code Generator. The Code Generator creates application source,
dependency information, and startup instructions, saves each file through MCP, and returns the
relative paths.

The Test Generator receives those paths, reads the actual application files through MCP, and asks
the shared model client for an application-specific pytest suite. The suite is saved and executed in
a bounded subprocess. Its result includes the number of collected tests, the number passed, the
test artifact paths, and structured failure details. If all application tests pass, the workflow
continues directly to Reviewer.

If the first test run reports repairable assertion failures, the orchestrator starts one repair
cycle. It sends the original requirements, current application files, and failure report back to the
Code Generator. After the application-only repair, the Test Generator verifies the original test
file fingerprints and reruns the same suite. The workflow never creates easier tests during repair
and never permits a second repair cycle. Reviewer then checks the latest test report and validates
the Python artifacts before the GUI receives the final result.

The workflow stores both the latest result for every role and the complete stage history. This is
important because a repaired workflow has two Code Generator entries and two Test Generator
entries. The GUI can therefore show the original failing report and the later retest instead of
overwriting the first result.

## Agent roles, models, and collaboration

The Requirements Analyst converts free-form GUI input into concise requirements without adding
unrequested features. In production it uses the shared tracked model client with the purpose
`requirements_analysis`. Its output is saved as a JSON artifact and becomes the stable input for
the remaining agents.

The Code Generator implements `AgentRole.CODE_GENERATOR`. For an initial request, it uses the
`code_generation` purpose and requests a strict JSON bundle containing complete file contents. It
requires at least one import-safe Python application file, `README.md`, and `requirements.txt`. Its
prompt asks for validated expense entry, required and custom categories, two inclusive ranges,
comparison calculations, persistence when requested, and a visible chart or graph. It separates
business logic from the user interface so tests can import real functions without launching a
browser or event loop.

The Test Generator uses the `test_generation` purpose. It receives the source rather than only a
summary, allowing the model to locate actual classes and functions. Its prompt requires at least ten
independent, deterministic tests and forbids skipped cases, network calls, browser launches, and
tests that duplicate the application logic. Chart requirements are tested through the totals and
categories that drive the visual output.

Reviewer performs deterministic checks and uses the `final_review` model purpose in production. It
confirms that files exist, validates Python syntax through MCP, checks the agreed test-report
contract, and compares the final source and tests with the requirements. A model approval cannot
override deterministic blocking issues.

All model-backed roles share one `TrackedModelClient`. This design prevents a member-specific model
call from being omitted from the usage report. It also keeps provider access separate from agent
logic, allowing automated tests to use controlled provider replies without claiming that those
fixtures are real model usage.

## Tools and MCP framework

The project uses the official Python MCP SDK. `WorkspaceMCPClient` is the agent-facing client, and
the MCP server supplies typed tools for saving, reading, listing, validating, and executing generated
files. The same server records semantic handoffs and concrete tool invocations. Tests use an
in-process transport for reliability but still cross the MCP client/server protocol boundary. The
server can also run over stdio or Streamable HTTP for deployment and demonstration.

Every artifact write uses `save_generated_file`. Paths are resolved inside a controlled generated
workspace, and absolute paths or traversal outside that root are rejected. Writes use a temporary
file followed by an atomic replacement so an interruption cannot leave a partially written file.
Python execution accepts only an existing generated `.py` file, captures standard output and error,
and enforces a timeout. Generated pytest files are executed by a separate worker process that
returns machine-readable outcomes.

Each handoff contains a workflow ID, sender, recipient, summary, payload, and timestamp. A separate
MCP audit log records the tool name, agent, workflow, success status, and error without copying full
source content into the log. These two views allow the GUI to show both the logical collaboration
pattern and evidence that the agents actually used MCP tools.

## Code generation and repair validation

The Code Generator validates the complete model response before it saves the first file. It rejects
invalid JSON, missing file lists, duplicate paths, unsupported types, hidden paths, reserved test
and requirements directories, oversized output, and Python syntax errors. The initial bundle is
also rejected when source code, dependency information, or startup instructions are missing. The
canonical paths returned by MCP are placed in both `AgentResult.artifacts` and the payload consumed
by the Test Generator.

Repair uses a stricter policy. The model can return only existing application source paths such as
Python, HTML, CSS, JavaScript, or application JSON. It cannot create a new path or modify tests,
requirements, dependencies, documentation, logs, or credentials. Only validated changed files are
saved, while the complete application list is returned for the next handoff. This prevents repair
from weakening the acceptance criteria.

The shared acceptance data contains four expenses: groceries of $10 on November 1, groceries of
$20 on November 30, groceries of $45 on December 1, and transportation of $5 on December 2. Full
month totals must be $30 for November and $50 for December. The custom period from November 30
through December 1 must total $65 in groceries, while December 2 through December 3 must total $5 in
transportation. Both end dates are inclusive.

## GUI and automated testing

The browser GUI accepts pasted requirements or an imported text, Markdown, or JSON brief. Starting
a run creates a unique identifier and isolated output directory. The browser polls that run and can
reattach after a page reload. The result area displays generated files, test histories, handoffs,
MCP calls, and model usage. Invalid Unicode, empty input, oversized requirements, and unreadable
saved snapshots receive explicit recovery messages.

The command-line test runner accepts a generated workspace and timeout. It prints JSON and returns a
nonzero status when pytest fails or fewer than ten cases run. The original test paths and SHA-256
fingerprints are retained for repair. Collection errors and execution timeouts are reported but are
not treated as reliable instructions for application repair.

GitHub Actions installed commit 7a1f8c3 on Linux with Python 3.12 and passed all 47 repository tests. The separate production run on December 3 submitted the Topic 7 brief through the GUI backend endpoint. The Code Generator produced six files, including a console application with Matplotlib charts. The first pytest collection stopped because the execution environment lacked Matplotlib. Zero tests ran. Reviewer marked the workflow failed, and no code repair was triggered.

After installing the declared dependency, the project runner stopped in the macOS graphics backend. Direct pytest execution with the noninteractive Agg backend then passed all 11 generated tests in 1.40 seconds. The application and test files were unchanged. A separate calculation using the four acceptance expenses returned $30 and $50 for the full months and $65 and $5 for the custom periods. This check exercised the calculation logic; the displayed charts still require visual verification.

## Error handling and usage tracking

Agent or provider exceptions are converted into structured workflow failures, and ordinary agent
stages have a bounded retry. Application assertion failures are not hidden by that retry mechanism;
they enter the separate one-repair path. Unsafe paths, malformed model JSON, invalid Python,
missing reports, insufficient test counts, changed test contents, timeouts, and evidence-collection
problems each produce a specific message.

The production provider calls the OpenAI Responses API through the shared asynchronous client. The client records the returned model identifier and response.usage.total_tokens for each successful request. Usage is grouped by model in the numApiCalls and totalTokens fields.

Run 449c0a50-34b5-43af-906f-8aa296b2a56d recorded four calls to gpt-4.1-mini-2025-04-14. Requirements analysis used 462 tokens, code generation 3,717, test generation 6,466, and final review 6,294, for a total of 16,939 tokens. The subsequent local test runs made no model calls.

## Reflection and limitations

The strongest design decision is the separation between orchestration, agents, MCP tools, and model
access. Each member could develop against shared contracts, and failures are easier to locate because
file operations, agent transitions, test execution, and model calls have separate evidence. Keeping
the original tests during repair also protects the credibility of the final result.

Strict model-response schemas improve integration but do not guarantee that a live provider will
always return valid output. Bounded retries handle temporary failures, while validation prevents an
invalid response from silently entering the workflow. The generated workspace restricts paths and
execution time but is not a complete operating-system sandbox. The final system should therefore be
demonstrated in a disposable course environment without sensitive credentials.

The live run exposed a deployment assumption: a generated project can declare a plotting library that the test worker has not installed. On macOS, installing that library alone still left the worker dependent on an interactive graphics backend. The next integration step is to provision declared dependencies in the execution environment and configure a headless backend for automated tests. The GUI can then be exercised again and the chart inspected interactively for the demo.

## Conclusion

Expense Comparator AI Coder provides a traceable pipeline from GUI requirements to source code,
tests, execution, optional repair, review, and usage reporting. Its specialized roles and MCP
communication make collaboration visible, while deterministic checks protect generated artifacts
and test integrity. The December 3 run generated working comparison logic and a suite that passed independently. Its stored Reviewer verdict remains failed because the integrated runner could not collect the tests in that environment.
