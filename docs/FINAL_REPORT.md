# Expense Comparator AI Coder

**SWE 119 Final Project Report - Group 8**

Team members: Fang Qu, Stella Jiang, and Kexin Chen

Date: December 3, 2026

# Introduction and project purpose

Expense Comparator AI Coder is a multi-agent software development system. It takes a graphical user interface input of functional requirements and converts them to an executable Expense Comparator application and a test suite. The system also runs the tests, allows one repair in case of failure of the application, reviews the final artifacts, and provides the final result to the user.

The application to develop is an Expense Comparator. Application requirements are to store amount, date, and category of each expense; allow groceries, transportation, entertainment, and other categories; allow comparison of two periods with inclusive dates; calculate total and per-category spending and display the results in graphs/charts. The AI Coder is the course project whereas the Expense Comparator is its input.

Traceability is the main focus of the project. Each artifact is created by some agent; all agent transitions can be displayed; model usage depends on provider's response not on estimation; the original failure report remains available after a repair. Such structure of the project makes the result more evident and doesn't allow a successful final screen to hide failures of the previous steps.

# System design and data flow

This architecture consists of four specialized agents which are orchestrated via the workflow orchestrator. Initially, the browser GUI sends the user's text to the Requirements Analyst. This agent prepares the structured requirements file and saves it using the Model Context Protocol (MCP). Then the orchestrator sends the structured data to the Code Generator. The Code Generator generates the application source code, dependencies, and startup instructions and saves them using the MCP, returning the relative paths.

The Test Generator gets these paths, retrieves the real application files using the MCP and requests the shared model client to prepare the pytest suite specific for that application. Then, the pytest suite is saved and run inside a bounded subprocess. The result contains the number of tests collected and passed, paths to the test artifacts, and structured failure details. If all tests for the application pass, the workflow goes straight to the Reviewer.

If the first test run reports a repairable failure, the orchestrator allows at most one application-only repair. It sends back the initial requirements, current application files, and failure report to the Code Generator. After repair, the Test Generator verifies the SHA-256 hashes of the original test files and reruns the unchanged suite. The Reviewer will then check the new test report and validate the Python files before forwarding it to the GUI.

The workflow saves the latest result and the full stage history. After a repair, the GUI displays both test reports.

# Agent roles, models, and collaboration

The Requirements Analyst takes the GUI inputs and makes requirements out of it without any additional features not asked for by the user. The agent is executed with the purpose requirements_analysis in production using the tracked model client that is shared. The output of this agent will be in JSON format and it will serve as the stable input for all other agents.

The Code Generator is an agent with the AgentRole.CODE_GENERATOR. An initial request to the Code Generator is made with the purpose code_generation, requesting a strict JSON bundle with the full contents of all files. At least one import-safe Python application file, README.md, and requirements.txt are needed. The prompt should include validation of expense entries, required and custom categories, two ranges, comparison calculations, persistence when requested, and charting/graphing functionality. Business logic should be separated from the user interface for testing purposes.

The Test Generator uses the test_generation purpose. The prompt used by it gets the source, not just a summary, so that the model can find real classes and functions. It needs at least ten independent deterministic tests and does not allow skipping cases, network calls, launching a browser, or tests duplicating the application logic. The chart requirements are verified based on totals and categories used for visualization.

The Reviewer performs deterministic checks and uses the shared model client with the final_review purpose. It verifies the existence of files, checks Python syntax using MCP, validates test-report contracts and verifies the final source and tests against the requirements. An approval of the model does not override the deterministic blocking issues.

All model-backed roles use one instance of TrackedModelClient. This approach ensures that a model call specific to a particular member is not missed in the usage report. It also makes the access to the provider independent from the agent logic and allows using provider responses during automatic testing without treating them as the model usage.

# Tools and MCP framework

The system uses the official Python implementation of the MCP SDK. The agent-facing client is called WorkspaceMCPClient, while the MCP server provides typed APIs for saving, reading, listing, validating, and executing the generated files. The same MCP server tracks the semantic handoffs and concrete tool invocations. Tests utilize an in-process transport for reliability but still cross the MCP client/server API boundary. The MCP server can be also executed over stdio or Streamable HTTP for deployment and demonstration purposes.

Agents save generated requirements, application files, and tests through the MCP tool save_generated_file. Paths are computed within a generated workspace. Any absolute path or out-of-root traversal is rejected. Artifact writes perform a temporary file creation followed by an atomic move so any kind of interruption does not leave any broken file in the workspace. Python execution accepts only existing generated .py files and captures its output and errors with a timeout. The pytest worker runs generated tests in a separate process and returns machine-readable results.

