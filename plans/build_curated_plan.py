import json,os,re,sys
sys.path.insert(0,os.path.expanduser("~/.assistant/resources/channels")); from yt import get
R=os.path.expanduser("~/.assistant/resources/")
NOTE=os.path.expanduser("~/notes/Learning channels and playlists.md")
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
for line in open(NOTE):
    if line.startswith("## "):
        sec=next((v for k,v in NOTESEC.items() if line[3:].startswith(k)),None); continue
    m=re.match(r"- \*\*\[(.+?)\]\((https://www\.youtube\.com/[^)]+)\)\*\*",line)
    if m and sec:
        t,u=m.groups(); a=sec
        if sec=="dist" and re.search("Database|CMU|Hussein",t): a="db"
        if t.startswith(("GPU MODE","Umar Jamil")): a="GPU and AI infra"
        if t.startswith("Dwarkesh"): a="Career growth"
        items.append((F[a],t+(" (YouTube channel)" if "/channel/" in u else " (playlist)"),u))
I={x["id"]:x for x in json.load(open(R+"youtube/saved_and_wl.json"))}
link=lambda it:("https://www.youtube.com/playlist?list=" if it["kind"]=="saved playlist" else "https://www.youtube.com/watch?v=")+it["yt_id"]
for o in json.load(open(R+"youtube/saved_and_wl.out.json")):
    if o["tier"] in "AB" and o["plan"] in F:
        it=I[o["id"]]; items.append((F[o["plan"]],f"{it['title']} ({it['channel']})",link(it)))
# channels_to_follow: resolve channel ids from example ids
have={u for _,_,u in items}
for c in json.load(open(R+"youtube/channels_to_follow.json")):
    if c["channel"]=="Alberta Tech" or c["area"] not in F: continue
    y=c["example_yt_id"]
    r=get("playlists",part="snippet",id=y) if len(y)>11 else get("videos",part="snippet",id=y)
    if not r.get("items"): print("unresolved",c["channel"]); continue
    u="https://www.youtube.com/channel/"+r["items"][0]["snippet"]["channelId"]
    if u in have: continue
    items.append((F[c["area"]],c["channel"]+" (YouTube channel)",u)); have.add(u)
# dedupe vs existing bookmarks and within
b=json.load(open(os.path.expanduser("~/Library/Application Support/Google/Chrome/Default/Bookmarks")))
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
json.dump(plan,open(os.path.expanduser("~/.assistant/resources/bookmarks_yt/plan.json"),"w"),indent=1)
from collections import Counter
for k,v in sorted(Counter("/".join(p["path"][:-1]) for p in plan).items()): print(v,k)
print("total",len(plan),"already bookmarked/dup skipped",dup)
