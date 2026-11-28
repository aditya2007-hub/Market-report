"""
Free Indian market report -> email (v2: summary cards, sectors, movers, 52-week range, breadth).
Data: yfinance (free) | News: RSS (free) | Summary: Gemini free tier (optional) | Email: Gmail SMTP (free)
Env vars: GMAIL_USER, GMAIL_APP_PASSWORD, TO_EMAIL, [GEMINI_API_KEY], [GEMINI_MODEL], [REPORT_MODE=daily|weekly], [DRY_RUN=1]
"""
import os, json, html, smtplib, datetime as dt, time
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from urllib.parse import urlparse

import feedparser
import requests
import yfinance as yf

MODE = os.getenv("REPORT_MODE", "daily").lower()               # daily | weekly
GEMINI_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")   # check current free model in Google AI Studio
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
LOOKBACK = 1 if MODE == "daily" else 5
PERIOD_LABEL = "1-Day" if MODE == "daily" else "1-Week"

# ---------------- Instruments (edit freely; failed symbols are skipped) ----------------
INDICES = {"Nifty 50": "^NSEI", "Sensex": "^BSESN", "Bank Nifty": "^NSEBANK", "India VIX": "^INDIAVIX"}
SECTORS = {
    "IT": "^CNXIT", "Auto": "^CNXAUTO", "FMCG": "^CNXFMCG", "Pharma": "^CNXPHARMA",
    "Metal": "^CNXMETAL", "Energy": "^CNXENERGY", "Realty": "^CNXREALTY",
    "Infra": "^CNXINFRA", "PSU Bank": "^CNXPSUBANK", "Media": "^CNXMEDIA",
}
GLOBAL = {"S&P 500": "^GSPC", "Nasdaq": "^IXIC", "Nikkei 225": "^N225", "Hang Seng": "^HSI", "FTSE 100": "^FTSE"}
MACRO = {"USD/INR": "INR=X", "Dollar Index": "DX-Y.NYB", "Brent Crude ($)": "BZ=F", "Gold ($)": "GC=F", "US 10Y Yield (%)": "^TNX"}
NIFTY50 = ("ADANIENT ADANIPORTS APOLLOHOSP ASIANPAINT AXISBANK BAJAJ-AUTO BAJFINANCE BAJAJFINSV BPCL BHARTIARTL "
           "BRITANNIA CIPLA COALINDIA DRREDDY EICHERMOT GRASIM HCLTECH HDFCBANK HDFCLIFE HEROMOTOCO HINDALCO "
           "HINDUNILVR ICICIBANK ITC INDUSINDBK INFY JSWSTEEL KOTAKBANK LT M&M MARUTI NTPC NESTLEIND ONGC "
           "POWERGRID RELIANCE SBILIFE SBIN SUNPHARMA TCS TATACONSUM TATAMOTORS TATASTEEL TECHM TITAN TRENT "
           "ULTRACEMCO WIPRO SHRIRAMFIN BEL").split()

FEEDS = {  # RSS URLs can change; if one stops working, replace it.
    "Markets": [
        "https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms",
        "https://www.moneycontrol.com/rss/marketreports.xml",
        "https://www.livemint.com/rss/markets",
        "https://www.business-standard.com/rss/markets-106.rss",
    ],
    "Business": [
        "https://www.moneycontrol.com/rss/business.xml",
        "https://www.livemint.com/rss/companies",
        "https://www.business-standard.com/rss/companies-101.rss",
    ],
    "Macro & Economy": [
        "https://economictimes.indiatimes.com/news/economy/rssfeeds/1373380680.cms",
        "https://www.livemint.com/rss/economy",
        "https://www.business-standard.com/rss/economy-102.rss",
    ],
}

PAGE_URL = os.getenv("PAGE_URL", "")   # optional: your GitHub Pages link, shown as a button in the email
GREEN, RED, NAVY, GREY = "#0a8f3c", "#c62828", "#1a3c6e", "#6b7280"


# ---------------- Data ----------------
def download(symbols, period):
    try:
        return yf.download(list(symbols), period=period, group_by="ticker", progress=False,
                           auto_adjust=True, threads=True)
    except Exception as e:
        print(f"[warn] download failed: {e}")
        return None


