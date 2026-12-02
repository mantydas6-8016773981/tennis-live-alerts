"""Capture Skyfair247 browser network diagnostics without sending alerts."""
from __future__ import annotations

import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from playwright.sync_api import sync_playwright

OUT = Path("playwright_diagnostics")
OUT.mkdir(exist_ok=True)
TARGET_URL = os.environ.get(
    "SKYFAIR247_PAGE_URL",
    "https://www.faire247.live/d/dash/inplay",
)
MAX_CAPTURE_BYTES = 300_000
MAX_HTTP_RECORDS = 20
MAX_WS_RECORDS = 20

http_records: list[dict] = []
ws_records: list[dict] = []
errors: list[str] = []


def safe_url(url: str) -> str:
    parts = urlsplit(url)
    # Keep path for endpoint identification, but omit query strings that may
    # contain session or tracking values.
    return urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))


def on_response(response):
    if len(http_records) >= MAX_HTTP_RECORDS:
        return
    try:
        headers = response.headers
        content_type = headers.get("content-type", "")
        if "json" not in content_type.lower() and "text" not in content_type.lower():
            return
        body = response.body()
        if len(body) > MAX_CAPTURE_BYTES:
            body = body[:MAX_CAPTURE_BYTES]
            truncated = True
        else:
            truncated = False
        text_body = body.decode("utf-8", errors="replace")
        record = {
            "url": safe_url(response.url),
            "status": response.status,
            "content_type": content_type,
            "body_truncated": truncated,
            "body": text_body,
        }
        # Only store responses that look potentially useful for event/score
        # detection, plus JSON API responses for schema discovery.
        if "json" in content_type.lower() or re.search(
            r"tennis|event|market|score|inplay|live", text_body[:10000], re.I
        ):
            http_records.append(record)
    except Exception as exc:
        errors.append(f"response_capture: {type(exc).__name__}: {exc}")


def on_websocket(ws):
    def received(payload):
        if len(ws_records) >= MAX_WS_RECORDS:
            return
        try:
            if isinstance(payload, bytes):
                payload = payload.decode("utf-8", errors="replace")
            value = str(payload)
            ws_records.append({
                "url": safe_url(ws.url),
                "direction": "received",
                "payload": value[:MAX_CAPTURE_BYTES],
                "truncated": len(value) > MAX_CAPTURE_BYTES,
            })
        except Exception as exc:
            errors.append(f"websocket_capture: {type(exc).__name__}: {exc}")
    ws.on("framereceived", received)


report = {
    "captured_at_utc": datetime.now(timezone.utc).isoformat(),
    "target_url": safe_url(TARGET_URL),
    "navigation": {},
    "dom": {},
    "http_response_count": 0,
    "websocket_frame_count": 0,
    "errors": errors,
}

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    context = browser.new_context(
        user_agent=(
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/131.0.0.0 Safari/537.36"
        ),
        viewport={"width": 1366, "height": 768},
        locale="en-IN",
        timezone_id="Asia/Kolkata",
    )
    page = context.new_page()
    page.on("response", on_response)
    page.on("websocket", on_websocket)

    try:
        response = page.goto(TARGET_URL, wait_until="domcontentloaded", timeout=45000)
        report["navigation"] = {
            "http_status": response.status if response else None,
            "final_url": safe_url(page.url),
            "title": page.title(),
        }
    except Exception as exc:
        report["navigation"] = {
            "final_url": safe_url(page.url),
            "error": f"{type(exc).__name__}: {exc}",
        }
        errors.append(f"navigation: {type(exc).__name__}: {exc}")

    # Give polling requests and WebSocket updates time to arrive.
    page.wait_for_timeout(25000)

    try:
        report["dom"] = page.evaluate("""() => {
          const selectors = [
            '.in-play', '.live-match', '.active-score',
            '[class*="inplay"]', '[class*="live"]',
            '[class*="score"]'
          ];
          const counts = {};
          for (const selector of selectors) {
            try { counts[selector] = document.querySelectorAll(selector).length; }
            catch (_) { counts[selector] = -1; }
          }
          return {
            body_text_start: (document.body?.innerText || '').slice(0, 5000),
            selector_counts: counts,
            document_ready_state: document.readyState
          };
        }""")
        page.screenshot(path=str(OUT / "debug.png"), full_page=True)
    except Exception as exc:
        errors.append(f"dom_capture: {type(exc).__name__}: {exc}")

    context.close()
    browser.close()

report["http_response_count"] = len(http_records)
report["websocket_frame_count"] = len(ws_records)
report["errors"] = errors

(OUT / "report.json").write_text(
    json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
)
(OUT / "http_responses.json").write_text(
    json.dumps(http_records, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
)
(OUT / "websocket_frames.json").write_text(
    json.dumps(ws_records, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
)

print("PLAYWRIGHT_DIAGNOSTIC_REPORT", json.dumps({
    "navigation": report["navigation"],
    "http_response_count": report["http_response_count"],
    "websocket_frame_count": report["websocket_frame_count"],
    "dom_selector_counts": report.get("dom", {}).get("selector_counts", {}),
    "errors": errors,
}, ensure_ascii=False))
