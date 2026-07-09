from pathlib import Path

import pytest

from app.archive.storage import LocalStorage

pytestmark = pytest.mark.unit


def test_save_load_exists_delete_roundtrip(tmp_path: Path) -> None:
    storage = LocalStorage(str(tmp_path))
    key = "default/12345.jpg"

    assert not storage.exists(key)
    saved_path = storage.save(key, b"jpeg-bytes")
    assert Path(saved_path).is_file()
    assert storage.exists(key)
    assert storage.load(key) == b"jpeg-bytes"

    storage.delete(key)
    assert not storage.exists(key)
    storage.delete(key)  # idempotent


def test_key_traversal_is_rejected(tmp_path: Path) -> None:
    storage = LocalStorage(str(tmp_path / "media"))
    with pytest.raises(ValueError, match="escapes base dir"):
        storage.save("../outside.bin", b"nope")
