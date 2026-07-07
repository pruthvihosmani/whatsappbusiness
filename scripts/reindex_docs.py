"""Rebuild the RAG index from docs-vault/ into pgvector.

Usage:
    python scripts/reindex_docs.py

Drops and recreates the `project_docs` collection so the index always
mirrors the current vault. Requires Postgres (docker compose up -d) and
OPENAI_API_KEY in the environment / .env.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from langchain_openai import OpenAIEmbeddings
from langchain_postgres import PGVector
from langchain_text_splitters import RecursiveCharacterTextSplitter

from core.config import get_settings
from scripts.vault_loader import load_vault

COLLECTION = "project_docs"


def main() -> int:
    settings = get_settings()
    if not settings.openai_api_key:
        print("OPENAI_API_KEY not set — cannot embed. Aborting.", file=sys.stderr)
        return 1

    docs = load_vault()
    if not docs:
        print("docs-vault/ has no notes to index. Aborting.", file=sys.stderr)
        return 1

    splitter = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=150)
    chunks = splitter.split_documents(docs)
    print(f"Indexing {len(docs)} notes → {len(chunks)} chunks into '{COLLECTION}'…")

    PGVector.from_documents(
        documents=chunks,
        embedding=OpenAIEmbeddings(model="text-embedding-3-small"),
        collection_name=COLLECTION,
        connection=settings.database_url,
        pre_delete_collection=True,
    )
    print("Done.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
