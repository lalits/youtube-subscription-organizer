import json, os, sys, tempfile, types, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "fetch"))
import fetch_subscriptions as fs


def item(cid, title):
    return {"snippet": {"title": title, "resourceId": {"channelId": cid}}}


class FakeApi:
    """Serves canned subscription pages per ordering, 2 items per page, and channel
    snippets by id for channels.list. Records the calls."""
    def __init__(self, by_order=None, descriptions=None):
        self.by_order, self.descriptions, self.calls = by_order or {}, descriptions or {}, []

    def get(self, path, **q):
        self.calls.append((path, dict(q)))
        if path == "channels":
            ids = q["id"].split(",")
            assert len(ids) <= 50, "channels.list takes at most 50 ids"
            # like the real API: unknown ids are left out, order is not the order asked for
            return {"items": [{"id": i, "snippet": {"title": "ignored", "description": self.descriptions[i]}}
                              for i in reversed(ids) if i in self.descriptions]}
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


class DescriptionTests(unittest.TestCase):
    def entries(self, n):
        return [{"channel_id": "UC%03d" % i, "title": "Channel %03d" % i} for i in range(n)]

    def test_trim_collapses_whitespace_and_cuts_to_the_limit(self):
        self.assertEqual(fs.trim_description("  Weekly\n\n videos\tabout   databases. "), "Weekly videos about databases.")
        self.assertEqual(len(fs.trim_description("x" * 1000)), 300)
        self.assertEqual(fs.trim_description("word " * 100, limit=10), "word word")
        self.assertEqual(fs.trim_description(None), "")
        self.assertEqual(fs.trim_description(" \n "), "")

    def test_ids_are_sent_in_batches_of_50(self):
        entries = self.entries(120)
        api = FakeApi(descriptions={e["channel_id"]: "About " + e["title"] for e in entries})
        fs.add_descriptions(api.get, entries, log=lambda *_: None)
        sizes = [len(q["id"].split(",")) for _, q in api.calls]
        self.assertEqual(sizes, [50, 50, 20])
        self.assertTrue(all(path == "channels" and q["part"] == "snippet" for path, q in api.calls))
        asked = [i for _, q in api.calls for i in q["id"].split(",")]
        self.assertEqual(asked, [e["channel_id"] for e in entries])
        self.assertTrue(all(e["description"] == "About " + e["title"] for e in entries))

    def test_descriptions_are_trimmed_and_matched_by_id(self):
        entries = self.entries(3)
        api = FakeApi(descriptions={"UC000": "first\n\nline", "UC001": "y" * 500, "UC002": "third"})
        fs.add_descriptions(api.get, entries, log=lambda *_: None)
        self.assertEqual([e["description"] for e in entries], ["first line", "y" * 300, "third"])

    def test_missing_and_empty_descriptions_leave_the_field_out(self):
        entries = self.entries(3)
        logged = []
        api = FakeApi(descriptions={"UC000": "has one", "UC001": "   "})  # UC002 is not returned at all
        fs.add_descriptions(api.get, entries, log=logged.append)
        self.assertEqual(entries, [{"channel_id": "UC000", "title": "Channel 000", "description": "has one"},
                                   {"channel_id": "UC001", "title": "Channel 001"},
                                   {"channel_id": "UC002", "title": "Channel 002"}])
        self.assertEqual(logged, ["api descriptions: 1 of 3 channels"])

    def test_item_without_a_snippet_is_tolerated(self):
        entries = self.entries(1)
        fs.add_descriptions(lambda path, **q: {"items": [{"id": "UC000"}, {}]}, entries, log=lambda *_: None)
        self.assertEqual(entries, [{"channel_id": "UC000", "title": "Channel 000"}])

    def test_entries_that_already_have_a_description_are_not_asked_about(self):
        entries = self.entries(2)
        entries[0]["description"] = "kept"
        api = FakeApi(descriptions={"UC000": "replaced?", "UC001": "new"})
        fs.add_descriptions(api.get, entries, log=lambda *_: None)
        self.assertEqual([q["id"] for _, q in api.calls], ["UC001"])
        self.assertEqual([e["description"] for e in entries], ["kept", "new"])

    def test_no_entries_means_no_api_call(self):
        api = FakeApi()
        fs.add_descriptions(api.get, [], log=lambda *_: None)
        self.assertEqual(api.calls, [])

    def test_ytdlp_keeps_a_description_only_where_the_dump_has_one(self):
        dump = {"entries": [{"id": "UC1", "title": "One", "description": " About\none "},
                            {"id": "UC2", "title": "Two", "description": None},
                            {"id": "UC3", "title": "Three"}]}
        self.assertEqual(fs.entries_from_ytdlp(dump), [{"channel_id": "UC1", "title": "One", "description": "About one"},
                                                       {"channel_id": "UC2", "title": "Two"},
                                                       {"channel_id": "UC3", "title": "Three"}])
        self.assertTrue(all("description" not in e for e in fs.entries_from_ytdlp(dump, descriptions=False)))

    def test_merge_keeps_a_description_from_either_source(self):
        api = [{"channel_id": "UC1", "title": "One"}, {"channel_id": "UC2", "title": "Two", "description": "from api"}]
        ytdlp = [{"channel_id": "UC1", "title": "One (other spelling)", "description": "from yt-dlp"},
                 {"channel_id": "UC2", "title": "Two", "description": "ignored, the first one wins"}]
        self.assertEqual(fs.merge(api, ytdlp), [{"channel_id": "UC1", "title": "One", "description": "from yt-dlp"},
                                                {"channel_id": "UC2", "title": "Two", "description": "from api"}])
        self.assertEqual(api[0], {"channel_id": "UC1", "title": "One"})  # inputs are not changed

    def test_subscription_fetch_alone_stores_no_descriptions(self):
        api = FakeApi({"alphabetical": [item("UC1", "A")], "relevance": [], "unread": []})
        got = fs.fetch_api(api.get, log=lambda *_: None)
        self.assertEqual(got, [{"channel_id": "UC1", "title": "A"}])
        self.assertTrue(all(path == "subscriptions" for path, _ in api.calls))


