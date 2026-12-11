from datetime import datetime, timedelta, timezone
from pathlib import Path
import re
import tempfile
import os
from xml.etree.ElementTree import fromstring
import unittest
from unittest.mock import patch


from alarm.providers import select_showing, Fandango, ProviderError, SUBJECT
from alarm.store import Store
from app import create_app, digest

NOW = datetime(2026, 12, 11, 17, tzinfo=timezone.utc)
ORIGIN = "https://alarm.example.test"
INVITE, JOB = "a"*43, "b"*43
BOOKING = "https://tickets.fandango.com/transaction/ticketing/fixture"
START = datetime(2027, 2, 19, 23, tzinfo=timezone.utc)

def fixture(*, theater="AAWWR", film="rerelease", format_id="film70", url=BOOKING, **show_fields):
    showing = {"id":"123", "dateTime":{"utc":START.isoformat()},
               "links":[{"rel":"purchase", "href":url}], **show_fields}
    variant = {"formatId":format_id, "amenityGroups":[{"showtimes":[showing]}]}
    movie = {"movieIds":[{"idProvider":"fandangoApi","value":film}], "movieVariants":[variant]}
    return {"data":{"theaterIds":[{"idProvider":"fandangoApi","value":theater}],
                    "displayDates":[{"displayDate":"2027-02-19","movies":[movie]}]}}

class Mail:
    def __init__(self):
        self.inbox, self.attempts, self.fail = {}, [], False
    def send(self, to, subject, body, key):
        self.attempts.append(key)
        self.inbox.setdefault(key, (to, subject, body))
        if self.fail:
            self.fail = False
            raise ProviderError("Simulated timeout after acceptance")
        return "provider-message-" + str(len(self.inbox))

class Feed:
    def __init__(self):
        self.response = fixture()
        self.response["data"]["displayDates"] = []
    def check(self, now):
        return select_showing(self.response, film_id="rerelease", format_id="film70",
                              purchase_rel="purchase", now=now)

class TestProvider(unittest.TestCase):
    def test_only_exact_verified_checkout(self):
        f = Feed()
        f.response = fixture()
        self.assertEqual(f.check(NOW), (START, BOOKING))
        for kw in ({"format_id":"digital-imax"}, {"film":"another"}, {"soldOut":True},
                   {"expired":True}, {"dateTime":{"utc":"2026-12-10T21:00:00Z"}},
                   {"url":"https://tickets.fandango.com.evil.test/book"},
                   {"url":"https://www.fandango.com/general-listing"}):
            with self.subTest(kw=kw):
                f.response = fixture(**kw)
                self.assertIsNone(f.check(NOW))
        f.response = fixture(theater="wrong")
        with self.assertRaises(ProviderError):
            f.check(NOW)

    def test_official_adapter_requires_second_ticketable_receipt(self):
        api = Fandango("not-a-real-key", "rerelease", "film70", "purchase")
        detail = {"data":{"id":"123", "theaterId":"aawwr", "movieId":"rerelease",
                          "isTicketing":False, "expired":False, "dateTime":{"utc":START.isoformat()}}}
        with patch("alarm.providers.request_json", side_effect=[fixture(), detail]) as send:
            self.assertIsNone(api.check(NOW))
            self.assertIn("/Fandango/ShowtimeById?", send.call_args.args[0])
        detail["data"]["isTicketing"] = True
        with patch("alarm.providers.request_json", side_effect=[fixture(), detail]):
            self.assertEqual(api.check(NOW), (START, BOOKING))
        detail["data"]["movieId"] = "wrong-film"
        with patch("alarm.providers.request_json", side_effect=[fixture(), detail]):
            with self.assertRaises(ProviderError):
                api.check(NOW)

