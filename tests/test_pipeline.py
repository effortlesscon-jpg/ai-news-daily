"""ネットにつながずに一連の流れを確かめるテスト。  python -m pytest -q"""
from datetime import datetime, timezone, timedelta
from email.utils import format_datetime
import json

import news.collect as collect_mod
import news.write as write_mod
from news.main import render_ok, render_ng

NOW = datetime(2026, 11, 23, 11, 0, tzinfo=timezone.utc)


def rss(items):
    body = "".join(
        f"<item><title>{t}</title><link>{u}</link><pubDate>{format_datetime(d)}</pubDate>"
        f"<description>{t} の説明</description></item>" for t, u, d in items)
    return f'<?xml version="1.0"?><rss version="2.0"><channel><title>x</title>{body}</channel></rss>'.encode()


class FakeResp:
    def __init__(self, content=b"", status=200, payload=None):
        self.content, self.status_code, self._p = content, status, payload
        self.text = content.decode() if content else json.dumps(payload or {})

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)

    def json(self):
        return self._p


def test_collect_dedupe_and_window(monkeypatch):
    feeds = {
        "a": rss([("OpenAI launches new model", "https://x.com/a?utm_source=1", NOW - timedelta(hours=2)),
                  ("Old news", "https://x.com/old", NOW - timedelta(hours=120))]),
        "b": rss([("OpenAI launches new model - TechCrunch", "https://y.com/b", NOW - timedelta(hours=3)),
                  ("Another story", "https://x.com/a", NOW - timedelta(hours=1))]),
    }
    monkeypatch.setattr(collect_mod, "SOURCES", [
        {"name": "A", "url": "a", "weight": 3, "lang": "en"},
        {"name": "B", "url": "b", "weight": 1, "lang": "en"},
        {"name": "DOWN", "url": "down", "weight": 1, "lang": "en"},
    ])

    def fake_get(url, **kw):
        if url == "down":
            raise ConnectionError("x")
        return FakeResp(feeds[url])
    monkeypatch.setattr(collect_mod.requests, "get", fake_get)
    monkeypatch.setattr(collect_mod.time, "sleep", lambda s: None)
    cands, log = collect_mod.collect(NOW)
    titles = [c["title"] for c in cands]
    assert "Old news" not in titles                       # 収集の幅より古いものは除く
    assert titles.count("OpenAI launches new model") == 1  # 公式(A)の方が残る
    assert not any("TechCrunch" in t for t in titles)     # 同じ見出しの報道は重複として除く
    assert "Another story" not in titles                  # utm違いの同一URLは重複
    assert any(l.startswith("NG DOWN") for l in log)       # 落ちた収集先があっても止まらない
    assert cands[0]["id"] == "c01"


def test_write_drops_made_up_ids(monkeypatch):
    cands = [{"id": f"c0{i}", "source": "S", "title": f"T{i}", "url": f"https://s/{i}",
              "published": "", "summary": ""} for i in range(1, 6)]
    reply = {"lead": "今日は", "items": [
        {"headline": "h1", "body": "b1", "why": "w", "ids": ["c01"]},
        {"headline": "h2", "body": "b2", "why": "w", "ids": ["c99"]},   # 作り話のid → 捨てる
        {"headline": "h3", "body": "b3", "why": "w", "ids": ["c02", "c03"]},
        {"headline": "h4", "body": "b4", "why": "w", "ids": ["c04"]},
    ]}
    calls = []

    def fake_post(url, **kw):
        calls.append(url)
        if "gemini-flash-latest" in url:
            return FakeResp(status=404, payload={})
        return FakeResp(payload={"candidates": [{"content": {"parts": [{"text": json.dumps(reply)}]}}]})
    monkeypatch.setattr(write_mod.requests, "post", fake_post)
    monkeypatch.setattr(write_mod.requests, "get", lambda *a, **k: (_ for _ in ()).throw(ConnectionError()))
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    log = []
    res = write_mod.write(cands, "k", log)
    assert [i["headline"] for i in res["items"]] == ["h1", "h3", "h4"]
    assert res["model"] == "gemini-flash-lite-latest"   # 404なら次のモデルへ
    assert res["items"][1]["sources"][1]["url"] == "https://s/3"
    md = render_ok("2026-11-23", res)
    assert md.startswith("STATUS: OK") and "https://s/1" in md and "c99" not in md


def test_render_ng():
    md = render_ng("2026-11-23", "理由", [{"source": "S", "title": "T", "url": "u"}])
    assert md.startswith("STATUS: NG") and "理由" in md


def test_window_by_weekday():
    wed = datetime(2026, 12, 2, 9, 0, tzinfo=timezone.utc)   # 水 18:00 JST
    sat = datetime(2026, 12, 5, 9, 0, tzinfo=timezone.utc)   # 土 18:00 JST
    assert collect_mod.window_hours(wed) == 100
    assert collect_mod.window_hours(sat) == 76