def series(df, sym):
    try:
        s = df[sym]["Close"].dropna()
        return s if len(s) >= 2 else None
    except Exception:
        return None


def metrics(s):
    if s is None:
        return None
    n = min(LOOKBACK, len(s) - 1)
    m = min(21, len(s) - 1)
    last, base, base1m = float(s.iloc[-1]), float(s.iloc[-1 - n]), float(s.iloc[-1 - m])
    d = {"last": last, "chg": last - base, "pct": (last - base) / base * 100,
         "pct1m": (last - base1m) / base1m * 100}
    if len(s) >= 150:
        lo, hi = float(s.min()), float(s.max())
        d["pos"] = (last - lo) / (hi - lo) * 100 if hi > lo else 50.0
        d["lo"], d["hi"] = lo, hi
    return d


def collect(group, df):
    return [(name, metrics(series(df, sym))) for name, sym in group.items() if metrics(series(df, sym))]


def get_market():
    allsyms = {**INDICES, **SECTORS, **GLOBAL, **MACRO}
    df = download(allsyms.values(), "1y")
    data = {
        "indices": collect(INDICES, df) if df is not None else [],
        "sectors": collect(SECTORS, df) if df is not None else [],
        "global": collect(GLOBAL, df) if df is not None else [],
        "macro": collect(MACRO, df) if df is not None else [],
    }
    stock_map = {s: f"{s}.NS" for s in NIFTY50}
    sdf = download(stock_map.values(), "1mo")
    stocks = []
    if sdf is not None:
        for name, sym in stock_map.items():
            m = metrics(series(sdf, sym))
            if m:
                stocks.append((name, m))
    data["stocks"] = stocks
    hist = {}
    if df is not None:
        for name, sym in {**INDICES, **GLOBAL}.items():
            sr = series(df, sym)
            if sr is not None:
                tail = sr.iloc[-60:]
                hist[name] = {"dates": [d.strftime("%Y-%m-%d") for d in tail.index],
                              "values": [round(float(v), 2) for v in tail.values]}
    data["history"] = hist
    return data


def get_news():
    max_age = 36 if MODE == "daily" else 24 * 7
    per_cat = 6 if MODE == "daily" else 10
    cutoff = time.time() - max_age * 3600
    out, seen = {}, set()
    for cat, urls in FEEDS.items():
        items = []
        for url in urls:
            try:
                feed = feedparser.parse(url)
                src = urlparse(url).netloc.replace("www.", "").split(".")[0].title()
                for e in feed.entries:
                    title = (e.get("title") or "").strip()
                    if not title or title.lower() in seen:
                        continue
                    ts = e.get("published_parsed") or e.get("updated_parsed")
                    if ts and time.mktime(ts) < cutoff:
                        continue
                    seen.add(title.lower())
                    items.append((time.mktime(ts) if ts else 0, title, e.get("link", ""), src))
            except Exception as ex:
                print(f"[warn] feed failed {url}: {ex}")
        items.sort(reverse=True)
        out[cat] = items[:per_cat]
    return out


# ---------------- Analysis ----------------
def get(data, key, name):
    for n, m in data[key]:
        if n == name:
            return m
    return None


def breadth(data):
    adv = sum(1 for _, m in data["stocks"] if m["pct"] > 0)
    dec = sum(1 for _, m in data["stocks"] if m["pct"] < 0)
    return adv, dec


def mood(data):
    nifty = get(data, "indices", "Nifty 50")
    if not nifty:
        return "N/A", GREY
    th = 0.5 if MODE == "daily" else 1.0
    p = nifty["pct"]
    if p > th:
        return "BULLISH", GREEN
    if p < -th:
        return "BEARISH", RED
    return "RANGE-BOUND", "#b7791f"


