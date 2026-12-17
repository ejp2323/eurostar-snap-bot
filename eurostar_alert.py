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

# Twilio (SMS) settings. These come from your .env file or
# Railway Variables, never from this file.
TWILIO_ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID")
TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN")
TWILIO_FROM_NUMBER = os.getenv("TWILIO_FROM_NUMBER")

# One or more phone numbers to text, separated by commas,
# in international format, e.g. +447700900123,+447700900456
TEXT_TO_NUMBERS = [
    number.strip()
    for number in os.getenv("TEXT_TO_NUMBERS", "").split(",")
    if number.strip()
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
current_build_id = "uWYrhIJsckTh0nz_ufvNg"


# ============================================================
# VALIDATION
# ============================================================

def validate_settings():
    """Stop immediately if any Twilio setting is missing."""

    required = {
        "TWILIO_ACCOUNT_SID": TWILIO_ACCOUNT_SID,
        "TWILIO_AUTH_TOKEN": TWILIO_AUTH_TOKEN,
        "TWILIO_FROM_NUMBER": TWILIO_FROM_NUMBER,
        "TEXT_TO_NUMBERS": TEXT_TO_NUMBERS,
    }

    for name, value in required.items():
        if not value:
            raise RuntimeError(
                f"{name} is missing. Add it to your .env file "
                "or Railway Variables."
            )


# ============================================================
# TEXT MESSAGES (TWILIO SMS)
# ============================================================

def send_text_message(message):
    """Send the same text message to every number in TEXT_TO_NUMBERS."""

    url = (
        "https://api.twilio.com/2010-04-01/Accounts/"
        f"{TWILIO_ACCOUNT_SID}/Messages.json"
    )

    for number in TEXT_TO_NUMBERS:
        response = requests.post(
            url,
            data={
                "From": TWILIO_FROM_NUMBER,
                "To": number,
                "Body": message,
            },
            auth=(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN),
            timeout=20,
        )

        if response.ok:
            print(f"Text sent to {number}", flush=True)
        else:
            # Keep going so one bad number doesn't block the other.
            print(
                f"Text to {number} FAILED: "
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

    if response.status_code == 404:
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
    one text message.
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
            "Automated alert from Elijah's Eurostar bot:",
            "SNAP TICKETS AVAILABLE",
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

        send_text_message("\n".join(lines).strip())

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
    print("Eurostar Snap text alert bot")
    for date, origin, destination in SEARCHES:
        print(f"Watching {route_name(origin, destination)} on {date}")
    print(f"Checking every {CHECK_EVERY_SECONDS // 60} minutes")
    print("Press Control + C to stop")
    print("========================================")

    send_text_message(
        "Automated message from Elijah's Eurostar bot: "
        "now watching Snap tickets Paris to London on Thu 31 Dec, "
        "and London to Paris on Sun 3 and Mon 4 Jan. "
        "You'll get a text if any appear."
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