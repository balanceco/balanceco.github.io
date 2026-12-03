#!/usr/bin/env python3
"""Reads the RSS/Atom feeds listed in feeds.json and writes news.json.
Only headline, link, source and date are kept (no article text or images)."""
import json, re, sys, html, urllib.request
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import xml.etree.ElementTree as ET

UA = "Mozilla/5.0 (compatible; BalanceCoNewsBot/1.0)"
ATOM = "{http://www.w3.org/2005/Atom}"

def clean(text, limit=160):
    text = re.sub(r"<[^>]+>", " ", html.unescape(text or ""))
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "\u2026"

def txt(el, tag):
    e = el.find(tag)
    return "".join(e.itertext()) if e is not None else ""

def parse_date(s):
    if not s:
        return None
    s = s.strip()
    try:
        d = parsedate_to_datetime(s)
    except Exception:
        try:
            d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        except Exception:
            return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.astimezone(timezone.utc)

def safe_link(u):
    u = (u or "").strip()
    return u if re.match(r"^https?://", u, re.I) else ""

def parse_feed(data, source):
    root = ET.fromstring(data)
    out = []
    for it in root.iter("item"):                       # RSS
        link = safe_link(it.findtext("link"))
        title = clean(txt(it, "title"))
        if title and link:
            out.append((title, link, parse_date(it.findtext("pubDate") or it.findtext("{http://purl.org/dc/elements/1.1/}date")), source))
    for en in root.iter(ATOM + "entry"):               # Atom
        link = ""
        for l in en.findall(ATOM + "link"):
            if l.get("rel", "alternate") == "alternate":
                link = safe_link(l.get("href"))
                break
        title = clean(txt(en, ATOM + "title"))
        if title and link:
            out.append((title, link, parse_date(en.findtext(ATOM + "updated") or en.findtext(ATOM + "published")), source))
    return out

def parse_pulse(data, source, include=None):
    """Best-effort reader for pulse.zerodha.com (no RSS feed exists).
    Takes each main headline link and the publisher name shown beside it."""
    page = data.decode("utf-8", "replace")
    out, now = [], datetime.now(timezone.utc)
    for m in re.finditer(r'<h2[^>]*>\s*<a\s[^>]*?href="([^"]+)"[^>]*>(.*?)</a>', page, re.S | re.I):
        link = safe_link(html.unescape(m.group(1)).split("#")[0])
        title = clean(m.group(2))
        if not (title and link):
            continue
        if include and not any(k in link for k in include):
            continue
        window = html.unescape(re.sub(r"<[^>]+>", "\n", page[m.end(): m.end() + 2500]))
        pub, when = source, now
        t = re.search(r"([\d.]+)\s*(minute|hour|day)s?\s+ago\s*\n*\s*[\u2014\u2013-]\s*\n*\s*([^\n]+)", window)
        if t:
            n = float(t.group(1)); unit = {"minute": 60, "hour": 3600, "day": 86400}[t.group(2)]
            when = datetime.fromtimestamp(now.timestamp() - n * unit, timezone.utc)
            pub = clean(t.group(3), 40) or source
        out.append((title, link, when, pub))
    return out

def main():
    cfg = json.load(open("feeds.json", encoding="utf-8"))
    per, total = cfg.get("max_per_feed", 5), cfg.get("max_total", 12)
    items, ok = [], 0
    for f in cfg["feeds"]:
        try:
            req = urllib.request.Request(f["url"], headers={"User-Agent": UA, "Accept": "application/rss+xml, application/xml, text/xml, */*"})
            with urllib.request.urlopen(req, timeout=25) as r:
                raw = r.read()
                if f.get("type") == "pulse":
                    got = parse_pulse(raw, f["name"], f.get("include_url_contains"))
                else:
                    got = parse_feed(raw, f["name"])
            if not got:
                raise ValueError("no items found in feed")
            items += [g + (f["name"],) for g in got[: f.get("max", per)]]
            ok += 1
            print(f"OK    {f['name']}: {len(got[: f.get('max', per)])} items")
        except Exception as e:
            print(f"FAIL  {f['name']} ({f['url']}): {e}", file=sys.stderr)
    seen, uniq = set(), []
    floor = datetime.min.replace(tzinfo=timezone.utc)
    for t, l, d, s, fd in sorted(items, key=lambda x: x[2] or floor, reverse=True):
        if l in seen:
            continue
        seen.add(l)
        uniq.append({"title": t, "link": l, "source": s, "feed": fd, "date": d.strftime("%Y-%m-%d") if d else ""})
    if not uniq:
        print("No items fetched; keeping the existing news.json.", file=sys.stderr)
        sys.exit(1)
    json.dump({"updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ"), "items": uniq[:total]},
              open("news.json", "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(f"Wrote {min(len(uniq), total)} items from {ok} feed(s).")

if __name__ == "__main__":
    main()
