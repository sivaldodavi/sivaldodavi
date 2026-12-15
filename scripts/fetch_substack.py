#!/usr/bin/env python3
"""Coleta posts dos Substacks via RSS e gera Markdown em content/artigos/."""

import hashlib
import html
import json
import re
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


def load_feeds():
    with open(FEEDS_FILE, encoding="utf-8") as f:
        return json.load(f)


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "sivaldodavi-site/1.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()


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


def make_slug(item, fallback_title):
    guid = (item.findtext("guid") or "").strip()
    link = (item.findtext("link") or "").strip()
    for candidate in (guid, link):
        path = urlparse(candidate).path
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
        return parsedate_to_datetime(s.strip())
    except Exception:
        try:
            return datetime.fromisoformat(s.strip().replace("Z", "+00:00"))
        except Exception:
            return None


def excerpt_from(item):
    desc = strip_tags(item.findtext("description") or "")
    if desc:
        base = desc
    else:
        base = strip_tags(item.findtext(f"{CONTENT_NS}encoded") or "")
    if not base:
        return ""
    if len(base) <= 180:
        return base
    return base[:180].rstrip() + "…"


def process_feed(feed):
    data = fetch(feed["feed"])
    root = ET.fromstring(data)
    channel = root.find("channel")
    items = channel.findall("item") if channel is not None else root.findall(".//item")
    results = []
    for it in items:
        title = (it.findtext("title") or "").strip()
        link = (it.findtext("link") or "").strip()
        guid = (it.findtext("guid") or link).strip()
        dt = parse_date(it.findtext("pubDate"))
        date_str = dt.isoformat() if dt else datetime.now(timezone.utc).isoformat()
        results.append({
            "title": title,
            "link": link,
            "guid": guid,
            "date": date_str,
            "excerpt": excerpt_from(it),
            "slug": make_slug(it, title),
            "brand": feed["slug"],
        })
    return results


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
    all_posts = []
    for feed in feeds:
        print(f"Processando {feed['feed']} ...")
        posts = process_feed(feed)
        all_posts.extend(posts)
        for p in posts:
            if write_post(p):
                written += 1
                print(f"  + {p['brand']}: {p['title']}")
    if update_readme(all_posts):
        print("  + README.md atualizado com os últimos textos.")
    print(f"Concluído. {written} arquivo(s) novo(s)/atualizado(s).")


if __name__ == "__main__":
    main()
