#!/usr/bin/env python3
"""Build the currency site.

Fetches a daily rates snapshot, then regenerates:
  - the snapshot + the static rates block + the nav inside index.html
  - one server-rendered page per currency (usd/eur/sar/aed/kwd/gbp)
  - sitemap.xml

Everything a crawler needs (rate, tables, FAQ) is written into the HTML at
build time. No JavaScript is required to see the numbers.
"""
import datetime
import html
import os
import json
import re
import sys
import time
import urllib.request

INDEX = "index.html"
SITE = "https://yfmahmoud.github.io/"
GA_ID = "G-ZDR8NMQ0H1"
GA_TAG = (
    '<script async src="https://www.googletagmanager.com/gtag/js?id=' + GA_ID + '"></script>\n'
    '<script>\n'
    "  window.dataLayer = window.dataLayer || [];\n"
    "  function gtag(){dataLayer.push(arguments);}\n"
    "  gtag('js', new Date());\n"
    "  gtag('config', '" + GA_ID + "');\n"
    '</script>'
)
ZOOM_GUARD = (
    "<style>html,body{touch-action:pan-x pan-y;-webkit-text-size-adjust:100%;"
    "text-size-adjust:100%}</style>\n"
    "<script>\n"
    "  ['gesturestart', 'gesturechange', 'gestureend'].forEach(function (name) {\n"
    "    document.addEventListener(name, function (event) { event.preventDefault(); },"
    " { passive: false });\n"
    "  });\n"
    "  document.addEventListener('touchmove', function (event) {\n"
    "    if (event.touches && event.touches.length > 1) event.preventDefault();\n"
    "  }, { passive: false });\n"
    "</script>"
)
SNAPSHOT_START = "<!-- rates-snapshot:start"
SNAPSHOT_END = "<!-- rates-snapshot:end -->"

PRIMARY = "https://open.er-api.com/v6/latest/EGP"
FALLBACKS = [
    "https://cdn.jsdelivr.net/npm/@fawazahmed0/currency-api@latest/v1/currencies/egp.json",
    "https://latest.currency-api.pages.dev/v1/currencies/egp.json",
]

AR_MONTHS = ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو",
             "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"]

CURRENCIES = [
    {
        "slug": "usd", "code": "USD", "name": "الدولار الأمريكي", "short": "الدولار",
        "unit": "دولار", "amounts": [1, 5, 10, 20, 50, 100, 200, 500, 1000],
        "intro": ("الدولار الأمريكي أكتر عملة المصريين بيدوّروا على سعرها، سواء للسفر أو "
                  "للتحويلات أو للشراء من مواقع برّه. السعر اللي فوق سعر سوق عالمي تقريبي، "
                  "وبيتحدّث تلقائيًا كل يوم، وتاريخ آخر تحديث مكتوب فوق."),
    },
    {
        "slug": "eur", "code": "EUR", "name": "اليورو", "short": "اليورو",
        "unit": "يورو", "amounts": [1, 5, 10, 20, 50, 100, 200, 500, 1000],
        "intro": ("اليورو عملة منطقة اليورو كلها، وبيحتاجه المسافرين لأوروبا والطلبة اللي "
                  "بيدرسوا هناك، وأي حد بيشتري من مواقع أوروبية. السعر فوق سعر سوق عالمي "
                  "تقريبي وبيتحدّث كل يوم."),
    },
    {
        "slug": "sar", "code": "SAR", "name": "الريال السعودي", "short": "الريال",
        "unit": "ريال", "amounts": [1, 5, 10, 20, 50, 100, 200, 500, 1000],
        "intro": ("الريال السعودي مهم لكل اللي شغّالين في السعودية أو بيستلموا تحويلات منها، "
                  "ولمسافري العمرة والحج. السعر فوق سعر سوق عالمي تقريبي وبيتحدّث كل يوم."),
    },
    {
        "slug": "aed", "code": "AED", "name": "الدرهم الإماراتي", "short": "الدرهم",
        "unit": "درهم", "amounts": [1, 5, 10, 20, 50, 100, 200, 500, 1000],
        "intro": ("الدرهم الإماراتي مرتبط بالدولار بسعر ثابت تقريبًا، وده اللي بيخلّي سعره في "
                  "مصر قريب من سعر الدولار. مهم للمصريين اللي شغّالين في الإمارات أو "
                  "بيستلموا تحويلات منها."),
    },
    {
        "slug": "kwd", "code": "KWD", "name": "الدينار الكويتي", "short": "الدينار",
        "unit": "دينار", "amounts": [1, 5, 10, 20, 50, 100, 200, 500],
        "intro": ("الدينار الكويتي من أغلى العملات في العالم، والدينار الواحد بيساوي مبلغ كبير "
                  "بالجنيه المصري، فخد بالك وأنت بتحوّل مبالغ كبيرة. السعر فوق سعر سوق عالمي "
                  "تقريبي وبيتحدّث كل يوم."),
    },
    {
        "slug": "gbp", "code": "GBP", "name": "الجنيه الإسترليني", "short": "الإسترليني",
        "unit": "جنيه إسترليني", "amounts": [1, 5, 10, 20, 50, 100, 200, 500, 1000],
        "intro": ("الجنيه الإسترليني (الباوند) مهم للمصريين اللي بيدرسوا أو بيشتغلوا في "
                  "بريطانيا، وللشراء من مواقع بريطانية. السعر فوق سعر سوق عالمي تقريبي "
                  "وبيتحدّث كل يوم."),
    },
]

