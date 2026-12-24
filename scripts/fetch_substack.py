#!/usr/bin/env python3
"""Coleta posts dos Substacks via RSS e gera Markdown em content/artigos/."""

import hashlib
import html
import json
import re
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import unquote, urlparse

ROOT = Path(__file__).resolve().parent.parent
FEEDS_FILE = ROOT / "scripts" / "substacks.json"
OUT_DIR = ROOT / "content" / "artigos"
CONTENT_NS = "{http://purl.org/rss/1.0/modules/content/}"

BROWSER_UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)
RSS_HEADERS = {
    "User-Agent": BROWSER_UA,
    "Accept": "application/rss+xml, application/xml;q=0.9, */*;q=0.8",
    "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
}


def load_feeds():
    with open(FEEDS_FILE, encoding="utf-8") as f:
        return json.load(f)


def http_get(url, headers, timeout=30):
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def fetch_direct(url):
    """Busca o feed direto na Substack. Pode retornar 403 em IPs de datacenter."""
    last = None
    for attempt in range(2):
        try:
            return http_get(url, RSS_HEADERS)
        except Exception as e:
            last = e
            if attempt == 0:
                time.sleep(2)
    raise last


def fetch_jina(url):
    """Busca o feed pelo leitor r.jina.ai (sem chave)."""
    data = http_get(
        "https://r.jina.ai/" + url,
        {"User-Agent": "sivaldodavi-site/1.0", "X-Return-Format": "text"},
        timeout=60,
    )
    head = data[:2000].lstrip()
    if b"<rss" not in head and b"<feed" not in head:
        raise ValueError("Jina não retornou RSS")
    return data


def fetch_rss2json(url):
    """Busca o feed pela API pública rss2json.com (sem chave)."""
    query = urllib.parse.urlencode({"rss_url": url})
    return http_get(
        "https://api.rss2json.com/v1/api.json?" + query,
        {"User-Agent": BROWSER_UA},
        timeout=60,
    )


def strip_tags(s):
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def slugify(text):
    text = text.lower()
    text = re.sub(r"[^a-z0-9]+", "-", text)
    text = re.sub(r"-+", "-", text).strip("-")
    return text or "post"


def slug_from(guid, link, fallback_title):
    for candidate in (guid, link):
        path = urlparse(candidate or "").path
        seg = unquote(path.rstrip("/").split("/")[-1])
        if seg and seg != "p":
            s = slugify(seg)
            if s and s != "p":
                return s
    return slugify(fallback_title)


def yaml_str(s):
    s = s.replace("\\", "\\\\").replace('"', '\\"')
    s = s.replace("\n", " ").replace("\r", " ")
    return '"' + s + '"'


