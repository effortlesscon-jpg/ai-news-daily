# ai-news-daily — AIニュースの自動収集と原稿づくり

毎週 水曜・土曜の 18:00（日本時間）に GitHub が自動で動き、AI業界のニュースを集めて Gemini が日本語の原稿を書きます。
編集長（アイカツくん）は 19:00 に `latest.md` を読んで確認し、部員へメールで配信します。

```
GitHub（水・土18:00） 収集(RSS) → Gemini執筆 → latest.md を保存
アイカツくん（水・土19:00）latest.md を読む → 確認・手直し → t00002.hn から部員へ配信
```

## 原稿の場所
- 最新：`latest.md`（先頭行が `STATUS: OK` なら配信してよい／`STATUS: NG` なら配信しない）
- 生データ：`https://raw.githubusercontent.com/effortlesscon-jpg/ai-news-daily/main/latest.md`
- 過去分：`drafts/YYYY-MM-DD.md`

## 設定
- Secrets → `GEMINI_API_KEY`（Google AI Studio で発行したキー。必須）
- Variables → `GEMINI_MODEL`（任意。空なら `gemini-flash-latest` → `gemini-2.5-flash` の順に試す）

## 手で動かす
Actions →「AIニュース原稿づくり」→ Run workflow

## しくみ（直すときの地図）
| ファイル | 役目 |
|---|---|
| `news/sources.py` | 収集先の一覧・重みづけ・件数の上限 |
| `news/collect.py` | RSSを読み、前回配信以降（水曜は約4日・土曜は約3日）の記事を集め、重複をまとめる（AIは使わない） |
| `news/write.py` | Geminiに候補を渡して日本語原稿を書かせる。URLは候補一覧から差し込むので作り話のリンクは出ない |
| `news/main.py` | 全体の流れと `latest.md` の書き出し |
| `tests/` | ネットなしで流れを確かめるテスト（`python -m pytest -q`） |

作り：Claude Code（実装）＋ Codex（レビュー）。執筆：Gemini。編集・配信：アイカツくん（Hark）。
