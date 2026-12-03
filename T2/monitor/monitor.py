#!/usr/bin/env python3
"""T2: Dify の流れ図が「いま、どの段か」を、分かりやすく見せる画面（社内の自作の道具のフローの画面をまねた）。

  python3 T2/monitor/monitor.py        → ブラウザで http://127.0.0.1:8800 を開く

- Dify の公開中の流れ図を、管理の API（console API）で取り、箱と線の図に描き直す（index.html）
- 2秒ごとに、いちばん新しい実行（作業役が API で流した物と、Dify の画面のテスト実行の、新しいほう）の、段ごとの状態を取り、
  動いている段＝オレンジで点滅・終わった段＝緑・失敗＝赤・まだ＝灰色 にする。かかった秒と、ループで何回動いたかも出す
- 上に、原文・使っているモデル・いまの段（例: ② ローカル LLM が訳を書いています（2回め））、終わったら訳と合否を大きく出す
Dify の管理者のアカウントは ~/dev/dify/admin_account.txt から読む（画面にもリポジトリにも出さない）。この画面は Mac の中だけで開く。
"""
from __future__ import annotations

import base64
import http.cookiejar
import json
import os
import re
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
DIFY = os.environ.get('DIFY_URL', 'http://127.0.0.1:8880')
ACCOUNT = Path.home() / 'dev' / 'dify' / 'admin_account.txt'
APP_ID_FILE = Path.home() / '.config' / 'gopenkhmerdictionary' / 'dify_app_id'
HOST, PORT = '127.0.0.1', 8800


class Console:
    """Dify の管理の API（ログインしたクッキーで呼ぶ）"""

    def __init__(self) -> None:
        self.jar = http.cookiejar.CookieJar()
        self.op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
        self.lock = threading.Lock()

    def csrf(self) -> str:
        return next((c.value for c in self.jar if c.name.endswith('csrf_token')), '')

    def _req(self, method: str, path: str, body: dict | None = None):
        req = urllib.request.Request(f'{DIFY}/console/api{path}', json.dumps(body).encode() if body is not None else None,
                                     {'Content-Type': 'application/json', 'X-CSRF-Token': self.csrf()}, method=method)
        with self.op.open(req, timeout=20) as r:
            raw = r.read()
            return json.loads(raw) if raw else {}

    def login(self) -> None:
        acct = ACCOUNT.read_text(encoding='utf-8')
        email = re.search(r'email:\s*(\S+)', acct).group(1)
        pw = re.search(r'password:\s*(.+)', acct).group(1).strip()
        self._req('POST', '/login', {'email': email, 'password': base64.b64encode(pw.encode()).decode(), 'remember_me': True})

    def get(self, path: str):
        with self.lock:
            try:
                return self._req('GET', path)
            except urllib.error.HTTPError as e:
                if e.code != 401:
                    raise
                self.login()
                return self._req('GET', path)


CONSOLE = Console()


def app_id() -> str:
    return APP_ID_FILE.read_text().strip()


def graph() -> dict:
    g = CONSOLE.get(f'/apps/{app_id()}/workflows/publish')['graph']
    nodes = [{'id': n['id'], 'title': n['data'].get('title', ''), 'type': n['data'].get('type', ''), 'parent': n.get('parentId'),
              'x': (n.get('positionAbsolute') or n['position'])['x'], 'y': (n.get('positionAbsolute') or n['position'])['y'],
              'w': n.get('width', 244), 'h': n.get('height', 90), 'loops': n['data'].get('loop_count')} for n in g['nodes']]
    edges = [{'s': e['source'], 't': e['target']} for e in g['edges']]
    return {'app_id': app_id(), 'nodes': nodes, 'edges': edges, 'difyUrl': f'{DIFY}/app/{app_id()}/workflow'}


def _json(v):
    if isinstance(v, str):
        try:
            return json.loads(v)
        except Exception:
            return {}
    return v or {}


def status() -> dict:
    a = app_id()
    runs = [{**x, 'kind': kind} for kind in ('app-run', 'debugging')
            for x in (CONSOLE.get(f'/apps/{a}/workflow-runs?limit=1&triggered_from={kind}').get('data') or [])]
    runs.sort(key=lambda x: x.get('created_at') or 0, reverse=True)
    if not runs:
        return {'run': None}
    r = runs[0]
    detail = CONSOLE.get(f"/apps/{a}/workflow-runs/{r['id']}")
    ex = CONSOLE.get(f"/apps/{a}/workflow-runs/{r['id']}/node-executions").get('data') or []
    nodes: dict[str, dict] = {}
    for n in sorted(ex, key=lambda x: (x.get('created_at') or 0, x.get('index') or 0)):   # 同じ段が何回も動いたら、あとの状態と回数
        cur = nodes.setdefault(n['node_id'], {'count': 0, 'elapsed': 0.0})
        cur.update(status=n.get('status'), error=n.get('error'), last=n.get('elapsed_time'))
        cur['count'] += 1
        cur['elapsed'] += float(n.get('elapsed_time') or 0)
    inputs, outputs = _json(detail.get('inputs')), _json(detail.get('outputs'))
    return {'run': {'id': r['id'], 'status': r.get('status'), 'elapsed': r.get('elapsed_time'), 'created_at': r.get('created_at'),
                    'by': 'API（作業役・AWS の中継から）' if r['kind'] == 'app-run' else 'Dify の画面のテスト実行',
                    'ja': inputs.get('ja'), 'scene': inputs.get('scene'), 'respect': inputs.get('respect'), 'llm': inputs.get('llm'),
                    'km': outputs.get('km'), 'passed': outputs.get('passed'), 'attempts': outputs.get('attempts'), 'note': outputs.get('note')},
            'nodes': nodes}


class H(BaseHTTPRequestHandler):
    def _send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path in ('/', '/index.html'):
            return self._send(200, (HERE / 'index.html').read_bytes(), 'text/html; charset=utf-8')
        fn = {'/api/graph': graph, '/api/status': status}.get(self.path)
        if not fn:
            return self._send(404, b'{}', 'application/json')
        try:
            out = fn()
        except Exception as e:
            out = {'error': f'{type(e).__name__}: {str(e)[:200]}'}
        self._send(200, json.dumps(out, ensure_ascii=False).encode('utf-8'), 'application/json; charset=utf-8')

    def log_message(self, *a):
        pass


if __name__ == '__main__':
    print(f'http://{HOST}:{PORT}', flush=True)
    ThreadingHTTPServer((HOST, PORT), H).serve_forever()
