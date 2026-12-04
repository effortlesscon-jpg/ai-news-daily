"""Gemini に候補を渡し、日本語のニュース原稿を書いてもらう。

Gemini には「どの候補を選んだか(id)」と日本語の文だけを書かせ、
URL・媒体名はこちらの候補一覧から差し込む（AIがリンクを作り話しないように）。
"""
from __future__ import annotations

import json
import os
import re
import time

import requests

API = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
LIST_API = "https://generativelanguage.googleapis.com/v1beta/models?pageSize=200"
# 先頭から順に試す。GEMINI_MODEL を設定すればそれを最優先にする。
# 名前の決め打ちは古くなる（2.5-flash は提供終了で404になった）ので、
# 足りないときは今使えるモデルの一覧から flash 系を探して足す。
DEFAULT_MODELS = ["gemini-flash-latest"]
# 最後の砦（軽量版。文章の質は少し落ちる）
LAST_RESORT = ["gemini-flash-lite-latest"]


def available_flash_models(api_key: str, log: list[str]) -> list[str]:
    """今このキーで使える flash 系モデルを、新しそうな順に返す。"""
    try:
        r = requests.get(LIST_API, headers={"x-goog-api-key": api_key}, timeout=30)
        r.raise_for_status()
        models = r.json().get("models", [])
    except Exception as ex:
        log.append(f"モデル一覧の取得に失敗: {type(ex).__name__}")
        return []
    names = []
    for m in models:
        name = m.get("name", "").removeprefix("models/")
        methods = m.get("supportedGenerationMethods", [])
        if "generateContent" not in methods or "flash" not in name:
            continue
        if any(x in name for x in ("image", "tts", "audio", "live", "embedding", "exp")):
            continue
        names.append(name)

    def key(n: str):
        m = re.search(r"(\d+)(?:\.(\d+))?", n)
        ver = (int(m.group(1)), int(m.group(2) or 0)) if m else (0, 0)
        # 正式版 > プレビュー、通常 > lite、新しい版ほど先
        return ("preview" not in n, "lite" not in n, ver)
    return sorted(set(names), key=key, reverse=True)[:4]

PROMPT = """あなたはAIニュースの記者です。読者は日本の会社員で、AIを仕事で使い始めた人たちです（専門家ではありません）。
下の「候補」は、前回の配信（{days}日前）以降に出たAI業界のニュースです（英語と日本語が混ざっています）。

やること：
1. AI業界全般で、いま話題になっている新しいニュースを {n_min}〜{n_max} 本選ぶ。
   - 「直近でホットな話題」だけを選ぶ。新しいもの（published が新しいもの、特にこの48時間）と、
     coverage（同じ話題を報じた媒体の数）が多いものを優先する。
   - 新しいモデルや機能の公開、大手企業の動き、規制・ルール、研究の大きな進展、仕事の使い方が変わる話を優先。
   - 下の「前回までに配信した見出し」と同じ話題は選ばない（大きな新展開があった場合だけ、その新展開として書く）。
   - 数日前の話の紹介記事・まとめ記事・解説記事・コラム・イベント告知・宣伝は選ばない。
   - 同じ話題が複数あれば1本にまとめ、一次情報（各社の公式発表）の候補を代表に選ぶ。
   - うわさ・宣伝だけの記事・具体的な中身のない記事は選ばない。
2. 選んだ各ニュースを日本語で書く。
   - headline: 30字以内の見出し
   - body: 2〜3文。何が起きたかを、候補に書いてある事実だけで書く。数字や日付は候補にあるものだけ。推測で足さない。
   - why: 1文。「仕事でどう関係しそうか」。言い切りすぎない。
   - ids: 根拠にした候補の id（1つ以上）
3. lead: この数日の全体を一言で（40字以内）。

守ること：専門用語は短く言い換える。誇張しない（「革命的」「最強」などは使わない）。候補にない事実を書かない。

出力はJSONだけ。形：
{{"lead": "...", "items": [{{"headline": "...", "body": "...", "why": "...", "ids": ["c01"]}}]}}

前回までに配信した見出し：
{previous}

候補：
{candidates}
"""


