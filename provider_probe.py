"""Inspect candidate provider pages for real, parseable tennis match structures.

This is a diagnostic only. HTTP 200 is not treated as proof that a provider
can supply the watchlist or that its data is safe to use for alerts/cleanup.
"""
from urllib.parse import urljoin
import re

import requests
from bs4 import BeautifulSoup

TARGETS = {
    "flashscore_live": "https://www.flashscore.com/tennis/",
    "tennisexplorer_results": "https://www.tennisexplorer.com/results/",
    "tennisstats247_live": "https://www.tennisstats247.com/",
    "skyfair_mirror_inplay": "https://fair247.live/in-play?tab=in-play",
    "skyfair_alt_inplay": "https://skyxch.vip/in-play?tab=in-play",
}
HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
}
BLOCK_MARKERS = (
    "access denied", "request blocked", "captcha", "cloudflare",
    "verify you are human", "unusual traffic",
)


def compact(value, limit=240):
    return re.sub(r"\\s+", " ", str(value or "")).strip()[:limit]


def inspect_page(name, url, session):
    response = session.get(url, headers=HEADERS, timeout=30)
    body = response.text
    soup = BeautifulSoup(body, "html.parser")
    blocked = any(marker in body.casefold() for marker in BLOCK_MARKERS)
    print(
        f"PROVIDER={name} HTTP={response.status_code} "
        f"BYTES={len(response.content)} FINAL_URL={response.url}"
    )
    print(f"CONTENT_TYPE={response.headers.get('content-type', '')}")
    print(f"BLOCKED_OR_CHALLENGE={blocked}")
    print(f"TITLE={compact(soup.title.get_text(' ', strip=True) if soup.title else '')}")

    scripts = []
    for tag in soup.select("script[src]"):
        src = urljoin(response.url, tag.get("src", ""))
        if src and src not in scripts:
            scripts.append(src)
    print(f"EXTERNAL_SCRIPT_COUNT={len(scripts)}")
    for src in scripts[:12]:
        print("SCRIPT_URL:", src)

    if name.startswith("skyfair_"):
        from skyfair_source import parse_live_board
        parsed_skyfair = parse_live_board(body)
        print(f"SKYFAIR PARSED LIVE TENNIS ROWS={len(parsed_skyfair)}")
        for match in parsed_skyfair:
            print("SKYFAIR PARSED:", match.status, match.player1, "vs", match.player2, "| sets:", match.sets, "| score:", match.set_scores, "| format:", match.match_format, "| id:", match.event_key)
        print("SKYFAIR_HEADINGS:", [compact(h.get_text(" ", strip=True), 80) for h in soup.find_all(["h1", "h2", "h3", "h4"])[:30]])
        for tag in soup.select("script[src]")[:20]:
            print("SKYFAIR_SCRIPT:", urljoin(response.url, tag.get("src", "")))
        print("SKYFAIR_VISIBLE_TEXT:", compact(soup.get_text(" ", strip=True), 1800))
        print("SKYFAIR_MATCH_LINKS:", [compact(a.get_text(" ", strip=True), 180) + " || " + str(a.get("href")) for a in soup.find_all("a") if re.search(r"tennis|in.play|live|\d+\)\s*\d+", a.get_text(" ", strip=True), re.I)][:40])
    if name == "tennisstats247_live":
        from tennisstats_source import parse_board_html
        parsed = parse_board_html(body, response.url)
        print(f"TENNISSTATS247 PARSED MATCHES={len(parsed)}")
        for match in parsed[:30]:
            print("TENNISSTATS247 MATCH:", match.status, match.tournament_name, "|", match.player1, "vs", match.player2, "| sets:", match.sets, "| scores:", match.set_scores, "| format:", match.match_format)
        from tennisstats247_alerts import load_alert_watchlist, fetch_watchlist_matches, is_alert_candidate
        watchlist = load_alert_watchlist()
        matched = fetch_watchlist_matches(watchlist)
        print(f"TENNISSTATS247 WATCHLIST={len(watchlist)} ENRICHED_MATCHES={len(matched)}")
        for match in matched:
            print("TENNISSTATS247 WATCHED:", match.status, match.tournament_name, "|", match.player1, "vs", match.player2, "| sets:", match.sets, "| scores:", match.set_scores, "| format:", match.match_format, "| DECIDER:", is_alert_candidate(match))
    tables = soup.find_all("table")
    print(f"TABLE_COUNT={len(tables)}")
    for index, table in enumerate(tables[:8], 1):
        rows = table.find_all("tr")
        print(f"TABLE_{index}_ROWS={len(rows)}")
        for row in rows[1:3]:
            print(f"TABLE_{index}_ROW_HTML:", str(row)[:1800])
        for row in rows[:4]:
            cells = [compact(cell.get_text(" ", strip=True), 100)
                     for cell in row.find_all(["th", "td"])]
            if cells:
                print(f"TABLE_{index}_SAMPLE:", " | ".join(cells[:8]))

    # Print only short visible text samples from likely match containers.
    candidates = []
    selectors = (
        "[class*=event]", "[class*=match]", "[class*=game]",
        "[data-event-id]", "[data-testid*=match]",
    )
    for selector in selectors:
        for node in soup.select(selector)[:30]:
            sample = compact(node.get_text(" ", strip=True), 220)
            if sample and len(sample) >= 12 and sample not in candidates:
                candidates.append(sample)
    print(f"MATCH_CONTAINER_CANDIDATES={len(candidates)}")
    for sample in candidates[:12]:
        print("MATCH_SAMPLE:", sample)

    if response.status_code != 200 or len(response.content) < 500 or blocked:
        raise RuntimeError(f"{name} did not return an unblocked usable HTML response")
    return {
        "name": name,
        "status": response.status_code,
        "tables": len(tables),
        "scripts": len(scripts),
        "match_candidates": len(candidates),
        "blocked": blocked,
    }


def main():
    session = requests.Session()
    results = []
    errors = []
    for name, url in TARGETS.items():
        try:
            results.append(inspect_page(name, url, session))
        except (requests.RequestException, RuntimeError) as exc:
            errors.append(f"{name}: {type(exc).__name__}: {exc}")
            print(f"PROVIDER_ERROR={errors[-1]}")

    print("=== DIAGNOSTIC SUMMARY ===")
    for result in results:
        print(
            f"{result['name']}: HTTP={result['status']} "
            f"tables={result['tables']} scripts={result['scripts']} "
            f"match_container_candidates={result['match_candidates']}"
        )
    if errors:
        raise SystemExit("Provider page inspection failed: " + "; ".join(errors))
    print(
        "DIAGNOSTIC ONLY: no match parser, player-identity coverage, "
        "score validation, or independent provider integration is certified."
    )


if __name__ == "__main__":
    main()
