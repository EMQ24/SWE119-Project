// Author: Kexin Chen | Student ID: 44411532
import { element, icon, renderResults } from "./results.js";
import { followRun, getConfiguration, readBrief, startRun, STAGES } from "./workflow.js";

const form = document.querySelector("#brief");
const requirements = document.querySelector("#requirements");
const example = document.querySelector("#example");
const importButton = document.querySelector("#import");
const importName = document.querySelector("#import-name");
const fileInput = document.querySelector("#brief-file");
const feedback = document.querySelector("#form-feedback");
const generate = document.querySelector("#generate");
const generateLabel = document.querySelector("#generate-label");
const workflowState = document.querySelector("#workflow-state");
const workflowLabel = document.querySelector("#workflow-label");
const resultPanel = document.querySelector("#result-panel");
const tabs = Array.from(document.querySelectorAll("[data-tab]"));
const stageIcons = ["file", "code", "tests", "review"];
const view = { run: null, handoffs: [], busy: false, importing: false, preview: false, failed: false };

let config;
let currentTab = "files";

const stageList = document.querySelector("#stages");
// Keep each stage row and status label available for updates during polling.
const stages = STAGES.map((stage, index) => {
  const row = element("li", "stage");
  const badge = element("span", "stage-icon");
  badge.append(icon(stageIcons[index]));
  const status = element("span", "stage-status");
  row.append(badge, element("span", "stage-name", stage.agent), status);
  stageList.append(row);
  return { id: stage.id, row, status };
});

/** Set the inline form error without changing the user's draft. */
function setFeedback(text = "") {
  feedback.textContent = text;
  feedback.hidden = !text;
}

/** Prevent duplicate runs and preserve the brief while agents are working. */
function updateControls() {
  const locked = view.busy || view.importing;
  example.disabled = !config || locked;
  importButton.disabled = !config || locked;
  requirements.readOnly = locked;
  generate.disabled = !config || locked || !requirements.value.trim();
  generate.setAttribute("aria-busy", String(view.busy));
  generateLabel.textContent = view.busy ? "Generating…" : "Generate";
}

/** Reflect active, completed, and failed stages from the actual workflow. */
function updateWorkflow() {
  const result = view.run?.result;
  const lastHandoff = view.handoffs.at(-1);
  const active = view.busy ? lastHandoff?.recipient ?? STAGES[0].id : null;
  const sent = new Set(view.handoffs.map((event) => event.sender));
  let label = "Ready";
  let state = "ready";
  if (view.busy) {
    const repair = view.handoffs.some((event) => event.sender === "test_generator" && event.recipient === "code_generator");
    label = repair && active === "code_generator" ? "Repairing"
      : repair && active === "test_generator" ? "Retesting" : "Running";
    state = "running";
  } else if (result?.status === "succeeded") {
    label = "Complete";
    state = "succeeded";
  } else if (view.failed || result?.status === "failed") {
    label = "Needs attention";
    state = "failed";
  }
  if (workflowLabel.textContent !== label) workflowLabel.textContent = label;
  workflowState.dataset.state = state;

  for (const { id, row, status } of stages) {
    const stage = result?.stage_results[id];
    let stageState = "pending";
    if (stage) stageState = stage.success ? "done" : "failed";
    else if (active === id) stageState = "active";
    else if (view.busy && sent.has(id)) stageState = "done";
    if (row.dataset.state === stageState) continue;
    row.dataset.state = stageState;
    status.replaceChildren();
    if (stageState === "active") status.textContent = "Working";
    else if (stageState === "done" || stageState === "failed") {
      status.append(icon(stageState === "done" ? "check" : "alert"),
        element("span", "visually-hidden", stageState === "done" ? "Complete" : "Failed"));
    } else {
      status.append(element("span", "visually-hidden", "Pending"));
    }
  }
}

/** Select a result tab and keep its keyboard and screen-reader state in sync. */
function selectTab(next, moveFocus = false) {
  currentTab = next;
  for (const tab of tabs) {
    const selected = currentTab === tab.dataset.tab;
    tab.tabIndex = selected ? 0 : -1;
    tab.setAttribute("aria-selected", String(selected));
    if (selected && moveFocus) tab.focus();
  }
  renderResults(resultPanel, currentTab, view);
}

/** Open the relevant workspace section from the navigation rail. */
function jumpTo(destination) {
  const railButtons = document.querySelectorAll(".rail-button");
  for (const button of railButtons) {
    if (button.dataset.jump === destination) button.setAttribute("aria-current", "location");
    else button.removeAttribute("aria-current");
  }
  if (destination === "mcp") selectTab("mcp");
  const target = document.querySelector(destination === "workspace" ? "#workspace" : "#results");
  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  target.focus({ preventScroll: true });
  target.scrollIntoView({ behavior: reducedMotion ? "auto" : "smooth", block: "start" });
}

