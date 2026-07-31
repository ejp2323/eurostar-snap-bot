# Eurostar Snap Telegram Bot

A lightweight Python bot that checks Eurostar Snap ticket availability and sends a Telegram notification when a ticket becomes available.

The bot is designed to run continuously on Railway, so it keeps checking even when your own computer is switched off.

## What it does

* Checks selected Eurostar Snap travel dates every minute
* Watches London St Pancras to Paris Gare du Nord
* Detects any available Snap train, regardless of price or departure time
* Sends a Telegram notification containing:

  * travel date
  * departure time
  * ticket price
  * direct booking link
* Avoids repeatedly alerting for the same departure
* Attempts to recover automatically if Eurostar changes its Next.js build ID

## Current watched dates

The dates are configured in `eurostar_alert.py`:

```python
DATES_TO_CHECK = [
    "2026-08-12",
    "2026-08-13",
    "2026-08-14",
]
```

To watch different dates, edit this list and redeploy the project.

## How it works

The bot queries the JSON endpoint used internally by the Eurostar Snap website.

For each watched date, it:

1. Requests the current Snap availability
2. Reads all available outbound time slots
3. Identifies trains with an available fare
4. Compares them with previously alerted departures
5. Sends a Telegram message for any newly available train
6. Waits one minute and checks again

## Requirements

* Python 3
* A Telegram bot token
* Your Telegram chat ID

Python dependencies are listed in `requirements.txt`.

## Running locally

Clone the repository:

```bash
git clone https://github.com/ejp2323/eurostar-snap-bot.git
cd eurostar-snap-bot
```

Install the dependencies:

```bash
python3 -m pip install -r requirements.txt
```

Create a file named `.env`:

```text
BOT_TOKEN=your_telegram_bot_token
CHAT_ID=your_telegram_chat_id
```

Do not commit the `.env` file. It is excluded through `.gitignore`.

Run the bot:

```bash
python3 eurostar_alert.py
```

Stop it with:

```text
Control + C
```

## Deploying on Railway

1. Create a Railway project
2. Select **Deploy from GitHub repo**
3. Choose this repository
4. Add the following service variables:

```text
BOT_TOKEN
CHAT_ID
```

5. Set the Railway start command to:

```bash
python eurostar_alert.py
```

6. Deploy the service

The Deploy Logs should show a new Eurostar availability check every minute.

## Telegram setup

Create a Telegram bot using `@BotFather`.

Use `/newbot` and follow the instructions to obtain a bot token.

Send a message to the new bot, then retrieve your chat ID using:

```text
https://api.telegram.org/botYOUR_BOT_TOKEN/getUpdates
```

Your chat ID appears inside the returned `chat` object.

Keep the bot token private.

## Configuration

The main configuration values are near the top of `eurostar_alert.py`.

```python
DATES_TO_CHECK = [
    "2026-08-12",
    "2026-08-13",
    "2026-08-14",
]

ORIGIN_ID = "7015400"
DESTINATION_ID = "8727100"

CHECK_EVERY_SECONDS = 60
```

Station identifiers currently used:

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
