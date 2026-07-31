import requests

token = "8949527801:AAEslMhH1WPpXB_rQVz8wMHejdwF91sRJP8"

url = f"https://api.telegram.org/bot{token}/getUpdates"

print(requests.get(url).json())