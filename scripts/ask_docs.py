"""Ask a question against the vault RAG index (sanity-check tool).

Usage:
    python scripts/ask_docs.py "How do we dedup webhooks?"

Retrieves top-k chunks from the `project_docs` pgvector collection and
answers with an LLM, citing sources. Requires a built index
(scripts/reindex_docs.py) and OPENAI_API_KEY.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from langchain_openai import ChatOpenAI, OpenAIEmbeddings
from langchain_postgres import PGVector

from core.config import get_settings

COLLECTION = "project_docs"

PROMPT = """Answer the question using ONLY the context below. If the context
does not contain the answer, say so.

Context:
{context}

Question: {question}
Answer:"""


def main() -> int:
    if len(sys.argv) < 2:
        print('Usage: python scripts/ask_docs.py "your question"', file=sys.stderr)
        return 2
    question = sys.argv[1]

    settings = get_settings()
    store = PGVector(
        embeddings=OpenAIEmbeddings(model="text-embedding-3-small"),
        collection_name=COLLECTION,
        connection=settings.database_url,
    )
    hits = store.similarity_search(question, k=4)
    if not hits:
        print("No results — is the index built? Run scripts/reindex_docs.py.")
        return 1

    context = "\n\n---\n\n".join(d.page_content for d in hits)
    llm = ChatOpenAI(model="gpt-4o-mini", temperature=0)
    answer = llm.invoke(PROMPT.format(context=context, question=question))
    print(answer.content)
    print("\nSources:")
    for d in hits:
        print(f"  - {d.metadata.get('source', '?')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
