# Flight search alerts

Searches Google Flights (through SerpApi) on a schedule for flights that match
`config.yaml`, and emails you when it finds matches. After the first email it
only emails again when a flight is cheaper than the best one it already sent.

## Setup

1. **Edit `config.yaml`** with your route, dates, budget, stops and layover limits.
2. **Make a Gmail app password**: Google Account → Security → 2-Step Verification
   (must be on) → App passwords. Create one called "flight search".
3. **Add secrets to the GitHub repo**: Settings → Secrets and variables → Actions →
   New repository secret:
   - `SERPAPI_KEY` – your SerpApi key
   - `GMAIL_ADDRESS` – the Gmail address that sends the alert
   - `GMAIL_APP_PASSWORD` – the app password from step 2
   - `ALERT_TO` – (optional) where to send alerts, if not the address in config.yaml
4. **Test it**: Actions tab → "Flight search" → Run workflow.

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
