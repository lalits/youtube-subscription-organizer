"""Build an add-only bookmark plan for curated channels, playlists and saved videos.

Three optional sources, each skipped if its file is missing:
  --note                               Markdown note: "## <section>" headings with lines like
                                       - **[Title](https://www.youtube.com/...)**
  <data-dir>/saved_and_wl.json         [{"id", "title", "channel", "kind", "yt_id"}, ...]
  <data-dir>/saved_and_wl.out.json     [{"id", "tier", "plan", "note"}, ...]  (output of prompts/yt_prompt.txt)
  <data-dir>/channels_to_follow.json   [{"channel", "area", "example_yt_id"}, ...]  (needs the YouTube API)
URLs already present in the Chrome bookmarks file are left out of the plan.
Writes --out: a JSON list of {"op": "create", "path": [folder, ...], "title", "url"}.
"""
import argparse,json,os,re,sys
REPO=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ap=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("--data-dir",default=os.environ.get("YT_CURATED_DIR",os.path.join(REPO,"data","curated")),help="folder with the JSON inputs (default: $YT_CURATED_DIR or data/curated)")
ap.add_argument("--note",default=None,help="Markdown note of channels and playlists (default: <data-dir>/learning_channels.md)")
ap.add_argument("--chrome-bookmarks",default=os.environ.get("CHROME_BOOKMARKS","~/Library/Application Support/Google/Chrome/Default/Bookmarks"),help="Chrome Bookmarks file used to skip URLs you already have (default: $CHROME_BOOKMARKS or the macOS default profile)")
ap.add_argument("--out",default=os.path.join(REPO,"out","curated_plan.json"),help="plan file to write (default: out/curated_plan.json)")
args=ap.parse_args()
R=os.path.expanduser(args.data_dir)
NOTE=os.path.expanduser(args.note) if args.note else os.path.join(R,"learning_channels.md")
def have_file(p):
    if os.path.exists(p): return True
    print("skipping, not found:",p); return False
SUB="YouTube channels and playlists"
C="Learning/"
F={ # area -> folder
 "dist":C+"Distributed systems and databases/Theory and papers","db":C+"Distributed systems and databases/Databases",
 "System design practice":C+"System design/Guides and courses",
 "Coding practice":C+"Algorithms and data structures/Courses and videos",
 "Concurrency":C+"Programming languages and tools/Java/Concurrency",
 "Kubernetes and cloud":C+"Cloud, Kubernetes and DevOps/Kubernetes and Docker",
 "LLM and agents":C+"AI and ML/ML courses and theory/Courses and lectures",
 "GPU and AI infra":C+"AI and ML/GPU and AI infrastructure",
 "Career growth":C+"Leadership and soft skills/Career growth",
 "Distributed systems theory":C+"Distributed systems and databases/Theory and papers",
 "Cooking":"Home/Cooking and recipes",
 "Travel":"Travel and outdoors/Trip ideas",
 "Language learning":"Hobbies/Language learning",
 "Photography and video":"Photography and creative/Photography and video",
 "Fitness":"Health and fitness/Exercise and workouts/Training plans",
}
NOTESEC={"Distributed systems":"dist","System design":"System design practice","Coding practice":"Coding practice","Java concurrency":"Concurrency","Kubernetes":"Kubernetes and cloud","LLMs, GPUs":"LLM and agents","Career growth":"Career growth"}
items=[] # (folder,title,url)
sec=None
for line in (open(NOTE) if have_file(NOTE) else []):
    if line.startswith("## "):
        sec=next((v for k,v in NOTESEC.items() if line[3:].startswith(k)),None); continue
    m=re.match(r"- \*\*\[(.+?)\]\((https://www\.youtube\.com/[^)]+)\)\*\*",line)
    if m and sec:
        t,u=m.groups(); a=sec
        if sec=="dist" and re.search("Database|CMU|Hussein",t): a="db"
        if t.startswith(("GPU MODE","Umar Jamil")): a="GPU and AI infra"
        if t.startswith("Dwarkesh"): a="Career growth"
        items.append((F[a],t+(" (YouTube channel)" if "/channel/" in u else " (playlist)"),u))
SAVED=os.path.join(R,"saved_and_wl.json"); RATED=os.path.join(R,"saved_and_wl.out.json")
ok=have_file(SAVED) and have_file(RATED)
I={x["id"]:x for x in json.load(open(SAVED))} if ok else {}
link=lambda it:("https://www.youtube.com/playlist?list=" if it["kind"]=="saved playlist" else "https://www.youtube.com/watch?v=")+it["yt_id"]
for o in (json.load(open(RATED)) if ok else []):
    if o["tier"] in "AB" and o["plan"] in F:
        it=I[o["id"]]; items.append((F[o["plan"]],f"{it['title']} ({it['channel']})",link(it)))
# channels_to_follow: resolve channel ids from example ids
have={u for _,_,u in items}
FOLLOW=os.path.join(R,"channels_to_follow.json")
follow=json.load(open(FOLLOW)) if have_file(FOLLOW) else []
if follow:
    sys.path.insert(0,REPO); from yt import get  # imported only here: importing yt refreshes the OAuth token
for c in follow:
    if c["channel"]=="Alberta Tech" or c["area"] not in F: continue
    y=c["example_yt_id"]
    r=get("playlists",part="snippet",id=y) if len(y)>11 else get("videos",part="snippet",id=y)
    if not r.get("items"): print("unresolved",c["channel"]); continue
    u="https://www.youtube.com/channel/"+r["items"][0]["snippet"]["channelId"]
    if u in have: continue
    items.append((F[c["area"]],c["channel"]+" (YouTube channel)",u)); have.add(u)
# dedupe vs existing bookmarks and within
BM=os.path.expanduser(args.chrome_bookmarks)
b=json.load(open(BM)) if have_file(BM) else {"roots":{}}
ex=set()
def w(n):
    for c in n.get("children",[]):
        if c.get("url"): ex.add(c["url"])
        w(c)
for r in b["roots"].values():
    if isinstance(r,dict): w(r)
plan=[];seen=set();dup=0
for f,t,u in items:
    if u in ex or u in seen: dup+=1; continue
    seen.add(u); plan.append({"op":"create","path":f.split("/")+[SUB],"title":t,"url":u})
OUT=os.path.expanduser(args.out); os.makedirs(os.path.dirname(os.path.abspath(OUT)),exist_ok=True)
json.dump(plan,open(OUT,"w"),indent=1)
from collections import Counter
for k,v in sorted(Counter("/".join(p["path"][:-1]) for p in plan).items()): print(v,k)
print("total",len(plan),"already bookmarked/dup skipped",dup)
