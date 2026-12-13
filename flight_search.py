"""Search Google Flights (via SerpApi) for flights that match config.yaml
and send new or better matches to Telegram (or email).

Environment variables (set as GitHub secrets):
  SERPAPI_KEY          your SerpApi key
  TELEGRAM_BOT_TOKEN   token from @BotFather
  TELEGRAM_CHAT_ID     your chat id with the bot
Optional, for email instead of Telegram:
  GMAIL_ADDRESS, GMAIL_APP_PASSWORD, ALERT_TO

Run locally without sending anything:  python flight_search.py --dry-run
"""

import argparse
import datetime as dt
import json
import os
import smtplib
import sys
from email.message import EmailMessage
from html import escape
from pathlib import Path
from urllib.parse import quote_plus

import requests
import yaml

HERE = Path(__file__).parent
STATE_FILE = HERE / "state.json"
API_URL = "https://serpapi.com/search.json"

CABINS = {"economy": 1, "premium_economy": 2, "business": 3, "first": 4}
STOPS = {"any": 0, 0: 1, 1: 2, 2: 3}


def load_config(path):
    with open(path) as f:
        return yaml.safe_load(f)


def load_state():
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text())
    return {"next_index": 0, "sent": {}, "best_sent_price": None}


def save_state(state):
    STATE_FILE.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n")


def date_pairs(cfg):
    """All (depart, return) combinations in the window. return is None for one-way."""
    start, end = (dt.date.fromisoformat(d) for d in cfg["trip"]["depart_between"])
    today = dt.date.today()
    lengths = cfg["trip"].get("trip_length_days")
    ret_window = cfg["trip"].get("return_between")
    pairs = []
    day = max(start, today + dt.timedelta(days=1))
    while day <= end:
        if ret_window:
            r0, r1 = (dt.date.fromisoformat(d) for d in ret_window)
            r = max(r0, day)
            while r <= r1:
                pairs.append((day.isoformat(), r.isoformat()))
                r += dt.timedelta(days=1)
        elif lengths:
            for n in range(lengths[0], lengths[1] + 1):
                pairs.append((day.isoformat(), (day + dt.timedelta(days=n)).isoformat()))
        else:
            pairs.append((day.isoformat(), None))
        day += dt.timedelta(days=1)
    return pairs


def build_params(cfg, depart, ret):
    lim, pax, budget = cfg["limits"], cfg["passengers"], cfg["budget"]
    p = {
        "engine": "google_flights",
        "api_key": os.environ["SERPAPI_KEY"],
        "departure_id": cfg["trip"]["from"],
        "arrival_id": cfg["trip"]["to"],
        "outbound_date": depart,
        "type": 1 if ret else 2,
        "travel_class": CABINS[cfg.get("cabin", "economy")],
        "adults": pax.get("adults", 1),
        "children": pax.get("children", 0),
        "infants_in_seat": pax.get("infants_in_seat", 0),
        "infants_on_lap": pax.get("infants_on_lap", 0),
        "bags": pax.get("carry_on_bags", 0),
        "currency": budget.get("currency", "EUR"),
        "max_price": budget["max_price"],
        "stops": STOPS.get(lim.get("max_stops", "any"), 0),
        "hl": "en",
    }
    if ret:
        p["return_date"] = ret
    if lim.get("max_layover_hours"):
        lo = int((lim.get("min_layover_hours") or 0) * 60)
        p["layover_duration"] = f"{lo},{int(lim['max_layover_hours'] * 60)}"
    if lim.get("max_total_travel_hours"):
        p["max_duration"] = int(lim["max_total_travel_hours"] * 60)
    if lim.get("depart_hours"):
        p["outbound_times"] = f"{lim['depart_hours'][0]},{lim['depart_hours'][1]}"
    if lim.get("include_airlines"):
        p["include_airlines"] = ",".join(lim["include_airlines"])
    elif lim.get("exclude_airlines"):
        p["exclude_airlines"] = ",".join(lim["exclude_airlines"])
    return p


def fits(cfg, f):
    """Double-check the API result against the criteria."""
    lim = cfg["limits"]
    if f.get("price") is None or f["price"] > cfg["budget"]["max_price"]:
        return False
    stops = len(f.get("layovers", []))
    if lim.get("max_stops") not in (None, "any") and stops > int(lim["max_stops"]):
        return False
    for lay in f.get("layovers", []):
        if lim.get("max_layover_hours") and lay["duration"] > lim["max_layover_hours"] * 60:
            return False
        if lim.get("min_layover_hours") and lay["duration"] < lim["min_layover_hours"] * 60:
            return False
    if lim.get("max_total_travel_hours") and f.get("total_duration", 0) > lim["max_total_travel_hours"] * 60:
        return False
    return True


