"""T2: AWS の中継（Lambda）。依頼を受け付けて、Mac に渡すだけ。辞書も LLM もここには無い。

  POST /translate   本文 {"ja": "原文", "scene": "narration", "respect": "普通", "llm": "q36"}・見出し x-api-key
                    → 依頼を DynamoDB に置き、SQS に番号を入れる。最大 WAIT 秒待ち、Mac が訳し終えていれば訳を返す（200）
                      まだなら {"jobId": ..., "status": "queued"}（202）
  GET  /jobs/<番号>  見出し x-api-key → 依頼の状態と、できていれば訳
  GET  /            生きているかの確かめ（キー不要。中身は返さない）

Mac の作業役（T2/worker.py）が SQS から番号を取り、Mac の中で辞書を引いて訳し、結果を DynamoDB に書く。
Mac が止まっていれば、依頼は queued のまま残る（SQS に 1日、DynamoDB に 1日）。
環境変数: QUEUE_URL・TABLE・RELAY_KEY（呼ぶ人に渡す鍵。Lambda の設定にだけ置き、リポジトリに入れない）
"""
from __future__ import annotations

import base64
import hmac
import json
from decimal import Decimal
import os
import time
import uuid

import boto3

SCENES = ('drama', 'youth', 'sns', 'narration')
RESPECTS = ('くだけた', '普通', '丁寧')
LLMS = ('q36', 'deepseek9b', 'inkling2', 'q38orca', 'flashnext')
MAX_JA = 500        # 1回に受ける原文の長さ（字）
WAIT = 20           # POST のあと、訳ができるのを待つ秒数（関数 URL の上限より短く）
KEEP = 24 * 3600    # 依頼と結果を残す秒数（DynamoDB の TTL）

_sqs = boto3.client('sqs')
_table = boto3.resource('dynamodb').Table(os.environ.get('TABLE', 'gOpenKhmerDictionary-jobs'))


def _num(o):
    """DynamoDB は数を Decimal で返すので、JSON にするときに int か float に戻す。"""
    if isinstance(o, Decimal):
        return int(o) if o == o.to_integral_value() else float(o)
    raise TypeError(f'JSON にできない型: {type(o).__name__}')


def _answer(code: int, body: dict) -> dict:
    return {'statusCode': code, 'headers': {'Content-Type': 'application/json; charset=utf-8'}, 'body': json.dumps(body, ensure_ascii=False, default=_num)}


def _key_ok(event: dict) -> bool:
    want = os.environ.get('RELAY_KEY', '')
    got = (event.get('headers') or {}).get('x-api-key', '')
    return bool(want) and hmac.compare_digest(want.encode(), got.encode())


def _public(item: dict) -> dict:
    out = {k: item[k] for k in ('jobId', 'status', 'llm', 'createdAt') if k in item}
    if item.get('result'):
        out['result'] = json.loads(item['result'])
    if item.get('error'):
        out['error'] = item['error']
    return out


def lambda_handler(event, context):
    http = (event.get('requestContext') or {}).get('http') or {}
    method, path = (http.get('method') or 'GET').upper(), http.get('path') or event.get('rawPath') or '/'
    if method == 'GET' and path == '/':
        return _answer(200, {'service': 'gOpenKhmerDictionary relay', 'note': 'AWS は中継だけ。訳すのは Mac'})
    if not _key_ok(event):
        return _answer(401, {'error': 'x-api-key が違います'})
    if method == 'GET' and path.startswith('/jobs/'):
        item = _table.get_item(Key={'jobId': path.split('/', 2)[2]}).get('Item')
        return _answer(200, _public(item)) if item else _answer(404, {'error': 'その番号の依頼はありません（1日で消えます）'})
    if method != 'POST' or path != '/translate':
        return _answer(404, {'error': '口は POST /translate・GET /jobs/<番号>'})
    raw = event.get('body') or ''
    if event.get('isBase64Encoded'):
        raw = base64.b64decode(raw).decode('utf-8')
    try:
        req = json.loads(raw or '{}')
    except json.JSONDecodeError:
        return _answer(400, {'error': '本文が JSON ではありません'})
    if not isinstance(req, dict):
        return _answer(400, {'error': '本文は JSON のオブジェクトで送ってください'})
    ja, scene, respect, llm = (req.get('ja') or '').strip(), req.get('scene') or 'narration', req.get('respect') or '普通', req.get('llm') or 'q36'
    if not ja or len(ja) > MAX_JA:
        return _answer(400, {'error': f'ja（原文）は 1〜{MAX_JA}字'})
    if scene not in SCENES or respect not in RESPECTS or llm not in LLMS:
        return _answer(400, {'error': f"scene は {'・'.join(SCENES)}、respect は {'・'.join(RESPECTS)}、llm は {'・'.join(LLMS)} のどれか"})
    job_id, now = uuid.uuid4().hex, int(time.time())
    _table.put_item(Item={'jobId': job_id, 'status': 'queued', 'ja': ja, 'scene': scene, 'respect': respect, 'llm': llm,
                          'createdAt': now, 'expiresAt': now + KEEP})
    _sqs.send_message(QueueUrl=os.environ['QUEUE_URL'], MessageBody=json.dumps({'jobId': job_id}))
    end = time.time() + min(int(req.get('wait', WAIT)), WAIT)
    while time.time() < end:
        time.sleep(1)
        item = _table.get_item(Key={'jobId': job_id}, ConsistentRead=True).get('Item') or {}
        if item.get('status') in ('done', 'failed'):
            return _answer(200, _public(item))
    return _answer(202, {'jobId': job_id, 'status': 'queued', 'note': f'Mac で訳しています。GET /jobs/{job_id} で結果を見てください'})
