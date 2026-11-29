"""One-time YouTube OAuth setup. Place client_secret.json beside this file, then run python oauth_setup.py."""
from pathlib import Path
from google_auth_oauthlib.flow import InstalledAppFlow
SCOPES=["https://www.googleapis.com/auth/youtube.upload","https://www.googleapis.com/auth/youtube.force-ssl"]
def main():
    client=Path("client_secret.json")
    if not client.exists(): raise SystemExit("Missing client_secret.json. Download a Desktop OAuth client from Google Cloud Console.")
    flow=InstalledAppFlow.from_client_secrets_file(str(client),SCOPES)
    credentials=flow.run_local_server(port=0,access_type="offline",prompt="consent")
    Path("token.json").write_text(credentials.to_json(),encoding="utf-8")
    print("Add complete token.json contents to GitHub secret YOUTUBE_TOKEN_JSON.")
    print("Next run: python main.py whoami")
if __name__=="__main__": main()
