"""Read-only probe of TennisStats247's live-board HTML for parser design."""
import re
import requests
from pathlib import Path

URL = "https://www.tennisstats247.com/"
WATCHLIST = Path("Matches.txt")


def main():
    response = requests.get(
        URL,
        headers={"User-Agent": "Mozilla/5.0 (compatible; TennisAlertIdentityAudit/1.0)"},
        timeout=30,
    )
    print("HTTP STATUS:", response.status_code)
    print("FINAL URL:", response.url)
    print("CONTENT TYPE:", response.headers.get("content-type", ""))
    response.raise_for_status()
    html = response.text
    print("HTML BYTES:", len(html.encode("utf-8")))
    title = re.search(r"<title[^>]*>(.*?)</title>", html, re.I | re.S)
    print("PAGE TITLE:", re.sub(r"\\s+", " ", title.group(1)).strip() if title else "not found")
    print("SCRIPT SOURCES:")
    for src in re.findall(r'<script[^>]+src=["\']([^"\']+)', html, re.I):
        print(" ", src)

    targets = []
    for line in WATCHLIST.read_text(encoding="utf-8").splitlines():
        if " | " in line:
            targets.extend(part.strip() for part in line.split(" | "))
    print("WATCHLIST PLAYER TOKENS:", len(targets))
    lower = html.lower()
    for name in targets:
        pos = lower.find(name.lower())
        if pos < 0:
            print("PLAYER NOT FOUND IN RAW HTML:", name)
            continue
        start, end = max(0, pos - 900), min(len(html), pos + len(name) + 1400)
        snippet = re.sub(r"\\s+", " ", html[start:end])
        print("PLAYER HTML CONTEXT:", name)
        print(snippet[:2500])

    print("PROBE COMPLETE — no files were changed.")


if __name__ == "__main__":
    main()
