import test from "node:test";
import assert from "node:assert/strict";
import { parsePlan, normalizeUrl, findFolder, findNode, rootChoices, diffPlan, summarize } from "../planner.js";
import { FakeBookmarks } from "./fake_bookmarks.js";

const A = { path: ["Subs", "Music"], title: "Example Guitar Lessons", url: "https://www.youtube.com/channel/UCexample000000000000007" };
const B = { path: ["Subs", "Music"], title: "Example Piano Lessons", url: "https://www.youtube.com/channel/UCexample000000000000011" };
const C = { path: ["Subs", "Other"], title: "Example Unrated Channel", url: "https://www.youtube.com/channel/UCexample000000000000009" };

async function barOf(fake) {
  return findNode(await fake.getTree(), "1");
}

test("parsePlan accepts both builder formats and keeps only path, title and url", () => {
  const text = JSON.stringify([A, { op: "create", ...B, note: "ignored" }]);
  const { entries, errors } = parsePlan(text);
  assert.deepEqual(errors, []);
  assert.deepEqual(entries, [A, B]);
});

test("parsePlan rejects text that is not a JSON list of entries", () => {
  assert.match(parsePlan("{oops").errors[0], /not valid JSON/);
  assert.match(parsePlan('{"path": []}').errors[0], /JSON list/);
  assert.match(parsePlan("[]").errors[0], /empty/);
});

test("parsePlan names each bad entry and then applies nothing", () => {
  const bad = [
    A,
    "a string",
    { ...A, path: [] },
    { ...A, path: ["Subs", ""] },
    { ...A, path: "Subs/Music" },
    { ...A, title: 5 },
    { path: ["Subs"], title: "no url" },
    { ...A, url: "javascript:alert(1)" },
    { ...A, url: "not a url" },
    { ...A, op: "delete" },
  ];
  const { entries, errors } = parsePlan(JSON.stringify(bad));
  assert.deepEqual(entries, []);
  assert.equal(errors.length, 9);
  assert.match(errors[0], /^entry 2: /);
  assert.match(errors[8], /^entry 10: op "delete" is not supported/);
});

test("parsePlan caps the number of errors it lists", () => {
  const { errors } = parsePlan(JSON.stringify(Array(30).fill({})));
  assert.equal(errors.length, 21);
  assert.equal(errors[20], "and 10 more");
});

test("normalizeUrl makes Chrome's stored form and the plan's form compare equal", () => {
  assert.equal(normalizeUrl("https://a.example"), "https://a.example/");
  assert.equal(normalizeUrl("HTTPS://A.example/x?y=1"), "https://a.example/x?y=1");
  assert.equal(normalizeUrl("nope"), null);
});

test("findFolder matches folders only, by exact title", () => {
  const node = { children: [{ id: "5", title: "Music", url: "https://a.example/" }, { id: "6", title: "Music" }, { id: "7", title: "music" }] };
  assert.equal(findFolder(node, "Music").id, "6");
  assert.equal(findFolder(node, "Films"), undefined);
  assert.equal(findFolder({}, "Music"), undefined);
});

test("rootChoices offers the Bookmarks bar and Other bookmarks", async () => {
  const fake = new FakeBookmarks();
  assert.deepEqual(rootChoices(await fake.getTree()), [{ id: "1", title: "Bookmarks bar" }, { id: "2", title: "Other bookmarks" }]);
});

test("rootChoices uses folderType when Chrome provides it and leaves out managed folders", () => {
  const tree = [{ id: "0", title: "", children: [
    { id: "9", title: "Managed bookmarks", folderType: "managed", unmodifiable: "managed", children: [] },
    { id: "1", title: "Bookmarks bar", folderType: "bookmarks-bar", children: [] },
    { id: "3", title: "Mobile bookmarks", folderType: "mobile", children: [] },
    { id: "2", title: "Other bookmarks", folderType: "other", children: [] },
  ] }];
  assert.deepEqual(rootChoices(tree).map((c) => c.id), ["1", "2"]);
  assert.deepEqual(rootChoices([]), []);
});

test("diffPlan on an empty bar: every folder is new, parents first, each listed once", async () => {
  const diff = diffPlan([A, B, C], await barOf(new FakeBookmarks()));
  assert.deepEqual(diff.foldersToCreate, [["Subs"], ["Subs", "Music"], ["Subs", "Other"]]);
  assert.deepEqual(diff.toAdd, [A, B, C]);
  assert.deepEqual(diff.skipped, []);
});

test("diffPlan reuses existing folders and skips a url already in the target folder", async () => {
  const fake = new FakeBookmarks();
  const subs = fake.seed("1", "Subs");
  const music = fake.seed(subs, "Music");
  fake.seed(music, "an older title for the same channel", A.url);
  const diff = diffPlan([A, B, C], await barOf(fake));
  assert.deepEqual(diff.foldersToCreate, [["Subs", "Other"]]);
  assert.deepEqual(diff.toAdd, [B, C]);
  assert.deepEqual(diff.skipped, [{ ...A, reason: "already present" }]);
});

test("diffPlan only looks in the target folder and under the chosen root", async () => {
  const fake = new FakeBookmarks();
  fake.seed("1", "loose on the bar", A.url); // same url, different folder
  const elsewhere = fake.seed("2", "Subs"); // same folder name, under Other bookmarks
  fake.seed(fake.seed(elsewhere, "Music"), A.title, A.url);
  const diff = diffPlan([A], await barOf(fake));
  assert.deepEqual(diff.foldersToCreate, [["Subs"], ["Subs", "Music"]]);
  assert.deepEqual(diff.toAdd, [A]);
});

test("diffPlan does not mistake a bookmark for a folder of the same name", async () => {
  const fake = new FakeBookmarks();
  fake.seed("1", "Subs", "https://subs.example/");
  const diff = diffPlan([A], await barOf(fake));
  assert.deepEqual(diff.foldersToCreate, [["Subs"], ["Subs", "Music"]]);
});

test("diffPlan skips an entry repeated in the plan, but not the same url in another folder", async () => {
  const elsewhere = { ...A, path: ["Subs", "Favourites"] };
  const diff = diffPlan([A, { ...A, title: "again" }, elsewhere], await barOf(new FakeBookmarks()));
  assert.deepEqual(diff.toAdd, [A, elsewhere]);
  assert.deepEqual(diff.skipped, [{ ...A, title: "again", reason: "duplicate in plan" }]);
});

test("diffPlan compares urls in normalized form", async () => {
  const fake = new FakeBookmarks();
  fake.seed(fake.seed("1", "Sites"), "home", "https://a.example/");
  const diff = diffPlan([{ path: ["Sites"], title: "home", url: "https://a.example" }], await barOf(fake));
  assert.equal(diff.toAdd.length, 0);
  assert.equal(diff.skipped[0].reason, "already present");
});

test("diffPlan does not change the tree or the plan it is given", async () => {
  const root = await barOf(new FakeBookmarks());
  const before = JSON.stringify([root, [A, B]]);
  diffPlan([A, B], root);
  assert.equal(JSON.stringify([root, [A, B]]), before);
});

test("summarize gives the three counts in words", () => {
  assert.deepEqual(summarize({ foldersToCreate: [["Subs"]], toAdd: [A, B], skipped: [] }), [
    "1 folder to create",
    "2 bookmarks to add",
    "0 bookmarks already present or repeated, skipped",
  ]);
});
