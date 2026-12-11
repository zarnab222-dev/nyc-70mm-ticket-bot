"""Run with Playwright and Chromium installed; never sends real email."""
import os
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright, expect

from app import create_app, digest
from tests.socketless import PGliteStore
from tests.test_alarm import NOW, Feed, Mail, INVITE, JOB, fixture, BOOKING, ORIGIN

def main():
    db = PGliteStore()
    try:
        db.migrate()
        feed, mail = Feed(), Mail()
        app = create_app(config={"ALARM_ENABLED":"true", "ALARM_ORIGIN":ORIGIN,
                                 "ALARM_JOB_TOKEN":JOB, "ALARM_INVITE_SHA256":digest(INVITE)},
                         store=db, feed=feed, mail=mail, clock=lambda: NOW)
        client = app.test_client()
        check = lambda: client.post("/api/alarm/check", headers={"Authorization":"Bearer "+JOB})
        assert check().get_json()["state"] == "waiting"

        def bridge(route):
            request = route.request
            url = urlsplit(request.url)
            with client.open(url.path, method=request.method, data=request.post_data,
                             headers=request.all_headers()) as reply:
                route.fulfill(status=reply.status_code, headers=dict(reply.headers), body=reply.get_data())

        with sync_playwright() as wp:
            browser = wp.chromium.launch(executable_path=os.getenv("CHROMIUM", "/usr/bin/chromium"),
                                         headless=True, args=["--no-sandbox"])
            for width in (390, 1280):
                page = browser.new_page(viewport={"width":width, "height":844})
                page.route(ORIGIN + "/**", bridge)
                page.goto(ORIGIN + "/#invite=" + INVITE)
                expect(page.get_by_role("link", name="RSS feed")).to_have_attribute("href", "/feed.xml")
                expect(page.get_by_label("Email address")).to_be_hidden()
                page.get_by_text("Get one email", exact=True).click()
                expect(page.get_by_label("Email address")).to_be_visible()
                assert page.evaluate("document.documentElement.scrollWidth") <= width
                if width == 390:
                    page.get_by_label("Email address").fill("test@example.test")
                    page.get_by_role("button", name="Subscribe").click()
                    expect(page.get_by_text("Check your inbox", exact=False)).to_be_visible()
                    copy = next(iter(mail.inbox.values()))[2]
                    confirm = next(line for line in copy.splitlines() if "#confirm" in line)
                    page.goto(confirm)
                    page.get_by_role("button", name="Confirm email").click()
                    expect(page.get_by_text("You’re signed up", exact=False)).to_be_visible()
                    assert "confirm=" not in page.url
                page.close()
            feed.response = fixture()
            assert check().get_json()["state"] == "mail_accepted"
            page = browser.new_page(viewport={"width":390,"height":844})
            page.route(ORIGIN + "/**", bridge)
            page.goto(ORIGIN)
            expect(page.get_by_role("link", name="Buy tickets on Fandango")).to_have_attribute("href", BOOKING)
            browser.close()
        print("Mobile and desktop browser checks passed")
    finally:
        db.close()

if __name__ == "__main__":
    main()
