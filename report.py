"""
Free Indian market report -> email.
Data: yfinance (free) | News: RSS (free) | Summary: Gemini free tier (optional) | Email: Gmail SMTP (free)
Env vars: GMAIL_USER, GMAIL_APP_PASSWORD, TO_EMAIL, [GEMINI_API_KEY], [GEMINI_MODEL], [REPORT_MODE=daily|weekly]
"""
import os, html, smtplib, datetime as dt, time
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import feedparser
import requests
import yfinance as yf

MODE = os.getenv("REPORT_MODE", "daily").lower()          # daily | weekly
GEMINI_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")  # check current free model in Google AI Studio
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))

TICKERS = {
    "Nifty 50": "^NSEI",
    "Sensex": "^BSESN",
    "Bank Nifty": "^NSEBANK",
    "India VIX": "^INDIAVIX",
    "USD/INR": "INR=X",
    "Brent Crude ($)": "BZ=F",
    "Gold ($)": "GC=F",
    "S&P 500": "^GSPC",
    "US 10Y Yield (%)": "^TNX",
}

# RSS URLs can change over time; if one stops working, just replace it.
FEEDS = {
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


def get_prices():
    rows = []
    lookback_days = 1 if MODE == "daily" else 5
    for name, sym in TICKERS.items():
        try:
            closes = yf.Ticker(sym).history(period="1mo")["Close"].dropna()
            if len(closes) < 2:
                continue
            n = min(lookback_days, len(closes) - 1)
            last, base = float(closes.iloc[-1]), float(closes.iloc[-1 - n])
            rows.append((name, last, last - base, (last - base) / base * 100))
        except Exception as e:
            print(f"[warn] price fetch failed for {name}: {e}")
    return rows


def get_news():
    max_age = 36 if MODE == "daily" else 24 * 7
    per_cat = 8 if MODE == "daily" else 12
    cutoff = time.time() - max_age * 3600
    out = {}
    seen = set()
    for cat, urls in FEEDS.items():
        items = []
        for url in urls:
            try:
                feed = feedparser.parse(url)
                for e in feed.entries:
                    title = (e.get("title") or "").strip()
                    if not title or title.lower() in seen:
                        continue
                    ts = e.get("published_parsed") or e.get("updated_parsed")
                    if ts and time.mktime(ts) < cutoff:
                        continue
                    seen.add(title.lower())
                    items.append((time.mktime(ts) if ts else 0, title, e.get("link", "")))
            except Exception as ex:
                print(f"[warn] feed failed {url}: {ex}")
        items.sort(reverse=True)
        out[cat] = items[:per_cat]
    return out


def ai_summary(prices, news):
    if not GEMINI_KEY:
        return None
    price_txt = "\n".join(f"{n}: {l:,.2f} ({c:+,.2f}, {p:+.2f}%)" for n, l, c, p in prices)
    news_txt = "\n".join(f"[{cat}] {t}" for cat, items in news.items() for _, t, _ in items)
    period = "today's session" if MODE == "daily" else "this past week"
    prompt = (
        f"You are a markets analyst writing a concise {MODE} report on the Indian market for a finance student.\n"
        f"Use ONLY the data and headlines below; do not invent numbers, causes or events not supported by them. "
        f"If the cause of a move is not in the headlines, say so rather than guess.\n"
        f"Format as plain text with section lines starting '## ' and bullets starting '- '. Sections: "
        f"## Market Snapshot (2-3 sentences on {period}), ## Key Drivers, ## Business News, ## Macro Watch, "
        f"## What to Watch Next. Keep it under 350 words.\n\n"
        f"PRICE DATA ({period}):\n{price_txt}\n\nHEADLINES:\n{news_txt}"
    )
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"
    try:
        r = requests.post(url, params={"key": GEMINI_KEY}, timeout=60,
                          json={"contents": [{"parts": [{"text": prompt}]}]})
        r.raise_for_status()
        return r.json()["candidates"][0]["content"]["parts"][0]["text"]
    except Exception as e:
        print(f"[warn] Gemini failed, using headlines only: {e}")
        return None


def text_to_html(text):
    out, in_list = [], False
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("- ") or line.startswith("* "):
            if not in_list:
                out.append("<ul>"); in_list = True
            out.append(f"<li>{html.escape(line[2:])}</li>")
            continue
        if in_list:
            out.append("</ul>"); in_list = False
        if line.startswith("#"):
            out.append(f"<h3 style='margin:18px 0 6px;color:#1a3c6e'>{html.escape(line.lstrip('# '))}</h3>")
        elif line:
            out.append(f"<p style='margin:6px 0'>{html.escape(line)}</p>")
    if in_list:
        out.append("</ul>")
    return "\n".join(out)


def build_html(prices, news, summary):
    now = dt.datetime.now(IST).strftime("%A, %d %b %Y, %I:%M %p IST")
    title = "Daily" if MODE == "daily" else "Weekly"
    chg_hdr = "1-Day" if MODE == "daily" else "1-Week"
    rows = ""
    for n, l, c, p in prices:
        col = "#0a8f3c" if c >= 0 else "#c62828"
        rows += (f"<tr><td style='padding:5px 10px'>{html.escape(n)}</td>"
                 f"<td style='padding:5px 10px;text-align:right'>{l:,.2f}</td>"
                 f"<td style='padding:5px 10px;text-align:right;color:{col}'>{c:+,.2f}</td>"
                 f"<td style='padding:5px 10px;text-align:right;color:{col}'>{p:+.2f}%</td></tr>")
    body = text_to_html(summary) if summary else ""
    heads = ""
    for cat, items in news.items():
        if not items:
            continue
        heads += f"<h3 style='margin:18px 0 6px;color:#1a3c6e'>{html.escape(cat)} headlines</h3><ul>"
        for _, t, link in items:
            heads += f"<li><a href='{html.escape(link)}' style='color:#1a3c6e'>{html.escape(t)}</a></li>"
        heads += "</ul>"
    return f"""<html><body style="font-family:Arial,sans-serif;max-width:680px;margin:auto;color:#222">
<h2 style="color:#1a3c6e;margin-bottom:2px">Indian Market Report - {title}</h2>
<div style="color:#777;font-size:13px">{now}</div>
<table style="border-collapse:collapse;width:100%;margin-top:14px;font-size:14px">
<tr style="background:#eef2f8"><th style="text-align:left;padding:6px 10px">Instrument</th>
<th style="text-align:right;padding:6px 10px">Last</th><th style="text-align:right;padding:6px 10px">{chg_hdr} chg</th>
<th style="text-align:right;padding:6px 10px">%</th></tr>{rows}</table>
{body}{heads}
<p style="color:#999;font-size:12px;margin-top:24px">Auto-generated from public data and news feeds. Not investment advice.</p>
</body></html>"""


def send_email(subject, html_body):
    user, pwd, to = os.environ["GMAIL_USER"], os.environ["GMAIL_APP_PASSWORD"], os.environ["TO_EMAIL"]
    msg = MIMEMultipart("alternative")
    msg["Subject"], msg["From"], msg["To"] = subject, user, to
    msg.attach(MIMEText(html_body, "html"))
    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as s:
        s.login(user, pwd)
        s.sendmail(user, [to], msg.as_string())


if __name__ == "__main__":
    prices = get_prices()
    news = get_news()
    summary = ai_summary(prices, news)
    body = build_html(prices, news, summary)
    date = dt.datetime.now(IST).strftime("%d %b %Y")
    subject = f"{'Daily' if MODE == 'daily' else 'Weekly'} Indian Market Report - {date}"
    if os.getenv("DRY_RUN"):
        open("preview.html", "w", encoding="utf-8").write(body)
        print("Saved preview.html")
    else:
        send_email(subject, body)
        print("Email sent:", subject)
