"""T2: 公開版の辞書（tools/kh.py）を、AWS Lambda で引けるようにする本体。

受け取る物（POST の本文。JSON）:
  {"cmd": "lookup", "scene": "narration", "respect": "普通", "ja": "原文"}
  {"cmd": "check",  "scene": "narration", "respect": "普通", "ja": "原文", "km": "訳", "ok": ""}
  {"cmd": "card"}

返す物（JSON）:
  {"version": "0.4.0", "cmd": "lookup", "text": "手元の python3 tools/kh.py lookup と同じ文字"}
  check のときは、ほかに "passed": true／false（【OK】なら true）

辞書の中身・出力は、手元の tools/kh.py と同じ（kh.py をそのまま読み込み、print した文字を返すだけ）。
訳すのは、呼んだ側の AI。この Lambda は訳さない。翻訳の API も呼ばない（Python の標準ライブラリだけ）。
"""
from __future__ import annotations

import base64
import contextlib
import io
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
# Lambda では zip の一番上に tools/ と data/ がある。手元では、このファイルの 1つ上がリポジトリの一番上
for root in (HERE, HERE.parent):
    if (root / 'tools' / 'kh.py').exists():
        sys.path.insert(0, str(root / 'tools'))
        break
import kh  # noqa: E402

MAX_JA = 2000  # 1回に受ける原文・訳の長さ（字）。長すぎる依頼は断る


def _answer(status: int, body: dict) -> dict:
    return {'statusCode': status, 'headers': {'Content-Type': 'application/json; charset=utf-8'},
            'body': json.dumps(body, ensure_ascii=False)}


def run(req: dict) -> tuple[int, dict]:
    """依頼 1つを、kh.py の関数で処理する（Lambda と手元の試験の両方から呼ぶ）"""
    cmd = req.get('cmd')
    if cmd == 'card':
        return 200, {'version': kh.VERSION, 'cmd': cmd, 'text': kh.CARD.format(v=kh.VERSION) + '\n'}
    if cmd not in ('lookup', 'check'):
        return 400, {'error': 'cmd は lookup・check・card のどれか'}
    scene, respect, ja = req.get('scene'), req.get('respect', '普通'), (req.get('ja') or '').strip()
    if scene not in kh.SCENES:
        return 400, {'error': f"scene は {'・'.join(kh.SCENES)} のどれか"}
    if respect not in kh.RESPECTS:
        return 400, {'error': f"respect は {'・'.join(kh.RESPECTS)} のどれか"}
    if not ja:
        return 400, {'error': 'ja（原文）が要ります'}
    km = (req.get('km') or '').strip()
    if cmd == 'check' and not km:
        return 400, {'error': 'check には km（訳）が要ります'}
    if len(ja) > MAX_JA or len(km) > MAX_JA:
        return 400, {'error': f'ja・km は {MAX_JA}字まで'}
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        if cmd == 'lookup':
            kh.lookup_one({'scene': scene, 'respect': respect, 'ja': ja}, brief=bool(req.get('brief')))
            passed = None
        else:
            passed = kh.check_one({'scene': scene, 'respect': respect, 'ja': ja, 'km': km, 'ok': req.get('ok') or ''})
    out = {'version': kh.VERSION, 'cmd': cmd, 'text': buf.getvalue()}
    if passed is not None:
        out['passed'] = bool(passed)
    return 200, out


def lambda_handler(event, context):
    """Lambda の関数 URL から呼ばれる入口"""
    method = (event.get('requestContext', {}).get('http', {}).get('method') or 'POST').upper()
    if method == 'GET':  # 生きているかの確かめ
        return _answer(200, {'version': kh.VERSION, 'cmds': ['lookup', 'check', 'card']})
    if method != 'POST':
        return _answer(405, {'error': 'POST で送ってください'})
    raw = event.get('body') or ''
    if event.get('isBase64Encoded'):
        raw = base64.b64decode(raw).decode('utf-8')
    try:
        req = json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        return _answer(400, {'error': '本文が JSON ではありません'})
    if not isinstance(req, dict):
        return _answer(400, {'error': '本文は JSON のオブジェクト（{...}）で送ってください'})
    return _answer(*run(req))
