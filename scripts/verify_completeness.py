import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import requests
from bs4 import BeautifulSoup

BASE = "http://14.139.238.229:8080"
STATE_FILE = Path(__file__).resolve().parent.parent / "data" / ".scraper_state.json"

state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
downloaded_handles = set()
for k in state["downloaded"]:
    h = k.split("::")[0]
    downloaded_handles.add(h)

print("Unique item handles in .scraper_state.json:", len(downloaded_handles))

def fetch_page(offset):
    url = f"{BASE}/xmlui/browse?type=title&rpp=100&offset={offset}"
    r = requests.get(url, timeout=20)
    soup = BeautifulSoup(r.text, "html.parser")
    ul = soup.find("ul", class_="ds-artifact-list")
    handles = []
    if ul:
        for li in ul.find_all("li", class_="ds-artifact-item", recursive=False):
            a = li.find("a", href=True)
            if a and "/handle/" in a["href"]:
                handles.append((a["href"], a.get_text(strip=True)))
    return handles

all_site_items = {}
with ThreadPoolExecutor(max_workers=8) as pool:
    for batch in pool.map(fetch_page, range(0, 3400, 100)):
        for href, title in batch:
            all_site_items[href] = title

print("Unique item handles in site-wide browse:", len(all_site_items))
missing = {h: t for h, t in all_site_items.items() if h not in downloaded_handles}
print("Missing from downloaded_handles:", len(missing))
for h, t in list(missing.items())[:30]:
    print(" ", h, "->", t)
