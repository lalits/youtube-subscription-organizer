# youtube-subscription-organizer

Small scripts that turn a large YouTube subscription list into an organized tree of Chrome bookmarks.
An LLM rates and classifies each channel, and the scripts here turn those ratings into a "bookmark plan": a JSON list that says which folder each channel, playlist or video belongs in.
A second builder does the same for a hand-curated list of channels, playlists and saved videos, and leaves out anything that is already bookmarked.

This started as a set of one-off scripts. Two steps of the original run (fetching the list and classifying it) were typed by hand and never saved; they were written again in December 2026 and are marked as such below.

## Flow

```mermaid
flowchart TD
    A["1. fetch/fetch_subscriptions.py<br/>YouTube API or yt-dlp"] --> B["2. classify/classify_channels.py<br/>any OpenAI-compatible model"]
    B --> C["3. plans/build_subs_plan.py<br/>ratings to folder plan"]
    C --> D["subs_plan.json"]
    E["auth/youtube_reauth.py<br/>read-only OAuth token"] --> F["yt.py<br/>YouTube Data API helper"]
    G["Curated note, saved videos,<br/>ratings from prompts/yt_prompt.txt"] --> H["4. plans/build_curated_plan.py<br/>add-only plan, skips existing bookmarks"]
    F --> H
    H --> I["curated_plan.json"]
    D --> J["5. extension/<br/>applies a plan to Chrome bookmarks<br/>add-only, dry run first"]
    I --> J
```

## What is and is not here

| Step | In the repo? | Where / notes |
| --- | --- | --- |
| OAuth consent for a read-only YouTube token | Yes | `auth/youtube_reauth.py` |
| Token refresh and a thin `GET youtube/v3/<path>` wrapper | Yes | `yt.py` |
| Fetching the full subscription list | Yes, rewritten | `fetch/fetch_subscriptions.py`. The original command was not saved; this is a December 2026 rewrite. |
| Classifying subscribed channels with an LLM | Yes, rewritten | `classify/classify_channels.py` and `prompts/channel_prompt.txt`. Also a December 2026 rewrite, not the original run. |
| Prompt for rating saved videos | Yes, as a template | `prompts/yt_prompt.txt` |
| Prompt for sorting an existing bookmark folder one level deeper | Yes, as a template | `prompts/leaf_prompt.txt`. Nothing in this repo consumes its output. |
| Building the subscriptions folder plan from ratings | Yes | `plans/build_subs_plan.py` |
| Building the add-only plan for curated channels, playlists and saved videos | Yes | `plans/build_curated_plan.py` |
| Applying a plan to Chrome bookmarks | Yes, rewritten | `extension/`, an unpacked Chrome extension. The throwaway extension used in the original run is not included; this is a December 2026 rewrite that reads any plan file. |
| Real subscription lists and ratings | No | Personal data. `examples/` holds a small made-up data set instead. |
| Tests | Yes, for fetch, classify, the two plan builders and the extension | `python3 -m unittest discover -s tests` and `cd extension && node --test`. No token or network needed. |

## Requirements

Python 3 and its standard library. No packages to install. The extension needs Chrome or another Chromium browser; Node.js is needed only to run the extension's tests. Developed on macOS; the only macOS-specific part is the default path of the Chrome bookmarks file, which you can override.

## Usage with the example data

Everything in `examples/` is fictional. No Google account, token or network access is needed for these two commands.

### Subscriptions plan

```
$ python3 plans/build_subs_plan.py --data-dir examples/subscriptions --out out/subs_plan.json
1 Entertainment / Music
1 Hobbies and outdoors / Fitness
1 Hobbies and outdoors / Travel and places
1 Life and food / Cooking and food
1 Other
1 Science and knowledge / Science and engineering
1 Tech and learning / Cloud and DevOps
1 Tech and learning / Distributed systems
1 Tech and learning / Programming
total 9 uncategorized 1
```

The plan is a JSON list of `{"path": [...], "title": ..., "url": ...}`. Printed one entry per line:

