// Author: Kexin Chen | Student ID: 44411532
import { downloadText, roleName } from "./workflow.js";

const SVG = "http://www.w3.org/2000/svg";
const KEYWORDS = /(#.*$|"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|\b(?:and|as|async|await|class|def|else|elif|except|False|for|from|if|import|in|is|None|not|or|raise|return|True|try|with|while|yield)\b)/g;
const count = new Intl.NumberFormat("en-US");

/** Make text nodes through textContent so generated artifacts stay inert. */
export function element(tag, className = "", text = "") {
  const node = document.createElement(tag);
  node.className = className;
  node.textContent = text;
  return node;
}

/** Create a consistent stroke icon from the page's symbol set. */
export function icon(name) {
  const svg = document.createElementNS(SVG, "svg");
  svg.classList.add("icon");
  svg.setAttribute("aria-hidden", "true");
  const use = document.createElementNS(SVG, "use");
  use.setAttribute("href", `#i-${name}`);
  svg.append(use);
  return svg;
}

/** Build an accessible action with a text label or an icon-only tooltip. */
function action(label, iconName, callback, compact = false) {
  const button = element("button", compact ? "icon-button" : "button button-outline size-compact");
  button.type = "button";
  button.setAttribute("aria-label", label);
  button.title = label;
  button.append(icon(iconName));
  if (!compact) button.append(label);
  button.addEventListener("click", () => callback(button));
  return button;
}

/** Render an empty or waiting state with one short status line. */
function emptyState(iconName, text) {
  const empty = element("div", "empty-state");
  empty.append(icon(iconName), element("p", "", text));
  return empty;
}

/** Copy text and confirm the outcome on the control itself. */
async function copyText(text, button) {
  const label = button.getAttribute("aria-label");
  const original = Array.from(button.childNodes);
  let feedback = "Copied";
  try {
    await navigator.clipboard.writeText(text);
  } catch {
    feedback = "Copy unavailable";
  }
  button.disabled = true;
  button.title = feedback;
  button.setAttribute("aria-label", feedback);
  if (button.classList.contains("icon-button")) {
    button.replaceChildren(icon(feedback === "Copied" ? "check" : "alert"));
  } else {
    button.textContent = feedback;
  }
  // Restore the original copy button after the temporary success or error message.
  setTimeout(() => {
    button.disabled = false;
    button.title = label;
    button.setAttribute("aria-label", label);
    button.replaceChildren(...original);
  }, 1100);
}

/** Present the selected file in a scrollable, line-numbered source viewer. */
function sourceViewer(file) {
  const panel = element("div", "file-view");
  const head = element("div", "file-head");
  const path = element("code", "", file.path);
  path.title = file.path;
  head.append(path);
  if (typeof file.content === "string") {
    const controls = element("div", "file-controls");
    controls.append(
      action("Copy file", "copy", (button) => copyText(file.content, button), true),
      action("Download file", "download", () => downloadText(file.path.split("/").at(-1), file.content), true),
    );
    head.append(controls);
  }
  const source = element("pre", "source-code");
  source.tabIndex = 0;
  source.setAttribute("aria-label", `Contents of ${file.path}`);
  const code = element("code");
  if (file.error) {
    code.textContent = file.error;
  } else {
    const lines = (file.content ?? "").replace(/\r?\n$/, "").split(/\r?\n/);
    for (const text of lines) code.append(sourceLine(text, file.path.endsWith(".py")));
  }
  source.append(code);
  panel.append(head, source);
  return panel;
}

/** Highlight a few Python tokens while preserving the original file text. */
function sourceLine(text, python) {
  const line = element("span", "source-line");
  if (!python) {
    line.textContent = text;
    return line;
  }
  let offset = 0;
  for (const match of text.matchAll(KEYWORDS)) {
    const token = match[0];
    line.append(text.slice(offset, match.index));
    const type = token[0] === "#" ? "comment" : /^["']/.test(token) ? "string" : "keyword";
    line.append(element("span", `source-${type}`, token));
    offset = match.index + token.length;
  }
  line.append(text.slice(offset));
  return line;
}

/** List generated text artifacts and make their real workspace path available. */
function filesView(view) {
  const artifacts = view.run?.artifacts ?? [];
  if (!artifacts.length) return emptyState("folder", view.busy ? "Generating files…" : "No files yet.");

  const toolbar = element("div", "workspace-path");
  const parts = view.run.workspace.split(/[/\\]/).filter(Boolean);
  const path = element("code", "", `…/${parts.slice(-4).join("/")}`);
  path.title = view.run.workspace;
  toolbar.append(path, action("Copy path", "copy", (button) => copyText(view.run.workspace, button)));

  const list = element("ul", "file-list");
  const browser = element("div", "file-browser");
  const selectedFile = artifacts.find((file) => file.path === view.selectedFile)
    ?? artifacts.find((file) => file.path.startsWith("app/") && file.path.endsWith(".py"))
    ?? artifacts.find((file) => file.path.endsWith(".py")) ?? artifacts[0];
  const buttons = artifacts.map((file) => {
    const button = element("button", "file-button");
    button.type = "button";
    button.title = file.path;
    button.setAttribute("aria-pressed", String(file === selectedFile));
    button.append(icon("file"), element("span", "", file.path));
    // Switch the source preview and retain the selection when another tab opens.
    button.addEventListener("click", () => {
      view.selectedFile = file.path;
      buttons.forEach((item) => item.setAttribute("aria-pressed", String(item === button)));
      browser.lastElementChild.replaceWith(sourceViewer(file));
    });
    const item = element("li");
    item.append(button);
    list.append(item);
    return button;
  });
  browser.append(list, sourceViewer(selectedFile));

  const root = element("div", "result-stack");
  root.append(toolbar, browser);
  return root;
}

/** Use a native table for outcomes and metrics, with scroll for narrow screens. */
function dataTable(headers, rows, numeric = []) {
  const wrapper = element("div", "table-scroll");
  const table = element("table");
  const thead = element("thead");
  const header = element("tr");
  headers.forEach((label, index) => {
    const cell = element("th", numeric.includes(index) ? "number" : "", label);
    cell.scope = "col";
    header.append(cell);
  });
  thead.append(header);
  const tbody = element("tbody");
  for (const row of rows) {
    const tr = element("tr");
    row.forEach((value, index) => {
      const first = index === 0;
      const cell = element(first ? "th" : "td", numeric.includes(index) ? "number" : "");
      if (first) cell.scope = "row";
      cell.append(value);
      tr.append(cell);
    });
    tbody.append(tr);
  }
  table.append(thead, tbody);
  wrapper.append(table);
  return wrapper;
}

/** Format a measured assertion operand without inventing unavailable values. */
function operand(value) {
  return value == null ? "—" : typeof value === "string" ? value : JSON.stringify(value);
}

/** Show initial and retest outcomes in the order they actually ran. */
function testsView(view) {
  const entries = view.run?.result.stage_history?.test_generator ?? [];
  if (!entries.length) return emptyState("tests", view.busy ? "Waiting for tests…" : "No test results yet.");

  const stack = element("div", "result-stack");
  for (const entry of entries) {
    const report = entry.payload?.test_report;
    const group = element("section", "insight");
    const header = element("div", "insight-head");
    const title = entry.payload?.reused_existing_tests ? "Retest" : view.preview ? "Simulated tests" : "Test run";
    header.append(element("h3", "", title));
    if (report) {
      const pill = element("span", "status-pill");
      pill.append(icon(entry.success ? "check" : "alert"), `${report.passed} / ${report.total} passed`);
      header.append(pill);
    }
    group.append(header);

    const failures = report?.failures ?? [];
    if (failures.length) {
      group.append(dataTable(["Test", "Expected", "Actual", "Details"], failures.map((failure) => [
        failure.test_name, operand(failure.expected), operand(failure.actual),
        element("pre", "diagnostic", failure.error),
      ])));
    } else if (!entry.success) {
      group.append(element("p", "subtle", entry.message));
    }
    if (entry.payload?.test_output) {
      const details = element("details", "test-output");
      details.append(element("summary", "", "Pytest output"), element("pre", "", entry.payload.test_output));
      group.append(details);
    }
    stack.append(group);
  }
  return stack;
}

/** Display real handoffs alongside the tool calls collected by the MCP server. */
function activityView(view) {
  const result = view.run?.result;
  const handoffs = result?.handoffs ?? view.handoffs;
  const calls = result?.mcp_calls ?? [];
  if (!handoffs.length && !calls.length) {
    return emptyState("flow", view.busy ? "Waiting for the first handoff…" : "No MCP activity yet.");
  }

  const root = element("div", "activity-columns");
  const collaboration = element("section", "insight");
  const events = element("ol", "activity-list");
  for (const event of handoffs) {
    const item = element("li");
    const route = element("div", "handoff-route");
    route.append(roleName(event.sender), icon("arrow"), roleName(event.recipient));
    item.append(route, element("p", "subtle", event.summary));
    events.append(item);
  }
  collaboration.append(element("h3", "", "Handoffs"), events);
  root.append(collaboration);

  if (calls.length) {
    const toolCalls = element("section", "insight");
    const head = element("div", "insight-head");
    head.append(element("h3", "", "Tool calls"));
    if (result) {
      head.append(action("Run JSON", "download", () => {
        downloadText("workflow-result.json", JSON.stringify(result, null, 2) + "\n", "application/json");
      }));
    }
    const list = dataTable(["Tool", "Status"], calls.map((call) => [
      element("code", "", call.tool), call.success ? "OK" : "Error",
    ]));
    list.classList.add("call-list");
    toolCalls.append(head, list);
    root.append(toolCalls);
  }
  return root;
}

/** Show the tracked provider data for the current workflow only. */
function usageView(view) {
  const usage = view.run?.result.usage_report ?? {};
  const models = Object.entries(usage);
  if (!models.length) {
    let text = "No model usage yet.";
    if (view.busy) text = "Waiting for usage…";
    else if (view.preview && view.run) text = "Preview used no model calls.";
    return emptyState("usage", text);
  }

  const group = element("section", "insight");
  const header = element("div", "insight-head");
  header.append(element("h3", "", "Model usage"), action("Usage JSON", "download", () => {
    downloadText("usage_report.json", JSON.stringify(usage, null, 2) + "\n", "application/json");
  }));
  group.append(header, dataTable(["Model", "API calls", "Total tokens"], models.map(([name, totals]) => [
    name, count.format(totals.numApiCalls), count.format(totals.totalTokens),
  ]), [1, 2]));
  return group;
}

const panels = { files: filesView, tests: testsView, mcp: activityView, usage: usageView };

/** Render one active tab from the current workflow snapshot. */
export function renderResults(panel, tab, view) {
  panel.setAttribute("aria-labelledby", `tab-${tab}`);
  panel.replaceChildren(panels[tab](view));
}
