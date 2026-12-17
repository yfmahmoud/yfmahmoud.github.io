#!/usr/bin/env python3
"""Refresh the rates snapshot embedded in index.html.

The page fetches live rates in the browser, but crawlers and slow or
blocked networks only ever see the HTML. This keeps the numbers in the
HTML fresh so the page is never empty.
"""
import json
import re
import sys
import time
import urllib.request

INDEX = "index.html"
PRIMARY = "https://open.er-api.com/v6/latest/EGP"
FALLBACKS = [
    "https://cdn.jsdelivr.net/npm/@fawazahmed0/currency-api@latest/v1/currencies/egp.json",
    "https://latest.currency-api.pages.dev/v1/currencies/egp.json",
]
START = "<!-- rates-snapshot:start"
END = "<!-- rates-snapshot:end -->"


def get_json(url, timeout=25):
    req = urllib.request.Request(url, headers={"User-Agent": "rates-snapshot/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.load(resp)


def from_primary(data):
    rates = data.get("rates") or {}
    if not rates.get("USD"):
        return None
    return {
        "base": "EGP",
        "apiUpdated": data.get("time_last_update_unix"),
        "fetchedAt": int(time.time() * 1000),
        "rates": rates,
    }


def from_fallback(data):
    src = data.get("egp") or data.get("rates") or {}
    rates = {}
    for key, value in src.items():
        code = str(key).upper()
        if len(code) != 3 or not code.isalpha():
            continue
        try:
            num = float(value)
        except (TypeError, ValueError):
            continue
        if num > 0:
            rates[code] = num
    if not rates.get("USD"):
        return None
    rates["EGP"] = 1
    updated = None
    day = data.get("date")
    if day:
        try:
            updated = int(time.mktime(time.strptime(day, "%Y-%m-%d")) - time.timezone)
        except ValueError:
            updated = None
    return {"base": "EGP", "apiUpdated": updated, "fetchedAt": int(time.time() * 1000), "rates": rates}


def main():
    payload = None
    try:
        payload = from_primary(get_json(PRIMARY))
    except Exception as exc:  # noqa: BLE001 - any network/parse failure falls through
        print("primary source failed:", exc)
    if not payload:
        for url in FALLBACKS:
            try:
                payload = from_fallback(get_json(url))
            except Exception as exc:  # noqa: BLE001
                print("fallback failed:", url, exc)
                payload = None
            if payload:
                break
    if not payload:
        print("no source produced rates; leaving index.html unchanged")
        return 1

    snapshot = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    with open(INDEX, encoding="utf-8") as fh:
        html = fh.read()

    pattern = re.compile(r"<!-- rates-snapshot:start[^>]*-->.*?<!-- rates-snapshot:end -->", re.S)
    if not pattern.search(html):
        print("snapshot markers not found in", INDEX)
        return 1
    block = (START + " (auto-refreshed by .github/workflows/refresh-rates.yml) -->\n"
             '<script id="ratesSnapshot" type="application/json">' + snapshot + "</script>\n"
             + END)
    html = pattern.sub(lambda _m: block, html, count=1)
    with open(INDEX, "w", encoding="utf-8") as fh:
        fh.write(html)
    print("snapshot updated:", len(payload["rates"]), "currencies, USD", payload["rates"]["USD"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
