"""Find the best chunks for a question, by meaning and by keywords together."""
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta

from index import open_index
from store import connect

POOL = 30              # how many results each search returns before merging
KEYWORD_WEIGHT = 0.5   # meaning search was the stronger one in our test
MERGE_SMOOTHING = 10   # lower = the top positions of each list count more
MAX_PER_ARTICLE = 2    # so an answer can use several articles
MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august",
          "september", "october", "november", "december"]
STOPWORDS = set("a an and are about any as at be been by can could did do does for from give had has have "
                "how i in is it its latest me my new news of on or show tell that the their there these they "
                "this to us was we were what when where which who why will with would you your happened".split())


def month_start(year, month):
    """First day of a month. Month 0 or 13 rolls into the next or previous year."""
    return datetime(year + (month - 1) // 12, (month - 1) % 12 + 1, 1)


def find_dates(question, now=None):
    """Return (start, end, question without the time words). No time words: (None, None, question)."""
    now = now or datetime.now()
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    tomorrow = today + timedelta(days=1)
    this_month = month_start(now.year, now.month)

    def month_range(match):
        month = MONTHS.index(match[1].lower()) + 1
        # Without a year, use the most recent one: "in December" asked in January is last year
        year = int(match[2]) if match[2] else now.year - (month > now.month)
        return month_start(year, month), month_start(year, month + 1)

    def last_n(match):
        days = int(match[1]) * {"day": 1, "week": 7, "month": 30}[match[2].lower()]
        return today - timedelta(days=min(days, 36500)), tomorrow

    rules = [
        (r"\btoday\b", lambda m: (today, tomorrow)),
        (r"\byesterday\b", lambda m: (today - timedelta(days=1), today)),
        (r"\b(?:in |over |during |from )?(?:the )?(?:last|past) (\d+) (day|week|month)s?\b", last_n),
        (r"\bthis week\b", lambda m: (today - timedelta(days=6), tomorrow)),
        (r"\b(?:the )?(?:last|past) week\b", lambda m: (today - timedelta(days=7), tomorrow)),
        (r"\bthis month\b", lambda m: (this_month, tomorrow)),
        (r"\blast month\b", lambda m: (month_start(now.year, now.month - 1), this_month)),
        (rf"\b(?:in|during|from) ({'|'.join(MONTHS)})(?: (\d{{4}}))?\b", month_range),
    ]
    for pattern, make_range in rules:
        match = re.search(pattern, question, re.IGNORECASE)
        if match:
            start, end = make_range(match)
            rest = " ".join((question[:match.start()] + question[match.end():]).split())
            return start, end, rest
    return None, None, question


def search_meaning(index, question, start, end):
    """Return [(chunk id, similarity)] from Chroma."""
    where = {"$and": [{"published": {"$gte": start}}, {"published": {"$lt": end}}]}
    results = index.similarity_search_with_score(question, k=POOL, filter=where)
    return [(doc.id, 1 - distance) for doc, distance in results]


def search_keywords(db, question, start, end):
    """Return [chunk id] from SQLite. Good for exact names and versions."""
    words = [w for w in re.findall(r"\w+(?:[.\-_]\w+)*", question.lower()) if w not in STOPWORDS]
    if not words:
        return []
    query = " OR ".join(f'"{w}"' for w in words)
    return [row[0] for row in db.execute(
        "SELECT chunk_id FROM chunks WHERE chunks MATCH ? AND published >= ? AND published < ? "
        "ORDER BY rank LIMIT ?", [query, start, end, POOL])]


def search(db, index, question, count=6, now=None, dates_from=None):
    """Return the best chunks as dictionaries, best first.

    dates_from: read the dates from this text instead, for a reworded question that lost its "this week".
    """
    now = now or datetime.now()
    start, end, text = find_dates(question, now)
    if dates_from:
        start, end, _ = find_dates(dates_from, now)
    has_dates = start is not None
    start = int(start.timestamp()) if has_dates else 0
    end = int(end.timestamp()) if has_dates else 2**40

    by_meaning = search_meaning(index, text or question, start, end)
    by_keywords = search_keywords(db, text, start, end)
    similarity = dict(by_meaning)

    # Merge by position in each list, because the two kinds of scores cannot be compared
    points = defaultdict(float)
    for weight, ids in ((1, [chunk_id for chunk_id, _ in by_meaning]), (KEYWORD_WEIGHT, by_keywords)):
        for position, chunk_id in enumerate(ids, 1):
            points[chunk_id] += weight / (MERGE_SMOOTHING + position)
    if not points:
        return []

    marks = ",".join("?" * len(points))
    rows = db.execute(
        "SELECT c.chunk_id, c.body, c.published, a.id AS article_id, a.title, a.source, a.link, a.published_at "
        f"FROM chunks c JOIN articles a ON a.id = c.article_id WHERE c.chunk_id IN ({marks})",
        list(points)).fetchall()

    def rank(row):
        # No dates in the question: newer articles get up to 5% extra
        age_days = max(0, now.timestamp() - row["published"]) / 86400
        return points[row["chunk_id"]] * (1 if has_dates else 1 + 0.05 / (1 + age_days / 30))

    best, used = [], Counter()
    for row in sorted(rows, key=rank, reverse=True):
        if used[row["article_id"]] < MAX_PER_ARTICLE:
            used[row["article_id"]] += 1
            best.append({**dict(row), "similarity": similarity.get(row["chunk_id"])})
        if len(best) == count:
            break
    return best


if __name__ == "__main__":
    question = " ".join(sys.argv[1:])
    if not question:
        sys.exit('Usage: python search.py "your question"')
    start, end, _ = find_dates(question)
    if start:
        print(f"Dates: {start:%Y-%m-%d} to {end - timedelta(days=1):%Y-%m-%d}")
    for r in search(connect(), open_index(), question):
        print(f"{r['published_at'][:10]}  {r['title'][:75]}  [{r['source']}]")
