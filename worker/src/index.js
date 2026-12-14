import cfg from "./config.js";

const CABINS = { economy: 1, premium_economy: 2, business: 3, first: 4 };
const STOPS = { any: 0, 0: 1, 1: 2, 2: 3 };
const STATE_KEY = "state";

const iso = (d) => d.toISOString().slice(0, 10);
const addDays = (d, n) => new Date(d.getTime() + n * 86400000);
const esc = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

function datePairs() {
  const [s, e] = cfg.trip.departBetween.map((d) => new Date(d + "T00:00:00Z"));
  const tomorrow = addDays(new Date(iso(new Date()) + "T00:00:00Z"), 1);
  const pairs = [];
  for (let d = s < tomorrow ? tomorrow : s; d <= e; d = addDays(d, 1)) {
    if (cfg.trip.returnBetween) {
      const [r0, r1] = cfg.trip.returnBetween.map((x) => new Date(x + "T00:00:00Z"));
      for (let r = r0 < d ? d : r0; r <= r1; r = addDays(r, 1)) pairs.push([iso(d), iso(r)]);
    } else pairs.push([iso(d), null]);
  }
  return pairs;
}

function buildParams(env, depart, ret) {
  const L = cfg.limits, P = cfg.passengers;
  const p = {
    engine: "google_flights", api_key: env.SERPAPI_KEY,
    departure_id: cfg.trip.from, arrival_id: cfg.trip.to, outbound_date: depart,
    type: ret ? 1 : 2, travel_class: CABINS[cfg.cabin] ?? 1,
    adults: P.adults ?? 1, children: P.children ?? 0,
    infants_in_seat: P.infantsInSeat ?? 0, infants_on_lap: P.infantsOnLap ?? 0, bags: P.carryOnBags ?? 0,
    currency: cfg.budget.currency, max_price: cfg.budget.maxPrice,
    stops: STOPS[L.maxStops] ?? 0, hl: "en",
  };
  if (ret) p.return_date = ret;
  if (L.maxLayoverHours) p.layover_duration = `${Math.round((L.minLayoverHours || 0) * 60)},${Math.round(L.maxLayoverHours * 60)}`;
  if (L.maxTravelHours) p.max_duration = Math.round(L.maxTravelHours * 60);
  if (L.departHours) p.outbound_times = `${L.departHours[0]},${L.departHours[1]}`;
  if (L.includeAirlines?.length) p.include_airlines = L.includeAirlines.join(",");
  else if (L.excludeAirlines?.length) p.exclude_airlines = L.excludeAirlines.join(",");
  return p;
}

function fits(f) {
  const L = cfg.limits;
  if (f.price == null || f.price > cfg.budget.maxPrice) return false;
  const lay = f.layovers || [];
  if (L.maxStops !== "any" && L.maxStops != null && lay.length > L.maxStops) return false;
  for (const l of lay) {
    if (L.maxLayoverHours && l.duration > L.maxLayoverHours * 60) return false;
    if (L.minLayoverHours && l.duration < L.minLayoverHours * 60) return false;
  }
  if (L.maxTravelHours && (f.total_duration || 0) > L.maxTravelHours * 60) return false;
  return true;
}

function summarize(f, depart, ret) {
  const segs = f.flights;
  let q = `Flights from ${cfg.trip.from} to ${cfg.trip.to} on ${depart}` + (ret ? ` returning ${ret}` : "");
  return {
    key: `${depart}|${ret}|` + segs.map((s) => s.flight_number || "?").join("-"),
    price: f.price, depart, ret,
    departs: segs[0].departure_airport.time, arrives: segs.at(-1).arrival_airport.time,
    route: [segs[0].departure_airport.id, ...segs.map((s) => s.arrival_airport.id)].join(" → "),
    airlines: [...new Set(segs.map((s) => s.airline))].join(", "),
    layovers: (f.layovers || []).map((l) => `${l.id} ${Math.floor(l.duration / 60)}h${String(l.duration % 60).padStart(2, "0")}`),
    hours: Math.round((f.total_duration || 0) / 6) / 10,
    link: "https://www.google.com/travel/flights?q=" + encodeURIComponent(q),
  };
}

async function search(env, depart, ret) {
  const url = "https://serpapi.com/search.json?" + new URLSearchParams(buildParams(env, depart, ret));
  const r = await fetch(url);
  const data = await r.json();
  if (data.error) { console.log(`${depart}/${ret}: ${data.error}`); return []; }
  if (!r.ok) throw new Error(`SerpApi ${r.status}`);
  const pi = data.price_insights;
  const insight = pi ? { level: pi.price_level, range: pi.typical_price_range, lowest: pi.lowest_price } : null;
  return [...(data.best_flights || []), ...(data.other_flights || [])].filter(fits)
    .map((f) => ({ ...summarize(f, depart, ret), insight }));
}