/** Load the selected requirements file into the same editable text field. */
async function importBrief() {
  const file = fileInput.files[0];
  if (!file || !config || view.busy || view.importing) return;
  view.importing = true;
  updateControls();
  try {
    requirements.value = await readBrief(file, config.max_requirements);
    importName.textContent = file.name;
    importName.title = file.name;
    setFeedback();
    requirements.focus();
  } catch (error) {
    setFeedback(error instanceof SyntaxError ? "The selected file contains invalid JSON." : error.message);
  } finally {
    fileInput.value = "";
    view.importing = false;
    updateControls();
  }
}

/** Keep the current run in the URL without adding a back-button entry. */
function saveRunLocation(id) {
  const url = new URL(window.location.href);
  if (id) url.searchParams.set("run", id);
  else url.searchParams.delete("run");
  window.history.replaceState(window.history.state, "", url);
}

/** Label the displayed run with the mode in which it was created. */
function showRunMode(preview) {
  view.preview = preview;
  const mode = document.querySelector("#mode");
  mode.dataset.mode = preview ? "preview" : "live";
  document.querySelector("#mode-label").textContent = preview ? "Preview" : "Live run";
  mode.hidden = false;
}

/** Start or reattach to a run and follow each real handoff until it finishes. */
async function watchRun(getId, restoreBrief = false) {
  Object.assign(view, { run: null, handoffs: [], busy: true, failed: false, selectedFile: null });
  showRunMode(config.preview);
  setFeedback();
  updateControls();
  updateWorkflow();
  renderResults(resultPanel, currentTab, view);
  try {
    const id = await getId();
    saveRunLocation(id);
    // Restore the original brief once and update the stage list as new handoffs arrive.
    view.run = await followRun(id, (snapshot) => {
      if (typeof snapshot.preview === "boolean" && snapshot.preview !== view.preview) {
        showRunMode(snapshot.preview);
      }
      if (restoreBrief) {
        const original = snapshot.requirements
          ?? snapshot.result?.stage_results?.requirements_analyst?.payload?.requirements?.join("\n");
        if (typeof original === "string") {
          requirements.value = original;
          restoreBrief = false;
        }
      }
      const handoffs = snapshot.handoffs ?? [];
      if (handoffs.length <= view.handoffs.length) return;
      view.handoffs = handoffs;
      updateWorkflow();
      if (currentTab === "mcp") renderResults(resultPanel, currentTab, view);
    });
    if (view.run.result.error) setFeedback(view.run.result.error);
    if (view.run.result.status === "failed" && currentTab === "files"
        && view.run.result.stage_history.test_generator) {
      currentTab = "tests";
    }
  } catch (error) {
    if (error.status === 404) saveRunLocation(null);
    view.failed = true;
    setFeedback(error.message);
  } finally {
    view.busy = false;
    updateControls();
    updateWorkflow();
    selectTab(currentTab);
  }
}

/** Submit an edited or imported brief as a new run. */
async function submit(event) {
  event.preventDefault();
  if (generate.disabled) return;
  const brief = requirements.value.trim();
  await watchRun(() => startRun(brief));
}

/** Read the run mode and resume the linked run or load the preview example. */
async function init() {
  updateWorkflow();
  renderResults(resultPanel, currentTab, view);
  try {
    config = await getConfiguration();
    showRunMode(config.preview);
    requirements.maxLength = config.max_requirements;
    const runId = new URL(window.location.href).searchParams.get("run");
    if (runId) await watchRun(() => runId, true);
    else if (config.preview && !requirements.value.trim()) requirements.value = config.example;
  } catch (error) {
    setFeedback(error.message);
  }
  updateControls();
}

form.addEventListener("submit", submit);
// Recheck whether the edited brief can be submitted and clear stale feedback.
requirements.addEventListener("input", () => {
  setFeedback();
  updateControls();
});
// Replace the imported brief with the example and reset the displayed file name.
example.addEventListener("click", () => {
  requirements.value = config.example;
  importName.textContent = "";
  importName.removeAttribute("title");
  setFeedback();
  updateControls();
  requirements.focus();
});
importButton.addEventListener("click", () => fileInput.click());
fileInput.addEventListener("change", importBrief);
for (const control of document.querySelectorAll("[data-jump]")) {
  control.addEventListener("click", () => jumpTo(control.dataset.jump));
}
tabs.forEach((tab, index) => {
  tab.addEventListener("click", () => selectTab(tab.dataset.tab));
  // Move focus with the selection when navigating result tabs from the keyboard.
  tab.addEventListener("keydown", (event) => {
    const target = {
      ArrowLeft: (index - 1 + tabs.length) % tabs.length,
      ArrowRight: (index + 1) % tabs.length,
      Home: 0,
      End: tabs.length - 1,
    }[event.key];
    if (target === undefined) return;
    event.preventDefault();
    selectTab(tabs[target].dataset.tab, true);
  });
});

init();
