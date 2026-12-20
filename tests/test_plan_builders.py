"""Tests for the two plan builders.

Both builders are scripts that do their work at import time, so each test runs one as a
subprocess, the way a user would, and checks the plan file it wrote. Inputs are the made-up
data in examples/ or small files written to a temp dir. No token and no network: the only
source that calls the YouTube API (channels_to_follow.json) is never present.
"""
import json, os, shutil, subprocess, sys, tempfile, unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EX_SUBS = os.path.join(REPO, "examples", "subscriptions")
EX_CURATED = os.path.join(REPO, "examples", "curated")
EX_BOOKMARKS = os.path.join(EX_CURATED, "chrome_bookmarks.json")
ROOT = "YouTube subscriptions"
SUB = "YouTube channels and playlists"
CHANNEL = "https://www.youtube.com/channel/"
PLAYLIST = "https://www.youtube.com/playlist?list="
VIDEO = "https://www.youtube.com/watch?v="


def write_json(folder, name, data):
    with open(os.path.join(folder, name), "w") as f:
        json.dump(data, f)


class BuilderCase(unittest.TestCase):
    script = None

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.out = os.path.join(self.tmp, "out", "plan.json")

    def build(self, *args, env=None):
        """Run the builder, expect success, return (plan, stdout)."""
        clean = {k: v for k, v in os.environ.items() if k not in ("YT_DATA_DIR", "YT_CURATED_DIR", "CHROME_BOOKMARKS")}
        clean.update(env or {})
        cmd = [sys.executable, os.path.join(REPO, "plans", self.script), "--out", self.out] + list(args)
        r = subprocess.run(cmd, capture_output=True, text=True, env=clean, cwd=self.tmp)
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(self.out) as f:
            return json.load(f), r.stdout


class SubsPlanExampleTests(BuilderCase):
    script = "build_subs_plan.py"

    def setUp(self):
        super().setUp()
        self.plan, self.stdout = self.build("--data-dir", EX_SUBS)
        self.by_title = {o["title"]: o for o in self.plan}

    def test_one_entry_per_channel_with_only_the_plan_keys(self):
        with open(os.path.join(EX_SUBS, "feed_channels.json")) as f:
            feed = json.load(f)["entries"]
        self.assertEqual(len(self.plan), 9)
        self.assertEqual(sorted(o["title"] for o in self.plan), sorted(e["title"] for e in feed))
        self.assertTrue(all(sorted(o) == ["path", "title", "url"] for o in self.plan))

    def test_urls_are_channel_urls_built_from_the_id(self):
        with open(os.path.join(EX_SUBS, "feed_channels.json")) as f:
            ids = {e["title"]: e["channel_id"] for e in json.load(f)["entries"]}
        for o in self.plan:
            self.assertEqual(o["url"], CHANNEL + ids[o["title"]])

    def test_tech_channels_get_a_category_folder_and_a_tier_folder(self):
        self.assertEqual(self.by_title["Example Distributed Systems Channel"]["path"],
                         [ROOT, "Tech and learning", "Distributed systems", "1. Excellent"])
        self.assertEqual(self.by_title["Example Kubernetes Weekly"]["path"],
                         [ROOT, "Tech and learning", "Cloud and DevOps", "2. Good"])
        self.assertEqual(self.by_title["Example Python Tutorials"]["path"],
                         [ROOT, "Tech and learning", "Programming", "3. Other"])

    def test_other_channels_get_a_group_folder_and_a_category_folder(self):
        self.assertEqual(self.by_title["Example Physics Channel"]["path"], [ROOT, "Science and knowledge", "Science and engineering"])
        self.assertEqual(self.by_title["Example Home Cooking"]["path"], [ROOT, "Life and food", "Cooking and food"])
        self.assertEqual(self.by_title["Example Travel Diaries"]["path"], [ROOT, "Hobbies and outdoors", "Travel and places"])

    def test_every_nontech_batch_file_is_read(self):
        # these two are rated in nontech_2.out.json, the others in nontech_1.out.json
        self.assertEqual(self.by_title["Example Guitar Lessons"]["path"], [ROOT, "Entertainment", "Music"])
        self.assertEqual(self.by_title["Example Gym Workouts"]["path"], [ROOT, "Hobbies and outdoors", "Fitness"])

    def test_channel_without_a_rating_falls_back_to_other(self):
        self.assertEqual(self.by_title["Example Unrated Channel"]["path"], [ROOT, "Other"])
        self.assertIn("total 9 uncategorized 1", self.stdout)

    def test_plan_is_sorted_by_path_then_title(self):
        keys = [(o["path"], o["title"].lower()) for o in self.plan]
        self.assertEqual(keys, sorted(keys))
        self.assertEqual(self.plan[0]["title"], "Example Guitar Lessons")
        self.assertEqual(self.plan[-1]["title"], "Example Python Tutorials")

    def test_summary_counts_each_folder(self):
        lines = self.stdout.splitlines()
        self.assertIn("1 Tech and learning / Programming", lines)
        self.assertIn("1 Other", lines)
        self.assertEqual(len(lines), 10)


