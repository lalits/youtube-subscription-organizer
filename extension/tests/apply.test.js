import test from "node:test";
import assert from "node:assert/strict";
import { applyPlan } from "../apply.js";
import { diffPlan, findNode } from "../planner.js";
import { FakeBookmarks } from "./fake_bookmarks.js";

const A = { path: ["Subs", "Music"], title: "Example Guitar Lessons", url: "https://www.youtube.com/channel/UCexample000000000000007" };
const B = { path: ["Subs", "Music"], title: "Example Piano Lessons", url: "https://www.youtube.com/channel/UCexample000000000000011" };
const C = { path: ["Subs", "Other"], title: "Example Unrated Channel", url: "https://www.youtube.com/channel/UCexample000000000000009" };

test("applyPlan creates the folders once and adds every bookmark", async () => {
  const fake = new FakeBookmarks();
  const counts = await applyPlan([A, B, C], "1", fake);
  assert.deepEqual(counts, { foldersCreated: 3, added: 3, skipped: 0, failed: 0 });
  assert.deepEqual(fake.listing("1"), [
    "Subs /",
    "Subs / Music /",
    "Subs / Music -> Example Guitar Lessons",
    "Subs / Music -> Example Piano Lessons",
    "Subs / Other /",
    "Subs / Other -> Example Unrated Channel",
  ]);
  assert.deepEqual(fake.listing("2"), []);
});

test("applying the same plan twice adds nothing the second time", async () => {
  const fake = new FakeBookmarks();
  await applyPlan([A, B, C], "1", fake);
  const before = fake.listing("1");
  const counts = await applyPlan([A, B, C], "1", fake);
  assert.deepEqual(counts, { foldersCreated: 0, added: 0, skipped: 3, failed: 0 });
  assert.deepEqual(fake.listing("1"), before);
});

test("applyPlan leaves what is already there in place and fills in around it", async () => {
  const fake = new FakeBookmarks();
  const music = fake.seed(fake.seed("1", "Subs"), "Music");
  fake.seed(music, "my own title", A.url);
  fake.seed(music, "something unrelated", "https://unrelated.example/");
  const counts = await applyPlan([A, B], "1", fake);
  assert.deepEqual(counts, { foldersCreated: 0, added: 1, skipped: 1, failed: 0 });
  assert.deepEqual(fake.listing("1"), [
    "Subs /",
    "Subs / Music /",
    "Subs / Music -> my own title",
    "Subs / Music -> something unrelated",
    "Subs / Music -> Example Piano Lessons",
  ]);
});

test("applyPlan works under the chosen root only", async () => {
  const fake = new FakeBookmarks();
  await applyPlan([A], "2", fake);
  assert.deepEqual(fake.listing("1"), []);
  assert.equal(fake.listing("2").length, 3);
});

test("applyPlan only ever reads children and creates", async () => {
  const fake = new FakeBookmarks();
  await applyPlan([A, B, C], "1", fake);
  assert.deepEqual([...new Set(fake.calls.map((c) => c[0]))].sort(), ["create", "getChildren"]);
});

test("applyPlan skips an entry repeated in the plan", async () => {
  const fake = new FakeBookmarks();
  const counts = await applyPlan([A, { ...A, title: "again" }], "1", fake);
  assert.deepEqual(counts, { foldersCreated: 2, added: 1, skipped: 1, failed: 0 });
});

test("a failed create is logged and counted, and the rest still goes in", async () => {
  const fake = new FakeBookmarks();
  fake.failOn = B.url;
  const lines = [];
  const counts = await applyPlan([A, B, C], "1", fake, (l) => lines.push(l));
  assert.deepEqual(counts, { foldersCreated: 3, added: 2, skipped: 0, failed: 1 });
  assert.ok(lines.some((l) => l.startsWith("FAILED: Example Piano Lessons") && l.includes("simulated failure")));
  assert.equal(lines.at(-1), "done: 3 folders created, 2 bookmarks added, 0 skipped, 1 failed");
});

test("the log names every folder created and every bookmark added or skipped", async () => {
  const fake = new FakeBookmarks();
  fake.seed(fake.seed(fake.seed("1", "Subs"), "Music"), A.title, A.url);
  const lines = [];
  await applyPlan([A, C], "1", fake, (l) => lines.push(l));
  assert.deepEqual(lines, [
    "skipped, already there: Example Guitar Lessons (Subs / Music)",
    "created folder: Subs / Other",
    "added: Example Unrated Channel (Subs / Other)",
    "done: 1 folders created, 1 bookmarks added, 1 skipped, 0 failed",
  ]);
});

test("what the dry run predicts is what apply does", async () => {
  const fake = new FakeBookmarks();
  fake.seed(fake.seed(fake.seed("1", "Subs"), "Music"), A.title, A.url);
  const diff = diffPlan([A, B, C, { ...C }], findNode(await fake.getTree(), "1"));
  const counts = await applyPlan([A, B, C, { ...C }], "1", fake);
  assert.equal(counts.foldersCreated, diff.foldersToCreate.length);
  assert.equal(counts.added, diff.toAdd.length);
  assert.equal(counts.skipped, diff.skipped.length);
});
