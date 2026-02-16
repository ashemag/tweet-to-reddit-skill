# Tweet to Reddit Skill

Open-source skill pack for Codex and Claude Code that:

1. Accepts a tweet/X URL.
2. Fetches the tweet content.
3. Finds relevant subreddits.
4. Proposes a Reddit post (title + body).
5. Optionally posts it via your Reddit OAuth credentials.

## What is included

- `skills/tweet-to-reddit-crosspost/SKILL.md` - Codex skill instructions.
- `skills/tweet-to-reddit-crosspost/agents/openai.yaml` - Codex UI metadata.
- `skills/tweet-to-reddit-crosspost/scripts/oauth_setup.py` - Reddit OAuth bootstrap.
- `skills/tweet-to-reddit-crosspost/scripts/tweet_to_reddit.py` - Main workflow script.
- `.claude/commands/tweet-to-reddit.md` - Claude Code slash-command style guide.

## Quick start

### 1) Create a Reddit app

Create a script app at: `https://www.reddit.com/prefs/apps`

- Name: anything
- Type: `script`
- Redirect URI: `http://localhost:8080/callback`

Collect:

- `client_id`
- `client_secret`

### 2) Generate and save OAuth tokens

```bash
python3 "skills/tweet-to-reddit-crosspost/scripts/oauth_setup.py" \
  --client-id "<CLIENT_ID>" \
  --client-secret "<CLIENT_SECRET>" \
  --redirect-uri "http://localhost:8080/callback"
```

This stores credentials in:

- `~/.config/tweet-to-reddit-skill/reddit_credentials.json`

### 3) Dry run (proposal only)

```bash
python3 "skills/tweet-to-reddit-crosspost/scripts/tweet_to_reddit.py" \
  --tweet-url "https://x.com/<user>/status/<id>"
```

### 4) Post for real

```bash
python3 "skills/tweet-to-reddit-crosspost/scripts/tweet_to_reddit.py" \
  --tweet-url "https://x.com/<user>/status/<id>" \
  --post \
  --yes-post
```

Optional flags:

- `--subreddit "someSubreddit"` to force target subreddit
- `--text-override "tweet text"` for private/deleted tweets or parser fallback

## Install as a Codex skill

Copy `skills/tweet-to-reddit-crosspost` into your Codex skills directory.

## Use with Claude Code

Copy `.claude/commands/tweet-to-reddit.md` into your project `.claude/commands/` folder, and keep the script paths available in the same repo.

## Safety notes

- Respect each subreddit rules before posting.
- Keep `--post` opt-in only.
- This tool does not bypass moderation or anti-spam controls.
