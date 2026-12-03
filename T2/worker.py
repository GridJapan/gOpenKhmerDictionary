"""T2: Mac の作業役。AWS の中継（SQS）から依頼の番号を取り、Mac の Dify の流れ図を動かして訳し、結果を DynamoDB に書く。

  uv run --with boto3 python T2/worker.py            ← 依頼を待ち続ける（止めるときはターミナルを閉じる）
  uv run --with boto3 python T2/worker.py --once     ← 今ある依頼だけ処理して終わる

AWS からの依頼が、Dify を動かすきっかけになる（SQS → この作業役 → Dify の API → 流れ図 → Mac の口 T2/server.py → 辞書とローカル LLM）。
--direct を付けると、Dify を通さず engine.py で訳す（Dify が止まっているときの確かめ用）。
Mac から AWS へ取りに行く形なので、Mac に外からの入口（ポートの開放）は要らない。
AWS の認証は、この Mac の aws configure の設定を使う。環境変数: KH_T2_QUEUE_URL・KH_T2_TABLE・AWS_REGION
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

import boto3

sys.path.insert(0, str(Path(__file__).resolve().parent))
import engine  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent / 'dify'))
import run_dify  # noqa: E402

REGION = os.environ.get('AWS_REGION', 'ap-northeast-1')
QUEUE_URL = os.environ.get('KH_T2_QUEUE_URL', '')
TABLE = os.environ.get('KH_T2_TABLE', 'gOpenKhmerDictionary-jobs')


def run(once: bool, direct: bool = False) -> None:
    sqs = boto3.client('sqs', region_name=REGION)
    table = boto3.resource('dynamodb', region_name=REGION).Table(TABLE)
    url = QUEUE_URL or sqs.get_queue_url(QueueName='gOpenKhmerDictionary-jobs')['QueueUrl']
    print(f'待っています: {url}', flush=True)
    while True:
        msgs = sqs.receive_message(QueueUrl=url, MaxNumberOfMessages=1, WaitTimeSeconds=20, VisibilityTimeout=1800).get('Messages', [])
        if not msgs:
            if once:
                return
            continue
        m = msgs[0]
        job_id = json.loads(m['Body']).get('jobId', '')
        item = table.get_item(Key={'jobId': job_id}).get('Item')
        if not item or item.get('status') != 'queued':
            sqs.delete_message(QueueUrl=url, ReceiptHandle=m['ReceiptHandle'])
            continue
        table.update_item(Key={'jobId': job_id}, UpdateExpression='SET #s = :s', ExpressionAttributeNames={'#s': 'status'},
                          ExpressionAttributeValues={':s': 'working'})
        t = time.time()
        try:
            res = (engine.translate if direct else run_dify.run)(item['ja'], item['scene'], item['respect'], item['llm'])
            table.update_item(Key={'jobId': job_id}, UpdateExpression='SET #s = :s, #r = :r', ExpressionAttributeNames={'#s': 'status', '#r': 'result'},
                              ExpressionAttributeValues={':s': 'done', ':r': json.dumps(res, ensure_ascii=False)})
            print(f"{job_id[:8]} done {res['llm']} {res['seconds']}s passed={res['passed']}", flush=True)
        except Exception as e:  # 訳せなかった依頼は failed にして、理由を残す（SQS からは消す）
            table.update_item(Key={'jobId': job_id}, UpdateExpression='SET #s = :s, #e = :e', ExpressionAttributeNames={'#s': 'status', '#e': 'error'},
                              ExpressionAttributeValues={':s': 'failed', ':e': f'{type(e).__name__}: {str(e)[:300]}'})
            print(f'{job_id[:8]} failed {round(time.time() - t, 1)}s {e}', flush=True)
        sqs.delete_message(QueueUrl=url, ReceiptHandle=m['ReceiptHandle'])


if __name__ == '__main__':
    for _s in (sys.stdout, sys.stderr):
        _s.reconfigure(encoding='utf-8')
    ap = argparse.ArgumentParser()
    ap.add_argument('--once', action='store_true')
    ap.add_argument('--direct', action='store_true', help='Dify を通さず engine.py で訳す')
    a = ap.parse_args()
    run(a.once, a.direct)