def test_model_discovery_and_retry(monkeypatch):
    listing = {"models": [
        {"name": "models/gemini-3.1-flash", "supportedGenerationMethods": ["generateContent"]},
        {"name": "models/gemini-3.1-flash-lite", "supportedGenerationMethods": ["generateContent"]},
        {"name": "models/gemini-3.2-flash-preview", "supportedGenerationMethods": ["generateContent"]},
        {"name": "models/gemini-3.1-flash-image", "supportedGenerationMethods": ["generateContent"]},
        {"name": "models/gemini-3.1-pro", "supportedGenerationMethods": ["generateContent"]},
    ]}
    monkeypatch.setattr(write_mod.requests, "get", lambda *a, **k: FakeResp(payload=listing))
    names = write_mod.available_flash_models("k", [])
    assert names[0] == "gemini-3.1-flash" and "gemini-3.1-flash-image" not in names and "gemini-3.1-pro" not in names

    reply = {"lead": "l", "items": [{"headline": f"h{i}", "body": "b", "why": "w", "ids": [f"c0{i}"]} for i in range(1, 4)]}
    def fake_post(url, **kw):
        if "flash-latest" in url:
            return FakeResp(status=503, payload={})   # 混雑 → 一覧から見つけた正規版へ
        return FakeResp(payload={"candidates": [{"content": {"parts": [{"text": json.dumps(reply)}]}}]})
    monkeypatch.setattr(write_mod.requests, "post", fake_post)
    monkeypatch.setattr(write_mod.time, "sleep", lambda s: None)
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    cands = [{"id": f"c0{i}", "source": "S", "title": "T", "url": f"u{i}", "published": "", "summary": ""} for i in range(1, 6)]
    res = write_mod.write(cands, "k", [])
    assert res["model"] == "gemini-3.1-flash"


def test_already_done(tmp_path, monkeypatch):
    import news.main as m
    monkeypatch.setattr(m, "ROOT", tmp_path)
    (tmp_path / "latest.md").write_text("STATUS: OK\nDATE: 2026-12-05\n", encoding="utf-8")
    assert m.already_done("2026-12-05")
    assert not m.already_done("2026-12-09")
    (tmp_path / "latest.md").write_text("STATUS: NG\nDATE: 2026-12-05\n", encoding="utf-8")
    assert not m.already_done("2026-12-05")


def test_coverage_and_exclude(monkeypatch):
    feeds = {
        "a": rss([("Big launch today", "https://a.com/1", NOW - timedelta(hours=5)),
                  ("Small thing", "https://a.com/2", NOW - timedelta(hours=1)),
                  ("Sent before", "https://a.com/old?utm_source=x", NOW - timedelta(hours=2))]),
        "b": rss([("Big launch today - Verge", "https://b.com/1", NOW - timedelta(hours=4))]),
        "c": rss([("Big launch today | ITmedia", "https://c.com/1", NOW - timedelta(hours=3))]),
    }
    monkeypatch.setattr(collect_mod, "SOURCES", [{"name": n, "url": n, "weight": 1, "lang": "en"} for n in "abc"])
    monkeypatch.setattr(collect_mod.requests, "get", lambda url, **kw: FakeResp(feeds[url]))
    monkeypatch.setattr(collect_mod.time, "sleep", lambda s: None)
    cands, log = collect_mod.collect(NOW, exclude_urls={"https://a.com/old"})
    assert cands[0]["title"].startswith("Big launch") and cands[0]["coverage"] == 3  # 3媒体が報じた話題が先頭
    assert all("Sent before" != c["title"] for c in cands)                            # 前回出した記事は除く


def test_previous_issues(tmp_path, monkeypatch):
    import news.main as m
    monkeypatch.setattr(m, "ROOT", tmp_path)
    (tmp_path / "drafts").mkdir()
    (tmp_path / "drafts" / "2026-12-02.md").write_text(
        "STATUS: OK\nDATE: 2026-12-02\n\n## 1. 見出しA\n\n本文\n\n- 出典：X「t」 https://x.com/a\n", encoding="utf-8")
    (tmp_path / "drafts" / "2026-12-04.md").write_text(
        "STATUS: OK\n## 1. 金曜の試運転\n- 出典：Z「t」 https://z.com/c\n", encoding="utf-8")   # 配信日でない
    (tmp_path / "drafts" / "2026-11-28.md").write_text("STATUS: NG\n## 1. 出してない\n- 出典：Y「t」 https://y.com/b\n", encoding="utf-8")
    urls, heads = m.previous_issues("2026-12-05")
    assert urls == {"https://x.com/a"} and heads == ["見出しA"]