def auto_points(data):
    pts = []
    nifty, sensex, vix = get(data, "indices", "Nifty 50"), get(data, "indices", "Sensex"), get(data, "indices", "India VIX")
    word = "session" if MODE == "daily" else "week"
    if nifty:
        s = f"Nifty 50 {'rose' if nifty['pct'] >= 0 else 'fell'} {abs(nifty['pct']):.2f}% to {nifty['last']:,.0f} this {word}"
        if sensex:
            s += f"; Sensex {sensex['pct']:+.2f}% at {sensex['last']:,.0f}"
        pts.append(s + ".")
    adv, dec = breadth(data)
    if adv + dec:
        pts.append(f"Breadth: {adv} Nifty 50 stocks advanced vs {dec} declined.")
    if data["sectors"]:
        ss = sorted(data["sectors"], key=lambda x: x[1]["pct"])
        pts.append(f"Best sector: {ss[-1][0]} ({ss[-1][1]['pct']:+.2f}%); weakest: {ss[0][0]} ({ss[0][1]['pct']:+.2f}%).")
    if data["stocks"]:
        st = sorted(data["stocks"], key=lambda x: x[1]["pct"])
        pts.append(f"Top gainer: {st[-1][0]} ({st[-1][1]['pct']:+.2f}%); top loser: {st[0][0]} ({st[0][1]['pct']:+.2f}%).")
    if vix:
        pts.append(f"India VIX at {vix['last']:.2f} ({vix['pct']:+.2f}%), "
                   f"{'volatility rising' if vix['pct'] > 0 else 'volatility easing'}.")
    inr, brent = get(data, "macro", "USD/INR"), get(data, "macro", "Brent Crude ($)")
    if inr and brent:
        pts.append(f"USD/INR at {inr['last']:.2f} ({inr['pct']:+.2f}%); Brent crude at ${brent['last']:.1f} ({brent['pct']:+.2f}%).")
    return pts


def ai_summary(data, news):
    if not GEMINI_KEY:
        return None

    def fmt(key):
        return "\n".join(f"{n}: {m['last']:,.2f} ({m['pct']:+.2f}% {PERIOD_LABEL}, {m['pct1m']:+.2f}% 1M)" for n, m in data[key])

    st = sorted(data["stocks"], key=lambda x: x[1]["pct"])
    movers = ", ".join(f"{n} {m['pct']:+.1f}%" for n, m in st[-5:][::-1]) + " | LOSERS: " + \
             ", ".join(f"{n} {m['pct']:+.1f}%" for n, m in st[:5])
    adv, dec = breadth(data)
    heads = "\n".join(f"[{c}] {t}" for c, items in news.items() for _, t, _, _ in items)
    period = "today's session" if MODE == "daily" else "this past week"
    prompt = (
        f"You are a markets analyst writing a {MODE} Indian market brief for a finance student.\n"
        f"Use ONLY the data and headlines below. Do not invent numbers, causes or events. "
        f"If a cause isn't in the headlines, say it is not clear from the news.\n"
        f"Output plain text. Section lines start with '## ', bullets start with '- '. Use exactly these sections:\n"
        f"## Key Takeaways (4-5 punchy bullets on {period})\n## Why Markets Moved (2-3 bullets)\n"
        f"## Business Highlights (3-4 bullets)\n## Macro Watch (3 bullets)\n## What to Watch Next (2-3 bullets)\n"
        f"Max 400 words, no intro or outro.\n\n"
        f"INDICES:\n{fmt('indices')}\n\nSECTORS:\n{fmt('sectors')}\n\nGLOBAL:\n{fmt('global')}\n\n"
        f"MACRO:\n{fmt('macro')}\n\nNIFTY50 BREADTH: {adv} up, {dec} down\nGAINERS: {movers}\n\nHEADLINES:\n{heads}"
    )
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"
    try:
        r = requests.post(url, params={"key": GEMINI_KEY}, timeout=60,
                          json={"contents": [{"parts": [{"text": prompt}]}]})
        r.raise_for_status()
        return r.json()["candidates"][0]["content"]["parts"][0]["text"]
    except Exception as e:
        print(f"[warn] Gemini failed, using auto summary: {e}")
        return None


# ---------------- HTML ----------------
def color(v):
    return GREEN if v >= 0 else RED


def h2(text):
    return (f"<div style='margin:22px 0 8px;padding-bottom:4px;border-bottom:2px solid {NAVY};"
            f"color:{NAVY};font-size:15px;font-weight:bold;letter-spacing:.3px'>{html.escape(text)}</div>")


