# Tech News Digest

A local AI agent that collects developer news, summarizes the five best articles of the day, and answers questions with checked sources. Everything runs on your own machine with a local LLM.

**Status:** works from the command line. A FastAPI service and n8n (daily schedule, delivery, chat page) are planned.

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
    R ==> Q["agent.py<br/>answer with checked sources"]
```

| File | Job |
|---|---|
| `store.py` | Download the feeds in `feeds.json` and save new articles |
| `fulltext.py` | Get the full text when a feed has too little |
| `index.py` | Split articles into chunks and make them searchable |
| `score.py`, `digest.py` | Score, pick and summarize the daily top five |
| `search.py` | Find chunks by meaning (Chroma) and by keywords (SQLite) |
| `agent.py` | Answer questions and check every fact |

## The agent loop

Built with LangGraph. The boxes are the functions in `agent.py`.

```mermaid
flowchart TD
    Q(["Question"]) ==> S["search_step<br/>find up to 6 chunks"]
    S ==> A["answer_step<br/>LLM writes 1 to 4 facts with sources"]
    A ==> D1{"check_or_retry<br/>any facts?"}
    D1 ==>|yes| C["check_step<br/>LLM checks each fact, false ones are removed"]
    C ==> D2{"retry_or_finish<br/>any facts left?"}
    D1 ==>|no| D3{"retry_or_finish<br/>fewer than 2 retries?"}
    D2 ==>|no| D3
    D3 ==>|yes| R["reword_step<br/>LLM writes new search words"]
    R ==>|search again| S
    D2 ==>|yes| F["finish_step"]
    D3 ==>|no| F
    F ==> O(["Facts with links,<br/>or: I don't know"])
```

In a small test with 29 hand written claims, the check accepted all 14 true ones and rejected 12 of 15 false ones.

## The digest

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

The LLM rates relevance and importance from 1 to 5, and the score is the sum. Off topic articles and product lists get a low score. Code then picks at most two articles per source and two per topic.

## Design decisions

| Decision | Reason |
|---|---|
| Local LLM through Ollama | No API cost, and the data stays on the machine |
| LangGraph only for the agent | It needs a loop with decisions, the digest is a straight line |
| Code picks the top five, not the LLM | When two articles swapped places, the LLM changed its choice in 28 of 36 pairs |
| Facts that fail the check are removed | Fewer facts are better than wrong ones |
| Save every article, filter later | The filter makes mistakes |

## Run it

You need Python 3.12 and [Ollama](https://ollama.com), which must be running.

```bash
ollama pull qwen3:4b
ollama pull nomic-embed-text
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt

.venv/bin/python store.py       # 1. collect articles
.venv/bin/python fulltext.py    # 2. get missing text
.venv/bin/python index.py       # 3. make them searchable
.venv/bin/python digest.py      # 4. build the digest
.venv/bin/python agent.py "What is new in Git 2.98?"
```

Change the feeds in `feeds.json` and your interests in `score.py`.

## Known limits

- The agent reads only the chunks it finds, so an answer from a long article can be incomplete.
- The claim check can miss a false fact when its words and numbers do appear in the source.
- Digest summaries are not checked against the article yet.