class TestAlarm(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if os.getenv("PGLITE_MODULE"):
            from tests.socketless import PGliteStore
            cls.store = PGliteStore()
            cls.store.migrate()
            cls.pg = None
            return
        import pgserver
        cls.tmp = tempfile.TemporaryDirectory()
        cls.pg = pgserver.get_server(Path(cls.tmp.name)/"postgres", cleanup_mode="stop")
        cls.store = Store(cls.pg.get_uri())
        cls.store.migrate()

    @classmethod
    def tearDownClass(cls):
        if cls.pg:
            cls.pg.cleanup()
            cls.tmp.cleanup()
        else:
            cls.store.close()

    def setUp(self):
        with self.store.connect() as conn:
            conn.execute("DELETE FROM ticket_alarm; INSERT INTO ticket_alarm (slot) VALUES (true)")
        self.now, self.feed, self.mail = NOW, Feed(), Mail()
        self.client = create_app(config={"ALARM_ENABLED":"true", "ALARM_ORIGIN":ORIGIN,
                                        "ALARM_JOB_TOKEN":JOB, "ALARM_INVITE_SHA256":digest(INVITE)},
                                 store=self.store, feed=self.feed, mail=self.mail,
                                 clock=lambda: self.now).test_client()

    def check(self):
        return self.client.post("/api/alarm/check", headers={"Authorization":"Bearer "+JOB})

    def post(self, action, token=INVITE, email="test@example.test"):
        return self.client.post("/api/alarm/"+action, headers={"Origin":ORIGIN},
                                json={"token":token,"email":email})

    def opt_in(self):
        self.assertEqual(self.check().get_json()["state"], "waiting")
        self.assertEqual(self.post("subscribe").status_code, 202)
        return re.search(r"#confirm=([A-Za-z0-9_-]{43})", next(iter(self.mail.inbox.values()))[2]).group(1)

    def test_rss_without_email_configuration(self):
        reader = create_app(config={"ALARM_ENABLED":"true", "ALARM_ORIGIN":ORIGIN, "ALARM_JOB_TOKEN":JOB},
                            store=self.store, feed=self.feed, clock=lambda: self.now).test_client()
        def poll():
            return reader.post("/api/alarm/check", headers={"Authorization":"Bearer "+JOB})
        self.assertEqual(poll().get_json()["state"], "waiting")
        self.assertFalse(reader.get("/api/status").get_json()["email_available"])
        initial = reader.get("/feed.xml")
        self.assertEqual(initial.mimetype, "application/rss+xml")
        self.assertFalse(fromstring(initial.data).findall("./channel/item"))
        self.feed.response = fixture()
        self.assertEqual(poll().get_json()["state"], "on_sale")
        item = fromstring(reader.get("/feed.xml").data).find("./channel/item")
        self.assertEqual(item.findtext("link"), BOOKING)
        self.assertEqual(len(self.mail.inbox), 0)
        self.feed.response = fixture(url=BOOKING+"-next")
        poll()
        item2 = fromstring(reader.get("/feed.xml").data).find("./channel/item")
        self.assertEqual(item2.findtext("guid"), item.findtext("guid"))
        self.now += timedelta(minutes=66)
        stale = reader.get("/feed.xml")
        self.assertEqual(stale.status_code, 503)
        self.assertFalse(fromstring(stale.data).findall("./channel/item"))

    def test_disabled_and_unauthorized(self):
        self.assertEqual(create_app(config={}).test_client().get("/api/status").get_json()["state"], "not_configured")
        self.assertEqual(self.client.post("/api/alarm/check").status_code, 404)
        self.assertEqual(self.post("subscribe").status_code, 503)
        self.check()
        self.assertEqual(self.post("subscribe", "x"*43).status_code, 403)
        self.assertEqual(self.client.post("/api/alarm/subscribe", json={}).status_code, 403)
        self.assertEqual(self.post("subscribe", email="bad").status_code, 400)
        self.assertEqual(len(self.mail.inbox), 0)

    def test_only_after_confirmation_and_once(self):
        token = self.opt_in()
        self.assertEqual(self.post("subscribe").status_code, 429)
        self.feed.response = fixture()
        self.assertEqual(self.check().get_json()["state"], "on_sale")
        with self.client.get("/?confirm=" + token) as page:
            self.assertEqual(page.status_code, 200)
        self.assertEqual(self.check().get_json()["state"], "on_sale")
        self.assertEqual(len(self.mail.inbox), 1)
        self.assertEqual(self.post("confirm", token).status_code, 200)
        self.assertEqual(self.check().get_json()["state"], "mail_accepted")
        self.assertEqual(self.check().get_json()["state"], "on_sale")
        self.assertEqual(len(self.mail.inbox), 2)
        self.assertEqual(list(self.mail.inbox.values())[1], (
            "test@example.test", SUBJECT,
            "Tickets for Star Wars (1977) at Williamsburg Cinemas are available. Book here: "+BOOKING))
        status = self.client.get("/api/status").get_json()
        self.assertEqual(status["buy_url"], BOOKING)
        self.assertNotIn("example.test", str(status))
        with self.store.hold() as (_, row):
            self.assertIsNone(row["email"])
            self.assertTrue(row["mail_receipt"])

    def test_uncertain_send_idempotency(self):
        self.post("confirm", self.opt_in())
        self.feed.response = fixture()
        self.mail.fail = True
        self.assertEqual(self.check().get_json()["state"], "mail_unavailable")
        self.assertEqual(self.check().get_json()["state"], "mail_accepted")
        self.assertEqual(self.mail.attempts[-1], self.mail.attempts[-2])
        self.assertEqual(len(self.mail.inbox), 2)

    def test_ambiguous_send_outside_retry_window(self):
        self.post("confirm", self.opt_in())
        self.feed.response = fixture()
        self.mail.fail = True
        self.check()
        self.now += timedelta(hours=21)
        self.assertEqual(self.check().get_json()["state"], "delivery_requires_review")
        self.assertEqual(len(self.mail.attempts), 2)

    def test_opt_out_and_stale_feed(self):
        token = self.opt_in()
        self.post("confirm", token)
        self.assertEqual(self.post("cancel", token).get_json()["state"], "cancelled")
        self.feed.response = fixture()
        self.check()
        self.assertEqual(len(self.mail.inbox), 1)
        self.now += timedelta(minutes=66)
        self.assertEqual(self.client.get("/api/status").get_json()["state"], "unavailable")
        self.feed.response = {}
        self.assertEqual(self.check().status_code, 503)
        self.assertEqual(self.client.get("/api/status").get_json()["state"], "unavailable")

    def test_expiry_and_retention_cleanup(self):
        token = self.opt_in()
        self.now += timedelta(hours=25)
        self.assertEqual(self.post("confirm", token).status_code, 410)
        self.check()
        with self.store.hold() as (_, row):
            self.assertIsNone(row["email"])
            self.assertIsNone(row["confirm_hash"])
