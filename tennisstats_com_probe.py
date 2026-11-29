"""Read-only test of public TennisStats.com routes.
No Cloudflare bypass, private endpoint guessing, watchlist edits, or Telegram sends.
"""
import re
import requests
from bs4 import BeautifulSoup

BASE = "https://tennisstats.com"
PUBLIC_PATHS = [
    "/", "/robots.txt", "/sitemap.xml", "/sitemap_index.xml",
    "/manifest.json", "/site.webmanifest", "/favicon.ico",
    "/api", "/about", "/contact",
    "/h2h/ignacio-antonio-becerra-otarola-vs-lawrence-bataljin-738407",
]
HEADERS = {
    "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

def main():
    session = requests.Session()
    for path in PUBLIC_PATHS:
        url = BASE + path
        try:
            r = session.get(url, headers=HEADERS, timeout=20)
            print("\nPATH:", path, "HTTP:", r.status_code,
                  "TYPE:", r.headers.get("content-type"),
                  "SERVER:", r.headers.get("server"),
                  "BYTES:", len(r.content),
                  "FINAL:", r.url)
            if "text" in r.headers.get("content-type", "") or "json" in r.headers.get("content-type", ""):
                body = re.sub(r"\\s+", " ", r.text[:700])
                print("BODY:", body)
                if r.ok and path in ("/", "/about", "/contact"):
                    soup = BeautifulSoup(r.text, "html.parser")
                    for a in soup.select("a[href]"):
                        href = a.get("href", "")
                        if any(k in href.lower() for k in ("live", "score", "match", "api", "json", "feed")):
                            print("PUBLIC_LINK:", href, a.get_text(" ", strip=True)[:100])
        except requests.RequestException as exc:
            print("ERROR:", path, repr(exc))
    print("\nSTANDARD_PUBLIC_ROUTE_TEST_COMPLETE")

if __name__ == "__main__":
    main()
