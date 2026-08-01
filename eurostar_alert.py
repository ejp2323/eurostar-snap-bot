import json
import os
import re
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlencode

import requests
from dotenv import load_dotenv


# Load secrets from a local .env file when running on your Mac.
# Railway supplies these values directly as environment variables.
load_dotenv()


# ============================================================
# YOUR SETTINGS
# ============================================================

BOT_TOKEN = os.getenv("BOT_TOKEN")
CHAT_ID = os.getenv("CHAT_ID")

DATES_TO_CHECK = [
    "2026-08-12",
    "2026-08-13",
    "2026-08-14",
]

ORIGIN_ID = "7015400"       # London St Pancras
DESTINATION_ID = "8727100"  # Paris Gare du Nord

CHECK_EVERY_SECONDS = 600


# ============================================================
# INTERNAL SETTINGS
# ============================================================

SEARCH_PAGE_URL = "https://snap.eurostar.com/uk-en/search"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 Chrome/126.0 Safari/537.36"
    ),
    "X-Nextjs-Data": "1",
}

STATE_FILE = Path(__file__).parent / "eurostar_alert_state.json"

# We know this build ID works now. If it stops working,
# the script automatically attempts to discover the new one.
current_build_id = "uWYrhIJsckTh0nz_ufvNg"


# ============================================================
# VALIDATION
# ============================================================

def validate_settings():
    """Stop immediately if Telegram settings are missing."""

    if not BOT_TOKEN:
        raise RuntimeError(
            "BOT_TOKEN is missing. Add it to your .env file "
            "or Railway Variables."
        )

    if not CHAT_ID:
        raise RuntimeError(
            "CHAT_ID is missing. Add it to your .env file "
            "or Railway Variables."
        )


# ============================================================
# TELEGRAM
# ============================================================

def send_telegram_message(message):
    """Send one Telegram message."""

    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"

    response = requests.post(
        url,
        json={
            "chat_id": CHAT_ID,
            "text": message,
            "disable_web_page_preview": True,
        },
        timeout=20,
    )

    response.raise_for_status()


# ============================================================
# SAVED ALERT HISTORY
# ============================================================

def load_alerted_trains():
    """Load trains that have already triggered an alert."""

    if not STATE_FILE.exists():
        return {}

    try:
        return json.loads(STATE_FILE.read_text())
    except (json.JSONDecodeError, OSError):
        return {}


def save_alerted_trains(alerted):
    """Save alert history to disk."""

    STATE_FILE.write_text(
        json.dumps(alerted, indent=2)
    )


# ============================================================
# AUTOMATIC BUILD-ID DISCOVERY
# ============================================================

def discover_build_id():
    """
    Download a real Eurostar search page and extract the
    current Next.js build ID.
    """

    params = {
        "adult": "1",
        "origin": ORIGIN_ID,
        "destination": DESTINATION_ID,
        "outbound": DATES_TO_CHECK[0],
    }

    response = requests.get(
        SEARCH_PAGE_URL,
        params=params,
        headers=HEADERS,
        timeout=20,
    )

    response.raise_for_status()
    html = response.text

    patterns = [
        r'"buildId":"([^"]+)"',
        r'/_next/static/([^/]+)/_buildManifest\.js',
        r'/_next/data/([^/]+)/',
    ]

    for pattern in patterns:
        match = re.search(pattern, html)

        if match:
            return match.group(1)

    raise RuntimeError(
        "Could not discover Eurostar's current BUILD_ID."
    )


def make_api_url(build_id):
    """Construct the Eurostar JSON API URL."""

    return (
        "https://snap.eurostar.com/"
        f"_next/data/{build_id}/uk-en/search.json"
    )


# ============================================================
# EUROSTAR AVAILABILITY
# ============================================================

def request_availability(date, build_id):
    """Make one request to Eurostar's availability endpoint."""

    params = {
        "adult": "1",
        "origin": ORIGIN_ID,
        "destination": DESTINATION_ID,
        "outbound": date,
        "outslot": "06:00",
    }

    return requests.get(
        make_api_url(build_id),
        params=params,
        headers=HEADERS,
        timeout=20,
    )