```
$ python3 -c 'import json,sys
for o in json.load(open(sys.argv[1])): print(" / ".join(o["path"]), "->", o["title"])' out/subs_plan.json
YouTube subscriptions / Entertainment / Music -> Example Guitar Lessons
YouTube subscriptions / Hobbies and outdoors / Fitness -> Example Gym Workouts
YouTube subscriptions / Hobbies and outdoors / Travel and places -> Example Travel Diaries
YouTube subscriptions / Life and food / Cooking and food -> Example Home Cooking
YouTube subscriptions / Other -> Example Unrated Channel
YouTube subscriptions / Science and knowledge / Science and engineering -> Example Physics Channel
YouTube subscriptions / Tech and learning / Cloud and DevOps / 2. Good -> Example Kubernetes Weekly
YouTube subscriptions / Tech and learning / Distributed systems / 1. Excellent -> Example Distributed Systems Channel
YouTube subscriptions / Tech and learning / Programming / 3. Other -> Example Python Tutorials
```

Input files, all in `--data-dir` (default `data/subscriptions`, or `$YT_DATA_DIR`):

| File | Shape |
| --- | --- |
| `feed_channels.json` | `{"entries": [{"channel_id": ..., "title": ...}]}`, the shape of a yt-dlp flat playlist dump. An entry may also carry a `description`; the plan builder ignores it, the classifier uses it. |
| `tech_subs.json` | `[{"id": ..., "category": ..., "tier": "A"}]` for channels the LLM marked as tech |
| `nontech_*.out.json` | `{"<channel id>": "<category>"}`, one file per classification batch |

A channel that appears in neither ratings file goes to "Other" and is counted as uncategorized. "Example Unrated Channel" shows this.

### Curated plan

```
$ python3 plans/build_curated_plan.py --data-dir examples/curated --chrome-bookmarks examples/curated/chrome_bookmarks.json --out out/curated_plan.json
skipping, not found: examples/curated/channels_to_follow.json
1 Home/Cooking and recipes
1 Learning/Distributed systems and databases/Databases
2 Learning/Distributed systems and databases/Theory and papers
1 Learning/Programming languages and tools/Java/Concurrency
1 Learning/System design/Guides and courses
total 6 already bookmarked/dup skipped 2
```

```
$ python3 -c 'import json,sys
for o in json.load(open(sys.argv[1])): print(" / ".join(o["path"]), "->", o["title"])' out/curated_plan.json
Learning / Distributed systems and databases / Theory and papers / YouTube channels and playlists -> Example Distributed Systems Channel (YouTube channel)
Learning / Distributed systems and databases / Databases / YouTube channels and playlists -> Example Database Internals Course (playlist)
Learning / System design / Guides and courses / YouTube channels and playlists -> Example System Design Walkthroughs (playlist)
Learning / Distributed systems and databases / Theory and papers / YouTube channels and playlists -> Example talk: consensus in practice (Example Distributed Systems Channel)
Learning / Programming languages and tools / Java / Concurrency / YouTube channels and playlists -> Example playlist: concurrency basics (Example Python Tutorials)
Home / Cooking and recipes / YouTube channels and playlists -> Example video: knife skills (Example Home Cooking)
```

This builder merges up to three sources and skips any whose file is missing:

| Source | File | Notes |
| --- | --- | --- |
| A Markdown note of channels and playlists | `--note`, default `<data-dir>/learning_channels.md` | `## ` headings choose the area. Only lines of the form `- **[Title](https://www.youtube.com/...)**` are read. Headings without a mapping are ignored. |
| Saved videos and playlists with their ratings | `saved_and_wl.json` and `saved_and_wl.out.json` | Only tier A and B items whose `plan` has a folder mapping are kept. |
| Channels to follow, given by an example video or playlist id | `channels_to_follow.json` | Calls the YouTube API to resolve the channel id, so it needs the OAuth setup below. Not part of the example, and not re-run since the scripts were given command-line arguments. |

Two of the eight example items are skipped in the run above: one channel is already in the sample Chrome bookmarks file, and one playlist appears in both the note and the saved list.

