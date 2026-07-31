import requests

BOT_TOKEN = "8949527801:AAEslMhH1WPpXB_rQVz8wMHejdwF91sRJP8"
CHAT_ID = "8645835006"

message = "🎉 Congratulations! Your Eurostar bot can send Telegram messages."

url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"

response = requests.post(
    url,
    data={
        "chat_id": CHAT_ID,
        "text": message
    }
)

print(response.json())