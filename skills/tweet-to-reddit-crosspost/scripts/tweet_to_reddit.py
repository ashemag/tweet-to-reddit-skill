#!/usr/bin/env python3
"""
Convert a tweet URL into subreddit recommendations and a Reddit post proposal.
Optionally post to Reddit after explicit confirmation flags.
"""

from __future__ import annotations

import argparse
import base64
import json
import math
import re
import textwrap
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any


CONFIG_DIR = Path.home() / ".config" / "tweet-to-reddit-skill"
CREDS_FILE = CONFIG_DIR / "reddit_credentials.json"

STOPWORDS = {
    "the",
    "a",
    "an",
    "and",
    "or",
    "to",
    "for",
    "of",
    "in",
    "on",
    "is",
    "are",
    "with",
    "this",
    "that",
    "it",
    "be",
    "as",
    "at",
    "from",
    "by",
    "we",
    "you",
    "i",
    "our",
    "your",
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Find relevant subreddits from a tweet and propose/post to Reddit."
    )
    parser.add_argument("--tweet-url", required=True, help="Tweet/X status URL")
    parser.add_argument(
        "--text-override",
        help="Manual tweet text if auto-fetch fails or tweet is private/deleted",
    )
    parser.add_argument(
        "--subreddit",
        help="Force a specific subreddit instead of auto-selecting top recommendation",
    )
    parser.add_argument(
        "--post",
        action="store_true",
        help="Actually submit to Reddit (default behavior is dry-run proposal only)",
    )
    parser.add_argument(
        "--yes-post",
        action="store_true",
        help="Required safety flag together with --post",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=8,
        help="Max subreddit recommendations to show (default: 8)",
    )
    return parser.parse_args()


def read_json_url(url: str, headers: dict[str, str] | None = None) -> dict[str, Any]:
    req = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def post_form_url(
    url: str,
    data: dict[str, str],
    headers: dict[str, str],
) -> dict[str, Any]:
    body = urllib.parse.urlencode(data).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def extract_tweet_id(tweet_url: str) -> str | None:
    match = re.search(r"/status/(\d+)", tweet_url)
    return match.group(1) if match else None


def fetch_tweet_text(tweet_url: str) -> str:
    tweet_id = extract_tweet_id(tweet_url)
    if not tweet_id:
        raise ValueError("Could not parse tweet ID from URL.")

    # Best-effort public endpoint (no X API key).
    fx_url = f"https://api.fxtwitter.com/status/{tweet_id}"
    try:
        payload = read_json_url(fx_url, headers={"User-Agent": "tweet-to-reddit-skill/0.1"})
        text = (
            payload.get("tweet", {}).get("text")
            or payload.get("text")
            or payload.get("tweetText")
        )
        if text:
            return normalize_text(text)
    except Exception:
        pass

    # Fallback to oEmbed endpoint.
    oembed_url = "https://publish.twitter.com/oembed?" + urllib.parse.urlencode({"url": tweet_url})
    try:
        payload = read_json_url(oembed_url, headers={"User-Agent": "tweet-to-reddit-skill/0.1"})
        html = payload.get("html", "")
        text = re.sub(r"<[^>]+>", " ", html)
        text = urllib.parse.unquote(text)
        text = normalize_text(text)
        if text:
            return text
    except Exception:
        pass

    raise RuntimeError("Unable to fetch tweet text automatically.")


def normalize_text(text: str) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    return text


def tokenize(text: str) -> list[str]:
    words = re.findall(r"[a-zA-Z][a-zA-Z0-9\-]{2,}", text.lower())
    return [w for w in words if w not in STOPWORDS]


def top_keywords(text: str, limit: int = 8) -> list[str]:
    counts: dict[str, int] = {}
    for token in tokenize(text):
        counts[token] = counts.get(token, 0) + 1
    return [k for k, _ in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:limit]]


def read_credentials() -> dict[str, str]:
    if not CREDS_FILE.exists():
        raise FileNotFoundError(
            f"Credentials not found at {CREDS_FILE}. Run oauth_setup.py first."
        )
    data = json.loads(CREDS_FILE.read_text(encoding="utf-8"))
    required = ["client_id", "client_secret", "refresh_token", "user_agent"]
    missing = [k for k in required if not data.get(k)]
    if missing:
        raise ValueError(f"Missing keys in credentials file: {', '.join(missing)}")
    return data


def get_access_token(creds: dict[str, str]) -> str:
    basic = base64.b64encode(
        f"{creds['client_id']}:{creds['client_secret']}".encode("utf-8")
    ).decode("utf-8")
    payload = {
        "grant_type": "refresh_token",
        "refresh_token": creds["refresh_token"],
    }
    data = post_form_url(
        "https://www.reddit.com/api/v1/access_token",
        payload,
        headers={
            "Authorization": f"Basic {basic}",
            "User-Agent": creds["user_agent"],
            "Content-Type": "application/x-www-form-urlencoded",
        },
    )
    token = data.get("access_token")
    if not token:
        raise RuntimeError("Failed to obtain Reddit access token.")
    return token