EXTRA_CSS = """
  .site-nav{display:flex;flex-wrap:wrap;gap:6px;padding:0 2px 10px;margin:0 0 4px}
  .site-nav a{flex:0 0 auto;border:1px solid var(--line);background:var(--card);color:var(--ink);
    border-radius:999px;padding:7px 11px;font-size:.76rem;font-weight:700;text-decoration:none;
    white-space:nowrap;box-shadow:0 1px 2px rgba(15,23,42,.04)}
  .site-nav a[aria-current="page"]{border-color:var(--accent);background:var(--accent-soft);color:var(--selected)}
  .card + .card{margin-top:16px}
  .sec{font-size:1.02rem;margin:0 0 10px;letter-spacing:-.1px}
  .body-text{margin:0;font-size:.88rem;line-height:1.85;color:var(--subtle)}
  .body-text + .body-text{margin-top:10px}
  .rates-table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums;font-size:.9rem}
  .rates-table th,.rates-table td{padding:11px 4px;border-bottom:1px solid var(--line);text-align:right}
  .rates-table thead th{color:var(--muted);font-size:.74rem;font-weight:700;padding-top:0}
  .rates-table tbody tr:last-child th,.rates-table tbody tr:last-child td{border-bottom:none}
  .rates-table tbody th{font-weight:600;color:var(--subtle)}
  .rates-table td:last-child{font-weight:800}
  .faq h3{font-size:.9rem;margin:16px 0 6px;line-height:1.5}
  .faq h3:first-of-type{margin-top:0}
  .faq p{margin:0;font-size:.86rem;line-height:1.85;color:var(--subtle)}
  .more-links{margin:18px 0 0;display:flex;flex-wrap:wrap;gap:8px}
  .more-links a{flex:1 1 auto;min-width:calc(50% - 4px);text-align:center;text-decoration:none;
    border:1px solid var(--line);background:var(--card);color:var(--ink);border-radius:13px;
    padding:12px 10px;font-size:.84rem;font-weight:700}
  .site-footer{margin-top:22px;text-align:center;color:var(--muted);font-size:.76rem;line-height:1.9}
  .site-footer a{color:var(--accent);text-decoration:none;font-weight:700}
  .updated{font-variant-numeric:tabular-nums}
  .sum-list{list-style:none;margin:12px 0 12px;padding:0;display:grid;gap:8px}
  .sum-list a{display:flex;justify-content:space-between;align-items:center;gap:10px;
    text-decoration:none;color:var(--ink);border:1px solid var(--line);background:var(--input);
    border-radius:13px;padding:12px 13px;font-size:.88rem;font-weight:700}
  .sum-name{color:var(--subtle)}
  .sum-rate{color:var(--accent);font-variant-numeric:tabular-nums;font-weight:800}
"""


