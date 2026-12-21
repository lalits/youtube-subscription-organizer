"""Fetch the full list of subscribed channels and write feed_channels.json.

Two sources, because neither is complete alone:

  api     YouTube Data API, subscriptions.list(mine=true). Official and needs only the
          read-only token from auth/youtube_reauth.py, but in practice it stops at about
          1,000 results per ordering. This script walks all three orderings and merges
          them, which recovers more, with no guarantee of all.
  ytdlp   yt-dlp against https://www.youtube.com/feed/channels using your browser's
          cookies. Returns everything, but depends on yt-dlp and on being signed in.

Output shape (what plans/build_subs_plan.py reads):
  {"entries": [{"channel_id": "UC...", "title": "...", "description": "..."}, ...]}

"description" is optional and only helps the classifier. With the api source it is fetched
with channels.list, 50 channels per call, and cut to the first 300 characters. The ytdlp
source keeps one only where the dump has it. --no-descriptions leaves the field out.
"""
import argparse, json, os, subprocess, sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FEED_URL = "https://www.youtube.com/feed/channels"
ORDERS = ("alphabetical", "relevance", "unread")
DESCRIPTION_LIMIT = 300  # characters kept per channel; enough for the classifier, small in a batch
ID_BATCH = 50            # channels.list accepts at most 50 ids per call


def trim_description(text, limit=DESCRIPTION_LIMIT):
    """Collapse all whitespace to single spaces and keep the first `limit` characters."""
    return " ".join((text or "").split())[:limit].rstrip()


def entries_from_api_items(items):
    """Map subscriptions.list items to {"channel_id", "title"}; skip malformed items."""
    out = []
    for it in items:
        sn = it.get("snippet") or {}
        cid = (sn.get("resourceId") or {}).get("channelId")
        if cid:
            out.append({"channel_id": cid, "title": (sn.get("title") or "").strip()})
    return out


def entries_from_ytdlp(dump, descriptions=True):
    """Map a `yt-dlp -J --flat-playlist` dump of /feed/channels to the same shape.

    A flat dump usually has no descriptions. One is kept only where the dump has it.
    """
    out = []
    for e in dump.get("entries") or []:
        if not e:
            continue
        cid = e.get("channel_id") or e.get("id")
        if cid and cid.startswith("UC"):
            entry = {"channel_id": cid, "title": (e.get("title") or e.get("channel") or "").strip()}
            desc = trim_description(e.get("description")) if descriptions else ""
            if desc:
                entry["description"] = desc
            out.append(entry)
    return out


def merge(*lists):
    """Union by channel id, first title wins, sorted by title so the file diffs cleanly.

    A description is taken from a later duplicate if the first one has none.
    """
    seen = {}
    for entries in lists:
        for e in entries:
            first = seen.setdefault(e["channel_id"], dict(e))
            if e.get("description") and not first.get("description"):
                first["description"] = e["description"]
    return sorted(seen.values(), key=lambda e: (e["title"].lower(), e["channel_id"]))


def fetch_api(get, orders=ORDERS, log=print):
    """`get` is yt.get. Pages through every ordering and merges the results."""
    lists = []
    for order in orders:
        items, token = [], None
        while True:
            q = {"part": "snippet", "mine": "true", "maxResults": 50, "order": order}
            if token:
                q["pageToken"] = token
            page = get("subscriptions", **q)
            items += page.get("items", [])
            token = page.get("nextPageToken")
            if not token:
                break
        log("api order=%s: %d items" % (order, len(items)))
        lists.append(entries_from_api_items(items))
    return merge(*lists)


def add_descriptions(get, entries, log=print):
    """`get` is yt.get. Fill in "description" for entries that have none, in place.

    Uses channels.list(part=snippet) with up to 50 ids per call. A channel the API does not
    return, or whose description is empty, is left without the field.
    """
    todo = [e for e in entries if not e.get("description")]
    found = 0
    for i in range(0, len(todo), ID_BATCH):
        chunk = todo[i:i + ID_BATCH]
        page = get("channels", part="snippet", id=",".join(e["channel_id"] for e in chunk), maxResults=ID_BATCH)
        by_id = {it.get("id"): trim_description((it.get("snippet") or {}).get("description")) for it in page.get("items") or []}
        for e in chunk:
            if by_id.get(e["channel_id"]):
                e["description"] = by_id[e["channel_id"]]
                found += 1
    log("api descriptions: %d of %d channels" % (found, len(todo)))
    return entries


def fetch_ytdlp(browser, binary="yt-dlp", descriptions=True):
    cmd = [binary, "--flat-playlist", "-J", "--cookies-from-browser", browser, FEED_URL]
    try:
        raw = subprocess.run(cmd, check=True, capture_output=True, text=True).stdout
    except FileNotFoundError:
        sys.exit("yt-dlp not found. Install it (https://github.com/yt-dlp/yt-dlp) or use --source api.")
    except subprocess.CalledProcessError as e:
        sys.exit("yt-dlp failed:\n" + e.stderr[-2000:])
    return merge(entries_from_ytdlp(json.loads(raw), descriptions))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", choices=("api", "ytdlp", "both"), default="api")
    ap.add_argument("--browser", default="chrome", help="browser whose cookies yt-dlp reads (default: chrome)")
    ap.add_argument("--no-descriptions", dest="descriptions", action="store_false",
                    help="do not store channel descriptions (by default the api source fetches them with channels.list)")
    ap.add_argument("--out", default=os.path.join(os.environ.get("YT_DATA_DIR", os.path.join(REPO, "data", "subscriptions")), "feed_channels.json"))
    args = ap.parse_args(argv)
    lists, yt = [], None
    if args.source in ("api", "both"):
        sys.path.insert(0, REPO)
        import yt  # refreshes the access token on import
        lists.append(fetch_api(yt.get))
    if args.source in ("ytdlp", "both"):
        lists.append(fetch_ytdlp(args.browser, descriptions=args.descriptions))
    entries = merge(*lists)
    if yt and args.descriptions:
        # after the merge, so with --source both the channels only yt-dlp found get one too
        add_descriptions(yt.get, entries)
    out = os.path.expanduser(args.out)
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, "w") as f:
        json.dump({"entries": entries}, f, indent=1, ensure_ascii=False)
    print("wrote %d channels to %s" % (len(entries), out))


if __name__ == "__main__":
    main()
