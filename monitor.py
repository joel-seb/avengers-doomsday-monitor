
import os
import re
import json
import requests

from datetime import datetime, date
from zoneinfo import ZoneInfo
from playwright.sync_api import sync_playwright

BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]

MOVIE_PAGE = (
    "https://in.bookmyshow.com/movies/kochi/"
    "avengers-doomsday/ET00439706"
)

DOLBY_2D_URL = (
    "https://in.bookmyshow.com/movies/kochi/"
    "avengers-doomsday-dolby-cinema-2d-kochi/"
    "buytickets/et00526329"
)

END_DATE = date(2026, 12, 22)
STATE_FILE = "state.json"

EXCLUDED = ["3D", "INFINITY", "4DX", "IMAX"]


def send_alert(message):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"

    response = requests.post(
        url,
        data={
            "chat_id": CHAT_ID,
            "text": message,
            "disable_web_page_preview": False
        },
        timeout=30
    )

    print("Telegram HTTP status:", response.status_code)

    result = response.json()
    print("Telegram API success:", result.get("ok"))

    if not result.get("ok"):
        raise RuntimeError(f"Telegram error: {result}")

    print("Telegram notification sent successfully!")


def load_state():
    try:
        with open(STATE_FILE, "r") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {"active": []}


def save_state(state):
    with open(STATE_FILE, "w") as f:
        json.dump(state, f, indent=2)


def is_2d_url(url):
    url = url.lower()

    return (
        "2d" in url
        and not any(word.lower() in url for word in EXCLUDED)
    )


def discover_urls(page):
    urls = [DOLBY_2D_URL]

    try:
        page.goto(
            MOVIE_PAGE,
            wait_until="domcontentloaded",
            timeout=60000
        )

        page.wait_for_timeout(3000)

        links = page.locator(
            "a[href*='/buytickets/']"
        ).evaluate_all(
            "(elements) => elements.map(e => e.href)"
        )

        for link in links:
            if is_2d_url(link):
                urls.append(link)

    except Exception as error:
        print("Movie page discovery error:", error)

    return list(set(urls))


def detect_booking(text):
    lines = [
        line.strip()
        for line in text.splitlines()
        if line.strip()
    ]

    for i, line in enumerate(lines):
        upper = line.upper()

        is_dolby = "DOLBY CINEMA 2D" in upper

        is_standard = (
            re.search(r"\b2D\b", upper)
            and not any(word in upper for word in EXCLUDED)
        )

        if not (is_dolby or is_standard):
            continue

        context = " ".join(
            lines[max(0, i - 2):i + 5]
        ).upper()

        if (
            "AVAILABLE" in context
            or "FAST FILLING" in context
        ):
            if is_dolby:
                return "Dolby Cinema 2D"

            return "Standard 2D"

    return None


def main():
    today = datetime.now(
        ZoneInfo("Asia/Kolkata")
    ).date()

    if today > END_DATE:
        print("Monitoring period has ended.")
        return

    state = load_state()
    old_active = set(state.get("active", []))

    available_now = set()
    checked = set()

    with sync_playwright() as p:

        browser = p.chromium.launch(headless=True)

        page = browser.new_page(
            locale="en-IN"
        )

        urls = discover_urls(page)

        print("Monitoring URLs:", len(urls))

        for url in urls:

            try:
                print("Checking:", url)

                page.goto(
                    url,
                    wait_until="domcontentloaded",
                    timeout=60000
                )

                page.wait_for_timeout(3000)

                text = page.locator("body").inner_text()

                if (
                    "Attention Required" in text
                    or "Sorry, you have been blocked" in text
                    or "Cloudflare Ray ID" in text
                ):
                    print("BLOCKED: BookMyShow rejected this request.")
                    continue
                
                checked.add(url)
                
                print("\n--- PAGE DEBUG ---")
                print("Page title:", page.title())
                print("Final URL:", page.url)
                print("Page text preview:")
                print(text[:4000])
                print("--- END DEBUG ---\n")
                
                booking = detect_booking(text)
                
                print("Detection result:", booking or "No eligible 2D availability detected")

                if booking:
                    print("Available:", booking)
                    available_now.add(url)

                    if url not in old_active:

                        send_alert(
                            "🎬 AVENGERS: DOOMSDAY\n\n"
                            f"Format: {booking}\n"
                            "Location: Kochi\n\n"
                            "Tickets appear to be available!\n\n"
                            f"Book here:\n{url}"
                        )

            except Exception as error:
                print("Page check failed:", error)

        browser.close()

    # Preserve previous state if a page could not be checked.
    available_now.update(old_active - checked)

    save_state({
        "active": sorted(available_now)
    })

    print("Monitoring completed.")


if __name__ == "__main__":
    main()
