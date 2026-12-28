# Tech News Digest

A local AI agent that collects developer news, picks the five best articles of the day and summarizes them. Everything runs on your own machine with a local LLM.

**Status:** the digest works and is started by hand. The daily schedule, delivery and a chat over the saved articles are planned.

## How it works

```mermaid
flowchart TD
    F["10 RSS feeds"] ==> S["store.py<br/>collect and clean"]
    S ==> DB[("news.db<br/>SQLite")]
    DB ==> T["fulltext.py<br/>get missing text"]
    T ==> DB
    DB ==> D["digest.py<br/>build the digest"]
    D ==> O["Daily digest<br/>5 articles with summaries"]
    DB ==> I["index.py<br/>chunk and embed"]
    I ==> C[("chroma/<br/>vector store")]
    C ==> R["search.py<br/>find chunks for a question"]
    DB ==> R
    R ==> Q["Chat with sources<br/>(planned)"]
```

Data is always collected and saved first. The digest reads only from the database and never from the internet.

| Step | File | Job | Uses AI |
|---|---|---|---|
| 1 | `store.py` | Download the feeds, clean the text, skip articles already saved | No |
| 2 | `fulltext.py` | Open article pages when the feed has little or no text | No |
| 3 | `index.py` | Split articles into chunks and store embeddings for search | Embedding model |
| 4 | `digest.py` | Score, pick, summarize and write the digest | LLM |

`score.py` holds the scoring logic and is called by `digest.py`. The feeds are listed in `feeds.json`.

`search.py` finds the best chunks for a question. It combines search by meaning (Chroma) with search by keywords (SQLite FTS5), understands phrases like "this week" or "in November", and returns at most two chunks per article.

## Inside the digest

```mermaid
flowchart TD
    A["Articles from the last 2 days"] ==> B["Score new ones<br/>(LLM)"]
    B ==> C{"Score 6 or more,<br/>not sent before?"}
    C ==>|no| X["Stay in the database"]
    C ==>|yes| E["Pick up to 5<br/>(plain code)"]
    E ==> G["Summarize<br/>(LLM)"]
    G ==> H["Mark as sent"]
    H ==> K["Digest text"]
```

### Scoring

The LLM reads the title and the first 1,500 characters, then fills in a fixed format:

| Field | Values |
|---|---|
| Topic | One of seven topics, or "other" |
| Relevance | 1 to 5: does it fit the topics? |
| Importance | 1 to 5: does it matter to developers? |
| Product list | Yes or no, for "10 best tools" style articles |

Code turns this into one score:

| Case | Score |
|---|---|
| Normal article | Relevance + importance |
| Off topic, or relevance of 2 or less | 2 |
| Product list | 5 at most |

### Picking

Articles are sorted by score, then newest first. The code walks down the list and takes up to five, with at most two per source and two per topic. If fewer articles are good enough, the digest is shorter.

## Data model

**SQLite, table `articles`:** one row per article. This is the main copy of the data.

| Column | Meaning |
|---|---|
| `id`, `link` | Identity. `link` is unique, which prevents duplicates |
| `title`, `source`, `text` | The article |
| `published_at`, `saved_at` | Times in UTC |
| `page_status` | Result of opening the article page |
| `topic`, `score` | Filled in by scoring |
| `digest_date` | The day it was in a digest, so it is not sent on another day |

**SQLite, table `chunks`:** the same chunks as in Chroma, for keyword search.

**Chroma, collection `articles`:** many chunks per article. Chunk `3-1` is part 1 of article 3 and carries `article_id = 3`, the title, link and date. It can be rebuilt from SQLite at any time.

## Design decisions

| Decision | Reason |
|---|---|
| Local LLM through Ollama | No API cost, and the data stays on the machine |
| Save every article, filter later | The filter makes mistakes, and a deleted article would be collected again |
| Code picks the top five, not the LLM | See below |
| Fixed output format for every LLM answer | Free text answers contained the model's thinking |
| One bad LLM answer is skipped | It must not stop the whole digest |
| Respect `robots.txt`, one second between pages of a site | Polite to the websites |

### Why the LLM does not pick the top five

The first version asked `qwen3:4b` to choose five articles from a list. In a small test:

- It chose numbers 1 to 5, and did so again after the list was reversed.
- When comparing two articles at a time, swapping their order changed the winner in 28 of 36 pairs.

The choice depended on position, not content, so it was replaced with rules that are predictable and easy to explain.

## Run it

You need Python 3.12 and [Ollama](https://ollama.com).

```bash
ollama pull qwen3:4b
ollama pull nomic-embed-text

python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

With Ollama running:

```bash
.venv/bin/python store.py       # 1. collect articles
.venv/bin/python fulltext.py    # 2. get missing text
.venv/bin/python index.py       # 3. make them searchable
.venv/bin/python digest.py      # 4. build the digest
```

Use `digest.py 7` for the last seven days. Use `search.py "your question"` to search the saved articles.

**To adapt it:** edit `feeds.json` for sources, `TOPICS` and `SKIP` in `score.py` for interests, and the settings at the top of `digest.py` for limits.

## Known limits

- Many good articles get the same score, so the newest one wins the tie.
- The small model sometimes misjudges an article or writes a summary that is too long.
- Summaries are not checked against the article yet.
- An article page is tried only once, even if the failure was temporary.

## Planned

- Chat built with LangGraph that checks its answers against the sources
- FastAPI service, with n8n for the daily schedule, delivery and chat page
