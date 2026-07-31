import requests

BUILD_ID = "uWYrhIJsckTh0nz_ufvNg"

url = f"https://snap.eurostar.com/_next/data/{BUILD_ID}/uk-en/search.json"

params = {
    "adult": "1",
    "origin": "7015400",
    "destination": "8727100",
    "outbound": "2026-08-12",
    "outslot": "06:00",
}

headers = {
    "User-Agent": "Mozilla/5.0",
    "X-Nextjs-Data": "1",
}

response = requests.get(
    url,
    params=params,
    headers=headers,
    timeout=20,
)

print("Status code:", response.status_code)
print("Final URL:", response.url)
print(response.text[:1000])