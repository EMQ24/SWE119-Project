# Kexin report section on the GUI and generated testing

## Interface and data flow

The browser GUI accepts pasted requirements or a text, Markdown, or JSON brief. Submitting the
form starts one workflow and gives the browser an ID to poll. The right-hand panel displays the
active agent based on recorded handoffs. The results tabs display generated files, pytest results,
MCP handoffs and tool calls, and per-model API calls and token totals. Each run has its own output
directory so that a test report and a usage report can be traced back to the same input. Reloading
a run restores the input and result associated with its ID.

## Generated tests and repair

The Test Generator reads application source through MCP and uses the shared tracked model client
to request a pytest suite. The prompt asks for separate, meaningful tests covering the expense
requirements, including date boundaries, category totals, and persistence where requested. The
agent saves the suite through MCP. The test tool runs it in a separate Python process with a
timeout, captures actual pytest outcomes, and sends structured failure details back through the
workflow. Application repair can use those details to identify the failing behavior.

The original test paths and content hashes are retained. Following repair, the Test Generator
verifies the test files and reruns the same suite. Both rounds remain available in the interface.
Collection errors and execution timeouts are reported separately from a failed application test.

## Validation and reflection

An integration fixture injects an end-date bug so we can confirm that real pytest output identifies
the failure and that the unchanged suite passes when the application is repaired. The credential-free
GUI preview is labeled and supports rehearsing that flow with simulated agents. Production
acceptance still needs the team's live Code Generator and the usage report from an actual model run.
Keeping those modes distinct makes the demo easier to rehearse while preserving traceable evidence
for the final recording. The [demo checklist](expense-comparator-demo.md) gives the input data and
expected comparison totals for the application walkthrough.
