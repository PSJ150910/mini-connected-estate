"""IS THE PUBLIC WEBSITE UP? Opens it in a real browser, like a visitor, and wakes it if it sleeps (Module 10).

GitHub runs this four times a day (.github/workflows/uptime.yml), and sends an email if it fails. The visit also
keeps the dashboard awake, because Streamlit puts it to sleep after 12 hours without a visitor.

Try it:  uv run --no-project --with playwright python src/check_website.py
(the first time also:  uv run --no-project --with playwright playwright install --with-deps chromium)
"""

import re
import sys
import time

from playwright.sync_api import Error, sync_playwright

WEBSITE = "https://greenfield-academy-twin.streamlit.app/"
LONGEST_WAIT = 8 * 60  # seconds. Streamlit may have to install everything again
WAKE_BUTTON = re.compile("get this app back up|try again", re.IGNORECASE)
PROOF = "Hottest room"  # this appears only when both halves work: the dashboard AND the data from the API


def look(page):
    """Returns "up", "asleep" (and presses the button), or "waiting". Streamlit puts the app inside a frame."""
    for frame in page.frames:
        try:
            if frame.get_by_text(PROOF).count():
                return "up"
            button = frame.get_by_role("button", name=WAKE_BUTTON)
            if button.count():
                button.first.click(timeout=5000)
                return "asleep"
        except Error:  # the page was just changing
            continue
    return "waiting"


def visit(address):
    started = time.monotonic()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()
        said = None
        while (waited := time.monotonic() - started) < LONGEST_WAIT:
            try:
                if said is None:
                    page.goto(address, timeout=60_000)
                state = look(page)
            except Error as error:
                state = f"no answer: {str(error).splitlines()[0]}"
            if state != said:
                print(f"{waited:4.0f} s  {state}", flush=True)
                said = None if state.startswith("no answer") else state
            if state == "up":
                page.wait_for_timeout(5000)  # stay a moment, so that it counts as a visit
                return True
            time.sleep(3)
        print("It did not open. This is what the page says:")
        for frame in page.frames:
            print(frame.locator("body").inner_text()[:500])
    return False


if __name__ == "__main__":
    sys.exit(0 if visit(sys.argv[1] if len(sys.argv) > 1 else WEBSITE) else 1)
