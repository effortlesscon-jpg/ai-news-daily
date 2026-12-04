"""AIニュースの候補を集める（ネットからRSSを読むだけ。AIは使わない）。"""
from __future__ import annotations

import calendar
import html
import re
import time
from dataclasses import dataclass, asdict
from datetime import datetime, timezone, timedelta
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode

import feedparser
import requests

from .sources import (SOURCES, BOOST_KEYWORDS, WINDOW_HOURS_BY_WEEKDAY, WINDOW_HOURS_DEFAULT,
                      PER_SOURCE_CAP, MAX_CANDIDATES)

UA = "Mozilla/5.0 (compatible; ai-news-daily/1.0; +https://github.com/)"
TRACKING_PREFIXES = ("utm_", "fbclid", "gclid", "mc_", "ref")


@dataclass
class Item:
    id: str
    source: str
    lang: str
    title: str
    url: str
    published: str  # ISO 8601 UTC
    summary: str
    score: float
    coverage: int = 1  # 同じ話題を報じた媒体の数（多いほど「話題になっている」）


def _clean_text(s: str, limit: int = 400) -> str:
    s = re.sub(r"<[^>]+>", " ", s or "")
    s = html.unescape(s)
    s = re.sub(r"\s+", " ", s).strip()
    return s[:limit]


def _normalize_url(u: str) -> str:
    try:
        p = urlsplit(u.strip())
        q = [(k, v) for k, v in parse_qsl(p.query) if not k.lower().startswith(TRACKING_PREFIXES)]
        return urlunsplit((p.scheme, p.netloc.lower(), p.path.rstrip("/"), urlencode(q), ""))
    except Exception:
        return u.strip()


def _title_key(t: str) -> str:
    # Google News は「見出し - 媒体名」の形なので媒体名を落としてから比べる
    t = re.sub(r"\s[-–|]\s[^-–|]{2,40}$", "", t)
    return re.sub(r"[\W_]+", "", t.lower())[:80]


def _entry_time(e) -> datetime | None:
    for key in ("published_parsed", "updated_parsed"):
        st = e.get(key)
        if st:
            return datetime.fromtimestamp(calendar.timegm(st), tz=timezone.utc)
    return None


def window_hours(now: datetime) -> int:
    jst = now.astimezone(timezone(timedelta(hours=9)))
    return WINDOW_HOURS_BY_WEEKDAY.get(jst.weekday(), WINDOW_HOURS_DEFAULT)


def fetch_source(src: dict, now: datetime, log: list[str], window: int) -> list[Item]:
    try:
        r = requests.get(src["url"], headers={"User-Agent": UA}, timeout=20)
        r.raise_for_status()
    except Exception as ex:  # 1つの収集先が落ちても全体は止めない
        log.append(f"NG {src['name']}: {type(ex).__name__}")
        return []
    feed = feedparser.parse(r.content)
    items: list[Item] = []
    for e in feed.entries:
        title = _clean_text(e.get("title", ""), 200)
        link = e.get("link", "")
        if not title or not link:
            continue
        ts = _entry_time(e)
        if ts is None:
            continue
        diff = (now - ts).total_seconds()
        if diff > window * 3600 or diff < -6 * 3600:  # 古すぎる／未来日付すぎるものは捨てる
            continue
        age_h = max((now - ts).total_seconds() / 3600, 0)
        boost = sum(1 for k in BOOST_KEYWORDS if k.lower() in title.lower())
        # 新しいほど高く（収集の幅の端では4割まで下げる）
        score = src["weight"] * (1 + 0.3 * min(boost, 3)) * (1.0 - 0.6 * age_h / window)
        items.append(Item(
            id="",
            source=src["name"],
            lang=src["lang"],
            title=title,
            url=link.strip(),
            published=ts.isoformat(timespec="minutes"),
            summary=_clean_text(e.get("summary", "") or e.get("description", "")),
            score=round(score, 3),
        ))
    items.sort(key=lambda x: x.score, reverse=True)
    log.append(f"OK {src['name']}: {len(items)}件")
    return items[:PER_SOURCE_CAP]


def collect(now: datetime | None = None, exclude_urls: set[str] | None = None) -> tuple[list[dict], list[str]]:
    """exclude_urls: 前回までに原稿にした記事のURL（同じ記事を二度出さない）"""
    now = now or datetime.now(timezone.utc)
    log: list[str] = []
    window = window_hours(now)
    log.append(f"収集の幅 {window}時間")
    pool: list[Item] = []
    for src in SOURCES:
        pool.extend(fetch_source(src, now, log, window))
        time.sleep(0.5)
    excluded = {_normalize_url(u) for u in (exclude_urls or set())}
    # 重複をまとめる（同じURL・ほぼ同じ見出しは、点数の高い方だけ残し、報じた媒体の数を数える）
    pool.sort(key=lambda x: x.score, reverse=True)
    by_url: dict[str, Item] = {}
    by_title: dict[str, Item] = {}
    picked: list[Item] = []
    dropped_sent = 0
    for it in pool:
        u, t = _normalize_url(it.url), _title_key(it.title)
        if u in excluded:
            dropped_sent += 1
            continue
        kept = by_url.get(u) or (by_title.get(t) if t else None)
        if kept:
            if kept.source != it.source:
                kept.coverage += 1
            continue
        by_url[u] = it
        if t:
            by_title[t] = it
        picked.append(it)
    if dropped_sent:
        log.append(f"前回までに出した記事を除外 {dropped_sent}件")
    # 話題になっているもの（複数の媒体が報じたもの）を上げる
    for it in picked:
        it.score = round(it.score * (1 + 0.4 * min(it.coverage - 1, 3)), 3)
    picked.sort(key=lambda x: x.score, reverse=True)
    picked = picked[:MAX_CANDIDATES]
    for i, it in enumerate(picked, 1):
        it.id = f"c{i:02d}"
    return [asdict(x) for x in picked], log
