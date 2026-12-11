# Williamsburg Cinemas ticket alarm

A small RSS feed and an optional private, account-free email subscription for one person. Both point to a Fandango booking link for the 1977 *Star Wars* anniversary release. The watch is
specific to Williamsburg Cinemas, 217 Grand St., Brooklyn, and to confirmed IMAX
70mm film. It does not reserve seats, add to cart, or purchase anything. Not an
instant feed: alert latency includes both the provider's update interval and
the worker's polling interval.

## Release status

**Not launch-ready.** This branch is disabled by default; it must not replace
the public alarm until the checks below pass. No subscriber data, keys, or
invite tokens belong in Git, Vercel build logs, or test fixtures.

- [Fandango's venue page](https://www.fandango.com/williamsburg-cinemas-aawwr/theater-page)
  has ticketing for the exact address. The [official API](https://developer.origin.fabricdata.com/origin/apis-all/fandango-api-docs)
  requires a paid Fabric Origin subscription and partner approval. This branch
  implements the documented API contract but has not called it with a live key.
- The free [Showtimes API archive](https://showtimes-api.com/archive) has US
  listings, but its Dec 8–10, 2026 files had no Williamsburg Cinemas at
  217 Grand St. The free live tier also omits format codes. Absence from these
  archive samples doesn't prove permanent lack of coverage.
- [Atom's exact venue](https://www.atomtickets.com/theaters/williamsburg-cinemas/27712)
  says it does not sell tickets there. IMAX lists Lincoln Square for prior 70mm
  releases; no source verified Williamsburg can project **IMAX 70mm film**.
  Keep the scope unless the owner explicitly switches to any format or another
  venue.
- Delivery uses [Resend's transactional API](https://resend.com/features/email-api)
  and a verified sender domain. A provider acceptance is not proof of inbox
  delivery. Tests use a fake mail provider and do not contact the intended recipient.

## Flow

The page shows the latest real status and a seller link when ticketing is verified.
Subscribe directly to `/feed.xml` in any RSS reader. The feed stays empty until
a matching bookable showing, and uses a stable ID so another poll or a changed
showtime does not look like a new alert. A stale upstream feed yields HTTP 503
rather than an empty "no tickets" report. RSS is independent of email setup.

For the optional email, open the invite → Get one email → enter email → confirm.
An explicit button and POST prevent mail link scanners from subscribing a user.
The same confirmation email provides a cancellation link. Only one address can
be confirmed; signup is capped at three confirmation attempts per invite, with a
10-minute cooldown. The invitation and confirmation secrets use URL fragments
to avoid HTTP referrer or request logging; only hashes are persisted. No public
listing or analytics. On cancellation, expiry or accepted delivery, the address
is removed; retain the non-address receipt for dedupe. Close and clear the slot
at the end of the release day in New York. Review your database backup retention
before storing personal data.

The worker uses the exact venue, partner-supplied release and format IDs, an
explicit purchase-link relation and a verified Fandango checkout host. It also
checks showtime detail for matching IDs, date and ticketability. Stale or failed
polls are labeled unavailable, not sold out. A PostgreSQL row lock and a durable
attempt record prevent concurrent send races. Resend's idempotency key covers
ambiguous retries within its 24-hour window; this worker stops auto-retrying at
20 hours, or if the originally attempted URL no longer matches.

## Run and verify

Use Python 3.12+, install the dependencies, then start Flask. No external email,
live source requests, or subscriptions occur in the default configuration.

```sh
python -m pip install -r requirements.txt
flask --app app run
# Integration tests with a local PostgreSQL server via pgserver:
python -m pip install pgserver
python -m unittest discover -v
```

For a socketless test environment, install `@electric-sql/pglite` in a
temporary npm prefix and set `PGLITE_MODULE` to its absolute `dist/index.js`.
This test harness uses PostgreSQL compiled to WASM and never runs in production.
For the mobile/desktop smoke test, also install Playwright and Chromium, set
`CHROMIUM` if needed, and run `python -m tests.browser_smoke`. The browser routes
to the real Flask handlers while ticket and email providers are simulated.

## Preview-to-production gates

1. Obtain approved Fandango credentials and check the real response for
   aawwr, the anniversary rerelease ID, actual supported format, purchase rel
   and seller URL. Confirm provider update cadence. Test two real shows at the
   exact theater: one ticketable show and one non-match. If Williamsburg cannot
   show the required format, decide whether venue or format takes priority
   before setting up production.
2. Provision dedicated PostgreSQL and apply `alarm/schema.sql`; use separate
   test/live databases. Configure a verified Resend sender and validate
   confirmation, cancellation, acceptance and inbox receipt on an authorized
   test inbox. Do not send a test to the intended subscriber. Production email
   copy must be approved before any real send.
3. Configure scoped secrets in the target environment only. Required:
   `DATABASE_URL`, `FANDANGO_KEY`, `FANDANGO_FILM_ID`,
   `FANDANGO_IMAX_70MM_FORMAT_ID`, `FANDANGO_PURCHASE_REL`,
   `ALARM_ORIGIN`, and `ALARM_JOB_TOKEN`. The optional email flow also needs
   `RESEND_API_KEY`, `RESEND_FROM`, and `ALARM_INVITE_SHA256`. Generate the invite and worker
   tokens independently with Python `secrets.token_urlsafe(32)`. Store only the
   SHA-256 digest of the invite on the server; share `/#invite=<token>` privately.
   Do not reuse an old invite or migrate anyone without a new opt-in.
4. Give the worker a monitored schedule calling `POST /api/alarm/check` with
   the bearer token. Check cadence and quota before launch; Vercel Hobby's
   [native cron frequency](https://vercel.com/docs/cron-jobs/usage-and-pricing)
   is daily, not a suitable default. No production cron is enabled here.
   Alert the operator on failed/missed checks, provider outages and delivery
   review. Keep `ALARM_ENABLED` unset until steps 1–4 pass.
5. Verify a monitored run, then get release approval and switch the existing
   domain. The old alarm and new worker must not be active for the same
   subscriber after cutover. Remove the old mailto path after migration and
   perform the end-of-watch data cleanup.
