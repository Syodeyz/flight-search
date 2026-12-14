// Your flight criteria. Edit this file, then run `npx wrangler deploy` again.
export default {
  trip: {
    from: "FRA",                               // departure airport code(s), comma-separated
    to: "KTM",                                 // arrival airport code(s)
    departBetween: ["2027-02-05", "2027-02-08"], // earliest and latest outbound day
    returnBetween: ["2027-02-25", "2027-02-27"], // earliest and latest return day (null = one-way)
  },
  passengers: { adults: 2, children: 0, infantsInSeat: 0, infantsOnLap: 0, carryOnBags: 0 },
  cabin: "economy",                            // economy, premium_economy, business, first
  budget: { maxPrice: 2000, currency: "EUR" }, // total for ALL passengers, round trip
  limits: {
    maxStops: 1,                               // 0 = nonstop, 1, 2, or "any"
    minLayoverHours: 1,
    maxLayoverHours: 6,
    maxTravelHours: 16,                        // outbound journey, door to door
    departHours: null,                         // e.g. [6, 23] to only depart between 6:00 and 23:00
    includeAirlines: [],                       // e.g. ["QR", "TK"] or ["STAR_ALLIANCE"]
    excludeAirlines: [],
  },
  alerts: {
    maxFlightsPerMessage: 5,
    minImprovement: 10,                        // only re-alert if at least this much cheaper
  },
  schedule: {
    stopAfter: "2026-12-31",                   // stop searching after this day
    // Searches per run. With the cron in wrangler.toml this sets your monthly SerpApi use:
    // every 2 hours x 1 search = 12/day, about 210 searches until Dec 31 (free plan = 250/month).
    searchesPerRun: 1,
  },
};
