from threading import Lock
from typing import Annotated

from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from ollama import ResponseError
from pydantic import BaseModel, StringConstraints
from starlette.middleware.trustedhost import TrustedHostMiddleware

from agent import ask, get_index
from digest import build_digest
from fulltext import fill_missing_text
from index import index_new_articles
from store import collect, connect

app = FastAPI(title="Tech News Digest")
# Together with --host 127.0.0.1 this keeps other computers and websites out
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
digest_lock = Lock()


class Question(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


@app.exception_handler(ConnectionError)
@app.exception_handler(ResponseError)
def ollama_failed(request, error):
    return JSONResponse({"detail": f"Ollama problem: {error}"}, status_code=503)


@app.post("/digest")
def run_digest():
    """Collect the news, make it searchable and build the digest. Takes a few minutes."""
    if not digest_lock.acquire(blocking=False):
        raise HTTPException(409, "A digest is already running")
    db = connect()
    try:
        feeds = collect(db)
        fill_missing_text(db)
        index_new_articles(db, get_index())
        try:
            text = build_digest(db)
        except RuntimeError as error:    # no article could be scored
            raise HTTPException(503, str(error))
        return {"text": text,
                "new_articles": sum(new for _, _, new, _ in feeds),
                "failed_feeds": [source for source, _, _, error in feeds if error]}
    finally:
        db.close()
        digest_lock.release()


@app.post("/ask")
def ask_question(body: Question):
    """Answer a question from the saved articles, with links."""
    result = ask(body.question)
    return {"answer": result["answer"], "links": result["links"]}
