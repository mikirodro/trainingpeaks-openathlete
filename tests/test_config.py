import pytest

from tp2oa.config import load_env_file, validate_base_url
from tp2oa.export import safe_name


def test_https_required():
    with pytest.raises(ValueError):
        validate_base_url("http://oa.example.invalid")
    validate_base_url("http://api:3000", allow_insecure_http=True)


def test_env_file_does_not_override(tmp_path, monkeypatch):
    monkeypatch.setenv("TP_USER", "keep")
    monkeypatch.delenv("TP_PASSWORD", raising=False)
    (tmp_path / "e").write_text("TP_USER=other\nTP_PASSWORD='a=b'\n")
    load_env_file(tmp_path / "e")
    import os

    assert os.environ["TP_USER"] == "keep" and os.environ["TP_PASSWORD"] == "a=b"


@pytest.mark.parametrize("name", ["../../etc/passwd", "..", "/abs"])
def test_safe_name_stays_inside(name):
    out = safe_name(name, 1)
    assert "/" not in out and not out.startswith(".")
