# Daily Market Digest — Setup

## 1. Install dependencies

```bash
pip install requests yfinance feedparser resend anthropic --break-system-packages
```

## 2. Get a Resend API key

1. Sign up free at https://resend.com
2. In the dashboard, create an API key (Settings → API Keys)
3. For testing, you can send from `onboarding@resend.dev` to **your own
   verified email address** with zero extra setup. To send to any address
   from your own domain (e.g. `digest@yourdomain.com`), verify a domain
   in the Resend dashboard first — takes about 10 minutes with DNS records.

## 3. Set your environment variables

Add these to your shell profile (`~/.zshrc`, `~/.bashrc`) or set them
in whatever scheduler you use:

```bash
export RESEND_API_KEY="re_your_key_here"
export DIGEST_FROM_EMAIL="onboarding@resend.dev"   # or your verified sender
export DIGEST_TO_EMAIL="you@example.com"
export ANTHROPIC_API_KEY="sk-ant-your-key-here"    # optional — see below
```

### About the ANTHROPIC_API_KEY (the "why did it move" step)

When an asset moves more than the threshold (3% by default), the script
calls the Claude API to write a one-line explanation grounded in the
headlines it already pulled. This is genuinely the "agent" part — it's
using judgment (only explain when something's notable) and reasoning
over data it gathered itself, rather than just reporting numbers.

- Get a key at https://console.anthropic.com (Settings → API Keys)
- If you skip this, the script still works fine — it just sends the
  digest without the "why" line, and headlines still show up.
- This step only fires for movers, so on a quiet day you'll make zero
  LLM calls and pay nothing.

## 4. Test it manually

```bash
python3 daily_digest.py
```

You should see progress printed to the terminal and get an email within
a few seconds.

## 5. Schedule it to run daily

### Option A: cron (Mac/Linux, runs from your own machine)

```bash
crontab -e
```

Add a line to run it every day at 8am:

```
0 8 * * * /usr/bin/python3 /full/path/to/daily_digest.py >> /tmp/digest.log 2>&1
```

Note: your machine needs to be on at 8am for this to fire.

### Option B: GitHub Actions (free, runs in the cloud, no machine needed)

1. Push `daily_digest.py` to a (private is fine) GitHub repo
2. Add `RESEND_API_KEY`, `DIGEST_FROM_EMAIL`, `DIGEST_TO_EMAIL` as repo
   secrets (Settings → Secrets and variables → Actions)
3. Add this workflow file at `.github/workflows/digest.yml`:

```yaml
name: Daily Market Digest
on:
  schedule:
    - cron: "0 13 * * *"  # 8am ET — adjust for your timezone (UTC)
  workflow_dispatch: {}     # lets you trigger it manually from the Actions tab

jobs:
  send-digest:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.11"
      - run: pip install requests yfinance feedparser resend anthropic
      - run: python3 daily_digest.py
        env:
          RESEND_API_KEY: ${{ secrets.RESEND_API_KEY }}
          DIGEST_FROM_EMAIL: ${{ secrets.DIGEST_FROM_EMAIL }}
          DIGEST_TO_EMAIL: ${{ secrets.DIGEST_TO_EMAIL }}
          ANTHROPIC_API_KEY: ${{ secrets.ANTHROPIC_API_KEY }}
```

This is the more "agent-in-production" way to run it — no server to
maintain, runs on Anthropic^H^H^H GitHub's infrastructure for free, and
you get a run history/log in the Actions tab.

## Notes on the data sources

- **CoinGecko** (crypto prices): free public API, no key required, rate
  limited but generous enough for a daily job.
- **Yahoo Finance via yfinance** (stock prices): unofficial but widely
  used and free. If it ever breaks (Yahoo occasionally changes things),
  swapping in Alpha Vantage or Finnhub (both have free tiers) is a
  ~20-line change in `get_stock_prices()`.
- **Google News RSS** (headlines): free, no key, no rate limit issues
  for this volume. Headlines are pulled by a simple text search per
  asset, so occasionally you'll get a loosely related result — that's
  the tradeoff for a zero-setup news source.

## How the threshold logic works

- Every asset's price still gets fetched every run.
- If **nothing** moved more than `MOVE_THRESHOLD_PCT` (5% by default,
  set near the top of the script), no email gets sent at all — you'll
  just see a log line saying so.
- If **something** did move, you get the full digest (all assets), with
  the mover(s) highlighted and a one-line "why" underneath, generated
  from the headlines the script already pulled for that asset.
- Change the threshold by editing `MOVE_THRESHOLD_PCT` at the top of
  `daily_digest.py`. Set it to `0` to always send, with a "why" line
  attempted for every asset that has headlines.

## Extending this later

- Add more tickers by editing `CRYPTO_IDS` / `STOCK_TICKERS` at the top
  of the script.
- Different thresholds per asset (e.g. 2% for stocks, 5% for volatile
  crypto) — swap `MOVE_THRESHOLD_PCT` for a per-ticker dict.
- Swap the email for a Slack message using a webhook instead of Resend.
- Have the LLM step also flag when a big move has *no* headline
  explanation at all — that's often the more interesting signal.