def parse_date(s):
    if not s:
        return None
    try:
        dt = parsedate_to_datetime(s.strip())
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except Exception:
        try:
            dt = datetime.fromisoformat(s.strip().replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt
        except Exception:
            return None


def make_excerpt(base):
    if len(base) <= 180:
        return base
    return base[:180].rstrip() + "…"


def make_post(brand, title, link, guid, dt, excerpt):
    date_str = dt.isoformat() if dt else datetime.now(timezone.utc).isoformat()
    return {
        "title": title,
        "link": link,
        "guid": guid,
        "date": date_str,
        "excerpt": excerpt,
        "slug": slug_from(guid, link, title),
        "brand": brand,
    }


def parse_feed_xml(data, brand):
    root = ET.fromstring(data)
    channel = root.find("channel")
    items = channel.findall("item") if channel is not None else root.findall(".//item")
    results = []
    for it in items:
        title = (it.findtext("title") or "").strip()
        link = (it.findtext("link") or "").strip()
        guid = (it.findtext("guid") or link).strip()
        dt = parse_date(it.findtext("pubDate"))
        base = strip_tags(it.findtext("description") or "")
        if not base:
            base = strip_tags(it.findtext(f"{CONTENT_NS}encoded") or "")
        results.append(make_post(brand, title, link, guid, dt, make_excerpt(base)))
    return results


def parse_feed_rss2json(data, brand):
    payload = json.loads(data)
    if payload.get("status") != "ok":
        raise ValueError(f"rss2json status={payload.get('status')}")
    results = []
    for it in payload.get("items") or []:
        title = (it.get("title") or "").strip()
        link = (it.get("link") or "").strip()
        guid = (it.get("guid") or link).strip()
        dt = parse_date(it.get("pubDate"))
        base = strip_tags(it.get("description") or "")
        results.append(make_post(brand, title, link, guid, dt, make_excerpt(base)))
    return results


def process_feed(feed):
    url = feed["feed"]
    brand = feed["slug"]
    routes = [
        ("direto", lambda: parse_feed_xml(fetch_direct(url), brand)),
        ("jina", lambda: parse_feed_xml(fetch_jina(url), brand)),
        ("rss2json", lambda: parse_feed_rss2json(fetch_rss2json(url), brand)),
    ]
    errors = []
    for name, route in routes:
        try:
            posts = route()
        except Exception as e:
            errors.append(f"{name}: {e}")
            continue
        if posts:
            if name != "direto":
                print(f"  (via {name})")
            return posts
        errors.append(f"{name}: resposta sem posts")
    raise RuntimeError(" | ".join(errors))


def unique_path(slug, guid):
    base = OUT_DIR / f"{slug}.md"
    if not base.exists():
        return base
    try:
        text = base.read_text(encoding="utf-8")
        if guid in text:
            return base
    except Exception:
        pass
    h = hashlib.sha1(guid.encode()).hexdigest()[:6]
    return OUT_DIR / f"{slug}-{h}.md"


def write_post(post):
    path = unique_path(post["slug"], post["guid"])
    lines = [
        "---",
        f"title: {yaml_str(post['title'])}",
        f"date: {yaml_str(post['date'])}",
        f"brand: {yaml_str(post['brand'])}",
        f"excerpt: {yaml_str(post['excerpt'])}",
        f"substack_url: {yaml_str(post['link'])}",
        "draft: false",
        "---",
        "",
        f"Publicado originalmente no [Substack]({post['link']}).",
        "",
    ]
    new_text = "\n".join(lines)
    if path.exists() and path.read_text(encoding="utf-8") == new_text:
        return False
    path.write_text(new_text, encoding="utf-8")
    return True


def update_readme(all_posts):
    readme = ROOT / "README.md"
    if not readme.exists() or not all_posts:
        return False
    text = readme.read_text(encoding="utf-8")
    start_marker = "<!-- SUBSTACK-POSTS:START -->"
    end_marker = "<!-- SUBSTACK-POSTS:END -->"
    if start_marker not in text or end_marker not in text:
        return False

    brand_names = {
        "cosmogelho": "Cosmogelho",
        "saopoesia": "São Poesia",
        "direitodigital": "Direito Digital",
    }
    latest = sorted(all_posts, key=lambda p: p["date"], reverse=True)[:3]
    lines = [start_marker]
    for p in latest:
        date_br = p["date"][:10]
        try:
            date_br = datetime.fromisoformat(p["date"]).strftime("%d/%m/%Y")
        except Exception:
            pass
        brand = brand_names.get(p["brand"], p["brand"])
        lines.append(f"- [{p['title']}]({p['link']}) — *{brand}* ({date_br})")
    lines.append(end_marker)
    block = "\n".join(lines)

    pattern = re.compile(
        re.escape(start_marker) + r".*?" + re.escape(end_marker),
        re.DOTALL,
    )
    new_text = pattern.sub(block, text, count=1)
    if new_text == text:
        return False
    readme.write_text(new_text, encoding="utf-8")
    return True


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    feeds = load_feeds()
    written = 0
    failed = 0
    all_posts = []
    for feed in feeds:
        print(f"Processando {feed['feed']} ...")
        try:
            posts = process_feed(feed)
        except Exception as e:
            failed += 1
            print(f"::warning::Feed {feed['feed']} falhou em todas as rotas: {e}")
            continue
        all_posts.extend(posts)
        for p in posts:
            if write_post(p):
                written += 1
                print(f"  + {p['brand']}: {p['title']}")
    if update_readme(all_posts):
        print("  + README.md atualizado com os últimos textos.")
    suffix = f" ({failed} feed(s) com falha)" if failed else ""
    print(f"Concluído{suffix}. {written} arquivo(s) novo(s)/atualizado(s).")


if __name__ == "__main__":
    main()
