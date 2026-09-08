#!/usr/bin/env python3
"""
Spica コピー検査スクリプト（禁止語・字数・免責文）

Spica_プロジェクト指示_2026年9月8日.md 第5章・第7章に準拠。
ネットワークアクセスなし・ローカル完結。ライブラリはPython標準のみ。

やること：
  1. 法令NG語・世界観NG語の検出（見つけても止めない。警告として一覧表示）
  2. クーポン名36文字／クーポン内容90文字の字数チェック（超過はNG扱い）
  3. 対象がホットペッパー／HP／配布物のとき、免責文の有無チェック（欠落はNG扱い）

このスクリプトは「言い換え案」は作らない。
言い換えは各ライターエージェント（.claude/agents/writer-*.md）の仕事。
このスクリプトの役目は「どこに何が引っかかったか」を機械的に指摘するところまで。

使い方：
  python3 checks/check_copy.py content/2026-09-08_example/01_元記事_hotpepper.md
  python3 checks/check_copy.py content/2026-09-08_example/*.md
  python3 checks/check_copy.py --text "むくみ解消キャンペーン" --target instagram

ファイル先頭に簡易フロントマターを書けます（省略可）：
  ---
  target: hotpepper        # hotpepper / hp / handout / instagram / threads
  coupon_name: クーポン名の文言
  coupon_body: クーポン内容の文言
  ---
  本文...
"""

import argparse
import json
import re
import sys
from pathlib import Path

RULES_PATH = Path(__file__).parent / "rules.json"


def load_rules():
    with open(RULES_PATH, encoding="utf-8") as f:
        return json.load(f)


def parse_frontmatter(text):
    """先頭の --- ... --- ブロックを簡易パースする（YAML風・key: value のみ）。"""
    meta = {}
    body = text
    if text.startswith("---"):
        end = text.find("\n---", 3)
        if end != -1:
            fm_block = text[3:end].strip("\n")
            body = text[end + 4 :].lstrip("\n")
            for line in fm_block.splitlines():
                if ":" in line:
                    key, _, value = line.partition(":")
                    meta[key.strip()] = value.strip()
    return meta, body


def find_disclaimer_spans(body, disclaimer_text):
    """本文中の免責文の出現位置（開始・終了インデックス）を全て返す。"""
    spans = []
    start = 0
    while True:
        idx = body.find(disclaimer_text, start)
        if idx == -1:
            break
        spans.append((idx, idx + len(disclaimer_text)))
        start = idx + len(disclaimer_text)
    return spans


def in_any_span(pos, spans):
    return any(s <= pos < e for s, e in spans)


def line_of(text, pos):
    return text.count("\n", 0, pos) + 1


def ng_scan_limit(body):
    """
    NG語スキャンの対象範囲を、実際のコピー本文だけに絞る。
    テンプレート運用では【字数】以降が「検査結果メモ・要確認事項」等の
    メタ情報になるため、そこにNG語が引用（言い換え前の語として言及）されていても
    誤検出しないよう、【字数】より前だけをスキャン対象にする。
    【字数】が無いファイルは全文をスキャンする。
    """
    idx = body.find("【字数】")
    return len(body) if idx == -1 else idx


def scan_ng_words(body, ng_words, exclude_spans):
    """NG語リストを本文（メタ情報を除く）から検出する。免責文と重なる出現は除外する。"""
    hits = []
    limit = ng_scan_limit(body)
    for word in ng_words:
        for m in re.finditer(re.escape(word), body):
            if m.start() >= limit:
                continue
            if in_any_span(m.start(), exclude_spans):
                continue
            hits.append(
                {
                    "word": word,
                    "line": line_of(body, m.start()),
                    "context": body[max(0, m.start() - 10) : m.end() + 10].replace("\n", " "),
                }
            )
    return hits


