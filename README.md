# NYC 70mm Ticket Bot

A tiny Python watcher for the 1977 Star Wars rerelease in NYC, limited to IMAX 70mm **film**.

    python api/status.py                 # one check
    python api/status.py --watch         # poll every 5 minutes, print changes
    python api/status.py --file status.json
    python -m unittest discover -s tests

No Python dependencies. On Vercel, `/api/status` serves the status and `/` is a shareable page.

Source of truth: [status.json](status.json). An independent daily watch checks official listings and writes verified changes to that file; this Python bot polls that public feed rather than scraping checkout pages. Forking the repo does not copy that schedule. A feed outage is not evidence of no tickets. IMAX's own email alert is linked separately.

When a venue publishes the real film print and sale time, record it as `presale`. Only switch to `on_sale` with an official, verified seller URL and exact NYC venue/showtime in the detail. Digital IMAX and other 70mm formats don't count. No automatic checkout, accounts, or payment data.
