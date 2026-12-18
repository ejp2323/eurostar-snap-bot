# Eurostar Snap Telegram Bot

A lightweight Python bot that checks Eurostar Snap ticket availability and sends a Telegram notification when a ticket becomes available.

The bot is designed to run continuously on Railway, so it keeps checking even when your own computer is switched off.

## What it does

* Checks selected Eurostar Snap travel dates every 5 minutes
* Watches Paris Gare du Nord and London St Pancras, in either direction
* Detects any available Snap train, regardless of price or departure time
* Sends a Telegram message (to one or more people) containing:

  * travel date
  * departure time
  * ticket price
  * direct booking link
* Avoids repeatedly alerting for the same departure
* Attempts to recover automatically if Eurostar changes its Next.js build ID

## Current watched dates

The dates are configured in `eurostar_alert.py`:

```python
SEARCHES = [
    ("2026-12-31", PARIS, LONDON),   # outbound
    ("2027-01-03", LONDON, PARIS),   # return option 1
    ("2027-01-04", LONDON, PARIS),   # return option 2
]
```

Each line is one date and direction. To watch different trains, edit this list and redeploy.

## How it works

The bot queries the JSON endpoint used internally by the Eurostar Snap website.

For each watched date, it:

1. Requests the current Snap availability
2. Reads all available outbound time slots
3. Identifies trains with an available fare
4. Compares them with previously alerted departures
5. Sends a Telegram message for any newly available train
6. Waits 5 minutes and checks again

## Requirements

* Python 3
* A Telegram bot token (from @BotFather)
* The Telegram chat ID of everyone who should get alerts

Python dependencies are listed in `requirements.txt`.

## Settings (secrets)

Never put these in the code. Locally they go in a `.env` file; on Railway they go in **Variables**.

```text
BOT_TOKEN=your_telegram_bot_token
CHAT_IDS=111111111,222222222
```

`CHAT_IDS` can hold one or more chat IDs, separated by commas (no spaces).

## Telegram setup

1. In Telegram, message `@BotFather`, send `/newbot` (or `/token` for an existing bot) and copy the token.
2. Each person who wants alerts opens the bot in Telegram and presses **Start** (or sends it any message).
3. Visit `https://api.telegram.org/botYOUR_BOT_TOKEN/getUpdates` and note each `"chat":{"id": ...}` number.

## Running locally

```bash
python3 -m pip install -r requirements.txt
python3 eurostar_alert.py
```

Stop it with `Control + C`.

## Deploying on Railway

1. Railway project -> **Deploy from GitHub repo** -> this repository
2. Add `BOT_TOKEN` and `CHAT_IDS` under **Variables**
3. Start command: `python eurostar_alert.py`
4. Deploy. The Deploy Logs show a check every 5 minutes.

## Configuration

The settings are near the top of `eurostar_alert.py`: the `SEARCHES` list above, and `CHECK_EVERY_SECONDS = 300` (5 minutes).

Station identifiers:

```text
7015400 — London St Pancras
8727100 — Paris Gare du Nord
```

## Important limitations

This project relies on an internal endpoint used by the Eurostar Snap website. Eurostar may change the endpoint, response structure, or access rules without notice.

The automatic build-ID recovery helps with some website deployments, but it cannot guarantee that the bot will continue working after every future Eurostar website change.

Railway storage may also be reset during redeployment. If that happens, the bot may send another alert for a train it previously detected.

## Security

Never place your Telegram bot token directly inside the Python source code.

Use:

* a local `.env` file when running on your own computer
* Railway service variables when deploying to Railway

The following files are excluded from Git:

```text
.env
eurostar_alert_state.json
__pycache__/
*.pyc
```

## Disclaimer

This project is not affiliated with, endorsed by, or supported by Eurostar.

Use it responsibly and avoid excessively frequent requests.
