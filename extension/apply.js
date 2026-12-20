// Applies a plan through a small bookmarks API that is passed in, so the same code runs
// against chrome.bookmarks in the popup and against a fake in the tests.
//
// `api` needs two async functions with the shapes of chrome.bookmarks:
//   getChildren(parentId) -> [{id, title, url?}]
//   create({parentId, title, url?}) -> {id, ...}
//
// Add-only by construction: these are the only two calls made. Nothing is moved, renamed or removed.
// The live tree is read again at every step instead of trusting an earlier dry run, so a bookmark
// added by hand in between is still seen.

import { normalizeUrl } from "./planner.js";

const isFolder = (node) => node.url === undefined || node.url === null;

export async function applyPlan(entries, rootId, api, log = () => {}) {
  const counts = { foldersCreated: 0, added: 0, skipped: 0, failed: 0 };
  const folderIds = new Map(); // JSON path -> folder id, for folders found or made in this run
  const urlsIn = new Map(); // folder id -> Set of normalized urls in it

  async function folderFor(path) {
    let parentId = rootId;
    for (let depth = 0; depth < path.length; depth++) {
      const key = JSON.stringify(path.slice(0, depth + 1));
      let id = folderIds.get(key);
      if (!id) {
        const existing = (await api.getChildren(parentId)).find((c) => isFolder(c) && c.title === path[depth]);
        if (existing) {
          id = existing.id;
        } else {
          id = (await api.create({ parentId, title: path[depth] })).id;
          counts.foldersCreated++;
          log("created folder: " + path.slice(0, depth + 1).join(" / "));
        }
        folderIds.set(key, id);
      }
      parentId = id;
    }
    return parentId;
  }

  for (const entry of entries) {
    const where = entry.path.join(" / ");
    try {
      const folderId = await folderFor(entry.path);
      if (!urlsIn.has(folderId)) {
        const children = await api.getChildren(folderId);
        urlsIn.set(folderId, new Set(children.filter((c) => !isFolder(c)).map((c) => normalizeUrl(c.url))));
      }
      const url = normalizeUrl(entry.url);
      if (urlsIn.get(folderId).has(url)) {
        counts.skipped++;
        log(`skipped, already there: ${entry.title} (${where})`);
        continue;
      }
      await api.create({ parentId: folderId, title: entry.title, url: entry.url });
      urlsIn.get(folderId).add(url);
      counts.added++;
      log(`added: ${entry.title} (${where})`);
    } catch (err) {
      counts.failed++;
      log(`FAILED: ${entry.title} (${where}): ${err && err.message ? err.message : err}`);
    }
  }
  log(`done: ${counts.foldersCreated} folders created, ${counts.added} bookmarks added, ${counts.skipped} skipped, ${counts.failed} failed`);
  return counts;
}
