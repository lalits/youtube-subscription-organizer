// An in-memory stand-in for chrome.bookmarks, shaped like the real tree:
// a root node "0" whose children are the Bookmarks bar ("1") and Other bookmarks ("2").

export class FakeBookmarks {
  constructor() {
    this.nextId = 3;
    this.calls = [];
    this.nodes = new Map();
    this.nodes.set("0", { id: "0", title: "", children: [] });
    this.add({ id: "1", parentId: "0", title: "Bookmarks bar" });
    this.add({ id: "2", parentId: "0", title: "Other bookmarks" });
  }

  add(node) {
    const stored = { ...node };
    if (stored.url === undefined) stored.children = [];
    this.nodes.get(stored.parentId).children.push(stored);
    this.nodes.set(stored.id, stored);
    return stored;
  }

  /** Test helper: make a folder (no url) or a bookmark and return its id. */
  seed(parentId, title, url) {
    return this.add({ id: String(this.nextId++), parentId, title, url }).id;
  }

  async getTree() {
    return [structuredClone(this.nodes.get("0"))];
  }

  async getChildren(parentId) {
    this.calls.push(["getChildren", parentId]);
    return this.nodes.get(parentId).children.map(({ children, ...rest }) => rest);
  }

  async create({ parentId, title, url }) {
    this.calls.push(["create", parentId, title, url]);
    if (this.failOn && this.failOn === url) throw new Error("simulated failure");
    const { children, ...rest } = this.add({ id: String(this.nextId++), parentId, title, url });
    return rest;
  }

  /** "Folder / Sub -> title" lines for everything under a node, in tree order. */
  listing(id = "1", prefix = []) {
    const out = [];
    for (const c of this.nodes.get(id).children) {
      if (c.url === undefined) {
        out.push(prefix.concat(c.title).join(" / ") + " /");
        out.push(...this.listing(c.id, prefix.concat(c.title)));
      } else {
        out.push(prefix.join(" / ") + " -> " + c.title);
      }
    }
    return out;
  }
}