def reddit_get(path: str, token: str, user_agent: str, params: dict[str, str]) -> dict[str, Any]:
    url = "https://oauth.reddit.com" + path + "?" + urllib.parse.urlencode(params)
    return read_json_url(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "User-Agent": user_agent,
        },
    )


def reddit_post(
    path: str,
    token: str,
    user_agent: str,
    data: dict[str, str],
) -> dict[str, Any]:
    return post_form_url(
        "https://oauth.reddit.com" + path,
        data,
        headers={
            "Authorization": f"Bearer {token}",
            "User-Agent": user_agent,
            "Content-Type": "application/x-www-form-urlencoded",
        },
    )


def discover_subreddits(
    tweet_text: str,
    token: str,
    user_agent: str,
    limit: int,
) -> list[dict[str, Any]]:
    keywords = top_keywords(tweet_text)
    if not keywords:
        keywords = ["technology"]
    query = " ".join(keywords[:4])
    payload = reddit_get(
        "/subreddits/search",
        token,
        user_agent,
        params={"q": query, "limit": str(max(limit * 3, 20)), "include_over_18": "off"},
    )
    children = payload.get("data", {}).get("children", [])
    recs = []
    for child in children:
        data = child.get("data", {})
        name = data.get("display_name")
        title = data.get("title", "")
        desc = data.get("public_description", "")
        if not name:
            continue
        searchable = f"{name} {title} {desc}".lower()
        overlap = sum(1 for kw in keywords if kw in searchable)
        subscribers = int(data.get("subscribers") or 0)
        active = int(data.get("active_user_count") or 0)
        score = overlap * 3 + math.log10(subscribers + 1) + min(active / 5000.0, 2.0)
        recs.append(
            {
                "name": name,
                "title": title,
                "description": desc,
                "subscribers": subscribers,
                "active_user_count": active,
                "score": round(score, 3),
                "keyword_overlap": overlap,
            }
        )

    recs.sort(key=lambda x: (x["score"], x["subscribers"]), reverse=True)
    # Deduplicate by subreddit name while preserving order.
    seen = set()
    unique: list[dict[str, Any]] = []
    for r in recs:
        if r["name"] in seen:
            continue
        seen.add(r["name"])
        unique.append(r)
    return unique[:limit]


def make_proposal(tweet_text: str, tweet_url: str) -> dict[str, str]:
    flat = normalize_text(tweet_text)
    short = flat[:250].rstrip()
    if len(flat) > 250:
        short += "..."

    title = short
    body = textwrap.dedent(
        f"""\
        Sharing an interesting take from X:

        "{flat}"

        Source: {tweet_url}

        What do you think?
        """
    ).strip()
    return {"title": title, "body": body}


def print_plan(
    tweet_text: str,
    recs: list[dict[str, Any]],
    proposal: dict[str, str],
    selected_subreddit: str,
) -> None:
    print("\nTweet text:")
    print(f"- {tweet_text}\n")
    print("Recommended subreddits:")
    if not recs:
        print("- (none found)")
    for i, r in enumerate(recs, start=1):
        print(
            f"{i}. r/{r['name']} | score={r['score']} | subs={r['subscribers']} | "
            f"active={r['active_user_count']}"
        )
        if r["title"]:
            print(f"   {r['title']}")

    print("\nSelected subreddit:")
    print(f"- r/{selected_subreddit}")
    print("\nProposed title:")
    print(proposal["title"])
    print("\nProposed body:\n")
    print(proposal["body"])
    print()


def submit_post(
    *,
    subreddit: str,
    proposal: dict[str, str],
    token: str,
    user_agent: str,
) -> str:
    payload = {
        "api_type": "json",
        "kind": "self",
        "sr": subreddit,
        "title": proposal["title"],
        "text": proposal["body"],
        "resubmit": "true",
    }
    result = reddit_post("/api/submit", token, user_agent, payload)
    errors = result.get("json", {}).get("errors", [])
    if errors:
        raise RuntimeError(f"Reddit rejected submit request: {errors}")
    url = result.get("json", {}).get("data", {}).get("url")
    if not url:
        raise RuntimeError("Submit response did not include post URL.")
    return url


def main() -> int:
    args = parse_args()
    creds = read_credentials()
    token = get_access_token(creds)

    tweet_text = args.text_override or fetch_tweet_text(args.tweet_url)
    recs = discover_subreddits(tweet_text, token, creds["user_agent"], limit=args.limit)
    selected = args.subreddit or (recs[0]["name"] if recs else "")
    if not selected:
        raise RuntimeError(
            "No subreddit recommendations found. Re-run with --subreddit to choose manually."
        )

    proposal = make_proposal(tweet_text, args.tweet_url)
    print_plan(tweet_text, recs, proposal, selected)

    if not args.post:
        print("Dry-run only. Add --post --yes-post to publish.")
        return 0

    if args.post and not args.yes_post:
        raise RuntimeError("Safety check failed: use --yes-post together with --post.")

    post_url = submit_post(
        subreddit=selected,
        proposal=proposal,
        token=token,
        user_agent=creds["user_agent"],
    )
    print("Posted successfully:")
    print(post_url)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
