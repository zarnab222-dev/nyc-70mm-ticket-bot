"""Single-invite ticket alarm. No payment, carts, or checkout automation."""
import hashlib
import hmac
import os
import re
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit
from xml.etree.ElementTree import Element, SubElement, tostring
from zoneinfo import ZoneInfo

from flask import Flask, Response, jsonify, request, send_from_directory
from psycopg import Error as DatabaseError

from alarm.providers import Fandango, ProviderError, Resend, SUBJECT, booking_url
from alarm.store import Store

PUBLIC = Path(__file__).with_name("public")
CLOSES = datetime(2027, 2, 20, 5, tzinfo=timezone.utc)
MAX_AGE = timedelta(minutes=65)
TOKEN_RE = re.compile(r"[A-Za-z0-9_-]{43}\Z")
EMAIL_RE = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+\Z")

def now_utc():
    return datetime.now(timezone.utc)

def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()

def match(candidate, expected, *, hashed=False):
    if not isinstance(candidate, str) or not TOKEN_RE.fullmatch(candidate) or not expected:
        return False
    return hmac.compare_digest(digest(candidate) if hashed else candidate, expected)

def configured_origin(value):
    try:
        uri = urlsplit(value)
        if uri.netloc and uri.path == "" and not (uri.query or uri.fragment or uri.username):
            if uri.scheme == "https" or (uri.scheme == "http" and uri.hostname == "127.0.0.1"):
                return value
    except ValueError:
        pass
    return ""

