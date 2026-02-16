# tweet-to-reddit

Turn a tweet/X URL into:

1. Relevant subreddit recommendations
2. A proposed Reddit title/body
3. Optional posting after explicit confirmation

## Inputs

- Tweet URL (required)
- Optional: preferred subreddit
- Optional: text override (if tweet cannot be fetched)

## Workflow

1. Confirm OAuth credentials exist at:
   - `~/.config/tweet-to-reddit-skill/reddit_credentials.json`
2. If missing, guide user to run:
   - `python3 skills/tweet-to-reddit-crosspost/scripts/oauth_setup.py --client-id ... --client-secret ... --redirect-uri http://localhost:8080/callback`
3. Run dry-run proposal:
   - `python3 skills/tweet-to-reddit-crosspost/scripts/tweet_to_reddit.py --tweet-url "<url>"`
4. Show recommendations and the exact proposed title/body.
5. Ask for explicit confirmation before posting.
6. If confirmed, run:
   - `python3 skills/tweet-to-reddit-crosspost/scripts/tweet_to_reddit.py --tweet-url "<url>" --post --yes-post`

## Safety requirements

- Never post automatically.
- Always show a proposal first.
- Respect subreddit rules.
