# Tech News Digest

A local AI agent that collects developer news, summarizes the five best articles of the day, and answers questions with checked sources. Everything runs on your own machine with a local LLM.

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
| `api.py` | Let other programs, such as n8n, run the digest and ask questions |
| `chat.py` | Chat page built with Streamlit |

## The agent loop

Built with LangGraph in `agent.py`. The LLM writes the answer as separate facts, checks each one against its source, and removes those that fail.

```mermaid
flowchart TD
    Q["Question"] ==> S["Search"]
    S ==> A["Answer"]
    A ==> C["Check facts"]
    C ==>|facts passed| F["Send answer with links"]
    C ==>|no facts| R["Reword"]
    R ==>|max 2 times| S
    C ==>|no retries left| N["I don't know"]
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

Or start the API, which only your own computer can reach:

```bash
.venv/bin/uvicorn api:app --host 127.0.0.1 --port 8000
```

| Request | Result |
|---|---|
| `POST /digest` | Runs steps 1 to 4 and returns the digest |
| `POST /ask` with `{"question": "..."}` | Returns the answer and its links |

### Daily digest on Telegram

n8n calls the API every day at 8:00 and sends the result. It needs Node 26 and the running API.

```bash
npm install
N8N_USER_FOLDER="$PWD" N8N_LISTEN_ADDRESS=127.0.0.1 npm run n8n
```

Open `http://127.0.0.1:5678`, import `flows/daily_digest.json`, add your Telegram credential and chat ID to both Telegram nodes, set your time zone in the workflow settings, and publish the flow.

### Chat page

With the API running, start the chat and open `http://127.0.0.1:8501`:

```bash
.venv/bin/streamlit run chat.py
```

Change the feeds in `feeds.json` and your interests in `score.py`.
