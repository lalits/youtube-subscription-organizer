"""Classify subscribed channels with an LLM and write the rating files the plan builder reads.

Talks to any OpenAI-compatible chat endpoint, so the model is a setting, not a code change:

  LLM_BASE_URL   default http://127.0.0.1:11434/v1  (a local Ollama server)
  LLM_MODEL      default gemma4:12b
  LLM_API_KEY    optional; sent as a Bearer token when set
  LLM_REASONING_EFFORT  optional; sent as "reasoning_effort" when set (for example none or low).
                 Some local reasoning models think for minutes on this task; "none" stops that.

Reads   <data-dir>/feed_channels.json     {"entries": [{"channel_id", "title", "description"}]}
                                          "description" is optional; when present it is sent to the model
Keeps   <data-dir>/ratings.json           every decision so far; a rerun skips rated channels
Writes  <data-dir>/tech_subs.json         [{"id", "title", "category", "tier"}]
        <data-dir>/nontech_1.out.json     {"<channel id>": "<category>"}

The model's answer is never trusted as is: each batch is checked for unknown ids, missing
ids, categories outside the allowed lists and bad tiers. Channels that fail are asked again
once, then left unrated and reported.
"""
import argparse, json, os, sys, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
TIERS = ("A", "B", "C")


def build_prompt(template, profile, cats):
    return (template.replace("{{OWNER_PROFILE}}", profile)
            .replace("{{TECH_CATEGORIES}}", "; ".join(cats["tech"]))
            .replace("{{OTHER_CATEGORIES}}", "; ".join(cats["other"])))


def http_chat(base_url, model, api_key=None, timeout=300, reasoning_effort=None):
    """Return chat(system, user) -> text for an OpenAI-compatible endpoint.

    `reasoning_effort` is passed through only when given, so endpoints that do not know the
    field never see it.
    """
    def chat(system, user):
        body = {"model": model, "temperature": 0, "response_format": {"type": "json_object"},
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
        if reasoning_effort:
            body["reasoning_effort"] = reasoning_effort
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = "Bearer " + api_key
        req = urllib.request.Request(base_url.rstrip("/") + "/chat/completions", json.dumps(body).encode(), headers)
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)["choices"][0]["message"]["content"]
    return chat


