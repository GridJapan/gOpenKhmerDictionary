#!/usr/bin/env python3
"""T1 のスライド（「AI 翻訳を、もう一段良くする辞書システム」）の例を、この公開版の辞書で動かす。

スライドの 8つの例文について、
  1. 引く（lookup）: 訳す AI に渡す「表の言い方」を出す
  2. 確かめる（check）: 3通りの訳（Google 翻訳・Haiku だけ・Haiku＋辞書システム）を、同じ check にかける
を順に出す。翻訳の API もネットも使わない（訳は、前に作った物をファイルから読むだけ）。

  python3 T1/demo.py            ← 8つの例を全部
  python3 T1/demo.py トンボ      ← 語か id で 1つだけ（C04 でもよい）
  python3 T1/demo.py --table    ← check の結果だけを表にする
"""
from __future__ import annotations
import contextlib, io, json, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'tools'))
import kh  # noqa: E402

METHODS = (('Google 翻訳', '訳_Google翻訳.jsonl'), ('Haiku だけ', '訳_Haikuだけ.jsonl'), ('Haiku＋辞書システム', '訳_Haiku＋辞書システム.jsonl'))


def rows(name: str) -> list[dict]:
    return [json.loads(l) for l in (HERE / name).read_text(encoding='utf-8').splitlines() if l.strip()]


def checked(it: dict, km: str) -> tuple[bool, str]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        ok = kh.check_one({**it, 'km': km, 'id': ''})
    return ok, buf.getvalue().rstrip()


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    table = '--table' in sys.argv
    src = rows('例文.jsonl')
    tr = {name: {r['id']: r['km'] for r in rows(f)} for name, f in METHODS}
    if args:
        src = [r for r in src if args[0] in (r['id'], r['word']) or args[0] in r['ja']]
        if not src:
            sys.exit('その語・id の例は有りません。例: トンボ・お守り・ファイト・バズって・鬼かわ・網走・納豆・リア充')
    if table:
        print('| スライド | 例 | ' + ' | '.join(n for n, _ in METHODS) + ' |')
        print('| --- | --- | ' + ' | '.join('---' for _ in METHODS) + ' |')
    for it in src:
        if table:
            print(f"| {it['slide']}枚め | {it['word']} | " + ' | '.join('OK' if checked(it, tr[n][it['id']])[0] else '直す' for n, _ in METHODS) + ' |')
            continue
        print(f"════ スライド {it['slide']}枚め「{it['word']}」 {it['id']} ［{it['scene']}・{it['respect']}］")
        print(f"日本語: {it['ja']}")
        print('\n── 1. 引く（lookup）')
        kh.lookup_one(it, brief=True)
        print('\n── 2. 確かめる（check）')
        for name, _ in METHODS:
            print(f'〔{name}〕')
            print(checked(it, tr[name][it['id']])[1])
        print()


if __name__ == '__main__':
    main()
