# Williamsburg Cinemas ticket alarm

Watches for a genuine IMAX 70mm screening of the 1977 Star Wars anniversary rerelease at Williamsburg Cinemas, 217 Grand St., Brooklyn only. The venue and format have not yet been confirmed. No auto-buy, reservation, payment or contact info collection.

**Email:** The private invite URL enables a prefilled opt-in email. No account creation. Subscribers send from the address where they want one alert. A separate scheduled checker verifies a seller buy link and uses the private mailbox; no subscriber addresses or invite parameters are committed. The checker targets a 30-minute cadence; listings and delivery are not instantaneous. Forking does not copy delivery infrastructure.

    python api/status.py
    python api/status.py --watch
    python api/status.py --file status.json
    python -m unittest discover -s tests

The Vercel API reads status.json as its source of truth. Use verified seller links only; a feed outage does not mean no tickets.
