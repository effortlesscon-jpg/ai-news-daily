"""水・土の流れ：集める → Geminiが書く → 原稿ファイルを出す。

出すファイル
- drafts/YYYY-MM-DD.md   その日の原稿（記録用）
- latest.md              アイカツくん（編集長）が水・土の19時に読む原稿
- latest.json            同じ内容の機械用データ（候補一覧・ログつき）

latest.md の先頭行は必ず `STATUS: OK` か `STATUS: NG` で始まる。
NG のときは配信しない決まり（理由は本文に書く）。
"""
from __future__ import annotations

import json
import os
import re
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

from .collect import collect, window_hours
from .write import write, WriteError

JST = timezone(timedelta(hours=9))
DELIVERY_WEEKDAYS = {2, 5}  # 水・土
ROOT = Path(__file__).resolve().parent.parent


def render_ok(date_s: str, result: dict) -> str:
    out = [
        "STATUS: OK",
        f"DATE: {date_s}",
        f"WRITER: Gemini ({result['model']})",
        "",
        f"# AIニュース {date_s}",
        "",
        f"**今回のひとこと：** {result['lead']}",
        "",
    ]
    for n, it in enumerate(result["items"], 1):
        out += [f"## {n}. {it['headline']}", "", it["body"], ""]
        if it["why"]:
            out += [f"**仕事との関係：** {it['why']}", ""]
        for s in it["sources"]:
            out.append(f"- 出典：{s['name']}「{s['title']}」 {s['url']}")
        out.append("")
    out += [
        "---",
        "※この原稿はAI（Gemini）が各社の発表・報道をもとに要約したものです。内容の正確さは出典でご確認ください。",
        "",
    ]
    return "\n".join(out)


def render_ng(date_s: str, reason: str, cands: list[dict]) -> str:
    out = [
        "STATUS: NG",
        f"DATE: {date_s}",
        "",
        f"# AIニュース {date_s}（原稿なし）",
        "",
        f"理由：{reason}",
        "",
        "## 集まった候補（参考）",
        "",
    ]
    out += [f"- [{c['source']}] {c['title']} {c['url']}" for c in cands[:20]]
    return "\n".join(out) + "\n"


def previous_issues(date_s: str, days: int = 14) -> tuple[set[str], list[str]]:
    """前回までの原稿（STATUS: OK のもの）から、出した記事のURLと見出しを集める。"""
    urls: set[str] = set()
    heads: list[str] = []
    today = datetime.strptime(date_s, "%Y-%m-%d").date()
    for p in sorted((ROOT / "drafts").glob("*.md")):
        try:
            d = datetime.strptime(p.stem, "%Y-%m-%d").date()
        except ValueError:
            continue
        if not (0 < (today - d).days <= days):
            continue
        if d.weekday() not in DELIVERY_WEEKDAYS:  # 配信日以外（試運転など）の原稿は数えない
            continue
        text = p.read_text(encoding="utf-8")
        if not text.startswith("STATUS: OK"):
            continue
        urls.update(re.findall(r"^- 出典：.* (https?://\S+)$", text, re.M))
        heads += re.findall(r"^## \d+\. (.+)$", text, re.M)
    return urls, heads


def already_done(date_s: str) -> bool:
    """同じ日の原稿がもう STATUS: OK でできていれば、作り直さない（予備の時刻の実行用）。"""
    p = ROOT / "latest.md"
    if not p.exists():
        return False
    head = p.read_text(encoding="utf-8").splitlines()[:2]
    return head == ["STATUS: OK", f"DATE: {date_s}"]


def main() -> int:
    now = datetime.now(timezone.utc)
    date_s = now.astimezone(JST).strftime("%Y-%m-%d")
    if already_done(date_s) and os.environ.get("FORCE") != "1":
        print(f"{date_s} の原稿はもうできています（STATUS: OK）。何もしません。")
        return 0
    prev_urls, prev_heads = previous_issues(date_s)
    cands, log = collect(now, exclude_urls=prev_urls)
    log.append(f"前回までの原稿：記事URL {len(prev_urls)}件・見出し {len(prev_heads)}件")
    log.append(f"候補 {len(cands)}件")

    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    status, result, reason = "NG", None, ""
    if not api_key:
        reason = "GEMINI_API_KEY が設定されていません"
    else:
        try:
            result = write(cands, api_key, log, days=round(window_hours(now) / 24), previous=prev_heads)
            status = "OK"
        except (WriteError, ValueError) as ex:
            reason = str(ex)

    md = render_ok(date_s, result) if status == "OK" else render_ng(date_s, reason, cands)
    (ROOT / "drafts").mkdir(exist_ok=True)
    (ROOT / "drafts" / f"{date_s}.md").write_text(md, encoding="utf-8")
    (ROOT / "latest.md").write_text(md, encoding="utf-8")
    (ROOT / "latest.json").write_text(json.dumps({
        "status": status, "date": date_s, "generated_at": now.isoformat(timespec="seconds"),
        "reason": reason, "result": result, "candidates": cands, "log": log,
    }, ensure_ascii=False, indent=1), encoding="utf-8")

    print("\n".join(log))
    print(f"STATUS: {status} {reason}")
    # NGでもファイルは出したので、ワークフローは成功扱いにして原稿（NG理由）を残す
    return 0


if __name__ == "__main__":
    sys.exit(main())