The handoff consists of the following data: workflow ID, sender, recipient, summary, payload and timestamp. A separate MCP audit log records the tool name, agent, workflow, success status, and error without copying full source content into the log. These two views allow the GUI to show both the logical collaboration pattern and evidence that the agents actually used MCP tools.

# Code generation and repair validation

The Code Generator validates the model's complete response before saving the first file. This validation will exclude invalid JSON, missing file list, duplicate paths, unsupported type, hidden paths, reserved test and requirements directories, large output, and Python Syntax Error. The initial bundle will be discarded in case there is no source code, dependency information, or startup instructions. The canonical paths that were received from MCP will be used both in AgentResult.artifacts and in the payload of the Test Generator.

Repair uses the stricter criteria compared to the generation. In particular, the model can only return the path to the existing application source files, i.e., Python file path, HTML, CSS, JavaScript or application JSON. It cannot create the new file path or alter tests, requirements, dependencies, documentation, logs, and credentials. The model proposes changes. The Code Generator checks the paths and Python syntax, saves the changed application files through MCP, and returns the complete application file list for the next handoff. Such restrictions are necessary to prevent weakening of the acceptance criteria.

The shared acceptance data contains four expenses: groceries of \$10 on November 1, groceries of \$20 on November 30, groceries of \$45 on December 1, and transportation of \$5 on December 2. Full month totals must be \$30 for November and \$50 for December. The custom period from November 30 through December 1 must total \$65 in groceries, while December 2 through December 3 must total \$5 in transportation. Both end dates are inclusive.

# GUI and automated testing

The browser GUI accepts pasted requirements or an imported text, Markdown, or JSON brief. Starting a run creates a unique identifier and isolated output directory. The browser polls that run and can reattach after a page reload. The result area displays generated files, test histories, handoffs, MCP calls, and model usage. Invalid Unicode, empty input, oversized requirements, and unreadable saved snapshots receive explicit recovery messages.

The command-line test runner accepts a generated workspace and timeout. It prints JSON and returns a nonzero status when pytest fails or fewer than ten cases run. The original test paths and SHA-256 fingerprints are retained for repair. Collection errors and execution timeouts are reported but are not treated as reliable instructions for application repair.

All 47 repository tests passed. On December 3, the team submitted the Expense Comparator brief through the production GUI. The integrated runner executed all 14 generated tests successfully. All four workflow stages completed, including Reviewer, without a repair cycle. Using the four acceptance expenses, the generated application returned \$30 and \$50 for November and December. The inclusive custom ranges returned \$65 in groceries and \$5 in transportation.

# Error handling and usage tracking

Agent or provider exceptions are converted into structured workflow failures, and ordinary agent stages have a bounded retry. Application assertion failures are not hidden by that retry mechanism; they enter the separate one-repair path. Unsafe paths, malformed model JSON, invalid Python, missing reports, insufficient test counts, changed test contents, timeouts, and evidence-collection problems each produce a specific message.

The shared model client uses the OpenAI Responses API. It records the returned model identifier and response.usage.total_tokens and groups the totals by model under numApiCalls and totalTokens. Run 9ed68901-532a-4251-a547-e866a8d0615d recorded four calls to gpt-4.1-mini-2025-04-14. Requirements analysis used 236 tokens, code generation 3,232, test generation 5,767, and final review 5,344, totaling 14,579 tokens.

# Reflection and limitations

The strongest design decision is the separation between orchestration, agents, MCP tools, and model access. Each member could develop against shared contracts, and failures are easier to locate because file operations, agent transitions, test execution, and model calls have separate evidence. Keeping the original tests during repair also protects the credibility of the final result.

Strict model-response schemas improve integration but do not guarantee that a live provider will always return valid output. Bounded retries handle temporary failures, while validation prevents an invalid response from silently entering the workflow. The generated workspace restricts paths and execution time but is not a complete operating-system sandbox. The final system should therefore be demonstrated in a disposable course environment without sensitive credentials.

Earlier runs exposed a missing plotting dependency and a macOS test worker that could wait for a chart window to close. After installing Matplotlib, the team configured the test worker to use its noninteractive Agg backend. We rendered both acceptance charts and verified that the bar heights matched the expected category totals. This generated version accepts four preset categories. From its generated directory, the verified launch command is python -m expense_comparator.app.

# Conclusion

Expense Comparator AI Coder provides a traceable pipeline from GUI requirements to source code, tests, execution, optional repair, review, and usage reporting. Its specialized roles and MCP communication make collaboration visible, while deterministic checks protect generated artifacts and test integrity. The final recorded GUI run completed generation, testing and review. The repository includes the saved application, tests and usage record so the team can replay the same result.
