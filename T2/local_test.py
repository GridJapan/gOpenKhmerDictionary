"""T2: ローカル LLM と AWS につながずに、Mac の処理（engine.py）と中継（relay/lambda_function.py）を確かめる。

  python3 T2/local_test.py

1. engine: 偽の LLM で、「表の言い方を使わない訳 → 指摘 → 直した訳で合格」「最後まで通らない」「日本語が混ざる」「空の返事」を通す
2. 中継: 偽の SQS・DynamoDB で、鍵の確かめ・誤った依頼・受け付け（SQS に番号が入る）・待つ間に Mac が書いた結果を返す・結果の取り出し
全部通れば「合格」と出て 0 で終わる。
"""
from __future__ import annotations

import json
import sys
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import engine  # noqa: E402

bad, n = [], 0


def ok(cond: bool, what: str) -> None:
    global n
    n += 1
    if not cond:
        bad.append(what)


# ---- 1. engine（偽の LLM） ----
JA = '秋の空に、赤いトンボが飛んでいます。'
WRONG = 'សត្វកន្លាតពណ៌ក្រហមកំពុងហើរនៅលើមេឃរដូវស្លឹកឈើជ្រុះ។'   # トンボがゴキブリ（表の言い方を使っていない）
RIGHT = 'កន្ទុំរុយពណ៌ក្រហមកំពុងហើរនៅលើមេឃរដូវស្លឹកឈើជ្រុះ។'


def fake(replies):
    seen = []

    def call(llm, messages):
        seen.append(messages)
        return replies[len(seen) - 1], {'completion_tokens': 10}
    return call, seen


engine.call_llm, seen = fake([WRONG, RIGHT])
r = engine.translate(JA, 'narration', '普通', 'q36')
ok(r['passed'] and r['km'] == RIGHT and r['attempts'] == 2, 'engine: 指摘のあと直して合格')
ok('កន្ទុំរុយ' in seen[0][1]['content'], 'engine: 1回めの依頼にヒントのカード（表の言い方）が入る')
ok('កន្ទុំរុយ' in seen[1][-1]['content'] and '直して' in seen[1][-1]['content'], 'engine: 2回めの依頼に、答え合わせの指摘が入る')
engine.call_llm, seen = fake([WRONG, WRONG, WRONG])
r = engine.translate(JA, 'narration', '普通', 'q36')
ok(not r['passed'] and r['attempts'] == 3 and 'កន្ទុំរុយ' in r['note'], 'engine: 3回とも通らなければ、最後の訳と指摘を返す')
engine.call_llm, seen = fake(['考えた結果: トンボは' + RIGHT, '', RIGHT])
r = engine.translate(JA, 'narration', '普通', 'q36')
ok(r['passed'] and r['attempts'] == 3 and len(seen) == 3, 'engine: 日本語が混ざる訳・空の返事は、書き直させる')
THAI = 'នៅរដូវរងារអាបាស៊ីរី បឹងទឹកเค็มត្រូវបានគ្របដណ្តប់ដោយទឹកកក។'   # 2026-12-03 に Qwen3.6 が返した訳（タイ文字が混ざる）
engine.call_llm, seen = fake([THAI, RIGHT])
r = engine.translate(JA, 'narration', '普通', 'q36')
ok(r['passed'] and r['attempts'] == 2 and 'タイ文字' in seen[1][-1]['content'], 'engine: タイ文字が混ざる訳は、書き直させる')
try:
    engine.translate(JA, 'narration', '普通', 'nope')
    ok(False, 'engine: 知らない llm を断る')
except engine.EngineError:
    ok(True, '')

# ---- 2. 中継（偽の SQS・DynamoDB） ----
store, queue = {}, []


class Table:
    def put_item(self, Item):
        store[Item['jobId']] = dict(Item)

    def get_item(self, Key, ConsistentRead=False):
        it = store.get(Key['jobId'])
        if it and it['status'] == 'queued' and queue:   # 待つ間に Mac の作業役が訳し終えた、とする
            it.update(status='done', result=json.dumps({'km': RIGHT, 'passed': True}))
        return {'Item': it} if it else {}


class Sqs:
    def send_message(self, QueueUrl, MessageBody):
        queue.append(json.loads(MessageBody)['jobId'])


fake_boto3 = types.SimpleNamespace(client=lambda *a, **k: Sqs(), resource=lambda *a, **k: types.SimpleNamespace(Table=lambda name: Table()))
sys.modules['boto3'] = fake_boto3
import os  # noqa: E402
os.environ.update(RELAY_KEY='test-key', QUEUE_URL='https://sqs.example/q', TABLE='t')
sys.path.insert(0, str(HERE / 'relay'))
import lambda_function as relay  # noqa: E402
relay.time.sleep = lambda s: None


def ev(method, path, body=None, key='test-key'):
    e = {'requestContext': {'http': {'method': method, 'path': path}}, 'headers': {'x-api-key': key} if key else {}}
    if body is not None:
        e['body'] = body if isinstance(body, str) else json.dumps(body, ensure_ascii=False)
    r = relay.lambda_handler(e, None)
    return r['statusCode'], json.loads(r['body'])


st, b = ev('GET', '/', key=None)
ok(st == 200 and 'ja' not in json.dumps(b), '中継: GET / は鍵なしで生きているかだけ返す')
ok(ev('POST', '/translate', {'ja': JA}, key=None)[0] == 401, '中継: 鍵が無ければ 401')
ok(ev('POST', '/translate', {'ja': JA}, key='wrong')[0] == 401, '中継: 鍵が違えば 401')
for body, why in [('{', 'JSON でない'), ([], 'オブジェクトでない'), ({}, '原文が無い'), ({'ja': 'あ' * 501}, '長すぎる'),
                  ({'ja': JA, 'scene': 'x'}, 'scene'), ({'ja': JA, 'respect': 'x'}, 'respect'), ({'ja': JA, 'llm': 'x'}, 'llm')]:
    ok(ev('POST', '/translate', body)[0] == 400, f'中継: 誤った依頼（{why}）は 400')
ok(not queue and not store, '中継: 誤った依頼は、SQS にも DynamoDB にも入れない')
st, b = ev('POST', '/translate', {'ja': JA, 'llm': 'deepseek9b'})
ok(st == 200 and b['status'] == 'done' and b['result']['km'] == RIGHT and len(queue) == 1, '中継: 受け付けて SQS に番号を入れ、Mac の結果を返す')
job = queue[0]
ok(store[job]['llm'] == 'deepseek9b' and store[job]['expiresAt'] - store[job]['createdAt'] == 86400, '中継: 依頼は 1日で消える印つき')
st, b = ev('GET', f'/jobs/{job}')
ok(st == 200 and b['result']['passed'] is True, '中継: GET /jobs/<番号> で結果を取り出せる')
ok(ev('GET', '/jobs/none')[0] == 404, '中継: 無い番号は 404')
ok(ev('DELETE', '/translate')[0] == 404, '中継: 決めていない口は 404')

print(f'{n}件中 {n - len(bad)}件 合っている' + (f"・違う: {'・'.join(bad)}" if bad else '（合格）'))
sys.exit(1 if bad else 0)
