import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "fetch"))
import fetch_subscriptions as fs


def item(cid, title):
    return {"snippet": {"title": title, "resourceId": {"channelId": cid}}}


class FakeApi:
    """Serves canned pages per ordering, 2 items per page, and records the calls."""
    def __init__(self, by_order):
        self.by_order, self.calls = by_order, []

    def get(self, path, **q):
        self.calls.append((path, dict(q)))
        items = self.by_order[q["order"]]
        start = int(q.get("pageToken", 0))
        page = {"items": items[start:start + 2]}
        if start + 2 < len(items):
            page["nextPageToken"] = str(start + 2)
        return page


class FetchTests(unittest.TestCase):
    def test_api_items_are_mapped_and_malformed_ones_skipped(self):
        got = fs.entries_from_api_items([item("UC1", " One "), {"snippet": {"title": "no id"}}, {}])
        self.assertEqual(got, [{"channel_id": "UC1", "title": "One"}])

    def test_ytdlp_dump_is_mapped(self):
        dump = {"entries": [{"id": "UC1", "title": "One"}, {"channel_id": "UC2", "channel": "Two"},
                            None, {"id": "PLnotachannel", "title": "playlist"}]}
        self.assertEqual(fs.entries_from_ytdlp(dump),
                         [{"channel_id": "UC1", "title": "One"}, {"channel_id": "UC2", "title": "Two"}])

    def test_merge_removes_duplicates_and_sorts_by_title(self):
        a = [{"channel_id": "UC2", "title": "beta"}, {"channel_id": "UC1", "title": "Alpha"}]
        b = [{"channel_id": "UC2", "title": "beta (renamed)"}, {"channel_id": "UC3", "title": "Gamma"}]
        self.assertEqual([e["channel_id"] for e in fs.merge(a, b)], ["UC1", "UC2", "UC3"])
        self.assertEqual(fs.merge(a, b)[1]["title"], "beta")

    def test_api_fetch_follows_pages_and_merges_orderings(self):
        api = FakeApi({
            "alphabetical": [item("UC1", "A"), item("UC2", "B"), item("UC3", "C")],
            "relevance": [item("UC3", "C"), item("UC4", "D")],
            "unread": [],
        })
        got = fs.fetch_api(api.get, log=lambda *_: None)
        self.assertEqual([e["channel_id"] for e in got], ["UC1", "UC2", "UC3", "UC4"])
        # 2 pages for alphabetical, 1 each for the others
        self.assertEqual(len(api.calls), 4)
        self.assertTrue(all(c[1]["mine"] == "true" and c[1]["maxResults"] == 50 for c in api.calls))


if __name__ == "__main__":
    unittest.main()
