# Tech News Digest

Get the five developer stories worth reading on Telegram every morning, and ask questions about everything collected. Answers come with links, and every fact is checked against its source first. The AI runs entirely on your own machine.

**Built with:** Python, LangChain, LangGraph, Ollama, Chroma, SQLite, FastAPI, n8n, Streamlit

## How it works

```mermaid
flowchart TD
    F["10 RSS feeds"] ==> S["Collect, clean<br/>and get full text"]
    S ==> DB[("SQLite<br/>articles, keywords")]
    S ==> C[("Chroma<br/>embeddings")]
    DB ==> D["Score, pick<br/>and summarize"]
    D ==> N["n8n<br/>every day at 8:00"]
    N ==> T["Telegram"]
    DB ==> A["LangGraph agent<br/>search, answer, check"]
    C ==> A
    A ==> W["Streamlit chat"]
```

n8n and Streamlit reach the Python code through a small FastAPI service.

## The agent loop

The LLM writes its answer as separate facts, and each fact is checked against its source. Facts that fail are removed. If none are left, the agent searches again with other words, or says that it doesn't know.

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

The LLM rates each article for relevance and importance. Plain code then picks the best five, with at most two per source and two per topic.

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

## Run it

You need Python 3.12, [Ollama](https://ollama.com), and Node 26 for n8n.

**1. Install**

```bash
ollama pull qwen3:4b
ollama pull nomic-embed-text
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
npm install
```

**2. Start**

With Ollama running, start each of these in its own terminal:

```bash
.venv/bin/uvicorn api:app --host 127.0.0.1 --port 8000
.venv/bin/streamlit run chat.py
N8N_USER_FOLDER="$PWD" N8N_LISTEN_ADDRESS=127.0.0.1 npm run n8n
```

**3. Collect the first articles**

```bash
curl -X POST http://127.0.0.1:8000/digest
```

This takes a few minutes and returns the first digest. Then open the chat at `http://127.0.0.1:8501`.

**4. Send the digest to Telegram**

1. Create a bot with [@BotFather](https://t.me/BotFather) and send it a message.
2. Open n8n at `http://127.0.0.1:5678` and import `flows/daily_digest.json`.
3. Add the bot token as a credential and your chat ID in both Telegram nodes.
4. Set your time zone in the workflow settings and publish the flow.

To make it yours, change the feeds in `feeds.json` and the topics in `score.py`.

## Files

| File | Job |
|---|---|
| `store.py` | Download the feeds and save new articles |
| `fulltext.py` | Get the full text when a feed has too little |
| `index.py` | Split articles into chunks and make them searchable |
| `score.py`, `digest.py` | Score, pick and summarize the daily top five |
| `search.py` | Find chunks by meaning and by keywords |
| `agent.py` | Answer questions and check every fact |
| `api.py` | `POST /digest` and `POST /ask` for n8n and the chat |
| `chat.py` | Chat page |
| `flows/daily_digest.json` | n8n flow for the daily message |
