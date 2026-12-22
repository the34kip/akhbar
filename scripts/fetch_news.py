#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Akhbar (اخبار) - a simple GitHub-hosted news relay.

Fetches a curated list of public RSS/Atom feeds, normalizes items
(title, link, source, published time, summary), removes duplicates,
merges them with what is already in docs/news.json, and renders a
plain, self-contained RTL Persian page (docs/index.html).

Standard library only.
"""

from __future__ import annotations

import email.utils
import html
import json
import os
import re
import sys
import unicodedata
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
NEWS_PATH = DOCS / "news.json"
STATUS_PATH = DOCS / "status.json"
HTML_PATH = DOCS / "index.html"

SITE_URL = "https://the34kip.github.io/akhbar/"
REPO_URL = "https://github.com/the34kip/akhbar"
RAW_NEWS_URL = "https://raw.githubusercontent.com/the34kip/akhbar/main/docs/news.json"

TEHRAN = timezone(timedelta(hours=3, minutes=30))

MAX_PER_SOURCE = 30
MAX_ITEMS = 400
LATEST_COUNT = 40
TIMEOUT = 25
MAX_BYTES = 6 * 1024 * 1024
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0 Safari/537.36 AkhbarNews/1.0 (+https://github.com/the34kip/akhbar)"
)

FEEDS = [
    # Persian
    {"id": "bbc-persian", "name": "BBC فارسی", "url": "https://feeds.bbci.co.uk/persian/rss.xml", "lang": "fa"},
    {"id": "dw-persian", "name": "DW فارسی", "url": "https://rss.dw.com/syndication/feeds/dwworld.per.xml", "lang": "fa"},
    {"id": "radiofarda", "name": "رادیو فردا", "url": "https://www.radiofarda.com/api/zrttpol-vomx-tpeoogpi", "lang": "fa"},
    {"id": "voa-persian", "name": "صدای آمریکا", "url": "https://ir.voanews.com/api/zkup_empmy", "lang": "fa"},
    {"id": "iranintl", "name": "ایران اینترنشنال", "url": "https://iranintl.com/feed", "lang": "fa"},
    {"id": "euronews-persian", "name": "یورونیوز فارسی", "url": "https://parsi.euronews.com/rss", "lang": "fa"},
    {"id": "mehr", "name": "خبرگزاری مهر", "url": "https://www.mehrnews.com/rss", "lang": "fa"},
    {"id": "tabnak", "name": "تابناک", "url": "https://www.tabnak.ir/fa/rss/allnews", "lang": "fa"},
    {"id": "isna", "name": "ایسنا", "url": "https://www.isna.ir/rss", "lang": "fa"},
    # English / world
    {"id": "bbc-world", "name": "BBC World", "url": "https://feeds.bbci.co.uk/news/world/rss.xml", "lang": "en"},
    {"id": "guardian-world", "name": "The Guardian World", "url": "https://www.theguardian.com/world/rss", "lang": "en"},
    {"id": "aljazeera", "name": "Al Jazeera", "url": "https://www.aljazeera.com/xml/rss/all.xml", "lang": "en"},
    {"id": "dw-english", "name": "DW English", "url": "https://rss.dw.com/rdf/rss-en-all", "lang": "en"},
    {"id": "npr-world", "name": "NPR World", "url": "https://feeds.npr.org/1004/rss.xml", "lang": "en"},
]


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


TAG_RE = re.compile(r"<[^>]+>")
WS_RE = re.compile(r"\s+")
CONTINUE_RE = re.compile(r"Continue reading\s*\.?\s*\.?\s*\.?", re.I)


def clean_text(value, limit: int = 420) -> str:
    if not value:
        return ""
    text = html.unescape(str(value))
    text = text.replace("\r", " ").replace("\n", " ").replace("\t", " ")
    text = TAG_RE.sub(" ", text)
    text = html.unescape(text)
    text = CONTINUE_RE.sub(" ", text)
    text = WS_RE.sub(" ", text).strip()
    if limit and len(text) > limit:
        cut = text[:limit]
        if " " in cut:
            cut = cut.rsplit(" ", 1)[0]
        text = cut.rstrip(" ,.;:-–—") + "…"
    return text


def parse_datetime(value) -> datetime | None:
    if not value:
        return None
    s = str(value).strip()
    if not s:
        return None
    try:
        dt = email.utils.parsedate_to_datetime(s)
        if dt is not None:
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc)
    except Exception:
        pass
    t = s.replace("Z", "+00:00")
    t = re.sub(r"([+-]\d{2})(\d{2})$", r"\1:\2", t)
    try:
        dt = datetime.fromisoformat(t)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None


TRACKING_RE = re.compile(
    r"^(utm_|at_|traffic_source|maca|fbclid|gclid|mc_cid|mc_eid|ref_src|ref_url|CMP|xtor)",
    re.I,
)


def clean_link(link: str) -> str:
    if not link:
        return ""
    link = html.unescape(str(link)).strip()
    try:
        parts = urlsplit(link)
    except Exception:
        return link
    if not parts.scheme or not parts.netloc:
        return link
    query = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if not TRACKING_RE.match(k)
    ]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query, doseq=True), ""))


PERSIAN_TRANS = str.maketrans("يكةۀ", "یکهه")


def title_key(title: str) -> str:
    t = unicodedata.normalize("NFKC", title or "").translate(PERSIAN_TRANS).lower()
    t = re.sub(r"[\s\u200c\u200e\u200f.\-–—:؛،,;!?؟\"'«»()\[\]|/]+", " ", t).strip()
    return t[:160]


def fetch_bytes(url: str) -> bytes:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml, */*;q=0.8",
            "Accept-Language": "fa,en;q=0.8",
        },
    )
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        data = resp.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise ValueError("response too large")
        return data


def parse_feed(data: bytes) -> list[dict]:
    root = ET.fromstring(data)
    root_name = local(root.tag)
    entries = []
    if root_name == "rss":
        channel = None
        for child in root:
            if local(child.tag) == "channel":
                channel = child
                break
        if channel is not None:
            entries = [c for c in channel if local(c.tag) == "item"]
    elif root_name == "RDF":
        entries = [c for c in root if local(c.tag) == "item"]
    elif root_name == "feed":
        entries = [c for c in root if local(c.tag) == "entry"]
    else:
        raise ValueError(f"unknown feed root <{root_name}>")

    parsed = []
    for el in entries:
        fields: dict[str, str] = {}
        links: list[tuple[str, str]] = []
        for child in el:
            name = local(child.tag)
            if name == "link":
                href = child.attrib.get("href")
                if href:
                    links.append((child.attrib.get("rel", "alternate"), href.strip()))
                elif child.text and child.text.strip():
                    links.append(("alternate", child.text.strip()))
                continue
            text = "".join(child.itertext()).strip()
            if text and len(text) > len(fields.get(name, "")):
                fields[name] = text

        link = ""
        for rel, href in links:
            if rel in ("alternate", "self"):
                link = href
                break
        if not link and links:
            link = links[0][1]
        if not link:
            candidate = fields.get("guid") or fields.get("id") or ""
            if candidate.startswith("http"):
                link = candidate
        if not link:
            continue

        title = clean_text(fields.get("title", ""), limit=300)
        if not title:
            continue
        summary = clean_text(
            fields.get("description")
            or fields.get("summary")
            or fields.get("encoded")
            or fields.get("content")
            or "",
            limit=420,
        )
        if summary and len(summary) < 6 and summary.strip(" .") == "":
            summary = ""
        date_raw = (
            fields.get("pubDate")
            or fields.get("date")
            or fields.get("published")
            or fields.get("updated")
            or fields.get("issued")
            or fields.get("created")
        )
        parsed.append(
            {
                "title": title,
                "link": clean_link(link),
                "published_dt": parse_datetime(date_raw),
                "summary": summary,
            }
        )
    return parsed


def load_existing() -> tuple[dict[str, list[dict]], dict[str, dict]]:
    old_by_source: dict[str, list[dict]] = {}
    old_status: dict[str, dict] = {}
    try:
        data = json.loads(NEWS_PATH.read_text(encoding="utf-8"))
    except Exception:
        return old_by_source, old_status
    for item in data.get("items", []):
        sid = item.get("source_id")
        if sid and item.get("link") and item.get("title"):
            old_by_source.setdefault(sid, []).append(
                {
                    "title": item.get("title", ""),
                    "link": item.get("link", ""),
                    "source_id": sid,
                    "source": item.get("source", ""),
                    "lang": item.get("lang", "fa"),
                    "published": item.get("published", ""),
                    "fetched_at": item.get("fetched_at", ""),
                    "summary": item.get("summary", ""),
                }
            )
    for st in data.get("sources", []):
        if st.get("id"):
            old_status[st["id"]] = st
    return old_by_source, old_status


def esc(value: str) -> str:
    return html.escape(value or "", quote=True)


def fmt_time_fallback(dt: datetime) -> str:
    return dt.astimezone(TEHRAN).strftime("%Y-%m-%d %H:%M")


def render_item(item: dict, show_source: bool = True) -> str:
    dt = parse_datetime(item.get("published")) or now_utc()
    ts = int(dt.timestamp())
    source_bit = f"{esc(item.get('source', ''))} · " if show_source else ""
    summary = item.get("summary") or ""
    summary_html = f'<p class="summary" dir="auto">{esc(summary)}</p>' if summary else ""
    return (
        f'<li class="item" data-src="{esc(item["source_id"])}">'
        f'<a class="title" dir="auto" href="{esc(item["link"])}" target="_blank" rel="noopener noreferrer">{esc(item["title"])}</a>'
        f'<div class="meta">{source_bit}<time datetime="{esc(item.get("published", ""))}" data-ts="{ts}">{esc(fmt_time_fallback(dt))}</time></div>'
        f"{summary_html}</li>"
    )


CSS = """
:root{color-scheme:light dark;--bg:#ffffff;--fg:#111111;--muted:#666666;--line:#e4e4e4;--chip:#f3f3f3}
@media (prefers-color-scheme:dark){:root{--bg:#0c0c0c;--fg:#f2f2f2;--muted:#9c9c9c;--line:#242424;--chip:#181818}}
*{box-sizing:border-box}
html,body{margin:0;padding:0;background:var(--bg);color:var(--fg)}
body{font-family:Tahoma,"Segoe UI",system-ui,-apple-system,Arial,sans-serif;line-height:1.85;font-size:15px}
.wrap{max-width:860px;margin:0 auto;padding:22px 16px 64px}
h1{font-size:23px;margin:0 0 4px;font-weight:800}
.sub{color:var(--muted);font-size:12.5px;margin:0 0 14px}
#q{width:100%;padding:10px 12px;border:1px solid var(--line);border-radius:6px;background:var(--bg);color:var(--fg);font:inherit;font-size:14px;margin:0 0 10px}
.chips{display:flex;flex-wrap:wrap;gap:6px;margin:0 0 16px}
.chips button{border:1px solid var(--line);background:var(--chip);color:var(--fg);border-radius:999px;padding:4px 11px;font:inherit;font-size:12.5px;cursor:pointer}
.chips button.active{background:var(--fg);color:var(--bg);border-color:var(--fg)}
h2{font-size:16px;margin:26px 0 6px;padding-bottom:6px;border-bottom:1px solid var(--line)}
ul.items{list-style:none;margin:0;padding:0}
li.item{padding:10px 0;border-bottom:1px solid var(--line)}
ul.items > li.item:last-child{border-bottom:0}
a.title{color:var(--fg);text-decoration:none;font-weight:700;font-size:15px}
a.title:hover{text-decoration:underline}
.meta{color:var(--muted);font-size:12px;margin:2px 0 4px}
.summary{color:var(--muted);font-size:13.5px;margin:0}
details.group{margin:6px 0 0}
details.group summary{cursor:pointer;font-weight:700;padding:9px 0;border-bottom:1px solid var(--line)}
details.group summary .count{color:var(--muted);font-weight:400;font-size:12.5px;margin-inline-start:6px}
.hidden{display:none !important}
footer{margin-top:40px;padding-top:14px;border-top:1px solid var(--line);color:var(--muted);font-size:12px}
footer a{color:inherit}
"""

JS = """
(function(){
  function norm(s){return (s||'').toLowerCase().replace(/ي/g,'ی').replace(/ك/g,'ک').replace(/\\u200c/g,' ');}
  var fmt = null;
  try { fmt = new Intl.DateTimeFormat('fa-IR', {dateStyle:'medium', timeStyle:'short'}); } catch(e){}
  if (fmt) {
    document.querySelectorAll('time[data-ts]').forEach(function(t){
      var d = new Date(Number(t.getAttribute('data-ts')) * 1000);
      if (!isNaN(d.getTime())) { try { t.textContent = fmt.format(d); } catch(e){} }
    });
  }
  var q = document.getElementById('q');
  var active = 'all';
  function apply(){
    var term = norm((q && q.value || '').trim());
    document.querySelectorAll('ul.items > li.item').forEach(function(li){
      var okSrc = active === 'all' || li.getAttribute('data-src') === active;
      var okQ = !term || norm(li.textContent).indexOf(term) !== -1;
      li.classList.toggle('hidden', !(okSrc && okQ));
    });
    document.querySelectorAll('details.group').forEach(function(g){
      var any = Array.prototype.some.call(g.querySelectorAll('li.item'), function(li){
        return !li.classList.contains('hidden');
      });
      g.classList.toggle('hidden', !any);
    });
  }
  if (q) q.addEventListener('input', apply);
  document.querySelectorAll('.chips button').forEach(function(b){
    b.addEventListener('click', function(){
      active = b.getAttribute('data-src');
      document.querySelectorAll('.chips button').forEach(function(x){
        x.classList.toggle('active', x === b);
      });
      apply();
    });
  });
})();
"""


def render_html(items: list[dict], sources: list[dict], generated_at: str) -> str:
    gen_dt = parse_datetime(generated_at) or now_utc()
    gen_ts = int(gen_dt.timestamp())
    by_source: dict[str, list[dict]] = {}
    for item in items:
        by_source.setdefault(item["source_id"], []).append(item)

    chips = [f'<button class="active" data-src="all">همه ({len(items)})</button>']
    for st in sources:
        sid = st["id"]
        count = len(by_source.get(sid, []))
        if count:
            chips.append(f'<button data-src="{esc(sid)}">{esc(st["name"])} ({count})</button>')

    latest_html = "\n".join(render_item(it) for it in items[:LATEST_COUNT])
    groups_html = []
    for st in sources:
        sid = st["id"]
        source_items = by_source.get(sid, [])
        if not source_items:
            continue
        rows = "\n".join(render_item(it, show_source=False) for it in source_items)
        groups_html.append(
            f'<details class="group" id="src-{esc(sid)}" open>'
            f'<summary>{esc(st["name"])}<span class="count">{len(source_items)} خبر</span></summary>'
            f'<ul class="items">{rows}</ul></details>'
        )

    return f"""<!doctype html>
<html lang="fa" dir="rtl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>اخبار</title>
<meta name="description" content="خبرخوان ساده از فیدهای RSS عمومی رسانه‌ها">
<style>{CSS}</style>
</head>
<body>
<div class="wrap">
<header>
<h1>اخبار</h1>
<p class="sub">آخرین خبرها از فیدهای RSS عمومی · به‌روزرسانی: <time datetime="{esc(generated_at)}" data-ts="{gen_ts}">{esc(fmt_time_fallback(gen_dt))}</time></p>
<input id="q" type="search" placeholder="جستجو در عنوان و خلاصه خبرها…" autocomplete="off">
<nav class="chips" aria-label="فیلتر بر اساس منبع">
{''.join(chips)}
</nav>
</header>
<main>
<section id="latest">
<h2>تازه‌ترین خبرها</h2>
<ul class="items">
{latest_html}
</ul>
</section>
<section id="by-source">
<h2>به تفکیک منبع</h2>
{''.join(groups_html)}
</section>
</main>
<footer>
<p>این صفحه از فیدهای RSS عمومی ساخته می‌شود و هر خبر مستقیماً به صفحهٔ اصلی منبع لینک می‌شود. <a href="news.json">دادهٔ خام (news.json)</a> · <a href="{esc(REPO_URL)}" target="_blank" rel="noopener">مخزن پروژه</a></p>
</footer>
</div>
<script>{JS}</script>
</body>
</html>
"""


def main() -> int:
    DOCS.mkdir(parents=True, exist_ok=True)
    old_by_source, old_status = load_existing()
    fetch_time = now_utc()
    feed_ids = {f["id"] for f in FEEDS}

    by_source: dict[str, list[dict]] = {}
    statuses: list[dict] = []

    for feed in FEEDS:
        sid = feed["id"]
        st = {
            "id": sid,
            "name": feed["name"],
            "url": feed["url"],
            "lang": feed["lang"],
            "ok": False,
            "items_fetched": 0,
            "items_new": 0,
            "items_kept": 0,
            "error": None,
            "checked_at": iso(fetch_time),
            "last_success": old_status.get(sid, {}).get("last_success"),
        }
        parsed: list[dict] = []
        try:
            data = fetch_bytes(feed["url"])
            parsed = parse_feed(data)
            st["ok"] = True
            st["items_fetched"] = len(parsed)
            st["last_success"] = iso(fetch_time)
        except Exception as exc:  # one bad feed must not stop the rest
            st["error"] = f"{type(exc).__name__}: {str(exc)[:220]}"

        old_list = [
            dict(it)
            for it in old_by_source.get(sid, [])
            if it.get("source_id") == sid
        ]
        links = {it["link"] for it in old_list}
        titles = {title_key(it["title"]) for it in old_list if title_key(it["title"])}
        merged = list(old_list)
        for p in parsed:
            link = p["link"]
            tk = title_key(p["title"])
            if not link or link in links or (tk and tk in titles):
                continue
            dt = p["published_dt"] or fetch_time
            merged.append(
                {
                    "title": p["title"],
                    "link": link,
                    "source_id": sid,
                    "source": feed["name"],
                    "lang": feed["lang"],
                    "published": iso(dt),
                    "fetched_at": iso(fetch_time),
                    "summary": p["summary"],
                }
            )
            links.add(link)
            if tk:
                titles.add(tk)
            st["items_new"] += 1

        merged.sort(key=lambda x: x.get("published", ""), reverse=True)
        merged = merged[:MAX_PER_SOURCE]
        by_source[sid] = merged
        st["items_kept"] = len(merged)
        statuses.append(st)

    # overall list: newest first, one entry per link
    all_items: list[dict] = []
    seen_links: set[str] = set()
    candidates = []
    for sid in feed_ids:
        candidates.extend(by_source.get(sid, []))
    candidates.sort(key=lambda x: x.get("published", ""), reverse=True)
    for it in candidates:
        if it["link"] in seen_links:
            continue
        seen_links.add(it["link"])
        all_items.append(it)
        if len(all_items) >= MAX_ITEMS:
            break

    generated_at = iso(fetch_time)
    news = {
        "generated_at": generated_at,
        "site": SITE_URL,
        "source_count": len(FEEDS),
        "item_count": len(all_items),
        "sources": statuses,
        "items": all_items,
    }
    status_out = {"generated_at": generated_at, "feeds": statuses}

    NEWS_PATH.write_text(json.dumps(news, ensure_ascii=False, indent=1), encoding="utf-8")
    STATUS_PATH.write_text(json.dumps(status_out, ensure_ascii=False, indent=1), encoding="utf-8")
    HTML_PATH.write_text(render_html(all_items, statuses, generated_at), encoding="utf-8")

    lines = [
        f"generated_at: {generated_at}",
        f"total items: {len(all_items)}",
        "",
        "| source | status | fetched | new | kept | error |",
        "|---|---|---|---|---|---|",
    ]
    for st in statuses:
        lines.append(
            f"| {st['name']} | {'ok' if st['ok'] else 'FAIL'} | {st['items_fetched']} | "
            f"{st['items_new']} | {st['items_kept']} | {st['error'] or ''} |"
        )
    report = "\n".join(lines)
    print(report)

    step_summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if step_summary:
        try:
            with open(step_summary, "a", encoding="utf-8") as fh:
                fh.write(report + "\n")
        except Exception:
            pass

    # exit 0 even if some feeds failed; fail only if everything failed
    ok_count = sum(1 for st in statuses if st["ok"])
    return 0 if ok_count > 0 else 1


if __name__ == "__main__":
    sys.exit(main())