class MainTests(unittest.TestCase):
    """Runs main() with a stand-in for the yt module, so no token is read and nothing is sent."""
    def run_main(self, *args):
        api = FakeApi({"alphabetical": [item("UC1", "One"), item("UC2", "Two")], "relevance": [], "unread": []},
                      descriptions={"UC1": "About\n one"})
        fake_yt = types.ModuleType("yt")
        fake_yt.get = api.get
        saved = sys.modules.get("yt")
        sys.modules["yt"] = fake_yt
        try:
            with tempfile.TemporaryDirectory() as d, open(os.devnull, "w") as quiet:
                out, stdout = os.path.join(d, "feed_channels.json"), sys.stdout
                sys.stdout = quiet
                try:
                    fs.main(["--source", "api", "--out", out] + list(args))
                finally:
                    sys.stdout = stdout
                with open(out) as f:
                    return json.load(f)["entries"], api
        finally:
            if saved is None:
                del sys.modules["yt"]
            else:
                sys.modules["yt"] = saved

    def test_api_source_stores_descriptions_by_default(self):
        entries, api = self.run_main()
        self.assertEqual(entries, [{"channel_id": "UC1", "title": "One", "description": "About one"},
                                   {"channel_id": "UC2", "title": "Two"}])
        self.assertEqual([q["id"] for path, q in api.calls if path == "channels"], ["UC1,UC2"])

    def test_no_descriptions_flag_skips_the_channels_call(self):
        entries, api = self.run_main("--no-descriptions")
        self.assertEqual(entries, [{"channel_id": "UC1", "title": "One"}, {"channel_id": "UC2", "title": "Two"}])
        self.assertFalse(any(path == "channels" for path, _ in api.calls))


if __name__ == "__main__":
    unittest.main()
