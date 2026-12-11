import json
import unittest
from pathlib import Path

from api.status import parse

BASE = Path(__file__).resolve().parents[1].joinpath("status.json").read_bytes()


class TicketStatusTests(unittest.TestCase):
    def test_waiting_hides_link(self):
        row = json.loads(BASE)
        row.update(state="waiting", bookingUrl="https://www.amctheatres.com/")
        self.assertIsNone(parse(json.dumps(row))["bookingUrl"])

    def test_verified_booking(self):
        row = json.loads(BASE)
        row.update(state="on_sale", bookingUrl="https://www.amctheatres.com/example")
        self.assertEqual(parse(json.dumps(row))["bookingUrl"], row["bookingUrl"])

    def test_reject_unofficial_or_missing_url(self):
        for url in ("https://www.amctheatres.com.evil.test/", "http://www.amctheatres.com/", None):
            row = json.loads(BASE)
            row.update(state="on_sale", bookingUrl=url)
            with self.assertRaises(ValueError):
                parse(json.dumps(row))
