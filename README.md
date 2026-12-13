# Flight search alerts

**The live version runs on Cloudflare Workers: see [`worker/README.md`](worker/README.md).**

The Python script below is the same search, for running by hand on your own computer.


Searches Google Flights (through SerpApi) on a schedule for flights that match
`config.yaml`, and sends you a Telegram message when it finds matches. After the
first message it only messages again when a flight is cheaper than the best one
it already sent. (Email via Gmail is also supported: set `alerts.method: email`.)

## Setup

1. **Edit `config.yaml`** with your route, dates, budget, stops and layover limits.
2. **Make a Telegram bot**: in Telegram, message `@BotFather`, send `/newbot`,
   pick a name, and copy the token it gives you. Then open your new bot and press
   **Start** (send it any message).
3. **Find your chat id**: open
   `https://api.telegram.org/bot<YOUR_TOKEN>/getUpdates` in a browser and copy the
   number after `"chat":{"id":`.
4. **Add secrets to the GitHub repo**: Settings → Secrets and variables → Actions →
   New repository secret:
   - `SERPAPI_KEY` – your SerpApi key
   - `TELEGRAM_BOT_TOKEN` – the token from step 2
   - `TELEGRAM_CHAT_ID` – the number from step 3
5. **Test it**: Actions tab → "Flight search" → Run workflow.

It then runs every 8 hours until `schedule.stop_after`. To stop early, disable the
workflow in the Actions tab.

## Run on your own computer

```
pip install -r requirements.txt
export SERPAPI_KEY=...            # Windows: set SERPAPI_KEY=...
python flight_search.py --dry-run # prints matches, sends nothing
```

## Notes

- Round-trip prices are the total for both directions; the email shows the outbound flight times.
- `state.json` remembers what was already emailed. Delete it to start fresh.
