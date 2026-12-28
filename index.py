"""Make saved articles searchable by meaning (the retrieval part of RAG)."""
import sys
from datetime import datetime

from chromadb.config import Settings
from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_ollama import OllamaEmbeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter

from store import ROOT, connect


class NomicEmbeddings(OllamaEmbeddings):
    """nomic-embed-text expects a label saying if a text is a document or a question."""

    def embed_documents(self, texts):
        return super().embed_documents([f"search_document: {t}" for t in texts])

    def embed_query(self, text):
        # Skip our own embed_documents, so the question gets only its own label
        return super().embed_documents([f"search_query: {text}"])[0]


splitter = RecursiveCharacterTextSplitter(
    chunk_size=1000, chunk_overlap=150, separators=[". ", " ", ""], keep_separator="end")


def open_index(path=ROOT / "chroma"):
    return Chroma(
        collection_name="articles",
        embedding_function=NomicEmbeddings(model="nomic-embed-text"),
        persist_directory=str(path),
        client_settings=Settings(anonymized_telemetry=False, is_persistent=True),
        collection_metadata={"hnsw:space": "cosine"},
    )


def split_article(article):
    """Cut one article into chunks. Each chunk keeps the title, date and link."""
    info = {
        "article_id": article["id"],
        "title": article["title"],
        "source": article["source"],
        "link": article["link"],
        "published": int(datetime.fromisoformat(article["published_at"]).timestamp()),
    }
    parts = splitter.split_text(article["text"]) or [""]    # no text: index the title only
    return [Document(id=f"{article['id']}-{n}", metadata=info,
                     page_content=f"{article['title']}\n\n{part}".strip())
            for n, part in enumerate(parts)]


def index_new_articles(db, index, batch_size=64):
    """Index articles that are not in Chroma yet, newest first."""
    articles = db.execute("SELECT * FROM articles ORDER BY published_at DESC").fetchall()
    # The last chunk is saved last, so if it is there the whole article is there
    chunks_by_article = [split_article(a) for a in articles]
    last_ids = [chunks[-1].id for chunks in chunks_by_article]
    done = set(index.get(ids=last_ids, include=[])["ids"]) if last_ids else set()
    new = [chunks for chunks in chunks_by_article if chunks[-1].id not in done]
    documents = [doc for chunks in new for doc in chunks]
    for start in range(0, len(documents), batch_size):
        index.add_documents(documents[start:start + batch_size])
        print(f"\r{min(start + batch_size, len(documents))}/{len(documents)} chunks", end="", flush=True)
    add_keywords(db, chunks_by_article)
    return len(new), len(documents)


def add_keywords(db, chunks_by_article):
    """Add chunks to the keyword index in SQLite, if they are not there yet."""
    done = {row[0] for row in db.execute("SELECT DISTINCT article_id FROM chunks")}
    with db:
        db.executemany(
            "INSERT INTO chunks (body, chunk_id, article_id, published) VALUES (?, ?, ?, ?)",
            [(doc.page_content, doc.id, doc.metadata["article_id"], doc.metadata["published"])
             for chunks in chunks_by_article for doc in chunks
             if doc.metadata["article_id"] not in done])


if __name__ == "__main__":
    index = open_index()
    if len(sys.argv) > 1:    # python index.py "your question"
        for doc, distance in index.similarity_search_with_score(" ".join(sys.argv[1:]), k=5):
            print(f"{1 - distance:.2f}  {doc.metadata['title']}  [{doc.metadata['source']}]")
    else:
        db = connect()
        articles, chunks = index_new_articles(db, index)
        print(f"\nAdded {articles} articles ({chunks} chunks)")
        db.close()