def text_to_html(text):
    out, in_list = [], False
    for line in text.splitlines():
        line = line.strip().replace("**", "")
        if line.startswith(("- ", "* ")):
            if not in_list:
                out.append("<ul style='margin:4px 0 4px 18px;padding:0'>")
                in_list = True
            out.append(f"<li style='margin:3px 0'>{html.escape(line[2:])}</li>")
            continue
        if in_list:
            out.append("</ul>")
            in_list = False
        if line.startswith("#"):
            out.append(f"<div style='margin:14px 0 4px;color:{NAVY};font-weight:bold;font-size:14px'>"
                       f"{html.escape(line.lstrip('# '))}</div>")
        elif line:
            out.append(f"<p style='margin:5px 0'>{html.escape(line)}</p>")
    if in_list:
        out.append("</ul>")
    return "\n".join(out)


def cards(data):
    cells = ""
    for name in INDICES:
        m = get(data, "indices", name)
        if not m:
            continue
        c = color(m["pct"]) if name != "India VIX" else (RED if m["pct"] >= 0 else GREEN)
        cells += (f"<td style='width:25%;padding:4px'><div style='background:#fff;border:1px solid #e3e8f0;"
                  f"border-radius:8px;padding:10px 8px;text-align:center'>"
                  f"<div style='font-size:11px;color:{GREY}'>{html.escape(name)}</div>"
                  f"<div style='font-size:17px;font-weight:bold;color:#111'>{m['last']:,.2f}</div>"
                  f"<div style='font-size:12px;font-weight:bold;color:{c}'>{m['pct']:+.2f}%</div></div></td>")
    return f"<table style='width:100%;border-collapse:collapse'><tr>{cells}</tr></table>"


def range_bar(pos):
    return (f"<div style='width:70px;height:6px;background:#e3e8f0;border-radius:3px;position:relative'>"
            f"<div style='width:{pos:.0f}%;height:6px;background:{NAVY};border-radius:3px'></div></div>")


def table(rows, show52=False, inverse=False):
    if not rows:
        return f"<p style='color:{GREY}'>Data unavailable.</p>"
    th = f"style='padding:6px 8px;text-align:right;font-size:12px;color:{GREY}'"
    head = (f"<tr style='background:#eef2f8'><th style='padding:6px 8px;text-align:left;font-size:12px;color:{GREY}'>Instrument</th>"
            f"<th {th}>Last</th><th {th}>{PERIOD_LABEL}</th><th {th}>1M</th>" + (f"<th {th}>52W range</th>" if show52 else "") + "</tr>")
    body = ""
    for i, (n, m) in enumerate(rows):
        bg = "#fafbfd" if i % 2 else "#fff"
        c1 = color(-m["pct"] if inverse else m["pct"])
        c2 = color(-m["pct1m"] if inverse else m["pct1m"])
        extra = f"<td style='padding:6px 8px'>{range_bar(m['pos'])}</td>" if show52 and "pos" in m else ("<td></td>" if show52 else "")
        body += (f"<tr style='background:{bg}'><td style='padding:6px 8px;font-size:13px'>{html.escape(n)}</td>"
                 f"<td style='padding:6px 8px;text-align:right;font-size:13px'>{m['last']:,.2f}</td>"
                 f"<td style='padding:6px 8px;text-align:right;font-size:13px;font-weight:bold;color:{c1}'>{m['pct']:+.2f}%</td>"
                 f"<td style='padding:6px 8px;text-align:right;font-size:13px;color:{c2}'>{m['pct1m']:+.2f}%</td>{extra}</tr>")
    return f"<table style='width:100%;border-collapse:collapse;border:1px solid #e3e8f0'>{head}{body}</table>"


def sector_bars(rows):
    if not rows:
        return ""
    rows = sorted(rows, key=lambda x: x[1]["pct"], reverse=True)
    mx = max(abs(m["pct"]) for _, m in rows) or 1
    out = "<table style='width:100%;border-collapse:collapse'>"
    for n, m in rows:
        w = max(3, int(abs(m["pct"]) / mx * 150))
        c = color(m["pct"])
        out += (f"<tr><td style='padding:3px 6px;font-size:13px;width:90px'>{html.escape(n)}</td>"
                f"<td style='padding:3px 6px;width:170px'><div style='width:{w}px;height:10px;background:{c};border-radius:2px'></div></td>"
                f"<td style='padding:3px 6px;font-size:13px;font-weight:bold;color:{c}'>{m['pct']:+.2f}%</td></tr>")
    return out + "</table>"