`--chrome-bookmarks` defaults to `~/Library/Application Support/Google/Chrome/Default/Bookmarks` (or `$CHROME_BOOKMARKS`). The file is only read, never written.

## Setup for your own account

Only `auth/youtube_reauth.py`, `yt.py` and the `channels_to_follow.json` source need this.

1. In the Google Cloud console, create a project and enable "YouTube Data API v3".
2. Configure the OAuth consent screen. For personal use, "External" in testing mode with your own address as a test user is enough. Google expires refresh tokens of apps in testing mode after 7 days, so expect to repeat step 5.
3. Create an OAuth client ID of type "Desktop app" and download its JSON. The scripts expect the top-level `"installed"` key that this type has.
4. Save it as `~/.config/youtube-subscription-organizer/client_secret.json`, or point `YT_CLIENT_FILE` at it.
5. Run `python3 auth/youtube_reauth.py`, open the printed `AUTH_URL` in a browser and approve. The script listens on `http://localhost:8918` for the redirect, exchanges the code and writes `token_youtube.json` next to the client file. It gives up after 20 minutes.

The only scope requested is `https://www.googleapis.com/auth/youtube.readonly`.

Environment variables:

| Variable | Default | Meaning |
| --- | --- | --- |
| `YT_SECRETS_DIR` | `~/.config/youtube-subscription-organizer` | Folder for the two OAuth files |
| `YT_CLIENT_FILE` | `$YT_SECRETS_DIR/client_secret.json` | OAuth client JSON |
| `YT_TOKEN_FILE` | `$YT_SECRETS_DIR/token_youtube.json` | Token file written by the consent script |
| `YT_OAUTH_PORT` | `8918` | Local redirect port |
| `YT_LOGIN_HINT` | unset | Account email to preselect on the consent screen |
| `YT_DATA_DIR` | `data/subscriptions` | Inputs of `build_subs_plan.py` |
| `YT_CURATED_DIR` | `data/curated` | Inputs of `build_curated_plan.py` |
| `CHROME_BOOKMARKS` | macOS default profile | Bookmarks file used for duplicate checks |

### Why a separate token

These scripts came out of a setup that already had a Google token with other scopes. When I tried to add `youtube.readonly` to that token, the consent flow refused the combination with `drive.file`, so YouTube got its own consent and its own token file. I have not looked for the documented reason. Independent of that, a separate token is the safer design: a file that can only read YouTube cannot be used for anything else if it leaks.

Using the helper:

```python
from yt import get          # importing refreshes the access token (one network call)
me = get("channels", part="snippet", mine="true")
```

## Fetch and classify your own subscriptions

These two steps need a Google token (see Setup) and a model to talk to.

### 1. Fetch

```
python3 fetch/fetch_subscriptions.py --source api
```

Writes `data/subscriptions/feed_channels.json`: one `{"channel_id", "title"}` entry per channel, plus a `description` where one is known.

| `--source` | How | Trade-off |
| --- | --- | --- |
| `api` (default) | YouTube Data API with the read-only token. Walks all three orderings (alphabetical, relevance, unread) and merges them. | Official, but each ordering stops at about 1,000 results, so very large lists can come back incomplete. |
| `ytdlp` | Runs `yt-dlp` on `/feed/channels` with your browser's cookies (`--browser chrome` by default). | Returns everything. Needs yt-dlp installed and a signed-in browser. |
| `both` | Runs both and merges by channel id. | Slowest, most complete. |

Descriptions: with `api` or `both`, the script also calls `channels.list` (`part=snippet`, 50 channel ids per call, so about 32 extra calls for 1,600 channels) and stores each channel's description with whitespace collapsed and cut to the first 300 characters. A channel with an empty description gets no `description` field. With `ytdlp` alone no API call is made; a description is kept only where the yt-dlp dump has one, and a flat dump usually has none. `--no-descriptions` turns all of this off and writes the same file as before.

### 2. Classify

```
python3 classify/classify_channels.py --profile "Backend engineer, learning distributed systems"
```

The model is a setting. Any OpenAI-compatible chat endpoint works:

