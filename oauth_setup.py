"""One-time Google OAuth setup. Run this on your Windows PC.

1. Download an OAuth Client ID of type Desktop app from Google Cloud Console.
2. Save the downloaded file as client_secret.json beside this script.
3. Run: python oauth_setup.py
Keep client_secret.json and token.json private. Never commit them or paste them into chat.
"""
from pathlib import Path
from google_auth_oauthlib.flow import InstalledAppFlow

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.force-ssl",
]
CLIENT_FILE = Path("client_secret.json")
TOKEN_FILE = Path("token.json")


def main():
    if not CLIENT_FILE.exists():
        raise SystemExit(
            "Missing client_secret.json. Download a Desktop app OAuth client from "
            "Google Cloud Console and place the file next to oauth_setup.py."
        )
    flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT_FILE), SCOPES)
    creds = flow.run_local_server(port=0, access_type="offline", prompt="consent")
    TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")
    print("OAuth saved to token.json. Do not commit or share this file.")
    print("Next, run: python main.py whoami")


if __name__ == "__main__":
    main()
