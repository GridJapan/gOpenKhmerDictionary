"""T2: AWS につながずに、Lambda の本体（lambda_function.py）を手元で確かめる。

  python3 T2/local_test.py

1. tests/cases.jsonl の全部の文で、Lambda の返す文字が、手元の python3 tools/kh.py lookup・check の出力と同じか
2. 関数 URL から来る形の依頼（POST・GET・base64・誤った依頼）に、決めた答えを返すか
を見る。全部通れば「合格」と出て 0 で終わる。
"""
from __future__ import annotations

import base64
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'T2'))
import lambda_function as lf  # noqa: E402

KH = [sys.executable, str(ROOT / 'tools' / 'kh.py')]
bad = []


def cli(*args: str) -> str:
    return subprocess.run(KH + list(args), capture_output=True, text=True, encoding='utf-8').stdout


def post(body, b64: bool = False) -> tuple[int, dict]:
    raw = json.dumps(body, ensure_ascii=False) if not isinstance(body, str) else body
    ev = {'requestContext': {'http': {'method': 'POST'}}, 'body': raw, 'isBase64Encoded': b64}
    if b64:
        ev['body'] = base64.b64encode(raw.encode('utf-8')).decode()
    r = lf.lambda_handler(ev, None)
    return r['statusCode'], json.loads(r['body'])


cases = [json.loads(l) for l in (ROOT / 'tests' / 'cases.jsonl').read_text(encoding='utf-8').splitlines() if l.strip()]
n = 0
for c in cases:
    base = ['--scene', c['scene'], '--respect', c['respect'], '--ja', c['ja']]
    st, got = post({'cmd': 'lookup', 'scene': c['scene'], 'respect': c['respect'], 'ja': c['ja']})
    n += 1
    if st != 200 or got['text'] != cli('lookup', *base):
        bad.append(f"{c['id']} lookup")
    if c.get('km'):
        st, got = post({'cmd': 'check', 'scene': c['scene'], 'respect': c['respect'], 'ja': c['ja'], 'km': c['km'], 'ok': c.get('ok', '')})
        want = cli('check', *base, '--km', c['km'], *(['--ok', c['ok']] if c.get('ok') else []))
        n += 1
        if st != 200 or got['text'] != want or got['passed'] != ('【OK】' in want):
            bad.append(f"{c['id']} check")

# 関数 URL の形
st, got = post({'cmd': 'card'})
n += 1
if st != 200 or got['text'] != cli('card'):
    bad.append('card')
st, got = post({'cmd': 'lookup', 'scene': 'narration', 'respect': '普通', 'ja': '秋の空に、赤いトンボが飛んでいます。'}, b64=True)
n += 1
if st != 200 or 'កន្ទុំរុយ' not in got['text']:
    bad.append('base64 の本文')
r = lf.lambda_handler({'requestContext': {'http': {'method': 'GET'}}}, None)
n += 1
if r['statusCode'] != 200 or json.loads(r['body'])['version'] != lf.kh.VERSION:
    bad.append('GET')
for body, why in [('{', 'JSON でない'), ([], 'オブジェクトでない'), ({'cmd': 'x'}, 'cmd が違う'),
                  ({'cmd': 'lookup', 'scene': 'x', 'ja': 'a'}, 'scene が違う'),
                  ({'cmd': 'lookup', 'scene': 'drama', 'respect': 'x', 'ja': 'a'}, 'respect が違う'),
                  ({'cmd': 'lookup', 'scene': 'drama'}, 'ja が無い'),
                  ({'cmd': 'check', 'scene': 'drama', 'ja': 'a'}, 'km が無い'),
                  ({'cmd': 'lookup', 'scene': 'drama', 'ja': 'あ' * (lf.MAX_JA + 1)}, '長すぎる')]:
    st, got = post(body)
    n += 1
    if st != 400 or 'error' not in got:
        bad.append(f'誤った依頼（{why}）')

print(f'{n}件中 {n - len(bad)}件 合っている' + (f"・違う: {'・'.join(bad)}" if bad else '（合格）'))
sys.exit(1 if bad else 0)
