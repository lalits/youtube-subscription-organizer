import json, os, urllib.request, urllib.parse
# Same environment variables as auth/youtube_reauth.py. Importing this module refreshes the access token (one network call).
S=os.path.expanduser(os.environ.get("YT_SECRETS_DIR","~/.config/youtube-subscription-organizer"))
TOKEN_FILE=os.environ.get("YT_TOKEN_FILE",os.path.join(S,"token_youtube.json")); CLIENT_FILE=os.environ.get("YT_CLIENT_FILE",os.path.join(S,"client_secret.json"))
tok=json.load(open(TOKEN_FILE)); c=json.load(open(CLIENT_FILE))["installed"]
AT=json.load(urllib.request.urlopen(urllib.request.Request("https://oauth2.googleapis.com/token",data=urllib.parse.urlencode({"client_id":c["client_id"],"client_secret":c["client_secret"],"refresh_token":tok["refresh_token"],"grant_type":"refresh_token"}).encode())))["access_token"]
def get(path,**q): return json.load(urllib.request.urlopen(urllib.request.Request("https://www.googleapis.com/youtube/v3/"+path+"?"+urllib.parse.urlencode(q),headers={"Authorization":"Bearer "+AT})))
