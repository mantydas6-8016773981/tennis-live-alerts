"""Read-only connectivity probe for the user's chosen TennisStats.com source.
No watchlist edits, Telegram sends, or production workflow changes.
"""
import re
import requests
from urllib.parse import urljoin, urlparse
from bs4 import BeautifulSoup

URLS = [
    "https://tennisstats.com/",
    "https://www.tennisstats.com/",
    "http://tennisstats.com/",
    "https://tennisstats.com/h2h/ignacio-antonio-becerra-otarola-vs-lawrence-bataljin-738407",
]
USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1",
]

def main():
    for url in URLS:
        for ua in USER_AGENTS:
            headers = {
                "User-Agent": ua,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
                "Accept-Language": "en-US,en;q=0.9",
                "Cache-Control": "no-cache",
                "Pragma": "no-cache",
                "Referer": "https://www.google.com/",
            }
            try:
                r = requests.get(url, headers=headers, timeout=25, allow_redirects=True)
                print("\nURL:", url)
                print("UA_TYPE:", "mobile" if "iPhone" in ua else "desktop")
                print("HTTP:", r.status_code, "| FINAL:", r.url, "| BYTES:", len(r.content))
                print("SERVER:", r.headers.get("server"), "| CONTENT_TYPE:", r.headers.get("content-type"))
                soup = BeautifulSoup(r.text, "html.parser")
                print("TITLE:", soup.title.get_text(" ", strip=True) if soup.title else "none")
                if r.status_code != 200:
                    print("BODY_PREVIEW:", re.sub(r"\\s+", " ", r.text[:900]))
                else:
                    print("PAGE_TEXT_PREVIEW:", soup.get_text(" ", strip=True)[:1200])
                    links = []
                    for a in soup.select('a[href*="/h2h/"]'):
                        href = urljoin(r.url, a.get("href", ""))
                        m = re.search(r"-(\\d+)/?$", urlparse(href).path)
                        if m:
                            links.append((m.group(1), href, a.get_text(" ", strip=True)))
                    print("H2H_MATCH_LINKS:", len(links))
                    for item in links[:15]:
                        print("MATCH:", item)
            except requests.RequestException as exc:
                print("REQUEST_ERROR:", url, repr(exc))
    print("\nCONNECTIVITY_PROBE_COMPLETE")

if __name__ == "__main__":
    main()
