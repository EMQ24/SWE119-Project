// Author: Kexin Chen | Student ID: 44411532
const PAUSE_MS = 650;
const MAX_POLL_RETRIES = 2;

export const STAGES = Object.freeze([
  { id: "requirements_analyst", agent: "Requirements Analyst" },
  { id: "code_generator", agent: "Code Generator" },
  { id: "test_generator", agent: "Test Generator" },
  { id: "reviewer", agent: "Reviewer" },
]);

/** Fetch one API response, preserving actionable errors from the server. */
async function getJSON(path, options) {
  const response = await fetch(path, options);
  const payload = await response.json().catch(() => null);
  if (!response.ok || !payload) {
    const error = new Error(payload?.error ?? `The server returned HTTP ${response.status}.`);
    error.status = response.status;
    throw error;
  }
  return payload;
}

/** Get the requirements example and this server's run mode. */
export function getConfiguration() {
  return getJSON("/api/config");
}

/** Submit once and return the server-assigned run ID. */
export async function startRun(requirements) {
  const { run_id: id } = await getJSON("/api/runs", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ requirements }),
  });
  return id;
}

/** Follow an existing run without submitting the requirements again. */
export async function followRun(id, onSnapshot) {
  const path = `/api/runs/${encodeURIComponent(id)}`;
  let retries = 0;
  while (true) {
    let run;
    try {
      run = await getJSON(path, { cache: "no-store" });
      retries = 0;
    } catch (error) {
      const transient = error instanceof TypeError || [502, 503, 504].includes(error.status);
      if (!transient || retries >= MAX_POLL_RETRIES) throw error;
      retries++;
    }
    if (run) {
      onSnapshot(run);
      if (run.state === "finished") {
        if (!run.result) throw new Error(run.error ?? "No workflow result was returned.");
        return run;
      }
    }
    await new Promise((resolve) => setTimeout(resolve, PAUSE_MS));
  }
}

/** Translate a workflow role for the activity view. */
export function roleName(id) {
  return STAGES.find((stage) => stage.id === id)?.agent
    ?? ({ gui: "GUI", orchestrator: "Orchestrator" })[id] ?? id;
}

/** Read an imported brief and normalize the team's JSON input format. */
export async function readBrief(file, maxLength) {
  if (file.size > 4 * maxLength) throw new Error("Choose a smaller requirements file.");
  let text = (await file.text()).trim();
  if (file.name.toLowerCase().endsWith(".json")) {
    const data = JSON.parse(text);
    if (!Array.isArray(data?.requirements) || !data.requirements.every((line) => typeof line === "string")) {
      throw new Error("The JSON file needs a requirements array of text lines.");
    }
    const requirements = data.requirements.map((line) => line.trim()).filter(Boolean);
    if (!requirements.length) throw new Error("The JSON file needs at least one nonempty requirement.");
    const project = typeof data.project_name === "string" ? data.project_name.trim() : "";
    text = [project, ...requirements].filter(Boolean).join("\n");
  }
  if (!text) throw new Error("The selected requirements file is empty.");
  if (text.length > maxLength) throw new Error(`Use at most ${maxLength.toLocaleString()} characters.`);
  return text;
}

/** Save the exact selected artifact or JSON report to the browser's downloads. */
export function downloadText(filename, text, type = "text/plain;charset=utf-8") {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([text], { type }));
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}