def summarize(f, depart, ret, cfg):
    segs = f["flights"]
    key = f"{depart}|{ret}|" + "-".join(s.get("flight_number", "?") for s in segs)
    q = f"Flights from {cfg['trip']['from']} to {cfg['trip']['to']} on {depart}"
    if ret:
        q += f" returning {ret}"
    return {
        "key": key,
        "price": f["price"],
        "depart_date": depart,
        "return_date": ret,
        "departs": segs[0]["departure_airport"]["time"],
        "arrives": segs[-1]["arrival_airport"]["time"],
        "route": " → ".join([segs[0]["departure_airport"]["id"]] + [s["arrival_airport"]["id"] for s in segs]),
        "airlines": ", ".join(dict.fromkeys(s["airline"] for s in segs)),
        "flight_numbers": ", ".join(s.get("flight_number", "") for s in segs),
        "stops": len(f.get("layovers", [])),
        "layovers": [f"{l['id']} {l['duration'] // 60}h{l['duration'] % 60:02d}" for l in f.get("layovers", [])],
        "total_hours": round(f.get("total_duration", 0) / 60, 1),
        "link": "https://www.google.com/travel/flights?q=" + quote_plus(q),
    }


def search(cfg, depart, ret):
    r = requests.get(API_URL, params=build_params(cfg, depart, ret), timeout=90)
    r.raise_for_status()
    data = r.json()
    if data.get("error"):
        # "no results" is reported as an error by SerpApi; treat it as empty
        print(f"  {depart} / {ret}: {data['error']}")
        return []
    results = data.get("best_flights", []) + data.get("other_flights", [])
    return [summarize(f, depart, ret, cfg) for f in results if fits(cfg, f)]


def pick_alerts(cfg, state, matches):
    """New matches that are worth sending: first ever, or cheaper than what was sent before."""
    best = state.get("best_sent_price")
    gap = cfg["alerts"].get("min_improvement", 0)
    out = []
    for m in sorted(matches, key=lambda m: m["price"]):
        old = state["sent"].get(m["key"])
        if old is not None and m["price"] >= old - gap:
            continue  # already sent at this price (or about it)
        if best is not None and m["price"] > best - gap and old is None:
            continue  # not better than the best flight already sent
        out.append(m)
    return out[: cfg["alerts"].get("max_flights_per_email", 5)]


def render_email(cfg, flights, best_before):
    cur = cfg["budget"].get("currency", "EUR")
    t = cfg["trip"]
    if best_before is None:
        subject = f"✈ {len(flights)} flight(s) {t['from']}→{t['to']} from {flights[0]['price']} {cur}"
        intro = "Found flights that match your criteria:"
    else:
        subject = f"✈ Better price {t['from']}→{t['to']}: {flights[0]['price']} {cur} (was {best_before})"
        intro = f"Found flights cheaper than the best one sent before ({best_before} {cur}):"
    rows, text = [], [intro, ""]
    for f in flights:
        dates = f["depart_date"] + (f" → {f['return_date']}" if f["return_date"] else " (one-way)")
        lay = ", ".join(f["layovers"]) or "nonstop"
        rows.append(
            f"<tr><td><b>{f['price']} {cur}</b></td><td>{escape(dates)}</td>"
            f"<td>{escape(f['route'])}<br><small>{escape(f['airlines'])} · {escape(f['flight_numbers'])}</small></td>"
            f"<td>{escape(f['departs'])} → {escape(f['arrives'])}<br><small>{f['total_hours']} h · {escape(lay)}</small></td>"
            f"<td><a href=\"{f['link']}\">View</a></td></tr>"
        )
        text.append(f"{f['price']} {cur} | {dates} | {f['route']} | {f['airlines']} | {f['total_hours']} h | {lay}\n  {f['link']}")
    note = "<p><small>Round-trip prices include the return; the times shown are for the outbound flight.</small></p>"
    html = (
        f"<p>{escape(intro)}</p><table border=1 cellpadding=6 cellspacing=0>"
        "<tr><th>Price</th><th>Dates</th><th>Route</th><th>Outbound</th><th></th></tr>"
        + "".join(rows) + f"</table>{note}"
    )
    return subject, "\n".join(text), html


