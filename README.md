# Williamsburg Cinemas ticket alarm

Watches for a genuine IMAX 70mm screening of the 1977 Star Wars anniversary rerelease at Williamsburg Cinemas, 217 Grand St., Brooklyn only. The venue and format have not yet been confirmed. No auto-buy, reservation, payment or contact info collection.

**Email:** [Open the alert issue](https://github.com/zarnab222-dev/nyc-70mm-ticket-bot/issues/1), click Subscribe, and enable email for watching in GitHub notification settings. A separate scheduled checker posts a ticket alert once it verifies an actual buy link. The checker targets a 30-minute cadence; listing changes and email delivery are not instantaneous. No routine issue updates. Forking this repo does not copy the checker or subscriptions.

    python api/status.py
    python api/status.py --watch
    python api/status.py --file status.json
    python -m unittest discover -s tests

The Vercel API reads status.json as its source of truth. Use verified seller links only; a feed outage does not mean no tickets.
