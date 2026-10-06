import json, os, urllib.request, urllib.parse
S=os.path.expanduser("~/.assistant/secrets/")
tok=json.load(open(S+"google_oauth_token_youtube.json")); c=json.load(open(S+"google_oauth_client_personal.json"))["installed"]
AT=json.load(urllib.request.urlopen(urllib.request.Request("https://oauth2.googleapis.com/token",data=urllib.parse.urlencode({"client_id":c["client_id"],"client_secret":c["client_secret"],"refresh_token":tok["refresh_token"],"grant_type":"refresh_token"}).encode())))["access_token"]
def get(path,**q): return json.load(urllib.request.urlopen(urllib.request.Request("https://www.googleapis.com/youtube/v3/"+path+"?"+urllib.parse.urlencode(q),headers={"Authorization":"Bearer "+AT})))
