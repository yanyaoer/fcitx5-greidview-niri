#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = ["google-auth-oauthlib>=1.2,<2", "requests>=2.32,<3"]
# ///
"""Authorize Drive on a desktop or through an SSH loopback port forward."""
import argparse
import json
import os
from pathlib import Path
import sys

from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import AuthorizedSession


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("client", type=Path, help="Google OAuth Desktop client JSON")
    parser.add_argument("--output", type=Path, default=Path.home()/".config/hl/drive.json")
    args = parser.parse_args()
    output = args.output.resolve()
    if output.exists() or Path(__file__).resolve().parents[1] in output.parents:
        parser.error("Choose a new file outside this repository")
    if args.client.stat().st_mode & 0o077:
        parser.error("Set client JSON permissions to 600")
    app = json.loads(args.client.read_text())["installed"]
    if (app["auth_uri"] != "https://accounts.google.com/o/oauth2/auth" or
            app["token_uri"] != "https://oauth2.googleapis.com/token"):
        parser.error("Expected a Google Desktop OAuth client")
    output.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    flow = InstalledAppFlow.from_client_config({"installed": app},
        ["https://www.googleapis.com/auth/drive.file"], autogenerate_code_verifier=True)
    creds = flow.run_local_server(host="127.0.0.1", port=8987, open_browser=False,
        prompt="consent", access_type="offline", timeout_seconds=300,
        success_message="Authorization received. Return to the terminal.")
    if not creds.refresh_token:
        sys.exit("No offline authorization received")
    with AuthorizedSession(creds) as session:
        result = session.post("https://www.googleapis.com/drive/v3/files",
            json={"name":"HL Linux R4 daily totals","mimeType":"application/vnd.google-apps.folder"},
            params={"fields":"id"}, timeout=30, allow_redirects=False)
        if result.status_code != 200:
            sys.exit(f"Drive folder creation failed (HTTP {result.status_code})")
        folder = result.json()["id"]
    with output.open("x") as stream:
        json.dump(dict(CLIENT_ID=app["client_id"],CLIENT_SECRET=app["client_secret"],
                       REFRESH_TOKEN=creds.refresh_token,FOLDER_ID=folder),stream)
    print("Drive authorized. Private configuration saved to",output)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        sys.exit(f"Drive setup failed ({type(error).__name__}). Check OAuth settings and port forwarding.")
