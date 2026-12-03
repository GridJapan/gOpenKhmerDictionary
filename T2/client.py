"""T2: AWS の中継に訳を頼む（呼ぶ側の例）。

  export KH_RELAY_URL="https://xxxxxxxx.lambda-url.ap-northeast-1.on.aws"
  export KH_RELAY_KEY="（中継の鍵。渡された人だけが持つ）"
  python3 T2/client.py --llm q36 --scene narration --respect 普通 "受験の前に、神社でお守りを買いました。"

中継に送り、Mac が訳し終えるまで待って、結果（訳・合格したか・指摘）を出す。Python の標準ライブラリだけで動く。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request

for _s in (sys.stdout, sys.stderr):
    _s.reconfigure(encoding='utf-8')
ap = argparse.ArgumentParser()
ap.add_argument('ja')
ap.add_argument('--scene', default='narration')
ap.add_argument('--respect', default='普通')
ap.add_argument('--llm', default='q36')
ap.add_argument('--timeout', type=int, default=1800, help='Mac の訳を待つ秒数')
a = ap.parse_args()
url, key = os.environ.get('KH_RELAY_URL', '').rstrip('/'), os.environ.get('KH_RELAY_KEY', '')
if not url or not key:
    sys.exit('環境変数 KH_RELAY_URL と KH_RELAY_KEY が要ります')


def call(method: str, path: str, body: dict | None = None) -> dict:
    req = urllib.request.Request(url + path, json.dumps(body, ensure_ascii=False).encode('utf-8') if body else None,
                                 {'Content-Type': 'application/json; charset=utf-8', 'x-api-key': key}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        sys.exit(f'{e.code}: {e.read().decode("utf-8", "replace")}')


d = call('POST', '/translate', {'ja': a.ja, 'scene': a.scene, 'respect': a.respect, 'llm': a.llm})
end = time.time() + a.timeout
while d.get('status') in ('queued', 'working') and time.time() < end:
    time.sleep(5)
    d = call('GET', f"/jobs/{d['jobId']}")
print(json.dumps(d, ensure_ascii=False, indent=1))
sys.exit(0 if d.get('status') == 'done' else 1)