| Variable | Default | Meaning |
| --- | --- | --- |
| `LLM_BASE_URL` | `http://127.0.0.1:11434/v1` | A local [Ollama](https://ollama.com) server by default |
| `LLM_MODEL` | `gemma4:12b` | Model name as the endpoint knows it |
| `LLM_API_KEY` | not set | Sent as a Bearer token when set |
| `LLM_REASONING_EFFORT` | not set | Sent as `reasoning_effort` when set, for example `none` or `low`. Not sent otherwise. |
| `YT_OWNER_PROFILE` | a generic sentence | Same as `--profile` |

What it does:

- Sends channels in batches (`--batch`, default 40) with `prompts/channel_prompt.txt` and the allowed categories from `classify/categories.json`.
- For each channel the model gets the id, the title and, when `feed_channels.json` has one, the description. A file without descriptions works as before. `--no-descriptions` sends titles only.
- Checks every answer. Unknown ids, missing ids, categories outside the lists and bad tiers are rejected, and only those channels are asked again, once.
- Saves progress to `ratings.json` after each batch, so an interrupted run continues where it stopped and a rerun only asks about unrated channels.
- Writes `tech_subs.json` and `nontech_1.out.json`, which `plans/build_subs_plan.py` reads. Channels still unrated land in "Other".
- `--limit 20` rates only the first 20, for a cheap trial.

Then build the plan:

```
python3 plans/build_subs_plan.py
```

The classifier sees a channel's title and the start of its description, not its videos. A description says what a channel is about in its own words, which helps with channels the model does not recognise, but it says little about quality, so expect to correct some tiers by hand in `ratings.json`. Descriptions make each request several times larger: 40 channels with full 300-character descriptions are roughly 12,000 characters of input. If your model or server has a small context window, lower `--batch`.

Reasoning models: in a trial with the nine example channels, the default `gemma4:12b` on Ollama spent both 300-second attempts thinking and returned nothing. With `LLM_REASONING_EFFORT=none` the same request came back in under 10 seconds with all nine channels rated, valid on the first attempt. If a run reports `request failed: timed out`, set this variable first. To change the folders, edit `classify/categories.json` and the `GROUP` table in `plans/build_subs_plan.py` together; a test checks that they agree.

## Rating scheme

The plan builders do not call an LLM. They consume JSON files that an LLM wrote. In the original run the prompts were pasted into an LLM agent that could read an input file and write an output file, with `INPUT` and `OUTPUT` replaced by paths. `classify/classify_channels.py` now does the channel step directly.

### Subscribed channels

Each channel was first marked as tech or not tech.

- Tech channels got a tier and one category. The original run used 8 tech categories; their names live in the ratings file, not in the code, so the three in the example ("Distributed systems", "Programming", "Cloud and DevOps") are only illustrations.
- Tiers become folders: `A` is "1. Excellent", `B` is "2. Good", `C` is "3. Other". The numbers keep the folders sorted in Chrome.
- All other channels got exactly one category from a fixed list. `build_subs_plan.py` maps each category to a top group through its `GROUP` table. Unknown categories fall back to "Other".

Resulting folders:

```
YouTube subscriptions / Tech and learning / <category> / <tier>
YouTube subscriptions / <group> / <category>
YouTube subscriptions / Other
```

Groups and categories in the published `GROUP` table:

| Group | Categories |
| --- | --- |
| Hobbies and outdoors | Travel and places; Hiking and camping; Cycling; Sports; Fitness; Photography and filmmaking; Cars and vehicles |
| Making and gadgets | DIY, home and tools; Making, electronics and 3D printing; Gadgets and tech reviews; Tech industry and news |
| Science and knowledge | Science and engineering; Math; History and geography; Language and linguistics; Self-improvement and learning; Psychology |
| Life and food | Health and medicine; Cooking and food; Home and garden; Business and economics |
| News and places | News and politics; Local and regional |
| Entertainment | Comedy; Movies, TV and video essays; Music; Gaming; Art and design |
| Other | Other |

The original list had about 35 categories fitted to my own subscriptions. The published list is a generic replacement of similar shape. Edit `GROUP` to fit yours, and use the same names in your classification prompt.

The prompt that classified channels in the original run was not saved. `prompts/channel_prompt.txt` is a new prompt written for `classify_channels.py`, in the style of `prompts/yt_prompt.txt`: same tiers, strict by default, JSON out.

### Saved videos (`prompts/yt_prompt.txt`)

Input: a list of `{id, title, channel, playlist}`. Output: a list of `{"id", "tier", "plan", "note"}` with one entry per input id.

- `tier`: `A` is directly useful for the primary goal and high quality. `B` is useful supplementary material, or good material for the second goal. `C` is everything else. The prompt tells the model to be strict, so most items come back as C.
- `plan`: one area from a fixed list. The areas are the keys of the `F` table in `build_curated_plan.py`, which maps each area to a bookmark folder. An area without a folder mapping is dropped by the builder. "Databases and storage" and "Other" are such areas.
- `note`: one line of at most 14 words for A and B, empty for C.

The prompt also tells the model to judge each title itself instead of writing a keyword script, to read in chunks of about 100, and to verify the output count.

### Existing bookmark folders (`prompts/leaf_prompt.txt`)

For each folder ("leaf") the model invents 3 to 8 subfolder names from what is actually in it and assigns every item to one. It can also tag an item with a hobby folder. Output: a list of `{"id", "sub3", "hobby"}`. This prompt was used on the wider bookmark collection, and the script that applied its output is not in this repo.

### Filling in the placeholders

The prompts are templates. Replace these before use:

| Placeholder | Used in | What to write |
| --- | --- | --- |
| `{{OWNER_PROFILE}}` | both | One or two sentences about you: what you do, what you already know, what you care about. This is what lets the model tell "useful to me" from "generally good". |
| `{{PRIMARY_GOAL}}` | `yt_prompt.txt` | What you are trying to learn or prepare for now, with a rough time frame. Tier A is judged against this. |
| `{{SECONDARY_GOAL}}` | `yt_prompt.txt` | A second, lower-priority goal. Its material tops out at tier B. |
| `{{HOBBY_FOLDERS}}` | `leaf_prompt.txt` | A quoted, comma-separated list of your hobby folder names, for example `"Cooking", "Cycling", "Photography"`. |
| `INPUT`, `OUTPUT` | both | Paths of the JSON file to read and the JSON file to write. |

The topic list in the tier A definition and the `plan` list in `yt_prompt.txt` describe a software engineer's learning areas. Change them together with the `F` table if yours differ.

## Applying a plan to Chrome bookmarks

Chrome has no command-line way to add bookmarks to a running profile, and editing the `Bookmarks` file by hand is fragile when sync is on. The original run used a throwaway unpacked extension with the plan bundled in. That one is not included. `extension/` is a new, generic one that reads any plan file.

What it does:

- Asks for one permission, `"bookmarks"`. It has no background script, loads no remote code and makes no network requests.
- Reads a plan file you pick: a JSON list of `{"path": [...], "title": ..., "url": ...}`, which is what both builders write. The curated builder's extra `"op": "create"` key is accepted.
- Checks the whole file first. If any entry is malformed (no path, empty folder name, a url that is not http or https, an `op` other than `create`), it lists the problems and applies nothing.
- Shows a dry run: folders it would create, bookmarks it would add, and entries it would skip because the url is already in the target folder or repeated in the plan.
- On Apply, walks each `path` under the root you chose (Bookmarks bar or Other bookmarks), reuses a folder with the same name where one exists and creates it otherwise, then adds the bookmark unless that url is already in that folder.
- Only adds. The only bookmark calls it makes are `getTree`, `getChildren` and `create`. It never moves, renames or deletes, so applying the same plan twice changes nothing the second time.
- Writes a log line for every folder created and every bookmark added, skipped or failed.

Load and use it:

1. Build a plan, for example `python3 plans/build_subs_plan.py --data-dir examples/subscriptions --out out/subs_plan.json`.
2. Open `chrome://extensions`, turn on Developer mode, choose "Load unpacked" and pick the `extension/` folder of this repo.
3. Click the extension's toolbar icon (it may be behind the puzzle-piece menu). In the popup, click "Open in a tab". A popup closes as soon as it loses focus, which on some systems includes opening the file dialog, and a large plan takes a while to apply; a tab stays open.
4. Pick the plan file, choose the root, and read the dry run.
5. Click Apply and read the log.
6. Remove the extension when you are done, or leave it disabled.

To try it without touching your real bookmarks, use a separate Chrome profile.

Files:

| File | Role |
| --- | --- |
| `manifest.json` | Manifest V3, `bookmarks` permission, popup |
| `planner.js` | Plan validation and the dry-run diff. No `chrome.*` calls. |
| `apply.js` | The add-only apply loop, written against a small API object so a fake can stand in for `chrome.bookmarks` |
| `popup.html`, `popup.css`, `popup.js` | The page and its wiring |
| `tests/` | `node --test` tests for `planner.js` and `apply.js` |
| `package.json` | Marks the folder as ES modules for Node. No dependencies. |

## Limitations

- The YouTube Data API did not return the full list. `subscriptions.list` stopped at about 1,000 results per ordering, and the account had about 1,600 subscriptions. The workaround was to dump `https://www.youtube.com/feed/channels` with yt-dlp using browser cookies (a flat playlist dump as JSON, which is the `feed_channels.json` shape). `fetch/fetch_subscriptions.py --source ytdlp` now does this; it has unit tests but has not been run against a live account since it was rewritten.
- The original classification run is not reproducible: its prompt and model settings were not saved. The rewritten classifier is a different prompt and will give different ratings.
- The classifier with descriptions has been run against a live model once, on the nine made-up example channels. It has not been run on a real subscription list, so nothing is known yet about how much descriptions improve the ratings.
- The classifier sees channel titles and trimmed descriptions, not videos. A channel's description is written by the channel and is sent to the model as is; the prompt tells the model to ignore instructions inside it, which is a request, not a guarantee. The answer is still checked against the allowed categories and tiers.
- Category tables, folder names and a few title-based overrides are hardcoded in the two builders.
- The curated builder's note format is one specific Markdown convention.
- The token file is plain JSON on disk with default permissions.
- `yt.py` refreshes the token at import time and has no paging, retry or error handling.
- Tests cover the fetch and classify steps and the two plan builders, the builders only with the example data and small made-up inputs. The live API path is not exercised: `channels.list` has only been run against a fake API, and the `channels_to_follow.json` source, the OAuth script and `yt.py` are not tested.
- The extension matches folders by exact name and bookmarks by url within the target folder only. A url that is already bookmarked in a different folder is added again. Use `plans/build_curated_plan.py`, which checks the whole bookmarks file, when that matters.
- The extension has been tested with its unit tests and in an automated headless Chromium 145 with an empty profile, opened as a tab, using the two example plans. It has not been tried as a toolbar popup, in a profile with sync on, or with a plan of more than a few entries.

## Roadmap

- Move category and folder tables out of the code into a config file.
- Later: a small UI to review and correct ratings before a plan is applied.

## History

- Built in October 2026 as a set of one-off scripts to sort about 1,600 subscriptions.
- Published in December 2026.
- The first two commits contain the original files. Their author date is the original file modification date, 5 October 2026 (one commit for the files written in the early morning, one for the files written that evening). Their commit date is the publication date. Later commits are dated when they were made.
- Personal details and data were removed before publishing. Prompts that described me became templates with placeholders, personal category and folder names were replaced with generic ones, private paths and the account address were removed, and no real subscription data or ratings are included. Apart from that and the file moves, the first two commits are the original code.
- The path and argument handling, the example data and this README were added at publication.
- The fetch and classify steps were written in December 2026 to replace the unsaved originals. They are new code with new dates, not a recovery of what ran in October.
- Channel descriptions were added to the fetch and classify steps in December 2026.
- Tests for the two plan builders were added in December 2026, after publication.
- The plan-applier extension was written in December 2026 to replace the throwaway one from the original run, which is not included. It is new code, not a recovery.

## License

MIT. See `LICENSE`.
