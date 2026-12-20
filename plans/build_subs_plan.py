"""Build a bookmark folder plan from a subscription list and its LLM ratings.

Reads from --data-dir:
  feed_channels.json     {"entries": [{"channel_id", "title"}, ...]}  (yt-dlp -J --flat-playlist shape)
  tech_subs.json         [{"id", "category", "tier": "A"|"B"|"C"}, ...]
  nontech_*.out.json     {"<channel id>": "<category>", ...}, one file per classification batch
Writes --out: a JSON list of {"path": [folder, ...], "title", "url"}.
"""
import argparse,glob,json,os
REPO=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ap=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("--data-dir",default=os.environ.get("YT_DATA_DIR",os.path.join(REPO,"data","subscriptions")),help="folder with the input files (default: $YT_DATA_DIR or data/subscriptions)")
ap.add_argument("--out",default=os.path.join(REPO,"out","subs_plan.json"),help="plan file to write (default: out/subs_plan.json)")
args=ap.parse_args()
D=os.path.expanduser(args.data_dir)
full=json.load(open(os.path.join(D,"feed_channels.json")))["entries"]
tech={x["id"]:x for x in json.load(open(os.path.join(D,"tech_subs.json")))}
cat={}
for f in sorted(glob.glob(os.path.join(D,"nontech_*.out.json"))): cat.update(json.load(open(f)))
ROOT="YouTube subscriptions"
GROUP={ # non-tech category -> top group
 "Travel and places":"Hobbies and outdoors","Hiking and camping":"Hobbies and outdoors","Cycling":"Hobbies and outdoors","Sports":"Hobbies and outdoors","Fitness":"Hobbies and outdoors","Photography and filmmaking":"Hobbies and outdoors","Cars and vehicles":"Hobbies and outdoors",
 "DIY, home and tools":"Making and gadgets","Making, electronics and 3D printing":"Making and gadgets","Gadgets and tech reviews":"Making and gadgets","Tech industry and news":"Making and gadgets",
 "Science and engineering":"Science and knowledge","Math":"Science and knowledge","History and geography":"Science and knowledge","Language and linguistics":"Science and knowledge","Self-improvement and learning":"Science and knowledge","Psychology":"Science and knowledge",
 "Health and medicine":"Life and food","Cooking and food":"Life and food","Home and garden":"Life and food","Business and economics":"Life and food",
 "News and politics":"News and places","Local and regional":"News and places",
 "Comedy":"Entertainment","Movies, TV and video essays":"Entertainment","Music":"Entertainment","Gaming":"Entertainment","Art and design":"Entertainment","Other":"Other"}
TIER={"A":"1. Excellent","B":"2. Good","C":"3. Other"}
plan=[];miss=0
for e in full:
    i=e["channel_id"]; url="https://www.youtube.com/channel/"+i; title=e["title"].strip()
    if i in tech:
        t=tech[i]; path=[ROOT,"Tech and learning",t["category"],TIER[t["tier"]]]
    else:
        c=cat.get(i)
        if not c: miss+=1; c="Other"
        g=GROUP.get(c,"Other"); path=[ROOT,g] if g=="Other" else [ROOT,g,c]
    plan.append({"path":path,"title":title,"url":url})
plan.sort(key=lambda o:(o["path"],o["title"].lower()))
OUT=os.path.expanduser(args.out); os.makedirs(os.path.dirname(os.path.abspath(OUT)),exist_ok=True)
json.dump(plan,open(OUT,"w"),indent=0)
from collections import Counter
for k,v in sorted(Counter(" / ".join(o["path"][1:3]) for o in plan).items()): print(v,k)
print("total",len(plan),"uncategorized",miss)