def create_app(*, config=None, store=None, feed=None, mail=None, clock=now_utc):
    app = Flask(__name__, static_folder=None)
    app.config["MAX_CONTENT_LENGTH"] = 1024
    cfg = os.environ if config is None else config
    origin = configured_origin(cfg.get("ALARM_ORIGIN", ""))
    invite_hash = cfg.get("ALARM_INVITE_SHA256", "")
    job_key = cfg.get("ALARM_JOB_TOKEN", "")
    format_label = "IMAX 70mm film"
    enabled = cfg.get("ALARM_ENABLED") == "true"
    if cfg.get("DATABASE_URL") and store is None:
        store = Store(cfg["DATABASE_URL"])
    fields = ("FANDANGO_KEY", "FANDANGO_FILM_ID", "FANDANGO_IMAX_70MM_FORMAT_ID", "FANDANGO_PURCHASE_REL")
    if feed is None and all(cfg.get(k) for k in fields):
        feed = Fandango(*(cfg[k] for k in fields))
    if mail is None and cfg.get("RESEND_API_KEY") and cfg.get("RESEND_FROM"):
        mail = Resend(cfg["RESEND_API_KEY"], cfg["RESEND_FROM"])
    feed_ready = bool(enabled and store is not None and feed is not None and origin and TOKEN_RE.fullmatch(job_key))
    email_ready = bool(feed_ready and mail is not None and re.fullmatch(r"[a-f0-9]{64}", invite_hash))

    @app.after_request
    def headers(response):
        response.headers.update({
            "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer", "X-Robots-Tag": "noindex, nofollow",
            "Content-Security-Policy": "default-src 'none'; style-src 'self'; script-src 'self'; connect-src 'self'; img-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'",
        })
        return response

    @app.errorhandler(DatabaseError)
    def db_failed(_error):
        return jsonify(error="The alarm is temporarily unavailable."), 503

    @app.errorhandler(413)
    def too_large(_error):
        return jsonify(error="Request is too large."), 413

    @app.get("/")
    def index():
        return send_from_directory(PUBLIC, "index.html")

    @app.get("/<any(app.js,style.css):asset>")
    def static_asset(asset):
        return send_from_directory(PUBLIC, asset)

    def snapshot():
        now = clock()
        if now >= CLOSES:
            return {"state": "closed"}
        if not feed_ready:
            return {"state": "not_configured"}
        row = store.read()
        if not row or not row["checked_at"]:
            return {"state": "pending_first_check"}
        checked = {"checked": row["checked_at"].isoformat()}
        if not row["healthy"] or now - row["checked_at"] > MAX_AGE:
            return {"state": "unavailable", **checked}
        url = booking_url(row["buy_url"])
        if url and row["starts_at"] and row["starts_at"] > now:
            return {"state": "on_sale", "buy_url": url,
                    "starts_at": row["starts_at"].isoformat(), **checked}
        return {"state": "waiting", **checked}

    @app.get("/api/status")
    def status():
        return jsonify(format=format_label, rss_available=feed_ready,
                       email_available=email_ready, **snapshot())

    @app.get("/feed.xml")
    def rss():
        current = snapshot()
        rss_root = Element("rss", {"version": "2.0"})
        channel = SubElement(rss_root, "channel")
        SubElement(channel, "title").text = "A New Hope at Williamsburg Cinemas"
        SubElement(channel, "link").text = (origin or request.host_url.rstrip("/")) + "/"
        SubElement(channel, "description").text = {
            "not_configured": "This preview is not connected to the ticket feed.",
            "pending_first_check": "Waiting for the first successful seller check.",
            "unavailable": "The ticket source is temporarily unavailable.",
            "closed": "The ticket watch has ended.",
        }.get(current["state"], "One update when an IMAX 70mm showing becomes bookable.")
        if current["state"] == "on_sale":
            item = SubElement(channel, "item")
            SubElement(item, "title").text = "Tickets listed: A New Hope at Williamsburg Cinemas"
            SubElement(item, "link").text = current["buy_url"]
            SubElement(item, "guid", {"isPermaLink": "false"}).text = "urn:ticket-alarm:williamsburg:a-new-hope:2027"
            starts = datetime.fromisoformat(current["starts_at"]).astimezone(ZoneInfo("America/New_York"))
            SubElement(item, "description").text = starts.strftime("%b %d, %Y at %I:%M %p %Z") + " · IMAX 70mm film. Check current availability with the seller."
        return Response(tostring(rss_root, encoding="utf-8", xml_declaration=True),
                        status=503 if current["state"] == "unavailable" else 200,
                        mimetype="application/rss+xml")

    @app.post("/api/alarm/<any(subscribe,confirm,cancel):action>")
    def signup(action):
        if not email_ready or (action != "cancel" and clock() >= CLOSES):
            return jsonify(error="Email signup is unavailable."), 503
        if request.headers.get("Origin") != origin or not request.is_json:
            return jsonify(error="Open the alarm page to continue."), 403
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify(error="Invalid request."), 400
        now = clock()
        token = data.get("token")
        if action != "subscribe":
            if not isinstance(token, str) or not TOKEN_RE.fullmatch(token):
                return jsonify(error="This link is invalid or has expired."), 404
            with store.hold() as (db, row):
                if not match(token, row["confirm_hash"], hashed=True) or row["cancelled"]:
                    return jsonify(error="This link is invalid or has expired."), 404
                if action == "cancel":
                    db.execute("UPDATE ticket_alarm SET email=NULL, confirm_hash=NULL, cancelled=true WHERE slot")
                    return jsonify(state="cancelled")
                if not row["confirmed_at"] and now >= row["expires_at"]:
                    return jsonify(error="This link expired. Open the invite to request a new one."), 410
                db.execute("UPDATE ticket_alarm SET confirmed_at=COALESCE(confirmed_at,%s) WHERE slot", (now,))
                return jsonify(state="confirmed")

        if not match(token, invite_hash, hashed=True):
            return jsonify(error="Open your private invite link to sign up."), 403
        snapshot = store.read()
        if (not snapshot or not snapshot["healthy"] or not snapshot["checked_at"] or
                now - snapshot["checked_at"] > MAX_AGE or snapshot["buy_url"]):
            return jsonify(error="Signup is unavailable. Check the screening status."), 503
        email = data.get("email")
        if isinstance(email, str):
            email = email.strip()
        if not isinstance(email, str) or len(email) > 254 or not EMAIL_RE.fullmatch(email):
            return jsonify(error="Enter a valid email address."), 400
        confirmation = secrets.token_urlsafe(32)
        with store.hold() as (db, row):
            if row["confirmed_at"] or row["cancelled"] or row["confirmation_count"] >= 3:
                return jsonify(error="This invitation is no longer available for signup."), 409
            if row["requested_at"] and (now - row["requested_at"] < timedelta(minutes=10) or
                                        (row["expires_at"] > now and row["email"] != email)):
                return jsonify(error="A link was recently requested. Check your inbox or try again later."), 429
            db.execute("""
                UPDATE ticket_alarm SET email=%s, confirm_hash=%s, expires_at=%s,
                requested_at=%s, confirmation_count=confirmation_count+1 WHERE slot
            """, (email, digest(confirmation), now + timedelta(hours=24), now))
        try:
            mail.send(email, "Confirm your Williamsburg Cinemas ticket alert",
                      "Confirm your one-time ticket alert:\n" + origin + "/#confirm=" + confirmation
                      + "\n\nTo cancel this alert, open:\n" + origin + "/#cancel=" + confirmation
                      + "\n\nIf you did not request this, ignore this email.",
                      "confirmation/" + digest(confirmation))
        except ProviderError:
            return jsonify(error="We couldn’t confirm the email was sent. Check your inbox before trying again in 10 minutes."), 503
        return jsonify(state="check_email"), 202

    @app.post("/api/alarm/check")
    def check():
        auth = request.headers.get("Authorization", "")
        if not auth.startswith("Bearer ") or not match(auth[7:], job_key):
            return jsonify(error="Not available."), 404
        if not feed_ready:
            return jsonify(state="not_configured"), 503
        now = clock()
        if now >= CLOSES:
            with store.hold() as (db, _row):
                db.execute("UPDATE ticket_alarm SET email=NULL, confirm_hash=NULL, cancelled=true WHERE slot")
            return jsonify(state="closed")
        try:
            showing = feed.check(now)
            healthy = True
        except ProviderError:
            showing, healthy = None, False
        starts, url = showing if showing else (None, None)
        with store.hold() as (db, row):
            # Expired, unconfirmed addresses are no longer needed.
            if row["email"] and not row["confirmed_at"] and row["expires_at"] <= now:
                db.execute("UPDATE ticket_alarm SET email=NULL, confirm_hash=NULL WHERE slot")
            if row["checked_at"] and row["checked_at"] > now:
                return jsonify(state="superseded")
            db.execute("""
                UPDATE ticket_alarm SET checked_at=%s, healthy=%s, starts_at=%s, buy_url=%s WHERE slot
            """, (now, healthy, starts, url))
            if not healthy:
                return jsonify(state="feed_unavailable"), 503
            if not (email_ready and url and row["email"] and row["confirmed_at"] and not row["cancelled"] and not row["mail_receipt"]):
                return jsonify(state="on_sale" if url else "waiting")
            if not row["mail_attempt_at"]:
                db.execute("UPDATE ticket_alarm SET mail_attempt_at=%s, mail_attempt_url=%s WHERE slot",
                           (now, url))
        # Write the first attempt before sending. Resend retains idempotency keys for
        # 24h, so fail closed rather than retrying an ambiguous send outside 20h.
        with store.hold() as (db, row):
            if row["cancelled"] or not row["email"] or row["mail_receipt"]:
                return jsonify(state="on_sale")
            if (clock() - row["mail_attempt_at"] >= timedelta(hours=20) or
                    not row["healthy"] or row["mail_attempt_url"] != row["buy_url"] or
                    not row["starts_at"] or row["starts_at"] <= clock()):
                return jsonify(state="delivery_requires_review"), 503
            try:
                receipt = mail.send(row["email"], SUBJECT,
                    "Tickets for Star Wars (1977) at Williamsburg Cinemas are available. Book here: " + row["buy_url"],
                    "ticket-alarm/" + row["confirm_hash"])
            except ProviderError:
                return jsonify(state="mail_unavailable"), 503
            db.execute("UPDATE ticket_alarm SET mail_receipt=%s, email=NULL WHERE slot", (receipt,))
        return jsonify(state="mail_accepted")

    return app

app = create_app()