def movers_table(stocks):
    if not stocks:
        return ""
    st = sorted(stocks, key=lambda x: x[1]["pct"])
    top, bot = st[-5:][::-1], st[:5]

    def col(rows, title, c):
        r = f"<div style='font-size:12px;font-weight:bold;color:{c};margin-bottom:4px'>{title}</div>"
        for n, m in rows:
            r += (f"<div style='font-size:13px;padding:3px 0;border-bottom:1px solid #eef2f8'>"
                  f"{html.escape(n)} <span style='float:right;font-weight:bold;color:{c}'>{m['pct']:+.2f}%</span></div>")
        return r
    return (f"<table style='width:100%;border-collapse:collapse'><tr>"
            f"<td style='width:50%;vertical-align:top;padding-right:10px'>{col(top, 'TOP GAINERS (Nifty 50)', GREEN)}</td>"
            f"<td style='width:50%;vertical-align:top;padding-left:10px'>{col(bot, 'TOP LOSERS (Nifty 50)', RED)}</td></tr></table>")


def news_html(news):
    out = ""
    for cat, items in news.items():
        if not items:
            continue
        out += f"<div style='margin:12px 0 4px;font-weight:bold;font-size:13px;color:{NAVY}'>{html.escape(cat)}</div>"
        for _, t, link, src in items:
            out += (f"<div style='font-size:13px;padding:4px 0;border-bottom:1px solid #eef2f8'>"
                    f"<a href='{html.escape(link)}' style='color:#111;text-decoration:none'>{html.escape(t)}</a> "
                    f"<span style='color:{GREY};font-size:11px'>- {html.escape(src)}</span></div>")
    return out


def build_html(data, news, summary):
    now = dt.datetime.now(IST).strftime("%A, %d %b %Y | %I:%M %p IST")
    title = "Daily" if MODE == "daily" else "Weekly"
    label, mcol = mood(data)
    adv, dec = breadth(data)
    breadth_html = ""
    if adv + dec:
        tot = adv + dec
        breadth_html = (f"<div style='margin-top:8px;font-size:12px;color:{GREY}'>Nifty 50 breadth: "
                        f"<b style='color:{GREEN}'>{adv} up</b> / <b style='color:{RED}'>{dec} down</b>"
                        f"<table style='width:100%;border-collapse:collapse;margin-top:4px'><tr>"
                        f"<td style='width:{adv / tot * 100:.0f}%;height:6px;background:{GREEN};padding:0'></td>"
                        f"<td style='width:{dec / tot * 100:.0f}%;height:6px;background:{RED};padding:0'></td></tr></table></div>")
    if summary:
        summary_html = text_to_html(summary)
        tag = "AI-assisted summary (based only on the data and headlines below)"
    else:
        summary_html = text_to_html("## Key Takeaways\n" + "\n".join("- " + p for p in auto_points(data)))
        tag = "Auto-generated summary"
    page_btn = (f'<a href="{html.escape(PAGE_URL)}" style="float:right;background:#fff;color:{NAVY};font-size:12px;'
                f'font-weight:bold;padding:6px 12px;border-radius:14px;text-decoration:none">Open full dashboard</a>') if PAGE_URL else ""
    return f"""<html><body style="margin:0;padding:0;background:#f4f6fa;font-family:Arial,Helvetica,sans-serif;color:#222">
<div style="max-width:700px;margin:auto;background:#f4f6fa;padding:12px">
<div style="background:{NAVY};color:#fff;border-radius:10px 10px 0 0;padding:16px 18px">
<div style="font-size:12px;opacity:.8">{now}</div>
<div style="font-size:21px;font-weight:bold;margin-top:2px">Indian Market Report - {title}</div>
{page_btn}<div style="margin-top:8px"><span style="background:{mcol};color:#fff;font-size:11px;font-weight:bold;padding:3px 10px;border-radius:10px">MOOD: {label}</span></div></div>
<div style="background:#fff;padding:14px 16px;border-radius:0 0 10px 10px;border:1px solid #e3e8f0;border-top:none">
{cards(data)}{breadth_html}
{h2("Summary")}
<div style="background:#f7f9fc;border-left:4px solid {NAVY};padding:8px 14px;font-size:14px;line-height:1.5">{summary_html}
<div style="font-size:10px;color:{GREY};margin-top:6px">{tag}</div></div>
{h2("Sector Performance (" + PERIOD_LABEL + ")")}{sector_bars(data["sectors"])}
{h2("Top Movers")}{movers_table(data["stocks"])}
{h2("Indian Indices")}{table(data["indices"], show52=True)}
{h2("Global Markets")}{table(data["global"])}
{h2("Currency, Commodities & Rates")}{table(data["macro"])}
{h2("Headlines")}{news_html(news)}
<p style="color:#9aa3b2;font-size:11px;margin-top:22px;border-top:1px solid #eef2f8;padding-top:8px">
Auto-generated from public data (Yahoo Finance) and news RSS feeds; prices may be delayed or unofficial. Educational use only, not investment advice.</p>
</div></div></body></html>"""


