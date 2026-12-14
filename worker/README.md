# Flight search on Cloudflare Workers

Runs on Cloudflare's scheduler (cron trigger) every 2 hours, searches Google
Flights via SerpApi for the criteria in `src/config.js`, and sends new or
cheaper matches to Telegram. What was already sent is stored in Workers KV.

## Deploy (one time, about 5 minutes)

You need Node.js installed and a free Cloudflare account.

```bash
cd worker
npx wrangler login                          # opens the browser to sign in to Cloudflare
npx wrangler secret put SERPAPI_KEY         # paste your SerpApi key
npx wrangler secret put TELEGRAM_BOT_TOKEN  # paste the token from @BotFather
npx wrangler secret put TELEGRAM_CHAT_ID    # paste your chat id
npx wrangler secret put RUN_TOKEN           # any password you make up, for manual runs
npx wrangler deploy
```

## Test it now

- `https://flight-search.<your-subdomain>.workers.dev/test?token=<RUN_TOKEN>`
  sends a test message to Telegram.
- `https://flight-search.<your-subdomain>.workers.dev/run?token=<RUN_TOKEN>`
  runs one search now and shows what it did. Live logs:
`npx wrangler tail`.

## Change criteria or frequency

- Criteria: edit `src/config.js`, then `npx wrangler deploy`.
- Frequency: `crons` in `wrangler.toml` and `schedule.searchesPerRun` in
  `src/config.js`. Keep runs/day x searchesPerRun x 30 under your SerpApi plan
  (free = 250/month).
- To stop: `npx wrangler delete`, or it stops by itself after `stopAfter`.
