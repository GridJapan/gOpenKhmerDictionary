#!/usr/bin/env python3
"""T2: Dify の流れ図（gopen_flow.yml を取り込んだアプリ）を、Dify の API で 1回動かす。作業役（T2/worker.py）が使う。

  python3 T2/dify/run_dify.py --llm q36 --scene narration --respect 普通 "受験の前に、神社でお守りを買いました。"

Dify の API: POST http://127.0.0.1:8880/v1/workflows/run（鍵は ~/.config/gopenkhmerdictionary/dify_app_key）。
ローカル LLM は 1文に数分かかることがあるので、返事は流しで受け取る（response_mode=streaming。待ち時間で切れない）。
返す値: 流れ図の出力（km・passed・note・attempts・tokens・llm）に、seconds（かかった秒）と difyRunId（Dify の実行の番号）を足した物。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

BASE = os.environ.get('DIFY_URL', 'http://127.0.0.1:8880')
KEYFILE = Path.home() / '.config' / 'gopenkhmerdictionary' / 'dify_app_key'


class DifyError(Exception):
    pass


def run(ja: str, scene: str, respect: str, llm: str, user: str = 'gopen-t2-worker') -> dict:
    key = os.environ.get('KH_T2_DIFY_KEY') or KEYFILE.read_text().strip()
    body = {'inputs': {'ja': ja, 'scene': scene, 'respect': respect, 'llm': llm}, 'response_mode': 'streaming', 'user': user}
    req = urllib.request.Request(f'{BASE}/v1/workflows/run', json.dumps(body, ensure_ascii=False).encode('utf-8'),
                                 {'Content-Type': 'application/json', 'Authorization': f'Bearer {key}'})
    t0 = time.time()
    run_id = ''
    with urllib.request.urlopen(req, timeout=3600) as r:
        for raw in r:
            line = raw.decode('utf-8', 'replace').strip()
            if not line.startswith('data:'):
                continue
            ev = json.loads(line[5:])
            run_id = ev.get('workflow_run_id') or run_id
            if ev.get('event') == 'workflow_finished':
                d = ev.get('data') or {}
                if d.get('status') != 'succeeded':
                    raise DifyError(f"Dify の流れ図が止まりました（{d.get('status')}）: {str(d.get('error'))[:300]}")
                out = dict(d.get('outputs') or {})
                out['passed'] = str(out.get('passed')) == 'true'
                out.update(seconds=round(time.time() - t0, 1), difyRunId=run_id, via='Dify')
                return out
            if ev.get('event') == 'error':
                raise DifyError(f"Dify がエラーを返しました: {ev.get('message')}")
    raise DifyError('Dify の返事が、終わりの知らせ（workflow_finished）の前に切れました')


if __name__ == '__main__':
    for _s in (sys.stdout, sys.stderr):
        _s.reconfigure(encoding='utf-8')
    ap = argparse.ArgumentParser()
    ap.add_argument('ja')
    ap.add_argument('--scene', default='narration')
    ap.add_argument('--respect', default='普通')
    ap.add_argument('--llm', default='q36')
    a = ap.parse_args()
    print(json.dumps(run(a.ja, a.scene, a.respect, a.llm), ensure_ascii=False, indent=1))