def get_json(url, timeout=25):
    req = urllib.request.Request(url, headers={"User-Agent": "rates-build/2.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.load(resp)


def from_primary(data):
    rates = data.get("rates") or {}
    if not rates.get("USD"):
        return None
    return {"base": "EGP", "apiUpdated": data.get("time_last_update_unix"),
            "fetchedAt": int(time.time() * 1000), "rates": rates,
            "dataDate": (datetime.datetime.utcfromtimestamp(data["time_last_update_unix"])
                         .date().isoformat() if data.get("time_last_update_unix") else None)}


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
    day = data.get("date")
    updated = None
    if day:
        try:
            updated = int(time.mktime(time.strptime(day, "%Y-%m-%d")) - time.timezone)
        except ValueError:
            updated = None
    return {"base": "EGP", "apiUpdated": updated, "fetchedAt": int(time.time() * 1000),
            "rates": rates, "dataDate": day}


def fetch_snapshot():
    payload = None
    try:
        payload = from_primary(get_json(PRIMARY))
    except Exception as exc:  # noqa: BLE001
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
        return None
    if not payload.get("dataDate"):
        payload["dataDate"] = datetime.datetime.utcnow().date().isoformat()
    return payload


def num(value, decimals=2):
    return f"{value:,.{decimals}f}"


def rate_decimals(value):
    if value >= 100:
        return 2
    if value >= 1:
        return 2
    return 4


def small(value):
    text = f"{value:.5f}".rstrip("0").rstrip(".")
    return text or "0"


def ar_date(iso_day):
    try:
        day = datetime.date.fromisoformat(iso_day)
    except (TypeError, ValueError):
        day = datetime.datetime.utcnow().date()
    return f"{day.day} {AR_MONTHS[day.month - 1]} {day.year}"


def egp_per_unit(snapshot, code):
    rate = snapshot["rates"].get(code)
    if not rate:
        return None
    return 1.0 / float(rate)


def page_css(index_html):
    """The shared stylesheet: styles.css once it exists, else the home page's block."""
    if os.path.exists("styles.css"):
        with open("styles.css", encoding="utf-8") as fh:
            return fh.read()
    match = re.search(r"<style>(.*?)</style>", index_html, re.S)
    if not match:
        raise SystemExit("no stylesheet found (no styles.css, no <style> in index.html)")
    return match.group(1) + EXTRA_CSS


def theme_script(index_html):
    match = re.search(r"<script>\s*(\(function.*?)</script>", index_html, re.S)
    if not match:
        return ""
    return "<script>\n" + match.group(1) + "</script>"


def nav_html(active_slug):
    items = [("/", "المحوّل", "home")] + [
        (f"/{c['slug']}.html", c["short"], c["slug"]) for c in CURRENCIES
    ]
    links = []
    for href, label, slug in items:
        current = ' aria-current="page"' if slug == active_slug else ""
        links.append(f'<a href="{href}"{current}>{label}</a>')
    return ('<nav class="site-nav" aria-label="صفحات أسعار العملات">'
            + "".join(links) + "</nav>")


def faq_items(snapshot, currency, egp):
    code = currency["code"]
    unit = currency["unit"]
    hundred = 100 * egp
    items = [
        (f"ليه سعر {currency['short']} هنا مختلف عن البنك؟",
         "السعر اللي فوق سعر سوق عالمي تقريبي (متوسط بين الشراء والبيع). البنوك وشركات "
         "الصرافة بتضيف هامش ربح ومصاريف، فالسعر اللي بتدفعه أو بتستلمه بيبقى أعلى أو أقل "
         "شوية من الرقم اللي هنا."),
        ("هل السعر محدّث؟",
         f"أيوه، السعر بيتحدّث تلقائيًا كل يوم من مصدر أسعار صرف عالمي، وتاريخ آخر تحديث "
         f"مكتوب فوق في أعلى الصفحة ({ar_date(snapshot['dataDate'])})."),
        (f"إزاي أحوّل مبلغ من {currency['name']} للجنيه المصري؟",
         f"اضرب المبلغ في سعر الوحدة اللي فوق. مثال: 100 {unit} × {num(egp)} = "
         f"{num(hundred)} جنيه مصري. ولو عايز تحوّل أي مبلغ تاني بسرعة، استخدم المحوّل في "
         f"<a href=\"/\">الصفحة الرئيسية</a>."),
        ("هل السعر للشراء ولا للبيع؟",
         "السعر اللي هنا سعر متوسط، مش سعر شراء ولا بيع لوحده. لو رايح بنك أو صرافة، اسأل عن "
         "سعر الشراء وسعر البيع عندهم قبل ما تحوّل، الفرق بينهم هو اللي بيتحسب في جيبك."),
        ("هل في عمولة أو رسوم؟",
         "الموقع ما بياخدش أي عمولة، والتحويل هنا حساب بسيط بس. لكن البنك أو شركة التحويل "
         "ممكن تاخد رسوم أو هامش في السعر، وده بيتحدد عندهم مش هنا."),
    ]
    return items


def render_currency_page(snapshot, currency, css, script):
    egp = egp_per_unit(snapshot, currency["code"])
    if not egp:
        raise SystemExit(f"no rate for {currency['code']}")
    inverse = float(snapshot["rates"][currency["code"]])
    title = f"سعر {currency['name']} اليوم بالجنيه المصري"
    desc = (f"سعر {currency['name']} اليوم بالجنيه المصري: 1 {currency['unit']} = "
            f"{num(egp)} جنيه. جدول تحويل سريع لمبالغ شائعة، وأسئلة شائعة عن السعر، "
            f"وتحديث يومي تلقائي.")
    url = f"{SITE}{currency['slug']}.html"
    updated = ar_date(snapshot["dataDate"])
    faq = faq_items(snapshot, currency, egp)

    rows = []
    for amount in currency["amounts"]:
        rows.append(
            f'<tr><th scope="row">{num(amount, 0)} {currency["unit"]}</th>'
            f'<td>{num(amount * egp)} جنيه</td></tr>'
        )
    reverse_rows = []
    for amount in (1, 5, 10, 25, 50, 100, 500, 1000):
        reverse_rows.append(
            f'<tr><th scope="row">{num(amount, 0)} جنيه</th>'
            f'<td>{small(amount * inverse)} {currency["unit"]}</td></tr>'
        )

    faq_html = "".join(f"<h3>{html.escape(q)}</h3><p>{a}</p>" for q, a in faq)
    faq_json = json.dumps([
        {"@type": "Question", "name": q,
         "acceptedAnswer": {"@type": "Answer",
                            "text": re.sub(r"<[^>]+>", "", a)}}
        for q, a in faq
    ], ensure_ascii=False)
    ld = ('{"@context":"https://schema.org","@graph":['
          '{"@type":"WebPage","name":' + json.dumps(title, ensure_ascii=False) +
          ',"description":' + json.dumps(desc, ensure_ascii=False) +
          ',"url":' + json.dumps(url) + ',"inLanguage":"ar","dateModified":' +
          json.dumps(snapshot["dataDate"]) +
          ',"isPartOf":{"@type":"WebSite","name":"محوّل العملات","url":' + json.dumps(SITE) + '}},'
          '{"@type":"BreadcrumbList","itemListElement":['
          '{"@type":"ListItem","position":1,"name":"محوّل العملات","item":' + json.dumps(SITE) + '},'
          '{"@type":"ListItem","position":2,"name":' + json.dumps(title, ensure_ascii=False) +
          ',"item":' + json.dumps(url) + '}]},'
          '{"@type":"FAQPage","mainEntity":' + faq_json + '}]}')

    ga = GA_TAG

    others = [c for c in CURRENCIES if c["slug"] != currency["slug"]]
    more = "".join(f'<a href="/{c["slug"]}.html">سعر {c["name"]}</a>' for c in others)

    return f"""<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="utf-8">
{ga}
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1, user-scalable=no, viewport-fit=cover">
<meta name="theme-color" content="#eef2f8">
<title>{html.escape(title)} | محوّل العملات</title>
<meta name="description" content="{html.escape(desc)}">
<link rel="canonical" href="{url}">
<meta property="og:type" content="website">
<meta property="og:title" content="{html.escape(title)}">
<meta property="og:description" content="{html.escape(desc)}">
<meta property="og:url" content="{url}">
<meta property="og:locale" content="ar_EG">
<meta property="og:site_name" content="محوّل العملات">
<meta property="og:image" content="{SITE}og-image.png">
<meta name="twitter:card" content="summary_large_image">
<link rel="icon" href="/favicon.ico" sizes="any">
<link rel="icon" type="image/png" sizes="512x512" href="/favicon-512.png">
<link rel="apple-touch-icon" href="/apple-touch-icon.png">
{script}
{ZOOM_GUARD}
<link rel="stylesheet" href="/styles.css">
<script type="application/ld+json">{ld}</script>
</head>
<body>
<main class="wrap">
{nav_html(currency["slug"])}
  <header>
    <button id="themeToggle" type="button" aria-label="الوضع الليلي" aria-pressed="false" title="الوضع الليلي">
      <svg class="moon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="M20.9 14.3A9 9 0 0 1 9.7 3.1a9.1 9.1 0 1 0 11.2 11.2Z"/></svg>
      <svg class="sun" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.4 1.4m11.2 11.2L19 19M5 19l1.4-1.4M17.6 6.4 19 5"/></svg>
    </button>
    <h1>{html.escape(title)}</h1>
    <p class="sub updated">آخر تحديث: {updated}</p>
  </header>

  <section class="result" aria-label="سعر اليوم">
    <div class="res-label">1 {html.escape(currency['name'])} يساوي</div>
    <div class="res-value">{num(egp)}</div>
    <div class="res-unit">جنيه مصري</div>
    <div class="rate-line">1 جنيه مصري = {small(inverse)} {html.escape(currency['unit'])} · آخر تحديث {updated}</div>
  </section>

  <section class="card">
    <h2 class="sec">تحويل سريع من {html.escape(currency['name'])} للجنيه</h2>
    <table class="rates-table">
      <thead><tr><th scope="col">المبلغ</th><th scope="col">بالجنيه المصري</th></tr></thead>
      <tbody>
        {''.join(rows)}
      </tbody>
    </table>
  </section>

  <section class="card">
    <h2 class="sec">تحويل من الجنيه المصري لـ{html.escape(currency['short'])}</h2>
    <table class="rates-table">
      <thead><tr><th scope="col">المبلغ</th><th scope="col">بال{html.escape(currency['unit'])}</th></tr></thead>
      <tbody>
        {''.join(reverse_rows)}
      </tbody>
    </table>
  </section>

  <section class="card">
    <h2 class="sec">عن سعر {html.escape(currency['name'])} في مصر</h2>
    <p class="body-text">{html.escape(currency['intro'])}</p>
    <p class="body-text">السعر اللي فوق هو سعر وحدة واحدة بالجنيه المصري، وبيتحدّث كل يوم
    تلقائيًا من مصدر أسعار صرف عالمي. لو محتاج تحوّل مبلغ مخصوص، اضرب المبلغ في الرقم اللي
    فوق، أو استخدم <a href="/">المحوّل</a> في الصفحة الرئيسية.</p>
  </section>

  <section class="card faq">
    <h2 class="sec">أسئلة شائعة عن سعر {html.escape(currency['short'])}</h2>
    {faq_html}
  </section>

  <nav class="more-links" aria-label="صفحات عملات تانية">
    {more}
  </nav>

  <footer class="site-footer">
    الأسعار استرشادية وممكن تختلف بسيط عن البنك أو المحوّل اللي بتستخدمه ·<br>
    <a href="/">محوّل العملات</a> · صفحة بسيطة بدون تسجيل · تعمل على الموبايل
  </footer>
</main>
</body>
</html>
"""


def patch_index(index_html, snapshot, css):
    """Keep index.html's snapshot, nav and static rates block current."""
    snapshot_json = json.dumps(
        {k: snapshot[k] for k in ("base", "apiUpdated", "fetchedAt", "rates")},
        ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    block = (SNAPSHOT_START + " (auto-refreshed by .github/workflows/refresh-rates.yml) -->\n"
             '<script id="ratesSnapshot" type="application/json">' + snapshot_json + "</script>\n"
             + SNAPSHOT_END)
    pattern = re.compile(r"<!-- rates-snapshot:start[^>]*-->.*?<!-- rates-snapshot:end -->", re.S)
    if not pattern.search(index_html):
        raise SystemExit("snapshot markers not found in index.html")
    index_html = pattern.sub(lambda _m: block, index_html, count=1)

    # nav
    nav = nav_html("home")
    nav_block = f"<!-- site-nav:start -->\n{nav}\n  <!-- site-nav:end -->"
    nav_pattern = re.compile(r"<!-- site-nav:start -->.*?<!-- site-nav:end -->", re.S)
    if nav_pattern.search(index_html):
        index_html = nav_pattern.sub(lambda _m: nav_block, index_html, count=1)
    else:
        index_html = index_html.replace('<main class="wrap">\n',
                                        '<main class="wrap">\n  ' + nav_block + "\n", 1)

    # static rates summary + last updated
    updated = ar_date(snapshot["dataDate"])
    items = []
    for currency in CURRENCIES:
        egp = egp_per_unit(snapshot, currency["code"])
        if not egp:
            continue
        items.append(
            f'<li><a href="/{currency["slug"]}.html">'
            f'<span class="sum-name">{html.escape(currency["name"])}</span>'
            f'<span class="sum-rate">{num(egp)} جنيه</span></a></li>'
        )
    summary = (
        '<!-- static-rates:start -->\n'
        '  <section class="card static-rates" aria-labelledby="staticRatesHeading">\n'
        '    <h2 id="staticRatesHeading" class="sec">أسعار اليوم بالجنيه المصري</h2>\n'
        '    <p class="body-text updated">آخر تحديث: ' + updated + '</p>\n'
        '    <ul class="sum-list">\n      ' + "\n      ".join(items) + "\n    </ul>\n"
        '    <p class="body-text">اضغط على أي عملة تشوف سعرها وتفاصيل التحويل والأسئلة '
        'الشائعة عنها.</p>\n'
        '  </section>\n'
        '  <!-- static-rates:end -->'
    )
    summary_pattern = re.compile(r"<!-- static-rates:start -->.*?<!-- static-rates:end -->", re.S)
    if summary_pattern.search(index_html):
        index_html = summary_pattern.sub(lambda _m: summary, index_html, count=1)
    else:
        marker = "  <footer>"
        if marker not in index_html:
            raise SystemExit("index.html footer marker not found")
        index_html = index_html.replace(marker, summary + "\n\n" + marker, 1)

    # shared stylesheet (idempotent)
    index_html = re.sub(r"<!-- extra-css:start -->.*?<!-- extra-css:end -->", "", index_html, flags=re.S)
    if "googletagmanager.com/gtag/js" not in index_html:
        index_html = index_html.replace('<meta charset="utf-8">',
                                        '<meta charset="utf-8">\n' + GA_TAG, 1)

    if 'href="/styles.css"' not in index_html:
        index_html = re.sub(r"<style>.*?</style>",
                            '<link rel="stylesheet" href="/styles.css">', index_html,
                            count=1, flags=re.S)
    return index_html


def main():
    snapshot = fetch_snapshot()
    if not snapshot:
        print("no source produced rates; leaving files unchanged")
        return 1

    with open(INDEX, encoding="utf-8") as fh:
        index_html = fh.read()

    css = page_css(index_html)
    script = theme_script(index_html)
    with open("styles.css", "w", encoding="utf-8") as fh:
        fh.write(css)

    index_html = patch_index(index_html, snapshot, css)
    with open(INDEX, "w", encoding="utf-8") as fh:
        fh.write(index_html)

    written = []
    for currency in CURRENCIES:
        page = render_currency_page(snapshot, currency, css, script)
        name = f"{currency['slug']}.html"
        with open(name, "w", encoding="utf-8") as fh:
            fh.write(page)
        written.append(name)

    urls = [SITE] + [f"{SITE}{c['slug']}.html" for c in CURRENCIES]
    sitemap = ['<?xml version="1.0" encoding="UTF-8"?>',
               '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for url in urls:
        sitemap.append("  <url>")
        sitemap.append(f"    <loc>{url}</loc>")
        sitemap.append(f"    <lastmod>{snapshot['dataDate']}</lastmod>")
        sitemap.append("    <changefreq>daily</changefreq>")
        sitemap.append(f"    <priority>{'1.0' if url == SITE else '0.8'}</priority>")
        sitemap.append("  </url>")
    sitemap.append("</urlset>")
    with open("sitemap.xml", "w", encoding="utf-8") as fh:
        fh.write("\n".join(sitemap) + "\n")

    print("data date:", snapshot["dataDate"], "| USD", num(egp_per_unit(snapshot, "USD")))
    print("wrote:", ", ".join([INDEX, "styles.css"] + written + ["sitemap.xml"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
