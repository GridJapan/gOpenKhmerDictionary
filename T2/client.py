"""T2: Lambda の関数 URL に依頼を送り、辞書を引く（呼ぶ側の例）。

  export KH_LAMBDA_URL="https://xxxxxxxx.lambda-url.ap-northeast-1.on.aws/"
  python3 T2/client.py lookup --scene narration --respect 普通 --ja "秋の空に、赤いトンボが飛んでいます。"
  python3 T2/client.py check  --scene narration --respect 普通 --ja "秋の空に、赤いトンボが飛んでいます。" --km "訳"
  python3 T2/client.py card

出る文字は、手元の python3 tools/kh.py と同じ。check は【OK】なら 0、【直す】なら 1 で終わる。
Python の標準ライブラリだけで動く（AWS の部品は要らない）。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request

for _s in (sys.stdout, sys.stderr):
    if hasattr(_s, 'reconfigure'):
        _s.reconfigure(encoding='utf-8')

p = argparse.ArgumentParser(description='Lambda の関数 URL で、gOpenKhmerDictionary を引く')
p.add_argument('cmd', choices=['lookup', 'check', 'card'])
p.add_argument('--scene')
p.add_argument('--respect', default='普通')
p.add_argument('--ja')
p.add_argument('--km')
p.add_argument('--ok', default='')
p.add_argument('--url', default=os.environ.get('KH_LAMBDA_URL', ''), help='関数 URL（環境変数 KH_LAMBDA_URL でもよい）')
a = p.parse_args()
if not a.url:
    sys.exit('関数 URL が要ります（--url か、環境変数 KH_LAMBDA_URL）')

body = {'cmd': a.cmd, 'scene': a.scene, 'respect': a.respect, 'ja': a.ja, 'km': a.km, 'ok': a.ok}
req = urllib.request.Request(a.url, json.dumps(body, ensure_ascii=False).encode('utf-8'),
                             {'Content-Type': 'application/json; charset=utf-8'}, method='POST')
try:
    with urllib.request.urlopen(req, timeout=30) as r:
        d = json.loads(r.read())
except urllib.error.HTTPError as e:
    sys.exit(f'{e.code}: {e.read().decode("utf-8", "replace")}')
print(d['text'], end='')
sys.exit(0 if d.get('passed', True) else 1)
