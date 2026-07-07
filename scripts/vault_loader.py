"""Load docs-vault markdown notes as LangChain Documents.

We deliberately do NOT use langchain_community.ObsidianLoader — the
langchain_community package is deprecated. Obsidian notes are plain
markdown; wiki-links and tags survive as text, which is fine for RAG.
"""

from pathlib import Path

from langchain_core.documents import Document

VAULT_DIR = Path(__file__).resolve().parent.parent / "docs-vault"


def load_vault(vault_dir: Path = VAULT_DIR) -> list[Document]:
    """Read every .md note in the vault (skips .canvas boards and dotfiles)."""
    docs: list[Document] = []
    for path in sorted(vault_dir.rglob("*.md")):
        if any(part.startswith(".") for part in path.parts):
            continue
        text = path.read_text(encoding="utf-8")
        if not text.strip():
            continue
        docs.append(
            Document(
                page_content=text,
                metadata={"source": str(path.relative_to(vault_dir))},
            )
        )
    return docs