class SubsPlanEdgeTests(BuilderCase):
    script = "build_subs_plan.py"

    def data(self, entries, tech=(), **nontech_files):
        d = os.path.join(self.tmp, "data")
        os.mkdir(d)
        write_json(d, "feed_channels.json", {"entries": entries})
        write_json(d, "tech_subs.json", list(tech))
        for name, ratings in nontech_files.items():
            write_json(d, name + ".out.json", ratings)
        return d

    def test_unknown_category_and_explicit_other_both_land_in_other(self):
        d = self.data([{"channel_id": "UCa", "title": "Made Up Category"}, {"channel_id": "UCb", "title": "Rated Other"}],
                      nontech_1={"UCa": "Underwater basket weaving", "UCb": "Other"})
        plan, stdout = self.build("--data-dir", d)
        self.assertEqual([o["path"] for o in plan], [[ROOT, "Other"], [ROOT, "Other"]])
        # both have a rating, so neither counts as uncategorized
        self.assertIn("total 2 uncategorized 0", stdout)

    def test_tech_rating_wins_over_a_nontech_rating(self):
        d = self.data([{"channel_id": "UCa", "title": "Both"}],
                      tech=[{"id": "UCa", "category": "Databases", "tier": "B"}], nontech_1={"UCa": "Music"})
        plan, _ = self.build("--data-dir", d)
        self.assertEqual(plan[0]["path"], [ROOT, "Tech and learning", "Databases", "2. Good"])

    def test_later_batch_file_overrides_an_earlier_one(self):
        d = self.data([{"channel_id": "UCa", "title": "Rated Twice"}], nontech_1={"UCa": "Music"}, nontech_2={"UCa": "Comedy"})
        plan, _ = self.build("--data-dir", d)
        self.assertEqual(plan[0]["path"], [ROOT, "Entertainment", "Comedy"])

    def test_titles_are_stripped_and_sorted_without_regard_to_case(self):
        d = self.data([{"channel_id": "UC1", "title": "beta"}, {"channel_id": "UC2", "title": "  Alpha  "}, {"channel_id": "UC3", "title": "Charlie"}],
                      nontech_1={"UC1": "Music", "UC2": "Music", "UC3": "Music"})
        plan, _ = self.build("--data-dir", d)
        self.assertEqual([o["title"] for o in plan], ["Alpha", "beta", "Charlie"])

    def test_data_dir_can_come_from_the_environment(self):
        plan, _ = self.build(env={"YT_DATA_DIR": EX_SUBS})
        self.assertEqual(len(plan), 9)


