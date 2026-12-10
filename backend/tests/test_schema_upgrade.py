"""An existing database from before a model change gets the new columns on startup, without a manual reset."""

from sqlalchemy import create_engine, text

from app import db as dbmod


def test_missing_column_is_added_with_the_model_default(tmp_path, monkeypatch):
    eng = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    with eng.begin() as c:
        c.execute(text(
            "create table sender (id integer primary key, tenant_id integer, created_at datetime,"
            " key varchar(40),"
            " name varchar(200), domain varchar(200), domains json, channel varchar(40),"
            " health_status varchar(20), daily_cap integer)"
        ))
        c.execute(text("insert into sender (key,name,domain,domains,channel,health_status,daily_cap)"
                       " values ('alexa','Alexa','a.example','[]','apollo','healthy',100)"))
    monkeypatch.setattr(dbmod, "engine", eng)
    added = dbmod.add_missing_columns()
    assert "sender.unhealthy_domains" in added
    with eng.connect() as c:
        assert c.execute(text("select unhealthy_domains from sender")).scalar() == "[]"
    assert "sender.unhealthy_domains" not in dbmod.add_missing_columns()  # nothing left to add
