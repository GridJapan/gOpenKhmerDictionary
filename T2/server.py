"""T2: Mac の中の HTTP の口（同じ Mac の中からだけ受ける。Dify などから呼ぶ用）。

  python3 T2/server.py                    → http://127.0.0.1:8799

  POST /translate  {"ja", "scene", "respect", "llm"}        → engine.translate の結果（1文を最後まで）
  POST /lookup     {"ja", "scene", "respect"}               → {"text": ヒントのカード, "messages": LLM への 1回めの依頼}
  POST /write      {"ja", "llm", "messages"}                → {"reply", "km", "note", "tokens"}（LLM に 1回書かせる）
  POST /check      {"ja", "km", "scene", "respect", "pre_note"} → {"passed", "text": 答え合わせ, "retry": 書き直しの依頼}
  （/lookup・/write・/check は、Dify の流れ図が 1段ずつ呼ぶ口）
  GET  /health     → 版と、動いているローカル LLM

外からの依頼は、AWS の中継（relay/）→ 作業役（worker.py）→ Dify の流れ図 → この口 の道で届く。この口を外に開かない
（Dify はコンテナの中から host.docker.internal:8799 で呼ぶ。Mac の外からは届かない）。
ローカル LLM は 1つずつしか訳せないので、依頼も 1つずつ処理する。
"""
from __future__ import annotations

import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import engine  # noqa: E402

HOST, PORT = '127.0.0.1', 8799  # OrbStack のコンテナから host.docker.internal で呼ぶと、接続元が 127.0.0.1 に見えるので届く
LOCK = threading.Lock()
SLOW = ('/write', '/translate')   # LLM を呼ぶ口
KEEPALIVE = 30


def handle(path: str, req: dict) -> tuple[int, dict]:
    ja, scene, respect = (req.get('ja') or '').strip(), req.get('scene') or 'narration', req.get('respect') or '普通'
    if path == '/translate':
        try:
            with LOCK:
                return 200, engine.translate(ja, scene, respect, req.get('llm'))
        except engine.EngineError as e:
            return 400, {'error': str(e)}
    if path == '/write':  # Dify の流れ図の 1段: LLM に 1回書かせる
        try:
            with LOCK:
                return 200, engine.write(req.get('llm') or engine.DEFAULT_LLM, req.get('messages') or [], ja)
        except engine.EngineError as e:
            return 400, {'error': str(e)}
    if scene not in engine.kh.SCENES or respect not in engine.kh.RESPECTS or not ja:
        return 400, {'error': 'ja・scene・respect を確かめてください'}
    if path == '/lookup':
        look = engine.lookup(ja, scene, respect)
        return 200, {'text': look, 'messages': engine.first_messages(ja, look), 'version': engine.kh.VERSION}
    if path == '/check':  # pre_note: /write が訳文を取り出せなかった理由（有れば、答え合わせをせずに書き直しへ）
        km, pre = (req.get('km') or '').strip(), (req.get('pre_note') or '').strip()
        passed, out = (False, pre) if pre or not km else engine.check(ja, km, scene, respect)
        out = out.strip() or '訳が空です'
        return 200, {'passed': passed, 'text': out, 'retry': '' if passed else engine.fix_request(out), 'version': engine.kh.VERSION}
    return 404, {'error': '口は /translate・/lookup・/write・/check・/health'}


class H(BaseHTTPRequestHandler):
    def _send(self, code: int, body: dict) -> None:
        data = json.dumps(body, ensure_ascii=False).encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == '/health':
            return self._send(200, {'version': engine.kh.VERSION, 'llm': engine.health()})
        self._send(404, {'error': 'GET は /health だけ'})

    def do_POST(self):
        try:
            req = json.loads(self.rfile.read(int(self.headers.get('Content-Length') or 0)) or b'{}')
        except json.JSONDecodeError:
            return self._send(400, {'error': '本文が JSON ではありません'})
        req = req if isinstance(req, dict) else {}
        if self.path not in SLOW:
            return self._send(*handle(self.path, req))
        # LLM を呼ぶ口は数分かかる。Dify の中継（squid）は 2分間なにも届かないと切るので、
        # 先に 200 を返し、待つ間は KEEPALIVE 秒ごとに空白を送り、最後に JSON を送る（JSON の前の空白は読むときに無視される。社内の自作の道具と同じ手当て）
        box: dict = {}
        th = threading.Thread(target=lambda: box.update(r=handle(self.path, req)), daemon=True)
        th.start()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Connection', 'close')
        self.end_headers()
        while th.is_alive():
            th.join(KEEPALIVE)
            if th.is_alive():
                self.wfile.write(b' ')
                self.wfile.flush()
        code, body = box.get('r') or (500, {'error': '処理が途中で止まりました'})
        self.wfile.write(json.dumps(body if code == 200 else {**body, 'status': code}, ensure_ascii=False).encode('utf-8'))
        self.close_connection = True

    def log_message(self, *a):
        pass


if __name__ == '__main__':
    print(f'http://{HOST}:{PORT}（止めるときは Ctrl-C ではなく、ターミナルを閉じる）', flush=True)
    ThreadingHTTPServer((HOST, PORT), H).serve_forever()
