"""Read-only TennisStats247 board parser probe; inspect identity fields on match cards."""
import json
import re
import requests
from bs4 import BeautifulSoup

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

    print("\nJAVASCRIPT SOURCES:")
    for node in soup.select("script[src]"):
        print("SCRIPT:", node.get("src"))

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

    print("\nJAVASCRIPT API / MATCH ENDPOINT SCAN:")
    for node in soup.select("script[src]"):
        src = node.get("src")
        if not src:
            continue
        js_url = src if src.startswith("http") else "https://www.tennisstats247.com" + src
        try:
            js_response = requests.get(js_url, headers={"User-Agent": "Mozilla/5.0"}, timeout=20)
            print("JS:", src, "| HTTP:", js_response.status_code, "| BYTES:", len(js_response.content))
            if not js_response.ok:
                continue
            js_text = js_response.text
            patterns = [
                r"""["']([^"' ]*(?:api|match|event|fixture|score|live)[^"' ]*)["']""",
                r"""https?://[^"' ]+""",
            ]
            found = set()
            for pattern in patterns:
                for match in re.findall(pattern, js_text, re.I):
                    value = match[:240]
                    if re.search(r"api|match|event|fixture|score|live", value, re.I):
                        found.add(value)
            for value in sorted(found)[:60]:
                print("  ROUTE/STRING:", value)
        except requests.RequestException as exc:
            print("JS FETCH ERROR:", src, repr(exc))

    print("\nSERVER-RENDERED MATCH DATA / API ROUTE CHECK:")
    for pattern, label in [
        (r"""["'](?:id|matchId|eventId|tournamentId|player1Id|player2Id)["']\s*:\s*[^,}]{1,100}""", "MATCH FIELD"),
        (r"""["'](?:/api/[^"']+|https?://[^"']+)["']""", "API URL"),
        (r"""(?:fetch|axios\.(?:get|post))\s*\([^)]{1,300}\)""", "NETWORK CALL"),
    ]:
        values = list(dict.fromkeys(re.findall(pattern, response.text, re.I)))
        print(label, "COUNT:", len(values))
        for value in values[:80]:
            print(" ", value[:300])

    print("\nMATCH CARDS AND IDENTITY ATTRIBUTES:")
    count = 0
    for player_row in soup.select("div.match-player-row"):
        card = player_row.parent.parent
        rows = card.select("div.match-player-row")
        if len(rows) != 2:
            continue
        p1 = rows[0].get_text(" ", strip=True)
        p2 = rows[1].get_text(" ", strip=True)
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
        links = [(a.get_text(" ", strip=True), a.get("href")) for a in card.select("a[href]")]
        print("CARD:", p1, "|", p2, "| STATUS:", status,
              "| SETS:", score_box.get_text(" ", strip=True) if score_box else "",
              "| TOURNAMENT:", tournament.get_text(" ", strip=True) if tournament else "unknown",
              "| LINKS:", links)
        node = card
        for depth in range(4):
            if node is None:
                break
            attrs = {k: v for k, v in node.attrs.items()
                     if k.startswith("data-") or k in ("id", "class", "href")}
            if attrs:
                print("  ANCESTOR", depth, "ATTRS:", attrs)
            node = node.parent
        count += 1
    print("MATCH CARD COUNT:", count)
    print("\nPOTENTIAL MATCH IDENTIFIER STRINGS:")
    for pattern in (r"matchId", r"match_id", r"eventId", r"event_id", r"fixtureId", r"data-match"):
        hits = list(re.finditer(pattern, response.text, re.I))
        print(pattern, "COUNT:", len(hits))
        for hit in hits[:8]:
            print("  CONTEXT:", response.text[max(0, hit.start()-100):hit.end()+180].replace("\\n", " ")[:300])

    print("\nTARGETED IDENTITY CONTEXT:")
    selected = None
    for player_row in soup.select("div.match-player-row"):
        card = player_row.parent.parent
        rows = card.select("div.match-player-row")
        if len(rows) != 2:
            continue
        names = [r.get_text(" ", strip=True) for r in rows]
        if "/" in names[0] or "/" in names[1]:
            continue
        h2h = [(a.get_text(" ", strip=True), a.get("href")) for a in card.select("a[href*='/h2h/']")]
        if h2h:
            selected = (card, names, h2h)
            break
    if selected:
        card, names, h2h = selected
        panel = card.find_parent("div", class_="league-panel")
        print("PAIR:", names, "| H2H PLAYER IDS:", h2h)
        print("CARD HTML:", str(card)[:2200])
        print("LEAGUE PANEL HTML:", str(panel)[:4500] if panel else "not found")
        for name in names:
            pos = response.text.find(name.split(" ")[0])
            print("RAW HTML NAME CONTEXT:", name, "| POSITION:", pos)
            if pos >= 0:
                print(response.text[max(0,pos-700):pos+1300])
    else:
        print("NO SINGLES CARD WITH H2H LINK FOUND IN THIS BOARD SNAPSHOT.")

    print("\\nMATCH OBJECT CLIENT COMPONENT CONTEXT:")
    for node in soup.select("script[src]"):
        src = node.get("src") or ""
        if "1_2f6t30oy88d.js" not in src:
            continue
        js_url = src if src.startswith("http") else "https://www.tennisstats247.com" + src
        js_text = requests.get(js_url, headers={"User-Agent": "Mozilla/5.0"}, timeout=20).text
        for needle in ("e.matches.map", "match.id", "match.player1Id", "match.p1Id", "match.p1Name"):
            pos = js_text.find(needle)
            print("NEEDLE:", needle, "| FOUND:", pos)
            if pos >= 0:
                print("CONTEXT:", js_text[max(0,pos-900):pos+1400])
        break


    print("\\nMATCH FORMAT / SCORE SEMANTICS SCAN:")
    for node in soup.select("script[src]"):
        src = node.get("src") or ""
        if "1_2f6t30oy88d.js" not in src:
            continue
        js_url = src if src.startswith("http") else "https://www.tennisstats247.com" + src
        js_text = requests.get(js_url, headers={"User-Agent": "Mozilla/5.0"}, timeout=20).text
        for needle in ("bestOf", "best_of", "match.format", "match.status", "setScores", "set_scores", "currentSet", "setsWon"):
            positions = [m.start() for m in re.finditer(re.escape(needle), js_text, re.I)]
            print("FORMAT NEEDLE:", needle, "| COUNT:", len(positions))
            for pos in positions[:4]:
                print("  CONTEXT:", js_text[max(0,pos-450):pos+750])
        break

    print("\nMATCH DETAIL PAGE FORMAT CHECK:")
    checked = 0
    seen = set()
    for link in soup.select('a.h2h-link[href*="/h2h/"]'):
        href = link.get("href", "")
        if not href or href in seen:
            continue
        seen.add(href)
        detail_url = href if href.startswith("http") else "https://www.tennisstats247.com" + href
        try:
            detail = requests.get(detail_url, headers={"User-Agent": "Mozilla/5.0"}, timeout=20)
            print("DETAIL:", detail_url, "| HTTP:", detail.status_code, "| BYTES:", len(detail.content))
            if detail.ok:
                page = BeautifulSoup(detail.text, "html.parser")
                page_text = page.get_text(" ", strip=True)
                for term in ("best of 3", "best-of-3", "best of 5", "best-of-5", "BO3", "BO5", "match format"):
                    pos = page_text.casefold().find(term.casefold())
                    if pos >= 0:
                        print("DETAIL FORMAT TEXT:", page_text[max(0,pos-120):pos+220])
                for term in ("bestOf", "best_of", "matchFormat", "match_format", "numberOfSets"):
                    hits = list(re.finditer(term, detail.text, re.I))
                    if hits:
                        print("DETAIL FORMAT FIELD:", term, "| COUNT:", len(hits))
                        for hit in hits[:3]:
                            print("  ", detail.text[max(0,hit.start()-150):hit.end()+250][:450])
            checked += 1
        except requests.RequestException as exc:
            print("DETAIL FETCH ERROR:", repr(exc))
        if checked >= 3:
            break

    print("\nTOURNAMENT PAGE FORMAT CHECK:")
    tournament_urls = []
    for node in soup.select("a.tournament-link[href]"):
        href = node.get("href", "")
        if href and href not in tournament_urls:
            tournament_urls.append(href)
    for href in tournament_urls[:3]:
        page_url = href if href.startswith("http") else "https://www.tennisstats247.com" + href
        try:
            page_response = requests.get(page_url, headers={"User-Agent": "Mozilla/5.0"}, timeout=20)
            print("TOURNAMENT:", page_url, "| HTTP:", page_response.status_code, "| BYTES:", len(page_response.content))
            if page_response.ok:
                page = BeautifulSoup(page_response.text, "html.parser")
                page_text = page.get_text(" ", strip=True)
                for term in ("best of 3", "best-of-3", "best of 5", "best-of-5", "BO3", "BO5", "best of three", "best of five"):
                    pos = page_text.casefold().find(term.casefold())
                    if pos >= 0:
                        print("TOURNAMENT FORMAT TEXT:", page_text[max(0,pos-160):pos+260])
                for term in ("bestOf", "best_of", "matchFormat", "match_format", "numberOfSets", "maxSets", "formatName"):
                    hits = list(re.finditer(term, page_response.text, re.I))
                    if hits:
                        print("TOURNAMENT FORMAT FIELD:", term, "| COUNT:", len(hits))
                        for hit in hits[:3]:
                            print("  ", page_response.text[max(0,hit.start()-900):hit.end()+600][:1500])
        except requests.RequestException as exc:
            print("TOURNAMENT FETCH ERROR:", repr(exc))

    print("\nALL BOARD TOURNAMENT NUMBER-OF-SETS AUDIT:")
    for node in soup.select("a.tournament-link[href]"):
        href = node.get("href", "")
        if not href:
            continue
        page_url = href if href.startswith("http") else "https://www.tennisstats247.com" + href
        try:
            page_response = requests.get(page_url, headers={"User-Agent": "Mozilla/5.0"}, timeout=20)
            if not page_response.ok:
                print("TOURNAMENT AUDIT HTTP:", page_url, page_response.status_code)
                continue
            decoded = page_response.text.replace('\\\\"', '"' )
            objects = re.findall(r'\{"id":\d+,"tournamentId":.*?"stageName":(?:null|"[^"]*")\}', decoded, re.S)
            counts = {}
            samples = []
            for raw_obj in objects:
                try:
                    obj = json.loads(raw_obj)
                except json.JSONDecodeError:
                    continue
                if "p1Name" not in obj or "p2Name" not in obj:
                    continue
                val = obj.get("numberOfSets")
                counts[str(val)] = counts.get(str(val), 0) + 1
                if len(samples) < 3:
                    samples.append((obj.get("p1Name"), obj.get("p2Name"), val, obj.get("status"), obj.get("id")))
            print("TOURNAMENT AUDIT:", href, "| objects:", len(objects), "| counts:", counts, "| samples:", samples)
        except requests.RequestException as exc:
            print("TOURNAMENT AUDIT ERROR:", href, repr(exc))

    print("PROBE COMPLETE — read-only; no repository data changed.")


if __name__ == "__main__":
    main()
