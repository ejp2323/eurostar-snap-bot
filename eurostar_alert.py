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

# Telegram settings. These come from your .env file or
# Railway Variables, never from this file.
BOT_TOKEN = (os.getenv("BOT_TOKEN") or "").strip()  # ignore stray spaces

# One or more Telegram chat IDs to alert, separated by commas,
# e.g. 8645835006,1234567890 (you, then your partner).
# The old single CHAT_ID variable still works too.
CHAT_IDS = [
    chat_id.strip()
    for chat_id in (
        os.getenv("CHAT_IDS") or os.getenv("CHAT_ID") or ""
    ).split(",")
    if chat_id.strip()
]

PARIS = "8727100"   # Paris Gare du Nord
LONDON = "7015400"  # London St Pancras

STATION_NAMES = {
    PARIS: "Paris",
    LONDON: "London",
}

# Each line is one search: (date, from station, to station).
SEARCHES = [
    ("2026-12-31", PARIS, LONDON),   # outbound
    ("2027-01-03", LONDON, PARIS),   # return option 1
    ("2027-01-04", LONDON, PARIS),   # return option 2
]


def route_name(origin, destination):
    """e.g. 'Paris to London'."""
    return f"{STATION_NAMES[origin]} to {STATION_NAMES[destination]}"

CHECK_EVERY_SECONDS = 300  # 5 minutes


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
current_build_id = "AhkMv8mhQH1K0SEMzHsra"  # checked 18 Dec 2026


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

    if not CHAT_IDS:
        raise RuntimeError(
            "CHAT_IDS is missing. Add it to your .env file "
            "or Railway Variables."
        )


# ============================================================
# TELEGRAM
# ============================================================

def send_alert(message):
    """Send the same Telegram message to every chat in CHAT_IDS."""

    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"

    for chat_id in CHAT_IDS:
        response = requests.post(
            url,
            json={
                "chat_id": chat_id,
                "text": message,
                "disable_web_page_preview": True,
            },
            timeout=20,
        )

        if response.ok:
            print(f"Telegram sent to {chat_id}", flush=True)
        else:
            # Keep going so one bad chat ID doesn't block the other.
            print(
                f"Telegram to {chat_id} FAILED: "
                f"{response.status_code} {response.text}",
                flush=True,
            )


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
        "origin": SEARCHES[0][1],
        "destination": SEARCHES[0][2],
        "outbound": SEARCHES[0][0],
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

def request_availability(date, origin, destination, build_id):
    """Make one request to Eurostar's availability endpoint."""

    params = {
        "adult": "1",
        "origin": origin,
        "destination": destination,
        "outbound": date,
        "outslot": "06:00",
    }

    return requests.get(
        make_api_url(build_id),
        params=params,
        headers=HEADERS,
        timeout=20,
    )


def fetch_available_trains(date, origin, destination):
    """
    Fetch every available Snap train for one date.

    If Eurostar changed its build ID, discover the new value
    and retry automatically.
    """

    global current_build_id

    response = request_availability(
        date, origin, destination, current_build_id
    )

    # 404 or 403 can both mean the build ID is out of date.
    if response.status_code in (403, 404):
        print(
            "Eurostar BUILD_ID appears outdated. "
            "Discovering the new one..."
        )

        current_build_id = discover_build_id()

        print(f"New BUILD_ID: {current_build_id}")

        response = request_availability(
            date,
            origin,
            destination,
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


def make_booking_url(date, origin, destination):
    """Create the normal Snap booking URL."""

    query = urlencode(
        {
            "adult": 1,
            "origin": origin,
            "destination": destination,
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

    for date, origin, destination in SEARCHES:
        route = route_name(origin, destination)
        label = f"{date} {route}"

        try:
            trains = fetch_available_trains(date, origin, destination)

        except Exception as error:
            print(
                f"{label}: ERROR — {error}",
                flush=True,
            )
            continue

        if not trains:
            print(
                f"{label}: no available Snap trains",
                flush=True,
            )
            continue

        print(
            f"{label}: FOUND {len(trains)} "
            "available train(s)",
            flush=True,
        )

        for train in trains:
            time_string = train["time"]
            price = train["price"]

            # Price is deliberately not part of the key.
            # A particular date and departure time alerts once.
            alert_key = f"{date}-{origin}-{destination}-{time_string}"

            if alert_key in alerted:
                print(
                    f"  Already alerted: "
                    f"{label} at {time_string}",
                    flush=True,
                )
                continue

            new_trains.append(
                {
                    "date": date,
                    "origin": origin,
                    "destination": destination,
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
        ]

        searches_with_alerts = sorted(
            {
                (train["date"], train["origin"], train["destination"])
                for train in new_trains
            }
        )

        for date, origin, destination in searches_with_alerts:
            lines.append(f"{route_name(origin, destination)}, {date}")

            trains_on_date = [
                train
                for train in new_trains
                if (train["date"], train["origin"], train["destination"])
                == (date, origin, destination)
            ]

            for train in trains_on_date:
                lines.append(
                    f"- {train['time']}: price {train['price']}"
                )

            lines.append(
                f"Book: {make_booking_url(date, origin, destination)}"
            )
            lines.append("")

        send_alert("\n".join(lines).strip())

        print(
            f"Alert sent for "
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
    for date, origin, destination in SEARCHES:
        print(f"Watching {route_name(origin, destination)} on {date}")
    print(f"Checking every {CHECK_EVERY_SECONDS // 60} minutes")
    print("Press Control + C to stop")
    print("========================================")

    send_alert(
        "✅ Elijah's Eurostar bot is now watching Snap tickets Paris to London on Thu 31 Dec, "
        "and London to Paris on Sun 3 and Mon 4 Jan. "
        "You'll get a message here if any appear."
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