// Pure planning logic: what would applying a plan change in a bookmark tree?
// Nothing in this file touches chrome.*, so it runs in the popup and under `node --test`.
//
// A plan is what the builders in plans/ write: a JSON list of
//   {"path": ["Folder", "Subfolder", ...], "title": "...", "url": "https://..."}
// An optional "op" key is accepted when it is "create", the only operation there is.

const MAX_SHOWN_ERRORS = 20;

/** Same page, same string: Chrome stores "https://a.example" as "https://a.example/". */
export function normalizeUrl(url) {
  try {
    return new URL(url).href;
  } catch {
    return null;
  }
}

function entryProblem(e) {
  if (e === null || typeof e !== "object" || Array.isArray(e)) return "not an object";
  if ("op" in e && e.op !== "create") return `op ${JSON.stringify(e.op)} is not supported, only "create"`;
  if (!Array.isArray(e.path) || e.path.length === 0) return "path must be a list with at least one folder name";
  if (!e.path.every((p) => typeof p === "string" && p.trim() !== "")) return "every folder name in path must be a non-empty string";
  if (typeof e.title !== "string") return "title must be a string";
  if (typeof e.url !== "string") return "url must be a string";
  const url = normalizeUrl(e.url);
  if (!url || !/^https?:/.test(url)) return "url must be an http or https address";
  return null;
}

/**
 * Parse and check the text of a plan file.
 * Returns {entries, errors}. If errors is not empty, entries is empty: a plan is applied whole or not at all.
 */
export function parsePlan(text) {
  let data;
  try {
    data = JSON.parse(text);
  } catch (err) {
    return { entries: [], errors: ["not valid JSON: " + err.message] };
  }
  if (!Array.isArray(data)) return { entries: [], errors: ["the file must contain a JSON list of plan entries"] };
  if (data.length === 0) return { entries: [], errors: ["the plan is empty"] };
  const entries = [];
  const errors = [];
  data.forEach((e, i) => {
    const problem = entryProblem(e);
    if (problem) errors.push(`entry ${i + 1}: ${problem}`);
    else entries.push({ path: [...e.path], title: e.title, url: e.url });
  });
  if (errors.length > MAX_SHOWN_ERRORS) {
    const more = errors.length - MAX_SHOWN_ERRORS;
    errors.length = MAX_SHOWN_ERRORS;
    errors.push(`and ${more} more`);
  }
  return errors.length ? { entries: [], errors } : { entries, errors };
}

const isFolder = (node) => node.url === undefined || node.url === null;

/** The folder directly under `node` with this title, or undefined. First match wins, as in Chrome's own UI order. */
export function findFolder(node, title) {
  return (node.children || []).find((c) => isFolder(c) && c.title === title);
}

/**
 * The top-level folders a plan can be applied under: the Bookmarks bar and Other bookmarks.
 * `tree` is the result of chrome.bookmarks.getTree(). Newer Chrome versions label the
 * top-level folders with folderType; older ones only have the fixed order (bar first, other second).
 */
export function rootChoices(tree) {
  const top = ((tree && tree[0] && tree[0].children) || []).filter((n) => isFolder(n) && !n.unmodifiable);
  const typed = top.filter((n) => n.folderType === "bookmarks-bar" || n.folderType === "other");
  const picked = typed.length ? typed : top.slice(0, 2);
  return picked.map((n) => ({ id: n.id, title: n.title || "(untitled)" }));
}

/** The node with this id anywhere in the tree, or undefined. */
export function findNode(tree, id) {
  const stack = [...(tree || [])];
  while (stack.length) {
    const n = stack.pop();
    if (n.id === id) return n;
    if (n.children) stack.push(...n.children);
  }
  return undefined;
}

/**
 * Compare a plan with the bookmarks under `root` (a BookmarkTreeNode with children).
 * Returns:
 *   foldersToCreate  paths (lists of names) of folders that do not exist yet, parents first
 *   toAdd            plan entries whose url is not yet in their target folder
 *   skipped          plan entries left alone, each with a reason:
 *                    "already present" or "duplicate in plan"
 * Only the target folder is checked for the url. The same url elsewhere in the tree is not a reason to skip.
 */
export function diffPlan(entries, root) {
  const foldersToCreate = [];
  const toAdd = [];
  const skipped = [];
  const newFolders = new Set();
  const planned = new Set();
  for (const entry of entries) {
    let node = root;
    entry.path.forEach((name, depth) => {
      node = node && findFolder(node, name);
      if (!node) {
        const prefix = entry.path.slice(0, depth + 1);
        const key = JSON.stringify(prefix);
        if (!newFolders.has(key)) {
          newFolders.add(key);
          foldersToCreate.push(prefix);
        }
      }
    });
    const url = normalizeUrl(entry.url);
    const key = JSON.stringify([entry.path, url]);
    if (planned.has(key)) {
      skipped.push({ ...entry, reason: "duplicate in plan" });
    } else if (node && (node.children || []).some((c) => !isFolder(c) && normalizeUrl(c.url) === url)) {
      skipped.push({ ...entry, reason: "already present" });
    } else {
      toAdd.push(entry);
    }
    planned.add(key);
  }
  return { foldersToCreate, toAdd, skipped };
}

/** One line per fact, for the dry-run panel. */
export function summarize(diff) {
  const n = (count, one, many) => `${count} ${count === 1 ? one : many}`;
  return [
    n(diff.foldersToCreate.length, "folder", "folders") + " to create",
    n(diff.toAdd.length, "bookmark", "bookmarks") + " to add",
    n(diff.skipped.length, "bookmark", "bookmarks") + " already present or repeated, skipped",
  ];
}
