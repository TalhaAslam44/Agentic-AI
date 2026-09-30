"""Publish an approved LinkedIn draft via the official LinkedIn API.

Usage:
    python linkedin-posts/post_to_linkedin.py <draft.md>            # preview only
    python linkedin-posts/post_to_linkedin.py <draft.md> --publish  # actually post
    python linkedin-posts/post_to_linkedin.py --check               # verify token works

Reads LINKEDIN_ACCESS_TOKEN from the environment or from the repo-root .env file.
The token needs the scopes: openid, profile, w_member_social.
"""

import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
API = "https://api.linkedin.com/v2"


def load_token():
    token = os.environ.get("LINKEDIN_ACCESS_TOKEN")
    env_file = REPO_ROOT / ".env"
    if not token and env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            key, _, value = line.partition("=")
            if key.strip() == "LINKEDIN_ACCESS_TOKEN":
                token = value.strip().strip('"').strip("'")
    if not token:
        sys.exit("No LINKEDIN_ACCESS_TOKEN found in environment or .env")
    return token


def api_request(method, url, token, body=None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Authorization", f"Bearer {token}")
    req.add_header("X-Restli-Protocol-Version", "2.0.0")
    if data:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, dict(resp.headers), json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace")
        if e.code == 401:
            sys.exit(f"401 Unauthorized: token is invalid or expired (tokens last 60 days). {detail}")
        sys.exit(f"LinkedIn API error {e.code}: {detail}")


def get_person_urn(token):
    _, _, info = api_request("GET", f"{API}/userinfo", token)
    return f"urn:li:person:{info['sub']}", info.get("name", "")


def parse_draft(path):
    text = path.read_text(encoding="utf-8")
    match = re.match(r"^---\n(.*?)\n---\n(.*)$", text, re.S)
    if not match:
        sys.exit("Draft is missing its front matter block")
    front, body = match.groups()
    # The post text ends at the "---\nSources:" separator.
    body = re.split(r"\n---\s*\nSources:", body, maxsplit=1)[0].strip()
    return front, body


def mark_posted(path, post_urn):
    text = path.read_text(encoding="utf-8")
    url = f"https://www.linkedin.com/feed/update/{post_urn}/"
    text = text.replace("status: draft", f"status: posted\nposted_url: {url}", 1)
    path.write_text(text, encoding="utf-8")
    return url


def main():
    sys.stdout.reconfigure(encoding="utf-8")  # Windows consoles default to cp1252
    args = sys.argv[1:]
    token = load_token()

    if "--check" in args:
        urn, name = get_person_urn(token)
        print(f"Token OK. Posting as: {name} ({urn})")
        return

    if not args:
        sys.exit(__doc__)
    path = Path(args[0]).resolve()
    front, body = parse_draft(path)

    if "status: posted" in front:
        sys.exit("This draft is already marked as posted. Refusing to post it twice.")

    print("----- POST PREVIEW -----")
    print(body)
    print(f"----- {len(body)} characters -----")

    if "--publish" not in args:
        print("Preview only. Re-run with --publish to post.")
        return

    urn, name = get_person_urn(token)
    payload = {
        "author": urn,
        "lifecycleState": "PUBLISHED",
        "specificContent": {
            "com.linkedin.ugc.ShareContent": {
                "shareCommentary": {"text": body},
                "shareMediaCategory": "NONE",
            }
        },
        "visibility": {"com.linkedin.ugc.MemberNetworkVisibility": "PUBLIC"},
    }
    _, headers, resp = api_request("POST", f"{API}/ugcPosts", token, payload)
    post_urn = resp.get("id") or headers.get("X-RestLi-Id") or headers.get("x-restli-id")
    url = mark_posted(path, post_urn)
    print(f"Posted as {name}: {url}")


if __name__ == "__main__":
    main()
