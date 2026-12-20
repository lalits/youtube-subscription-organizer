import json, os, re, sys, unittest
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "classify"))
import classify_channels as cc

CATS = {"tech": ["Programming", "Databases"], "other": ["Music", "Other"]}
ENTRIES = [{"channel_id": "UC%d" % i, "title": "Channel %d" % i} for i in range(1, 6)]


def read(*parts):
    with open(os.path.join(REPO, *parts)) as f:
        return f.read()


def reply(*rows):
    return json.dumps({"channels": [dict(zip(("id", "kind", "category", "tier"), r)) for r in rows]})


class Scripted:
    """A fake model: returns the next canned reply and records what it was asked."""
    def __init__(self, *replies):
        self.replies, self.asked = list(replies), []

    def __call__(self, system, user):
        self.asked.append([c["id"] for c in json.loads(user)])
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


class ParseTests(unittest.TestCase):
    def test_plain_object(self):
        self.assertEqual(len(cc.parse_reply(reply(("UC1", "other", "Music", None)))), 1)

    def test_fenced_and_chatty_replies(self):
        body = reply(("UC1", "other", "Music", None))
        self.assertEqual(len(cc.parse_reply("```json\n" + body + "\n```")), 1)
        self.assertEqual(len(cc.parse_reply("Here you go:\n" + body + "\nDone.")), 1)

    def test_garbage_gives_nothing(self):
        self.assertEqual(cc.parse_reply("I cannot help with that"), [])
        self.assertEqual(cc.parse_reply('{"channels": "nope"}'), [])


class ValidateTests(unittest.TestCase):
    def test_rejects_what_the_model_must_not_invent(self):
        decisions = cc.parse_reply(reply(
            ("UC1", "tech", "Programming", "A"),      # fine
            ("UC2", "tech", "Rust", "A"),             # category not in the list
            ("UC3", "tech", "Databases", "S"),        # tier not allowed
            ("UC4", "other", "Programming", None),    # tech category used for other
            ("UC9", "other", "Music", None),          # id we never asked about
            ("UC1", "other", "Music", None),          # duplicate
            ("UC5", "maybe", "Music", None)))         # kind not allowed
        good, problems = cc.validate(decisions, {"UC1", "UC2", "UC3", "UC4", "UC5"}, CATS)
        self.assertEqual(good, {"UC1": {"kind": "tech", "category": "Programming", "tier": "A"}})
        self.assertEqual(len(problems), 6)


class ClassifyTests(unittest.TestCase):
    def run_classify(self, model, ratings=None, **kw):
        ratings = {} if ratings is None else ratings
        left = cc.classify(ENTRIES, model, "sys", CATS, ratings, log=lambda *_: None, **kw)
        return ratings, left

    def test_batches_cover_every_channel(self):
        model = Scripted(reply(("UC1", "tech", "Programming", "B"), ("UC2", "other", "Music", None)),
                         reply(("UC3", "other", "Other", None), ("UC4", "tech", "Databases", "C")),
                         reply(("UC5", "other", "Music", None)))
        ratings, left = self.run_classify(model, batch=2)
        self.assertEqual(model.asked, [["UC1", "UC2"], ["UC3", "UC4"], ["UC5"]])
        self.assertEqual((len(ratings), left), (5, []))

    def test_only_the_failed_channels_are_asked_again(self):
        model = Scripted(reply(("UC1", "tech", "Programming", "B"), ("UC2", "tech", "Rust", "A")),
                         reply(("UC2", "tech", "Databases", "A")))
        ratings = {}
        left = cc.classify(ENTRIES[:2], model, "sys", CATS, ratings, batch=2, log=lambda *_: None)
        self.assertEqual(model.asked, [["UC1", "UC2"], ["UC2"]])
        self.assertEqual(ratings["UC2"], {"kind": "tech", "category": "Databases", "tier": "A"})
        self.assertEqual(left, [])

    def test_gives_up_after_the_retry_and_reports_what_is_left(self):
        model = Scripted("not json", RuntimeError("server down"))
        ratings = {}
        left = cc.classify(ENTRIES[:2], model, "sys", CATS, ratings, batch=2, log=lambda *_: None)
        self.assertEqual(model.asked, [["UC1", "UC2"], ["UC1", "UC2"]])
        self.assertEqual((ratings, left), ({}, ["UC1", "UC2"]))

    def test_rerun_skips_channels_already_rated(self):
        done = {"UC1": {"kind": "other", "category": "Music"}, "UC2": {"kind": "other", "category": "Music"}}
        model = Scripted(reply(("UC3", "other", "Other", None), ("UC4", "other", "Other", None), ("UC5", "other", "Other", None)))
        ratings, left = self.run_classify(model, ratings=done, batch=40)
        self.assertEqual(model.asked, [["UC3", "UC4", "UC5"]])
        self.assertEqual(len(ratings), 5)

    def test_progress_is_saved_after_each_batch(self):
        saved = []
        model = Scripted(reply(("UC1", "other", "Music", None)), reply(("UC2", "other", "Music", None)))
        cc.classify(ENTRIES[:2], model, "sys", CATS, {}, batch=1, save=lambda r: saved.append(len(r)), log=lambda *_: None)
        self.assertEqual(saved, [1, 2])


class OutputTests(unittest.TestCase):
    def test_shapes_match_what_the_plan_builder_reads(self):
        ratings = {"UC1": {"kind": "tech", "category": "Programming", "tier": "A"}, "UC2": {"kind": "other", "category": "Music"},
                   "UCgone": {"kind": "other", "category": "Music"}}
        tech, other = cc.outputs(ENTRIES, ratings)
        self.assertEqual(tech, [{"id": "UC1", "title": "Channel 1", "category": "Programming", "tier": "A"}])
        self.assertEqual(other, {"UC2": "Music"})


class CategoryFileTests(unittest.TestCase):
    def test_every_other_category_has_a_folder_group_in_the_plan_builder(self):
        cats = json.loads(read("classify", "categories.json"))
        src = read("plans", "build_subs_plan.py")
        group_block = src[src.index("GROUP={"):src.index("TIER=")]
        known = set(re.findall(r'"([^"]+)":"', group_block))
        self.assertEqual(sorted(set(cats["other"]) - known), [])

    def test_prompt_has_all_placeholders(self):
        text = read("prompts", "channel_prompt.txt")
        filled = cc.build_prompt(text, "someone", CATS)
        self.assertNotIn("{{", filled)
        self.assertIn("Programming; Databases", filled)


if __name__ == "__main__":
    unittest.main()