def check_text(label, raw_text, rules, target=None, coupon_name=None, coupon_body=None):
    meta, body = parse_frontmatter(raw_text)
    target = target or meta.get("target")
    coupon_name = coupon_name if coupon_name is not None else meta.get("coupon_name")
    coupon_body = coupon_body if coupon_body is not None else meta.get("coupon_body")

    disclaimer_text = rules["disclaimer_text"]
    disclaimer_spans = find_disclaimer_spans(body, disclaimer_text)

    legal_hits = scan_ng_words(body, rules["ng_legal"], disclaimer_spans)
    world_hits = scan_ng_words(body, rules["ng_worldview"], disclaimer_spans)

    ok = True
    print(f"\n=== {label} ===")
    if target:
        print(f"対象: {target}")

    if legal_hits:
        print("【禁止語（法令）】検出あり ⚠️  ※ブロックはしません。同じ強さの言い換えを3案添えて修正してください")
        for h in legal_hits:
            print(f"  - {h['line']}行目: 「{h['word']}」 … 前後: 「{h['context']}」")
    else:
        print("【禁止語（法令）】なし ✅")

    if world_hits:
        print("【禁止語（世界観）】検出あり ⚠️")
        for h in world_hits:
            print(f"  - {h['line']}行目: 「{h['word']}」 … 前後: 「{h['context']}」")
    else:
        print("【禁止語（世界観）】なし ✅")

    if coupon_name is not None:
        n = len(coupon_name)
        limit = rules["coupon_name_max"]
        status = "OK" if n <= limit else "NG（超過）"
        if n > limit:
            ok = False
        print(f"【クーポン名字数】{n}/{limit}文字 … {status}")

    if coupon_body is not None:
        n = len(coupon_body)
        limit = rules["coupon_body_max"]
        status = "OK" if n <= limit else "NG（超過）"
        if n > limit:
            ok = False
        print(f"【クーポン内容字数】{n}/{limit}文字 … {status}")

    if target in rules["disclaimer_required_targets"]:
        if disclaimer_spans:
            print("【免責文】あり ✅")
        else:
            print("【免責文】なし ❌ … ホットペッパー・HP・配布物には必須です")
            ok = False
    elif target:
        print(f"【免責文】対象外（target={target}）のためチェックしません")
    else:
        if disclaimer_spans:
            print("【免責文】あり（参考）")
        else:
            print("【免責文】なし（target未指定のため必須判定はスキップ）")

    return ok


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("files", nargs="*", help="検査するMarkdown/テキストファイル")
    parser.add_argument("--text", help="ファイルを介さず直接テキストを検査する")
    parser.add_argument("--target", choices=["hotpepper", "hp", "handout", "instagram", "threads"], help="媒体種別（免責文チェックの要否に影響）")
    parser.add_argument("--coupon-name", help="クーポン名を直接指定して字数チェック")
    parser.add_argument("--coupon-body", help="クーポン内容を直接指定して字数チェック")
    args = parser.parse_args()

    if not args.files and not args.text:
        parser.print_help()
        sys.exit(1)

    rules = load_rules()
    all_ok = True

    if args.text is not None:
        ok = check_text(
            "--text 入力",
            args.text,
            rules,
            target=args.target,
            coupon_name=args.coupon_name,
            coupon_body=args.coupon_body,
        )
        all_ok = all_ok and ok

    for path_str in args.files:
        path = Path(path_str)
        if not path.exists():
            print(f"\n=== {path_str} ===\n❌ ファイルが見つかりません")
            all_ok = False
            continue
        raw_text = path.read_text(encoding="utf-8")
        ok = check_text(
            str(path),
            raw_text,
            rules,
            target=args.target,
            coupon_name=args.coupon_name,
            coupon_body=args.coupon_body,
        )
        all_ok = all_ok and ok

    print("\n" + ("=" * 40))
    if all_ok:
        print("総合結果: OK ✅（禁止語の警告が残っていても、言い換えを添えれば公開可）")
    else:
        print("総合結果: 要修正 ❌（字数超過 or 免責文欠落）")
    sys.exit(0 if all_ok else 1)


if __name__ == "__main__":
    main()