class WriteError(RuntimeError):
    pass


def _candidates_text(cands: list[dict]) -> str:
    lines = []
    for c in cands:
        lines.append(f"- id={c['id']} | {c['source']} | {c['published']} | coverage={c.get('coverage', 1)}\n  title: {c['title']}\n  summary: {c['summary']}")
    return "\n".join(lines)


def _extract_json(text: str) -> dict:
    text = text.strip()
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise WriteError("GeminiがJSONを返しませんでした")
    return json.loads(m.group(0))


def call_gemini(prompt: str, api_key: str, log: list[str]) -> tuple[dict, str]:
    models = [os.environ["GEMINI_MODEL"]] if os.environ.get("GEMINI_MODEL") else []
    models += [m for m in DEFAULT_MODELS if m not in models]
    models += [m for m in available_flash_models(api_key, log) if m not in models]
    models += [m for m in LAST_RESORT if m not in models]
    log.append("試すモデル: " + ", ".join(models))
    last_err = ""
    for model in models:
        for attempt in range(4):
            try:
                r = requests.post(
                    API.format(model=model),
                    headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
                    json={
                        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                        "generationConfig": {"temperature": 0.3, "responseMimeType": "application/json"},
                    },
                    timeout=120,
                )
            except requests.RequestException as ex:
                last_err = f"{model}: {type(ex).__name__}"
                time.sleep(5 * (attempt + 1))
                continue
            if r.status_code == 404:  # そのモデル名が使えない → 次のモデルへ
                last_err = f"{model}: 404"
                break
            if r.status_code in (429, 500, 502, 503, 504):
                last_err = f"{model}: {r.status_code}"
                time.sleep(20 * (attempt + 1))  # 混雑(503)は少し待てば通ることが多い
                continue
            if r.status_code != 200:
                raise WriteError(f"{model}: HTTP {r.status_code} {r.text[:200]}")
            data = r.json()
            try:
                text = data["candidates"][0]["content"]["parts"][0]["text"]
            except (KeyError, IndexError):
                last_err = f"{model}: 空の応答"
                continue
            log.append(f"Gemini OK: {model}")
            return _extract_json(text), model
        log.append(f"Gemini NG: {last_err}")
    raise WriteError(f"Geminiで執筆できませんでした（{last_err}）")


def write(cands: list[dict], api_key: str, log: list[str], n_min: int = 6, n_max: int = 8, days: int = 3,
          previous: list[str] | None = None) -> dict:
    if len(cands) < 3:
        raise WriteError(f"候補が少なすぎます（{len(cands)}件）")
    prev_text = "\n".join(f"- {h}" for h in (previous or [])) or "（なし）"
    prompt = PROMPT.format(n_min=n_min, n_max=n_max, days=days, previous=prev_text,
                           candidates=_candidates_text(cands))
    out, model = call_gemini(prompt, api_key, log)
    by_id = {c["id"]: c for c in cands}
    items = []
    for it in out.get("items", []):
        ids = [i for i in it.get("ids", []) if i in by_id]
        if not ids or not it.get("headline") or not it.get("body"):
            log.append(f"捨てた項目（根拠のidなし）: {it.get('headline', '')[:30]}")
            continue
        items.append({
            "headline": str(it["headline"]).strip(),
            "body": str(it["body"]).strip(),
            "why": str(it.get("why", "")).strip(),
            "sources": [{"name": by_id[i]["source"], "title": by_id[i]["title"], "url": by_id[i]["url"]} for i in ids],
        })
    if len(items) < 3:
        raise WriteError(f"使える記事が{len(items)}本しかありませんでした")
    return {"lead": str(out.get("lead", "")).strip(), "items": items[:n_max], "model": model}
