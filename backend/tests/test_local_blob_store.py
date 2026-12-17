"""Local blob files stay on disk when a caller releases them."""

from __future__ import annotations

import stat

import pytest

from app.storage.local import LocalBlobStore


def test_put_materialize_is_read_only_and_release_keeps_the_file(tmp_path):
    store = LocalBlobStore(tmp_path)
    key = store.put("task-image/7/9/abc", b"png-bytes")
    path = store.materialize(key)
    assert path.is_file()
    assert path.read_bytes() == b"png-bytes"
    assert path == (tmp_path / "task-image" / "7" / "9" / "abc").resolve()
    assert stat.S_IMODE(path.stat().st_mode) & 0o222 == 0
    store.release_materialized(path, key)
    assert path.is_file()
    assert path.read_bytes() == b"png-bytes"


def test_materialize_copy_is_writable_and_does_not_replace_the_blob(tmp_path):
    store = LocalBlobStore(tmp_path)
    key = store.put("notes/a.txt", b"hello")
    source = store.materialize(key)
    copied = store.materialize_copy(key)
    assert copied != source
    copied.write_bytes(b"rewritten")
    store.release_materialized(copied, key)
    assert copied.is_file()
    assert source.read_bytes() == b"hello"
    copied.unlink()


def test_missing_blob_raises_and_delete_removes_a_read_only_file(tmp_path):
    store = LocalBlobStore(tmp_path)
    with pytest.raises(FileNotFoundError, match="上传文件丢失"):
        store.materialize("missing/key")
    key = store.put("kept/file", b"x")
    store.materialize(key)
    assert store.exists(key)
    store.delete(key)
    assert store.exists(key) is False


@pytest.mark.parametrize(
    "key",
    [
        "../etc/passwd",
        "..\\windows\\system32",
        "/etc/passwd",
        "C:/Windows/system.ini",
        "a/../../b",
        "",
        "foo/\x00bar",
    ],
)
def test_rejects_path_traversal(tmp_path, key):
    store = LocalBlobStore(tmp_path)
    with pytest.raises(ValueError):
        store.put(key, b"no")
    with pytest.raises(ValueError):
        store.materialize(key)