def render_telegram(cfg, flights, best_before):
    cur = cfg["budget"].get("currency", "EUR")
    t = cfg["trip"]
    if best_before is None:
        head = f"✈️ <b>{len(flights)} flight(s) {escape(t['from'])}→{escape(t['to'])} match your criteria</b>"
    else:
        head = f"✈️ <b>Better price {escape(t['from'])}→{escape(t['to'])}: {flights[0]['price']} {cur}</b> (was {best_before})"
    parts = [head]
    for f in flights:
        dates = f["depart_date"] + (f" → {f['return_date']}" if f["return_date"] else " (one-way)")
        lay = ", ".join(f["layovers"]) or "nonstop"
        parts.append(
            f"<b>{f['price']} {cur}</b> · {escape(dates)}\n"
            f"{escape(f['route'])} · {escape(f['airlines'])}\n"
            f"Out: {escape(f['departs'])} → {escape(f['arrives'])} ({f['total_hours']} h)\n"
            f"Layovers: {escape(lay)}\n"
            f"<a href=\"{escape(f['link'])}\">View on Google Flights</a>"
        )
    parts.append("<i>Round-trip prices include the return flight.</i>")
    return "\n\n".join(parts)[:4000]


def send_telegram(text):
    r = requests.post(
        f"https://api.telegram.org/bot{os.environ['TELEGRAM_BOT_TOKEN']}/sendMessage",
        json={"chat_id": os.environ["TELEGRAM_CHAT_ID"], "text": text,
              "parse_mode": "HTML", "disable_web_page_preview": True},
        timeout=30,
    )
    if not r.ok:
        sys.exit(f"Telegram error {r.status_code}: {r.text}")


def send_email(cfg, subject, text, html):
    sender = os.environ["GMAIL_ADDRESS"]
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = sender
    msg["To"] = os.environ.get("ALERT_TO") or cfg["alerts"]["email_to"]
    msg.set_content(text)
    msg.add_alternative(html, subtype="html")
    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as s:
        s.login(sender, os.environ["GMAIL_APP_PASSWORD"])
        s.send_message(msg)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=str(HERE / "config.yaml"))
    ap.add_argument("--dry-run", action="store_true", help="print results, don't email or save state")
    args = ap.parse_args()

    cfg = load_config(args.config)
    stop = dt.date.fromisoformat(cfg["schedule"]["stop_after"])
    if dt.date.today() > stop:
        print(f"Past stop_after date ({stop}); nothing to do.")
        return

    pairs = date_pairs(cfg)
    if not pairs:
        print("No departure dates left in the window; nothing to do.")
        return

    state = load_state()
    n = min(cfg["schedule"].get("max_searches_per_run", 4), len(pairs))
    start = state.get("next_index", 0) % len(pairs)
    batch = [pairs[(start + i) % len(pairs)] for i in range(n)]
    state["next_index"] = (start + n) % len(pairs)

    matches = []
    for depart, ret in batch:
        print(f"Searching {depart}" + (f" → {ret}" if ret else ""))
        found = search(cfg, depart, ret)
        print(f"  {len(found)} matching")
        matches += found

    alerts = pick_alerts(cfg, state, matches)
    print(f"{len(matches)} matches this run, {len(alerts)} worth sending")
    if not alerts:
        if not args.dry_run:
            save_state(state)
        return

    best_before = state.get("best_sent_price")
    use_telegram = cfg["alerts"].get("method", "telegram") == "telegram"
    if use_telegram:
        msg = render_telegram(cfg, alerts, best_before)
        if args.dry_run:
            print("\n" + msg)
            return
        send_telegram(msg)
        print("Telegram message sent.")
    else:
        subject, text, html = render_email(cfg, alerts, best_before)
        if args.dry_run:
            print("\n" + subject + "\n" + text)
            return
        send_email(cfg, subject, text, html)
        print("Email sent.")
    for m in alerts:
        state["sent"][m["key"]] = m["price"]
    best = state.get("best_sent_price")
    state["best_sent_price"] = min([m["price"] for m in alerts] + ([best] if best is not None else []))
    save_state(state)


if __name__ == "__main__":
    try:
        main()
    except KeyError as e:
        sys.exit(f"Missing setting or secret: {e}")
