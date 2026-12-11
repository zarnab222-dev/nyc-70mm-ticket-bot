"""Official read-only ticket lookup and the transactional email adapter."""
from datetime import datetime
import json
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

THEATER_ID = "aawwr"
FIRST_DAY = "2027-02-19"
LAST_DAY = "2027-02-28"
SUBJECT = "Williamsburg Cinemas tickets are on sale"

class ProviderError(RuntimeError):
    pass

class NoRedirect(HTTPRedirectHandler):
    # Never forward provider keys to a redirect destination.
    def redirect_request(self, *args, **kwargs):
        return None

def request_json(url, headers, payload=None):
    body = None if payload is None else json.dumps(payload).encode()
    req = Request(url, data=body, headers={"Accept": "application/json", **headers})
    try:
        with build_opener(NoRedirect()).open(req, timeout=6) as reply:
            raw = reply.read(2_000_001)
        if len(raw) > 2_000_000:
            raise ValueError("oversized response")
        result = json.loads(raw)
        if not isinstance(result, dict):
            raise ValueError("expected an object")
        return result
    except (OSError, ValueError) as err:
        # Do not propagate provider URLs, request headers, or email addresses.
        raise ProviderError("Bad provider response") from err

def booking_url(url):
    if not isinstance(url, str) or any(ord(c) <= 32 for c in url):
        return None
    try:
        u = urlsplit(url)
        if (u.scheme == "https" and u.netloc == "tickets.fandango.com" and
                u.path not in ("", "/") and not u.fragment):
            return url
    except ValueError:
        pass
    return None

def arr(data, key):
    value = data.get(key)
    if not isinstance(value, list) or any(not isinstance(row, dict) for row in value):
        raise ProviderError("Unexpected ticket schema")
    return value

def provider_id(data, key, expected):
    return any(str(row.get("idProvider", "")).casefold() == "fandangoapi" and
               str(row.get("value", "")).casefold() == expected.casefold()
               for row in arr(data, key))

def matching_showings(response, *, film_id, format_id, purchase_rel, now):
    """A direct purchase link plus explicit event allowlists, never a title guess."""
    data = response.get("data")
    if not isinstance(data, dict) or not provider_id(data, "theaterIds", THEATER_ID):
        raise ProviderError("Theater identity did not match")
    found = []
    for day in arr(data, "displayDates"):
        if not (FIRST_DAY <= str(day.get("displayDate", ""))[:10] <= LAST_DAY):
            continue
        for movie in arr(day, "movies"):
            if not provider_id(movie, "movieIds", film_id):
                continue
            for variant in arr(movie, "movieVariants"):
                if variant.get("formatId") != format_id:
                    continue
                for group in arr(variant, "amenityGroups"):
                    for show in arr(group, "showtimes"):
                        if show.get("expired") is True or show.get("soldOut") is True:
                            continue
                        try:
                            starts = datetime.fromisoformat(show["dateTime"]["utc"])
                        except (KeyError, ValueError, TypeError):
                            continue
                        if starts.tzinfo is None or starts <= now:
                            continue
                        show_id = show.get("id")
                        if not isinstance(show_id, str) or not show_id:
                            continue
                        for link in arr(show, "links"):
                            url = booking_url(link.get("href"))
                            if url and link.get("rel") == purchase_rel:
                                found.append((starts, url, show_id))
    return sorted(set(found))

def select_showing(response, *, film_id, format_id, purchase_rel, now):
    rows = matching_showings(response, film_id=film_id, format_id=format_id,
                             purchase_rel=purchase_rel, now=now)
    return rows[0][:2] if rows else None

class Fandango:
    def __init__(self, key, film_id, format_id, purchase_rel):
        self.key, self.film_id, self.format_id, self.purchase_rel = key, film_id, format_id, purchase_rel

    def check(self, now):
        q = urlencode({"TheaterId": THEATER_ID, "IdProvider": "fandangoApi",
                       "StartDisplayDate": FIRST_DAY, "EndDisplayDate": LAST_DAY})
        result = request_json("https://api.origin.fabricdata.com/Fandango/Theater/showtime-groupings?" + q,
                              {"Ocp-Apim-Subscription-Key": self.key})
        matches = matching_showings(result, film_id=self.film_id, format_id=self.format_id,
                                    purchase_rel=self.purchase_rel, now=now)
        for starts, url, show_id in matches[:3]:
            params = urlencode({"ShowtimeId": show_id, "IdProvider": "fandangoApi"})
            detail = request_json("https://api.origin.fabricdata.com/Fandango/ShowtimeById?" + params,
                                  {"Ocp-Apim-Subscription-Key": self.key}).get("data")
            if not isinstance(detail, dict):
                raise ProviderError("Missing showtime detail")
            if (str(detail.get("theaterId", "")).casefold() != THEATER_ID or
                    str(detail.get("movieId", "")).casefold() != self.film_id.casefold() or
                    detail.get("id") != show_id):
                raise ProviderError("Showtime identity did not match")
            if detail.get("isTicketing") is True and detail.get("expired") is False and detail.get("soldOut") is not True:
                try:
                    detail_start = datetime.fromisoformat(detail["dateTime"]["utc"])
                except (KeyError, TypeError, ValueError):
                    raise ProviderError("Malformed showtime date") from None
                if detail_start == starts:
                    return starts, url
        return None

class Resend:
    def __init__(self, key, sender):
        self.key, self.sender = key, sender

    def send(self, to, subject, body, request_id):
        result = request_json("https://api.resend.com/emails", {
            "Authorization": "Bearer " + self.key, "Content-Type": "application/json",
            "Idempotency-Key": request_id,
        }, {"from": self.sender, "to": [to], "subject": subject, "text": body})
        if not isinstance(result.get("id"), str) or not result["id"]:
            raise ProviderError("Email service did not acknowledge send")
        return result["id"]
