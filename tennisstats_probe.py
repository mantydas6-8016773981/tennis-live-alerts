"""Read-only TennisStats247 board parser probe."""
import json
import re
import requests
from bs4 import BeautifulSoup
from pathlib import Path

URL = "https://www.tennisstats247.com/"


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
    soup = BeautifulSoup(response.text, "html.parser")
    print("HTML BYTES:", len(response.content))
    print("PAGE TITLE:", soup.title.get_text(" ", strip=True) if soup.title else "not found")

    print("\nJSON-LD SPORTS EVENTS:")
    jsonld_count = 0
    for node in soup.select('script[type="application/ld+json"]'):
        try:
            payload = json.loads(node.string or node.get_text())
        except (json.JSONDecodeError, TypeError):
            continue
        objects = payload if isinstance(payload, list) else [payload]
        for obj in objects:
            if not isinstance(obj, dict) or obj.get("@type") != "SportsEvent":
                continue
            jsonld_count += 1
            competitors = [p.get("name", "") for p in obj.get("competitor", []) if isinstance(p, dict)]
            print("EVENT:", obj.get("name"), "| DATE:", obj.get("startDate"),
                  "| TOURNAMENT:", (obj.get("superEvent") or {}).get("name"),
                  "| PLAYERS:", " vs ".join(competitors))
    print("JSON-LD EVENT COUNT:", jsonld_count)

    print("\nMATCH CARDS:")
    seen = set()
    count = 0
    for player_row in soup.select("div.match-player-row"):
        card = player_row.parent.parent
        rows = card.select("div.match-player-row")
        if len(rows) != 2:
            continue
        p1 = rows[0].get_text(" ", strip=True)
        p2 = rows[1].get_text(" ", strip=True)
        key = (id(card), p1, p2)
        if key in seen:
            continue
        seen.add(key)
        time_box = card.select_one(".match-time-col")
        action_box = card.select_one(".match-action-col")
        panel = card.find_parent("div", class_="league-panel")
        tournament = panel.select_one(".tournament-link") if panel else None
        score_box = card.select_one(".set-scores")
        if action_box and action_box.select_one(".match-status--live-label"):
            status = "live"
        elif time_box and time_box.select_one(".match-status--ft"):
            status = "finished"
        elif time_box and time_box.select_one(".live-text"):
            status = "live"
        elif time_box and time_box.select_one(".local-time"):
            status = "scheduled"
        else:
            status = "unknown"
        href = action_box.select_one("a.h2h-link") if action_box else None
        print(
            "CARD:", p1, "|", p2,
            "| STATUS:", status,
            "| SET SCORES:", score_box.get_text(" ", strip=True) if score_box else "",
            "| TOURNAMENT:", tournament.get_text(" ", strip=True) if tournament else "unknown",
            "| H2H URL:", href.get("href") if href else "none",
        )
        count += 1
    print("MATCH CARD COUNT:", count)
    print("PROBE COMPLETE — no files were changed.")


if __name__ == "__main__":
    main()