class CuratedPlanExampleTests(BuilderCase):
    script = "build_curated_plan.py"

    def setUp(self):
        super().setUp()
        self.plan, self.stdout = self.build("--data-dir", EX_CURATED, "--chrome-bookmarks", EX_BOOKMARKS)
        self.by_url = {o["url"]: o for o in self.plan}

    def test_plan_matches_the_readme_example(self):
        learning = ["Learning", "Distributed systems and databases"]
        self.assertEqual([(o["path"], o["title"], o["url"]) for o in self.plan], [
            (learning + ["Theory and papers", SUB], "Example Distributed Systems Channel (YouTube channel)", CHANNEL + "UCexample000000000000001"),
            (learning + ["Databases", SUB], "Example Database Internals Course (playlist)", PLAYLIST + "PLexample0000000001"),
            (["Learning", "System design", "Guides and courses", SUB], "Example System Design Walkthroughs (playlist)", PLAYLIST + "PLexample0000000002"),
            (learning + ["Theory and papers", SUB], "Example talk: consensus in practice (Example Distributed Systems Channel)", VIDEO + "exVideo0001"),
            (["Learning", "Programming languages and tools", "Java", "Concurrency", SUB], "Example playlist: concurrency basics (Example Python Tutorials)", PLAYLIST + "PLexample0000000003"),
            (["Home", "Cooking and recipes", SUB], "Example video: knife skills (Example Home Cooking)", VIDEO + "exVideo0002"),
        ])

    def test_entries_are_add_only_and_end_in_the_shared_subfolder(self):
        self.assertTrue(all(sorted(o) == ["op", "path", "title", "url"] for o in self.plan))
        self.assertTrue(all(o["op"] == "create" and o["path"][-1] == SUB for o in self.plan))

    def test_url_already_in_chrome_bookmarks_is_skipped(self):
        self.assertNotIn(CHANNEL + "UCexample000000000000003", self.by_url)

    def test_item_in_both_the_note_and_the_saved_list_appears_once(self):
        self.assertEqual(self.by_url[PLAYLIST + "PLexample0000000002"]["title"], "Example System Design Walkthroughs (playlist)")
        self.assertEqual(len(self.by_url), len(self.plan))
        self.assertIn("total 6 already bookmarked/dup skipped 2", self.stdout)

    def test_note_section_without_a_mapping_is_ignored(self):
        self.assertNotIn(CHANNEL + "UCexample000000000000010", self.by_url)

    def test_tier_c_and_unmapped_areas_are_left_out(self):
        self.assertNotIn(VIDEO + "exVideo0003", self.by_url)

    def test_missing_channels_to_follow_file_is_reported_and_skipped(self):
        self.assertIn("skipping, not found: " + os.path.join(EX_CURATED, "channels_to_follow.json"), self.stdout)


class CuratedPlanMissingInputTests(BuilderCase):
    script = "build_curated_plan.py"

    def test_empty_data_dir_gives_an_empty_plan(self):
        empty = os.path.join(self.tmp, "empty")
        os.mkdir(empty)
        plan, stdout = self.build("--data-dir", empty, "--chrome-bookmarks", os.path.join(empty, "Bookmarks"))
        self.assertEqual(plan, [])
        self.assertEqual(stdout.count("skipping, not found:"), 4)
        self.assertIn("total 0 already bookmarked/dup skipped 0", stdout)

    def test_missing_bookmarks_file_means_nothing_counts_as_bookmarked(self):
        plan, stdout = self.build("--data-dir", EX_CURATED, "--chrome-bookmarks", os.path.join(self.tmp, "no-such-file"))
        self.assertIn(CHANNEL + "UCexample000000000000003", [o["url"] for o in plan])
        self.assertIn("total 7 already bookmarked/dup skipped 1", stdout)

    def test_note_alone_is_enough(self):
        plan, _ = self.build("--data-dir", os.path.join(self.tmp, "nothing-here"), "--note", os.path.join(EX_CURATED, "learning_channels.md"),
                             "--chrome-bookmarks", EX_BOOKMARKS)
        self.assertEqual(len(plan), 3)
        self.assertTrue(all(o["title"].endswith((" (YouTube channel)", " (playlist)")) for o in plan))

    def test_saved_list_without_its_ratings_file_is_skipped(self):
        d = os.path.join(self.tmp, "data")
        os.mkdir(d)
        shutil.copy(os.path.join(EX_CURATED, "saved_and_wl.json"), d)
        plan, stdout = self.build("--data-dir", d, "--chrome-bookmarks", EX_BOOKMARKS)
        self.assertEqual(plan, [])
        self.assertIn("skipping, not found: " + os.path.join(d, "saved_and_wl.out.json"), stdout)

    def test_bookmarks_file_can_come_from_the_environment(self):
        plan, _ = self.build("--data-dir", EX_CURATED, env={"CHROME_BOOKMARKS": EX_BOOKMARKS})
        self.assertEqual(len(plan), 6)


if __name__ == "__main__":
    unittest.main()