def fetch_available_trains(date):
    """
    Fetch every available Snap train for one date.

    If Eurostar changed its build ID, discover the new value
    and retry automatically.
    """

    global current_build_id

    response = request_availability(date, current_build_id)

    if response.status_code == 404:
        print(
            "Eurostar BUILD_ID appears outdated. "
            "Discovering the new one..."
        )

        current_build_id = discover_build_id()

        print(f"New BUILD_ID: {current_build_id}")

        response = request_availability(
            date,
            current_build_id,
        )

    response.raise_for_status()

    data = response.json()

    slots = (
        data
        .get("pageProps", {})
        .get("outboundTimeSlots", [])
    )

    available_trains = []

    for slot in slots:
        slot_id = slot.get("id", "")

        if "-outbound-" not in slot_id:
            continue

        fare = slot.get("fare")

        if not fare:
            continue

        prices = fare.get("prices")

        if not prices:
            continue

        total_price = prices.get("total")

        if total_price is None:
            continue

        time_string = slot_id.split(
            "-outbound-",
            1,
        )[1]

        available_trains.append(
            {
                "time": time_string,
                "price": total_price,
            }
        )

    return available_trains


def make_booking_url(date):
    """Create the normal Snap booking URL."""

    query = urlencode(
        {
            "adult": 1,
            "origin": ORIGIN_ID,
            "destination": DESTINATION_ID,
            "outbound": date,
        }
    )

    return (
        "https://snap.eurostar.com/"
        f"uk-en/search?{query}"
    )


# ============================================================
# CHECK ALL DATES
# ============================================================

def check_all_dates():
    """
    Check every watched date.

    Any new trains found during this check are grouped into
    one Telegram message.
    """

    alerted = load_alerted_trains()
    new_trains = []
    changed = False

    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"\n[{now}] Checking Eurostar Snap...", flush=True)

    for date in DATES_TO_CHECK:
        try:
            trains = fetch_available_trains(date)

        except Exception as error:
            print(
                f"{date}: ERROR — {error}",
                flush=True,
            )
            continue

        if not trains:
            print(
                f"{date}: no available Snap trains",
                flush=True,
            )
            continue

        print(
            f"{date}: FOUND {len(trains)} "
            "available train(s)",
            flush=True,
        )

        for train in trains:
            time_string = train["time"]
            price = train["price"]

            # Price is deliberately not part of the key.
            # A particular date and departure time alerts once.
            alert_key = f"{date}-{time_string}"

            if alert_key in alerted:
                print(
                    f"  Already alerted: "
                    f"{date} at {time_string}",
                    flush=True,
                )
                continue

            new_trains.append(
                {
                    "date": date,
                    "time": time_string,
                    "price": price,
                }
            )

            alerted[alert_key] = {
                "date": date,
                "time": time_string,
                "price": price,
                "alerted_at": datetime.now().isoformat(),
            }

            changed = True

    if new_trains:
        lines = [
            "🚄 EUROSTAR SNAP AVAILABLE",
            "",
            "London → Paris",
            "",
        ]

        dates_with_alerts = sorted(
            {train["date"] for train in new_trains}
        )

        for date in dates_with_alerts:
            lines.append(f"📅 {date}")

            trains_on_date = [
                train
                for train in new_trains
                if train["date"] == date
            ]

            for train in trains_on_date:
                lines.append(
                    f"• {train['time']} — €{train['price']}"
                )

            lines.append(
                f"Book: {make_booking_url(date)}"
            )
            lines.append("")

        send_telegram_message("\n".join(lines))

        print(
            f"Telegram sent for "
            f"{len(new_trains)} new train(s).",
            flush=True,
        )

    if changed:
        save_alerted_trains(alerted)


# ============================================================
# START
# ============================================================

def main():
    validate_settings()

    print("========================================")
    print("Eurostar Snap Telegram alert bot")
    print("Watching London → Paris")
    print("Dates: 12, 13 and 14 August 2026")
    print("Checking every 10 minutes")
    print("Press Control + C to stop")
    print("========================================")

    send_telegram_message(
        "✅ Eurostar Snap watcher has started.\n\n"
        "Watching London → Paris on:\n"
        "• 12 August 2026\n"
        "• 13 August 2026\n"
        "• 14 August 2026"
    )

    while True:
        try:
            check_all_dates()

        except KeyboardInterrupt:
            print("\nBot stopped.")
            break

        except Exception as error:
            print(
                f"Unexpected error: {error}",
                flush=True,
            )

        print(
            f"Waiting "
            f"{CHECK_EVERY_SECONDS // 60} minutes...",
            flush=True,
        )

        time.sleep(CHECK_EVERY_SECONDS)


if __name__ == "__main__":
    main()