"""Open article pages to get the text that some feeds leave out."""
import json
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import httpx
import trafilatura

from store import ROOT, connect

USER_AGENT = "news-digest/1.0"
DELAY = 1              # seconds between pages of the same site
MAX_BYTES = 5_000_000
MAX_CHARS = 50_000     # cut very long pages, such as full changelogs


def load_robots(client, site):
    """Read the site's robots.txt, which says what programs may open."""
    robots = RobotFileParser()
    try:
        response = client.get(f"{site}/robots.txt")
    except httpx.HTTPError:
        robots.disallow_all = True
        return robots
    if response.status_code >= 500:
        robots.disallow_all = True
    elif response.status_code >= 400:
        robots.allow_all = True    # no robots.txt means no rules
    else:
        robots.parse(response.text.splitlines())
    return robots


def read_page(client, link):
    """Return (text, status) for one page."""
    try:
        with client.stream("GET", link) as response:
            if response.status_code != 200:
                return "", f"http {response.status_code}"
            if "html" not in response.headers.get("content-type", ""):
                return "", "not a web page"
            body = b""
            for part in response.iter_bytes():
                body += part
                if len(body) > MAX_BYTES:
                    return "", "too large"
    except (httpx.HTTPError, httpx.InvalidURL):
        return "", "connection failed"
    text = " ".join((trafilatura.extract(body, include_comments=False) or "").split())
    return (text[:MAX_CHARS], "ok") if text else ("", "no text found")


def read_site(site, articles):
    """Open one site's pages one by one, with a pause between them."""
    results = []
    with httpx.Client(timeout=20, follow_redirects=True,
                      headers={"User-Agent": USER_AGENT}) as client:
        robots = load_robots(client, site)
        delay = max(DELAY, robots.crawl_delay(USER_AGENT) or 0)
        for article in articles:
            if robots.can_fetch(USER_AGENT, article["link"]):
                time.sleep(delay)
                text, status = read_page(client, article["link"])
            else:
                text, status = "", "blocked by robots.txt"
            results.append((article["id"], text, status))
    return results


def fill_missing_text(db, limit=200):
    """Get page text for articles we have not tried yet, newest first."""
    feeds = json.loads((ROOT / "feeds.json").read_text())
    sources = [f["source"] for f in feeds if f.get("fetch_page")]
    marks = ",".join("?" * len(sources))
    rows = db.execute(
        f"SELECT id, link FROM articles WHERE page_status IS NULL AND source IN ({marks}) "
        "ORDER BY published_at DESC LIMIT ?", [*sources, limit]).fetchall()

    sites = defaultdict(list)
    for row in rows:
        parts = urlsplit(row["link"])
        sites[f"{parts.scheme}://{parts.netloc}"].append(dict(row))

    counts = Counter()
    with ThreadPoolExecutor(5) as pool:
        jobs = [pool.submit(read_site, site, articles) for site, articles in sites.items()]
        for job in as_completed(jobs):
            with db:
                for article_id, text, status in job.result():
                    counts[status] += 1
                    # Keep the feed's text if the page gave us less
                    db.execute("UPDATE articles SET page_status = ?, text = CASE "
                               "WHEN length(?) > length(text) THEN ? ELSE text END WHERE id = ?",
                               (status, text, text, article_id))
    return counts


if __name__ == "__main__":
    limit = int(sys.argv[1]) if len(sys.argv) > 1 else 200
    db = connect()
    for status, count in fill_missing_text(db, limit).most_common():
        print(f"{count:>4}  {status}")
    db.close()
