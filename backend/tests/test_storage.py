import pytest

from app.storage import LocalStorage, get_storage


def test_roundtrip(tmp_path):
    s = LocalStorage(tmp_path)
    ref = s.save("card 01.png", b"abc")
    assert s.read(ref) == b"abc"
    assert (tmp_path / ref).exists()


def test_save_strips_directories(tmp_path):
    s = LocalStorage(tmp_path / "root")
    ref = s.save("../../evil.txt", b"x")
    assert ref == "evil.txt" and (tmp_path / "root" / "evil.txt").exists()
    assert not (tmp_path / "evil.txt").exists()


def test_read_traversal_blocked(tmp_path):
    (tmp_path / "secret.txt").write_text("s")
    s = LocalStorage(tmp_path / "root")
    s.save("a.txt", b"1")
    with pytest.raises(ValueError):
        s.read("../secret.txt")
    with pytest.raises(ValueError):
        s.read("/etc/passwd")


def test_get_storage_env(tmp_path, monkeypatch):
    monkeypatch.setenv("UPLOADS_DIR", str(tmp_path))
    assert get_storage().root == tmp_path.resolve()
