// Popup wiring: read the file, show the dry run, apply on click. All decisions live in
// planner.js and apply.js; this file only connects them to the page and to chrome.bookmarks.

import { parsePlan, rootChoices, findNode, diffPlan, summarize } from "./planner.js";
import { applyPlan } from "./apply.js";

const $ = (id) => document.getElementById(id);
const MAX_LISTED = 500;
let entries = []; // the validated plan, empty until a good file is picked

function log(line) {
  $("log").textContent += line + "\n";
  $("log").scrollTop = $("log").scrollHeight;
}

function fillList(detailsId, listId, lines) {
  const list = $(listId);
  list.replaceChildren();
  for (const line of lines.slice(0, MAX_LISTED)) {
    const li = document.createElement("li");
    li.textContent = line;
    list.append(li);
  }
  if (lines.length > MAX_LISTED) {
    const li = document.createElement("li");
    li.textContent = `and ${lines.length - MAX_LISTED} more`;
    list.append(li);
  }
  $(detailsId).hidden = lines.length === 0;
}

function showProblem(lines) {
  $("summary").className = "box error";
  $("summary").textContent = lines.join("\n");
  $("summary").style.whiteSpace = "pre-wrap";
  for (const id of ["d-folders", "d-add", "d-skip"]) $(id).hidden = true;
  $("apply").disabled = true;
}

async function dryRun() {
  if (!entries.length) return;
  const tree = await chrome.bookmarks.getTree();
  const root = findNode(tree, $("root").value);
  if (!root) return showProblem(["The chosen bookmark folder no longer exists. Reopen this window."]);
  const diff = diffPlan(entries, root);
  $("summary").className = "box";
  $("summary").style.whiteSpace = "pre-wrap";
  $("summary").textContent = [`${entries.length} entries in the plan, under "${root.title}":`, ...summarize(diff)].join("\n");
  fillList("d-folders", "l-folders", diff.foldersToCreate.map((p) => p.join(" / ")));
  fillList("d-add", "l-add", diff.toAdd.map((e) => `${e.title} (${e.path.join(" / ")})`));
  fillList("d-skip", "l-skip", diff.skipped.map((e) => `${e.title} (${e.path.join(" / ")}): ${e.reason}`));
  $("apply").disabled = diff.toAdd.length === 0;
}

async function onFile() {
  entries = [];
  const file = $("file").files[0];
  if (!file) return showProblem(["Pick a plan file to see what it would do."]);
  const parsed = parsePlan(await file.text());
  if (parsed.errors.length) return showProblem([`${file.name} cannot be applied:`, ...parsed.errors]);
  entries = parsed.entries;
  await dryRun();
}

async function onApply() {
  $("apply").disabled = true;
  $("file").disabled = $("root").disabled = true;
  const rootTitle = $("root").selectedOptions[0].textContent;
  log(`applying ${entries.length} entries under "${rootTitle}"`);
  try {
    await applyPlan(entries, $("root").value, chrome.bookmarks, log);
  } catch (err) {
    log("stopped: " + (err && err.message ? err.message : err));
  }
  $("file").disabled = $("root").disabled = false;
  await dryRun(); // shows what is left, which should be nothing to add
}

async function init() {
  // The link is only useful in the popup; in a tab it would open a second copy.
  const tab = await chrome.tabs.getCurrent();
  if (tab) {
    $("open-tab").hidden = true;
    document.body.style.width = "auto";
    document.body.style.maxWidth = "720px";
  }
  for (const choice of rootChoices(await chrome.bookmarks.getTree())) {
    const option = document.createElement("option");
    option.value = choice.id;
    option.textContent = choice.title;
    $("root").append(option);
  }
  $("file").addEventListener("change", () => onFile().catch((err) => showProblem([String(err)])));
  $("root").addEventListener("change", () => dryRun().catch((err) => showProblem([String(err)])));
  $("apply").addEventListener("click", onApply);
}

init().catch((err) => showProblem([String(err)]));
