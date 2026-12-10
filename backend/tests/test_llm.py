import pytest

from app import config_store, llm
from app.models import LlmCall, TenantConfig


@pytest.fixture(autouse=True)
def _reset(monkeypatch):
    llm.set_stub(None)
    config_store.clear_cache()
    yield
    llm.set_stub(None)


def test_offline_when_no_key(monkeypatch):
    monkeypatch.setattr(llm.settings, "openai_api_key", "")
    monkeypatch.setattr(llm.settings, "llm_mode", "auto")
    assert llm.mode() == "offline" and not llm.available()
    with pytest.raises(llm.LLMNotConfiguredError):
        llm.call_json("p", "s", "x", "{}")


def test_auto_with_key_is_openai(monkeypatch):
    monkeypatch.setattr(llm.settings, "openai_api_key", "k")
    monkeypatch.setattr(llm.settings, "llm_mode", "auto")
    assert llm.mode() == "openai" and llm.available()
    monkeypatch.setattr(llm.settings, "llm_mode", "offline")
    assert llm.mode() == "offline"


def test_stub_and_logging(db, monkeypatch):
    monkeypatch.setattr(llm.settings, "llm_mode", "offline")
    seen = {}

    def fn(purpose, system, prompt):
        seen.update(purpose=purpose, system=system, prompt=prompt)
        return {"stage": "Qualify"}

    llm.set_stub(fn)
    assert llm.mode() == "stub" and llm.available()
    out = llm.call_json("stage", "sys", "hello", "{stage}", db=db)
    assert out == {"stage": "Qualify"} and seen["purpose"] == "stage"
    db.commit()
    row = db.query(LlmCall).one()
    assert row.mode == "stub" and row.purpose == "stage" and row.latency_ms >= 0
    assert row.tokens_in > 0 and row.cost_usd >= 0


def test_stub_without_db_logs_nothing():
    llm.set_stub(lambda p, s, q: {"a": 1})
    assert llm.call_json("p", "s", "q", "{}") == {"a": 1}


def test_cost_from_config(db):
    db.add(
        TenantConfig(name="llm", value_json={"prices": {"input_per_mtok": 1000000.0, "output_per_mtok": 0.0}})
    )
    db.commit()
    llm.set_stub(lambda p, s, q: {"a": 1})
    llm.call_json("p", "system", "q", "{}", db=db)
    db.commit()
    row = db.query(LlmCall).one()
    assert row.cost_usd == pytest.approx(row.tokens_in)


def test_parse_json_strict():
    assert llm.parse_json('```json\n{"a": 1}\n```') == {"a": 1}
    with pytest.raises(ValueError):
        llm.parse_json("sure! {a}")
    with pytest.raises(ValueError):
        llm.parse_json("[1, 2]")


def test_openai_call_uses_images_and_usage(db, monkeypatch):
    monkeypatch.setattr(llm.settings, "openai_api_key", "test-key")
    monkeypatch.setattr(llm.settings, "llm_mode", "openai")
    captured = {}

    class Message:
        content = '{"name": "A"}'

    class Choice:
        message = Message()

    class Usage:
        prompt_tokens = 10
        completion_tokens = 5

    class Resp:
        choices = [Choice()]
        usage = Usage()

    class Completions:
        def create(self, **kw):
            captured.update(kw)
            return Resp()

    class Chat:
        completions = Completions()

    class Client:
        chat = Chat()

    monkeypatch.setattr(llm, "_client", lambda: Client())
    out = llm.call_json("vision", "sys", "read", "{name}", db=db, images=[b"\x89PNG\r\n\x1a\n123"])
    assert out == {"name": "A"}
    blocks = captured["messages"][1]["content"]
    url = blocks[0]["image_url"]["url"]
    assert blocks[0]["type"] == "image_url" and url.startswith("data:image/png;base64,")
    assert captured["temperature"] == 0 and captured["model"]
    db.commit()
    row = db.query(LlmCall).one()
    assert (row.tokens_in, row.tokens_out, row.mode) == (10, 5, "openai")
    expected = (10 * 2.5 + 5 * 10.0) / 1e6
    assert row.cost_usd == pytest.approx(expected)


def test_config_store_merge(db, tmp_path):
    base = config_store.get("llm")
    assert base["temperature"] == 0
    db.add(TenantConfig(name="llm", value_json={"prices": {"input_per_mtok": 9.0}, "extra": 1}))
    db.commit()
    merged = config_store.get("llm", db)
    assert merged["prices"]["input_per_mtok"] == 9.0
    assert merged["prices"]["output_per_mtok"] == base["prices"]["output_per_mtok"]  # deep merge
    assert merged["extra"] == 1
    assert "extra" not in config_store.get("llm")  # no db: file only
    assert config_store.get("does_not_exist") == {}
    merged["prices"]["input_per_mtok"] = 0
    assert config_store.get("llm")["prices"]["input_per_mtok"] != 0  # callers get copies
