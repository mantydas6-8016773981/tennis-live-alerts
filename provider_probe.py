"""Probe candidate independent providers from the same GitHub Actions network used in production."""
import requests

TARGETS = {
    "flashscore_live": "https://www.flashscore.com/tennis/",
    "tennisexplorer_results": "https://www.tennisexplorer.com/results/",
}

def main():
    session = requests.Session()
    headers = {"User-Agent": "Mozilla/5.0 (compatible; TennisAlertsProviderProbe/1.0)"}
    failed = False
    for name, url in TARGETS.items():
        try:
            response = session.get(url, headers=headers, timeout=25)
            body = response.text
            print(f"PROVIDER={name} HTTP={response.status_code} BYTES={len(response.content)} FINAL_URL={response.url}")
            print(f"CONTENT_TYPE={response.headers.get('content-type', '')}")
            print(f"BLOCK_MARKERS={any(x in body.casefold() for x in ('access denied', 'request blocked', 'captcha', 'cloudflare'))}")
            print(f"HTML_MARKERS={{'html': '<html' in body.casefold(), 'script': '<script' in body.casefold(), 'tennis': 'tennis' in body.casefold()}}")
            if response.status_code != 200 or len(response.content) < 500:
                failed = True
        except requests.RequestException as exc:
            failed = True
            print(f"PROVIDER={name} ERROR={type(exc).__name__}: {exc}")
    if failed:
        raise SystemExit("At least one candidate provider is not reliably reachable from Actions.")
    print("PROBE COMPLETE: reachability only; parsing and match coverage are NOT yet validated.")

if __name__ == "__main__":
    main()
