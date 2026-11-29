"""Read-only probe for the user's chosen source: https://tennisstats.com/ .
This script does not edit Matches.txt, send Telegram messages, or touch production workflows.
"""
import re
import json
from urllib.parse import urljoin, urlparse
import requests
from bs4 import BeautifulSoup

BASE = "https://tennisstats.com/"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; TennisStatsComReadOnlyProbe/1.0)"}
SESSION = requests.Session()
SESSION.headers.update(HEADERS)


def clean(node):
    return node.get_text(" ", strip=True) if node else ""


def main():
    r = SESSION.get(BASE, timeout=30)
    print("BOARD_HTTP:", r.status_code)
    print("BOARD_FINAL_URL:", r.url)
    print("BOARD_BYTES:", len(r.content))
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")
    print("TITLE:", clean(soup.title))

    # The public board uses H2H detail links with a numeric suffix.
    links = []
    for a in soup.select('a[href*="/h2h/"]'):
        href = urljoin(BASE, a.get("href", ""))
        m = re.search(r"-(\d+)/?$", urlparse(href).path)
        if not m:
            continue
        label = clean(a)
        panel = a.find_parent(class_=re.compile(r"league|tournament", re.I))
        context = clean(panel)[:500] if panel else ""
        item = (m.group(1), href, label, context)
        if item not in links:
            links.append(item)

    print("H2H_LINKS_FOUND:", len(links))
    for item in links[:35]:
        print("BOARD_MATCH_LINK:", "|".join(item[:3]), "| CONTEXT:", item[3])

    # Inspect a representative sample of real detail pages (live, finished,
    # and scheduled if present) without making assumptions about status.
    inspected = set()
    for match_id, url, label, context in links[:12]:
        if match_id in inspected:
            continue
        inspected.add(match_id)
        try:
            page = SESSION.get(url, timeout=30)
            print("\nDETAIL:", url, "| HTTP:", page.status_code, "| BYTES:", len(page.content))
            if not page.ok:
                continue
            detail = BeautifulSoup(page.text, "html.parser")
            title = clean(detail.title)
            h1 = clean(detail.find("h1"))
            body = clean(detail.body)
            print("DETAIL_TITLE:", title)
            print("DETAIL_H1:", h1)
            # Capture relevant match status, set scores, and format text.
            lines = [x.strip() for x in detail.stripped_strings]
            for i, line in enumerate(lines):
                if re.search(r"live match|match stats|set [1-5]|best of|3 sets|5 sets|finished|in play|retired|walkover|cancelled", line, re.I):
                    print("DETAIL_SIGNAL:", " | ".join(lines[max(0, i-2):min(len(lines), i+5)])[:600])
            # Inspect likely structured data and script sources.
            for node in detail.select('script[type="application/ld+json"]'):
                raw = node.string or node.get_text()
                print("DETAIL_JSONLD:", raw[:1200])
            for node in detail.select("script[src]")[:12]:
                print("DETAIL_SCRIPT:", urljoin(url, node.get("src", "")))
            # Print compact HTML context around format/status clues.
            for needle in ("bestOf", "best_of", "best of", "matchFormat", "match_format", "LIVE MATCH"):
                pos = page.text.lower().find(needle.lower())
                if pos >= 0:
                    print("RAW_CONTEXT", needle, ":", page.text[max(0, pos-250):pos+700].replace("\\n", " ")[:950])
        except requests.RequestException as exc:
            print("DETAIL_ERROR:", url, repr(exc))

    print("\nBOARD_SCRIPT_SOURCES:")
    for node in soup.select("script[src]")[:30]:
        print(urljoin(BASE, node.get("src", "")))
    print("\nPROBE_COMPLETE_READ_ONLY")


if __name__ == "__main__":
    main()