function pickAlerts(state, matches) {
  const best = state.bestSentPrice, gap = cfg.alerts.minImprovement || 0;
  return matches
    .sort((a, b) => a.price - b.price)
    .filter((m) => {
      const old = state.sent[m.key];
      if (old != null) return m.price < old - gap;          // same flight, price dropped
      return best == null || m.price <= best - gap;          // new flight, beats best sent
    })
    .slice(0, cfg.alerts.maxFlightsPerMessage || 5);
}

function render(flights, bestBefore) {
  const cur = cfg.budget.currency, t = cfg.trip;
  const head = bestBefore == null
    ? `✈️ <b>${flights.length} flight(s) ${esc(t.from)}→${esc(t.to)} match your criteria</b>`
    : `✈️ <b>Better price ${esc(t.from)}→${esc(t.to)}: ${flights[0].price} ${cur}</b> (was ${bestBefore})`;
  const parts = [head, ...flights.map((f) =>
    `<b>${f.price} ${cur}</b> · ${f.depart}${f.ret ? " → " + f.ret : " (one-way)"}\n` +
    `${esc(f.route)} · ${esc(f.airlines)}\n` +
    `Out: ${esc(f.departs)} → ${esc(f.arrives)} (${f.hours} h)\n` +
    `Layovers: ${esc(f.layovers.join(", ") || "nonstop")}\n` +
    (f.insight?.level ? `Google: prices for these dates are <b>${esc(f.insight.level)}</b>` +
      (f.insight.range ? ` (typical ${f.insight.range[0]}–${f.insight.range[1]} ${cur})` : "") + "\n" : "") +
    `<a href="${esc(f.link)}">View on Google Flights</a>`),
    "<i>Price is the total for all passengers, round trip.</i>"];
  return parts.join("\n\n").slice(0, 4000);
}

async function telegram(env, text) {
  const r = await fetch(`https://api.telegram.org/bot${env.TELEGRAM_BOT_TOKEN}/sendMessage`, {
    method: "POST", headers: { "content-type": "application/json" },
    body: JSON.stringify({ chat_id: env.TELEGRAM_CHAT_ID, text, parse_mode: "HTML", disable_web_page_preview: true }),
  });
  if (!r.ok) throw new Error(`Telegram ${r.status}: ${await r.text()}`);
}

async function run(env) {
  if (iso(new Date()) > cfg.schedule.stopAfter) return "Past stopAfter date; nothing to do.";
  const pairs = datePairs();
  if (!pairs.length) return "No dates left in the window.";
  const state = (await env.STATE.get(STATE_KEY, "json")) || { nextIndex: 0, sent: {}, bestSentPrice: null };
  const n = Math.min(cfg.schedule.searchesPerRun || 1, pairs.length);
  const start = (state.nextIndex || 0) % pairs.length;
  const batch = Array.from({ length: n }, (_, i) => pairs[(start + i) % pairs.length]);
  state.nextIndex = (start + n) % pairs.length;

  const matches = [];
  for (const [d, r] of batch) matches.push(...(await search(env, d, r)));
  const alerts = pickAlerts(state, matches);
  const log = `Searched ${batch.map((b) => b.join("→")).join(", ")}: ${matches.length} matches, ${alerts.length} sent`;
  if (alerts.length) {
    await telegram(env, render(alerts, state.bestSentPrice));
    for (const m of alerts) state.sent[m.key] = m.price;
    state.bestSentPrice = Math.min(...alerts.map((m) => m.price), state.bestSentPrice ?? Infinity);
  }
  await env.STATE.put(STATE_KEY, JSON.stringify(state));
  console.log(log);
  return log;
}

export default {
  async scheduled(event, env, ctx) {
    ctx.waitUntil(run(env));
  },
  // Open https://<your-worker>.workers.dev/run?token=<RUN_TOKEN> to run a search right now.
  async fetch(req, env) {
    const url = new URL(req.url);
    if (!["/run", "/test"].includes(url.pathname))
      return new Response("Flight search is running. Use /test or /run with ?token=", { status: 404 });
    if (!env.RUN_TOKEN) return new Response("RUN_TOKEN secret is not set in Cloudflare", { status: 403 });
    if (url.searchParams.get("token") !== env.RUN_TOKEN) return new Response("Wrong token", { status: 403 });
    const missing = ["SERPAPI_KEY", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"].filter((k) => !env[k]);
    if (missing.length) return new Response("Missing secrets: " + missing.join(", "), { status: 500 });
    try {
      if (url.pathname === "/test") {
        await telegram(env, "✅ Flight search is connected. You'll get a message here when a matching flight shows up.");
        return new Response("Test message sent to Telegram.");
      }
      return new Response(await run(env));
    }
    catch (e) { return new Response("Error: " + e.message, { status: 500 }); }
  },
  _test: { run, datePairs, pickAlerts, render },
};