def send_email(subject, html_body):
    user, pwd, to = os.environ["GMAIL_USER"], os.environ["GMAIL_APP_PASSWORD"], os.environ["TO_EMAIL"]
    msg = MIMEMultipart("alternative")
    msg["Subject"], msg["From"], msg["To"] = subject, user, to
    msg.attach(MIMEText(html_body, "html"))
    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as s:
        s.login(user, pwd)
        s.sendmail(user, [to], msg.as_string())


def export_json(data, news, summary):
    label, mcol = mood(data)
    adv, dec = breadth(data)
    st = sorted(data["stocks"], key=lambda x: x[1]["pct"])

    def rows(key):
        return [{"name": n, **m} for n, m in data[key]]
    return {
        "mode": MODE,
        "period_label": PERIOD_LABEL,
        "generated_at": dt.datetime.now(IST).isoformat(timespec="minutes"),
        "mood": {"label": label, "color": mcol},
        "breadth": {"adv": adv, "dec": dec},
        "summary": summary if summary else "## Key Takeaways\n" + "\n".join("- " + p for p in auto_points(data)),
        "summary_source": "ai" if summary else "auto",
        "indices": rows("indices"), "sectors": rows("sectors"),
        "global": rows("global"), "macro": rows("macro"),
        "top_gainers": [{"name": n, **m} for n, m in st[-5:][::-1]],
        "top_losers": [{"name": n, **m} for n, m in st[:5]],
        "history": data.get("history", {}),
        "news": {c: [{"title": t, "link": l, "source": src, "ts": int(ts)} for ts, t, l, src in items]
                 for c, items in news.items()},
    }


if __name__ == "__main__":
    data = get_market()
    news = get_news()
    summary = ai_summary(data, news)

    # 1) Website data (always written; the page in /docs reads this file)
    os.makedirs("docs", exist_ok=True)
    with open(f"docs/data-{MODE}.json", "w", encoding="utf-8") as f:
        json.dump(export_json(data, news, summary), f, ensure_ascii=False)
    print(f"Wrote docs/data-{MODE}.json")

    # 2) Email (optional: skipped if Gmail secrets are not set; never blocks the website update)
    body = build_html(data, news, summary)
    nifty = get(data, "indices", "Nifty 50")
    tag = f"Nifty {nifty['pct']:+.2f}% | " if nifty else ""
    date = dt.datetime.now(IST).strftime("%d %b %Y")
    subject = f"{tag}{'Daily' if MODE == 'daily' else 'Weekly'} Indian Market Report - {date}"
    if os.getenv("DRY_RUN"):
        open("preview.html", "w", encoding="utf-8").write(body)
        print("Saved preview.html")
    elif os.getenv("GMAIL_USER") and os.getenv("GMAIL_APP_PASSWORD") and os.getenv("TO_EMAIL"):
        try:
            send_email(subject, body)
            print("Email sent:", subject)
        except Exception as e:
            print(f"[warn] email failed: {e}")
    else:
        print("Email secrets not set; skipped email.")
