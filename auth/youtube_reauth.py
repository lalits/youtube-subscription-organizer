#!/usr/bin/env python3
"""Separate read-only YouTube consent for the personal Google account (cannot be combined with drive.file).

Paths and port come from the environment (see README):
  YT_SECRETS_DIR  folder holding the OAuth files (default ~/.config/youtube-subscription-organizer)
  YT_CLIENT_FILE  OAuth client JSON, "Desktop app" type (default $YT_SECRETS_DIR/client_secret.json)
  YT_TOKEN_FILE   where the token is written (default $YT_SECRETS_DIR/token_youtube.json)
  YT_OAUTH_PORT   local redirect port (default 8918)
  YT_LOGIN_HINT   optional account email to preselect on the consent screen
"""
import json, os, urllib.request, urllib.parse, http.server, sys, time

SECRETS = os.path.expanduser(os.environ.get('YT_SECRETS_DIR', '~/.config/youtube-subscription-organizer'))
TOKEN_FILE = os.environ.get('YT_TOKEN_FILE', f'{SECRETS}/token_youtube.json')
CLIENT_FILE = os.environ.get('YT_CLIENT_FILE', f'{SECRETS}/client_secret.json')
PORT = int(os.environ.get('YT_OAUTH_PORT', '8918'))

client = json.load(open(CLIENT_FILE))['installed']

# YouTube uses its own token (youtube_reauth.py): Google refuses youtube.readonly together with drive.file
SCOPES = 'https://www.googleapis.com/auth/youtube.readonly'

redirect_uri = f'http://localhost:{PORT}'
params = {
    'client_id': client['client_id'],
    'redirect_uri': redirect_uri,
    'response_type': 'code',
    'scope': SCOPES,
    'access_type': 'offline',
    'prompt': 'consent',
}
if os.environ.get('YT_LOGIN_HINT'):
    params['login_hint'] = os.environ['YT_LOGIN_HINT']
auth_url = 'https://accounts.google.com/o/oauth2/auth?' + urllib.parse.urlencode(params)
print('AUTH_URL:', auth_url, flush=True)

code_holder = {}

class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        if 'code' in qs:
            code_holder['code'] = qs['code'][0]
            body = b'<h2>Authorized. You can close this tab.</h2>'
        else:
            body = b'<h2>No code received.</h2>'
        self.send_response(200)
        self.send_header('Content-Type', 'text/html')
        self.end_headers()
        self.wfile.write(body)
    def log_message(self, *a):
        pass

srv = http.server.HTTPServer(('localhost', PORT), Handler)
srv.timeout = 30
start = time.time()
while 'code' not in code_holder and time.time() - start < 1200:
    srv.handle_request()
srv.server_close()

if 'code' not in code_holder:
    print('TIMEOUT: no authorization received within 20 minutes', flush=True)
    sys.exit(1)

data = urllib.parse.urlencode({
    'client_id': client['client_id'],
    'client_secret': client['client_secret'],
    'code': code_holder['code'],
    'grant_type': 'authorization_code',
    'redirect_uri': redirect_uri,
}).encode()
resp = json.load(urllib.request.urlopen(
    urllib.request.Request('https://oauth2.googleapis.com/token', data=data)))
resp['token'] = resp['access_token']
json.dump(resp, open(TOKEN_FILE, 'w'), indent=2)
print('TOKEN SAVED. Scopes:', resp.get('scope', '')[:200], flush=True)
