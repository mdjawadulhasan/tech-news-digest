import html
import json
import re
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import feedparser
import httpx

ROOT = Path(__file__).parent
DB_PATH = ROOT / "news.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS articles (
    id           INTEGER PRIMARY KEY,
    link         TEXT NOT NULL UNIQUE,  -- UNIQUE is what blocks duplicates
    title        TEXT NOT NULL,
    source       TEXT NOT NULL,
    published_at TEXT NOT NULL,         -- UTC
    saved_at     TEXT NOT NULL,         -- UTC
    text         TEXT NOT NULL,
    topic        TEXT,                  -- filled in later by scoring
    score        INTEGER,
    page_status  TEXT,                  -- result of opening the article page
    digest_date  TEXT                   -- day it was in the digest, so it is not sent twice
);
CREATE INDEX IF NOT EXISTS idx_published ON articles (published_at);

-- Same chunks as in Chroma, for keyword search
CREATE VIRTUAL TABLE IF NOT EXISTS chunks USING fts5(
    body, chunk_id UNINDEXED, article_id UNINDEXED, published UNINDEXED,
    tokenize = 'porter unicode61'
);
"""


def connect(path=DB_PATH):
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    return db


def clean_link(link):
    """Remove tracking parts, so the same article always has the same link."""
    parts = urlsplit(link.strip())
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
             if not k.lower().startswith("utm_")]
    return urlunsplit((parts.scheme, parts.netloc.lower(), parts.path, urlencode(query), ""))


def clean_text(raw):
    """Turn HTML into plain text."""
    raw = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", raw)
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", raw)).split())


def save_articles(db, articles):
    """Save new articles and return how many were added."""
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    before = db.total_changes
    with db:
        db.executemany(
            "INSERT INTO articles (link, title, source, published_at, saved_at, text) "
            "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (link) DO NOTHING",
            [(clean_link(a["link"]), clean_text(a["title"]), a["source"],
              a["published_at"] or now, now, clean_text(a["text"])) for a in articles],
        )
    return db.total_changes - before


def fetch_feed(feed):
    """Download one feed and return its articles."""
    response = httpx.get(feed["url"], timeout=25, follow_redirects=True,
                         headers={"User-Agent": "news-digest/1.0"})
    response.raise_for_status()
    articles = []
    for entry in feedparser.parse(response.content).entries:
        if not entry.get("link") or not entry.get("title"):
            continue
        date = entry.get("published_parsed") or entry.get("updated_parsed")
        texts = [c.get("value", "") for c in entry.get("content", [])] + [entry.get("summary", "")]
        articles.append({
            "link": entry.link,
            "title": entry.title,
            "source": feed["source"],
            "published_at": datetime(*date[:6], tzinfo=timezone.utc).isoformat() if date else None,
            "text": max(texts, key=len) if feed.get("has_text", True) else "",
        })
    if not articles:
        raise ValueError("no articles found")
    return articles


def try_fetch(feed):
    """One broken feed must not stop the others."""
    try:
        return feed, fetch_feed(feed), None
    except (httpx.HTTPError, ValueError) as error:
        return feed, [], error


def collect(db):
    """Download all feeds, save the new articles, and return [(source, found, new, error)]."""
    feeds = json.loads((ROOT / "feeds.json").read_text())
    with ThreadPoolExecutor(5) as pool:
        return [(feed["source"], len(articles), save_articles(db, articles), error)
                for feed, articles, error in pool.map(try_fetch, feeds)]


if __name__ == "__main__":
    db = connect()
    for source, found, new, error in collect(db):
        print(f"{source:<15} " + (f"FAILED: {error}" if error else f"{found:>3} found, {new:>3} new"))
    print("Total saved:", db.execute("SELECT count(*) FROM articles").fetchone()[0])
    db.close()
