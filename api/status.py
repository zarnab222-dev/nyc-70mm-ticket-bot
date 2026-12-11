"""NYC 70mm ticket watch: Vercel endpoint and zero-dependency CLI."""
import argparse
import json
import sys
import time
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import urlopen

FEED = "https://raw.githubusercontent.com/zarnab222-dev/nyc-70mm-ticket-bot/main/status.json"
SELLERS = {"www.amctheatres.com", "www.imax.com", "www.fandango.com", "tickets.fandango.com", "www.atomtickets.com", "www.regmovies.com"}
STATES = {"waiting", "presale", "on_sale"}


def parse(data):
    row = json.loads(data)
    if not isinstance(row, dict) or row.get("state") not in STATES:
        raise ValueError("invalid ticket state")
    for key in ("title", "detail", "checked"):
        if not isinstance(row.get(key), str) or not row[key].strip():
            raise ValueError(f"missing {key}")
    if row["state"] == "on_sale":
        start = row.get("bookingUrl")
        if not isinstance(start, str):
            raise ValueError("missing seller URL")
        url = urlsplit(start)
        if url.scheme != "https" or url.netloc not in SELLERS:
            raise ValueError("not an official seller URL")
    else:
        row["bookingUrl"] = None
    return {key: row.get(key) for key in ("state", "title", "detail", "checked", "bookingUrl")}


def fetch_status(source=FEED):
    with urlopen(source, timeout=7) as response:
        return parse(response.read(16_384))


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        try:
            body = fetch_status()
            code = 200
        except (OSError, ValueError, TypeError):
            body = {"error": "Ticket feed unavailable. Check the official seller links."}
            code = 503
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "public, s-maxage=60" if code == 200 else "no-store")
        self.end_headers()
        self.wfile.write(json.dumps(body).encode("utf-8"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--watch", action="store_true", help="poll and print only when status changes")
    parser.add_argument("--interval", type=int, default=300, help="seconds between checks, minimum 60")
    parser.add_argument("--file", type=Path, help="read a local fixture instead of the public feed")
    args = parser.parse_args()
    last = None
    while True:
        try:
            row = parse(args.file.read_bytes()) if args.file else fetch_status()
            state = (row["state"], row["title"], row["detail"], row["bookingUrl"])
            if state != last:
                print(json.dumps(row, ensure_ascii=False), flush=True)
                if args.watch and row["state"] in ("presale", "on_sale"):
                    print("\a", end="", flush=True)
                last = state
        except (OSError, ValueError, TypeError) as error:
            print(f"Feed unavailable: {error}", file=sys.stderr, flush=True)
            if not args.watch:
                return 1
        if not args.watch:
            return 0
        time.sleep(max(60, args.interval))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