def parse_reply(text):
    """Pull the list of channel decisions out of a model reply. Returns [] if unusable."""
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`")
        text = text[text.find("\n") + 1:] if "\n" in text else text
    try:
        data = json.loads(text)
    except ValueError:
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end <= start:
            return []
        try:
            data = json.loads(text[start:end + 1])
        except ValueError:
            return []
    if isinstance(data, dict):
        data = data.get("channels", [])
    return [d for d in data if isinstance(d, dict)] if isinstance(data, list) else []


def validate(decisions, wanted_ids, cats):
    """Keep only well-formed decisions for ids we asked about. Returns ({id: rating}, [problems])."""
    good, problems = {}, []
    for d in decisions:
        cid, kind, cat, tier = d.get("id"), d.get("kind"), d.get("category"), d.get("tier")
        if cid not in wanted_ids:
            problems.append("unknown id %r" % (cid,)); continue
        if cid in good:
            problems.append("duplicate id %s" % cid); continue
        if kind == "tech":
            if cat not in cats["tech"]:
                problems.append("%s: tech category %r not allowed" % (cid, cat)); continue
            if tier not in TIERS:
                problems.append("%s: tier %r not allowed" % (cid, tier)); continue
            good[cid] = {"kind": "tech", "category": cat, "tier": tier}
        elif kind == "other":
            if cat not in cats["other"]:
                problems.append("%s: category %r not allowed" % (cid, cat)); continue
            good[cid] = {"kind": "other", "category": cat}
        else:
            problems.append("%s: kind %r not allowed" % (cid, kind))
    return good, problems


def model_input(entry, descriptions=True):
    """What the model is shown for one channel. The description is included only if there is one."""
    row = {"id": entry["channel_id"], "title": entry["title"]}
    if descriptions and (entry.get("description") or "").strip():
        row["description"] = entry["description"].strip()
    return row


def classify(entries, chat, system, cats, ratings, batch=40, retries=1, save=None, log=print, descriptions=True):
    """Rate every entry not already in `ratings` (mutated in place). Returns ids left unrated."""
    todo = [e for e in entries if e["channel_id"] not in ratings]
    left = []
    for i in range(0, len(todo), batch):
        pending = {e["channel_id"]: model_input(e, descriptions) for e in todo[i:i + batch]}
        for attempt in range(retries + 1):
            if not pending:
                break
            user = json.dumps(list(pending.values()), ensure_ascii=False)
            try:
                reply = chat(system, user)
            except Exception as e:  # network or server error: count as a failed attempt
                log("batch %d attempt %d: request failed: %s" % (i // batch + 1, attempt + 1, e))
                continue
            good, problems = validate(parse_reply(reply), set(pending), cats)
            for p in problems:
                log("batch %d attempt %d: %s" % (i // batch + 1, attempt + 1, p))
            ratings.update(good)
            for cid in good:
                del pending[cid]
            if save:
                save(ratings)
        left += list(pending)
        log("batch %d: %d rated so far, %d unrated in this batch" % (i // batch + 1, len(ratings), len(pending)))
    return left


def outputs(entries, ratings):
    """Shape ratings into the two files plans/build_subs_plan.py reads."""
    title = {e["channel_id"]: e["title"] for e in entries}
    tech = [{"id": cid, "title": title[cid], "category": r["category"], "tier": r["tier"]}
            for cid, r in ratings.items() if r["kind"] == "tech" and cid in title]
    other = {cid: r["category"] for cid, r in ratings.items() if r["kind"] == "other" and cid in title}
    return sorted(tech, key=lambda t: (t["category"], t["tier"], t["title"].lower())), other


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-dir", default=os.environ.get("YT_DATA_DIR", os.path.join(REPO, "data", "subscriptions")))
    ap.add_argument("--categories", default=os.path.join(HERE, "categories.json"))
    ap.add_argument("--prompt", default=os.path.join(REPO, "prompts", "channel_prompt.txt"))
    ap.add_argument("--profile", default=os.environ.get("YT_OWNER_PROFILE", "A software engineer who wants the learning channels separated from everything else."),
                    help="one or two sentences about you (default: $YT_OWNER_PROFILE)")
    ap.add_argument("--batch", type=int, default=40, help="channels per request (default: 40)")
    ap.add_argument("--limit", type=int, default=0, help="rate at most this many channels, for a trial run")
    ap.add_argument("--no-descriptions", dest="descriptions", action="store_false",
                    help="send titles only, even when feed_channels.json has descriptions")
    args = ap.parse_args(argv)

    d = os.path.expanduser(args.data_dir)
    with open(os.path.join(d, "feed_channels.json")) as f:
        entries = json.load(f)["entries"]
    if args.limit:
        entries = entries[:args.limit]
    with open(args.categories) as f:
        cats = json.load(f)
    with open(args.prompt) as f:
        system = build_prompt(f.read(), args.profile, cats)
    ratings_path = os.path.join(d, "ratings.json")
    ratings = {}
    if os.path.exists(ratings_path):
        with open(ratings_path) as f:
            ratings = json.load(f)

    def save(r):
        with open(ratings_path, "w") as f:
            json.dump(r, f, indent=1, ensure_ascii=False)

    base = os.environ.get("LLM_BASE_URL", "http://127.0.0.1:11434/v1")
    model = os.environ.get("LLM_MODEL", "gemma4:12b")
    with_desc = sum(1 for e in entries if model_input(e, args.descriptions).get("description"))
    print("model %s at %s, %d channels (%d with a description), %d already rated"
          % (model, base, len(entries), with_desc, sum(e["channel_id"] in ratings for e in entries)))
    chat = http_chat(base, model, os.environ.get("LLM_API_KEY"), reasoning_effort=os.environ.get("LLM_REASONING_EFFORT"))
    left = classify(entries, chat, system, cats, ratings,
                    batch=args.batch, save=save, descriptions=args.descriptions)

    tech, other = outputs(entries, ratings)
    with open(os.path.join(d, "tech_subs.json"), "w") as f:
        json.dump(tech, f, indent=1, ensure_ascii=False)
    with open(os.path.join(d, "nontech_1.out.json"), "w") as f:
        json.dump(other, f, indent=1, ensure_ascii=False)
    print("tech %d, other %d, unrated %d" % (len(tech), len(other), len(left)))
    if left:
        print("unrated channels fall into Other in the plan; rerun to try them again")
        sys.exit(2)


if __name__ == "__main__":
    main()
