#!/usr/bin/env python3
"""T2: 「引く → ローカル LLM が訳す → 答え合わせ（通るまで 3回まで）」を、Dify のワークフローのファイル（DSL）に書き出す。

  python3 T2/dify/flow_build.py            → T2/dify/gopen_flow.yml を作り直す
  python3 T2/dify/flow_build.py --check    → 今のファイルが、この道具の出力と同じかを確かめる

Dify は、Mac の口（T2/server.py・:8799）を 1段ずつ呼ぶだけ。決まり（ヒントのカード・訳の取り出し方・答え合わせ・書き直しの依頼）は、
流れ図の側に書かない。流れ図の中のコードは、依頼を組む・返事から値を取り出すだけ。
AWS の中継から来た依頼は、Mac の作業役（T2/worker.py）が、この流れ図を Dify の API で動かす。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / 'gopen_flow.yml'
MAC = 'http://host.docker.internal:8799'
TRIES = 3          # 1回め ＋ 書き直し 2回
LOOP = 'write_loop'
SCENES = ['narration', 'drama', 'youth', 'sns']
LLMS = ['q36', 'deepseek9b', 'inkling2', 'q38orca', 'flashnext']

nodes: list[dict] = []
edges: list[tuple[str, str, str]] = []

PY_HEAD = '''import json

def body(**kw):
    return json.dumps(kw, ensure_ascii=False)
'''


def node(nid, title, typ, data, parent=None, w=244, h=90):
    n = {'data': {'desc': '', 'selected': False, 'title': title, 'type': typ, **data}, 'height': h, 'id': nid,
         'position': {'x': 0, 'y': 0}, 'positionAbsolute': {'x': 0, 'y': 0}, 'selected': False,
         'sourcePosition': 'right', 'targetPosition': 'left', 'type': 'custom', 'width': w}
    if parent:
        n['parentId'] = parent
        n['zIndex'] = 1002
        n['data'].update({'isInLoop': True, 'isInIteration': False, 'loop_id': parent})
    nodes.append(n)


def code(nid, title, inputs, outputs, src, parent=None):
    node(nid, title, 'code', {'code': PY_HEAD + '\n' + src.strip('\n') + '\n', 'code_language': 'python3',
                              'variables': [{'variable': k, 'value_selector': list(v)} for k, v in inputs.items()],
                              'outputs': {k: {'children': None, 'type': t} for k, t in outputs.items()}}, parent, h=54)


def http(nid, title, path, body_from, read=60, parent=None):
    node(nid, title, 'http-request', {
        'method': 'post', 'url': MAC + path, 'authorization': {'type': 'no-auth', 'config': None}, 'headers': 'Content-Type:application/json', 'params': '',
        'body': {'type': 'raw-text', 'data': [{'id': f'{nid}-body', 'key': '', 'type': 'text', 'value': '{{#%s.%s#}}' % body_from}]},
        'timeout': {'connect': 10, 'read': read, 'write': 30, 'max_connect_timeout': 0, 'max_read_timeout': 0, 'max_write_timeout': 0},
        'retry_config': {'retry_enabled': False, 'max_retries': 1, 'retry_interval': 1000}, 'ssl_verify': True, 'variables': []}, parent)


def build() -> dict:
    nodes.clear()
    edges.clear()
    node('start', '開始（原文・場面・敬意・モデル）', 'start', {'variables': [
        {'label': '日本語の原文（1文）', 'max_length': 500, 'options': [], 'required': True, 'type': 'paragraph', 'variable': 'ja'},
        {'label': '場面（narration＝語りの文／drama＝会話／youth＝若者の会話／sns＝SNS のコメント）', 'max_length': 48, 'options': SCENES, 'required': True, 'type': 'select', 'variable': 'scene'},
        {'label': '敬意', 'max_length': 48, 'options': ['くだけた', '普通', '丁寧'], 'required': True, 'type': 'select', 'variable': 'respect'},
        {'label': '訳を書かせるローカル LLM', 'max_length': 48, 'options': LLMS, 'required': True, 'type': 'select', 'variable': 'llm'}]})
    S = {k: ('start', k) for k in ('ja', 'scene', 'respect', 'llm')}
    code('c_in', '依頼を組む', {k: S[k] for k in ('ja', 'scene', 'respect')}, {'lookup_body': 'string'}, '''
def main(ja, scene, respect):
    return {'lookup_body': body(ja=ja, scene=scene, respect=respect)}
''')
    http('h_look', '① 辞書を引く（ヒントのカード）', '/lookup', ('c_in', 'lookup_body'))
    code('c_look', 'LLM への依頼を取り出す', {'resp': ('h_look', 'body')}, {'messages': 'string', 'card': 'string'}, '''
def main(resp):
    d = json.loads(resp)
    return {'messages': json.dumps(d['messages'], ensure_ascii=False), 'card': d.get('text') or ''}
''')
    node(LOOP, f'②③ LLM が訳し、辞書が答え合わせ（{TRIES}回まで）', 'loop', {
        'break_conditions': [{'comparison_operator': 'is', 'id': 'c-passed', 'value': 'yes', 'varType': 'string', 'variable_selector': [LOOP, 'passed']}],
        'logical_operator': 'and', 'loop_count': TRIES, 'start_node_id': f'{LOOP}start', 'error_handle_mode': 'terminated',
        'loop_variables': [
            {'id': 'lv-msgs', 'label': 'msgs', 'value': ['c_look', 'messages'], 'value_type': 'variable', 'var_type': 'string'},
            {'id': 'lv-passed', 'label': 'passed', 'value': 'no', 'value_type': 'constant', 'var_type': 'string'},
            {'id': 'lv-km', 'label': 'km', 'value': '', 'value_type': 'constant', 'var_type': 'string'},
            {'id': 'lv-note', 'label': 'note', 'value': '', 'value_type': 'constant', 'var_type': 'string'},
            {'id': 'lv-n', 'label': 'n', 'value': '0', 'value_type': 'constant', 'var_type': 'number'},
            {'id': 'lv-tokens', 'label': 'tokens', 'value': '0', 'value_type': 'constant', 'var_type': 'number'}]})
    nodes[-1]['zIndex'] = 1
    nodes.append({'data': {'desc': '', 'isInLoop': True, 'selected': False, 'title': '', 'type': 'loop-start'}, 'draggable': False, 'height': 48,
                  'id': f'{LOOP}start', 'parentId': LOOP, 'position': {'x': 0, 'y': 0}, 'positionAbsolute': {'x': 0, 'y': 0}, 'selectable': False,
                  'sourcePosition': 'right', 'targetPosition': 'left', 'type': 'custom-loop-start', 'width': 44, 'zIndex': 1002})
    L = {k: (LOOP, k) for k in ('msgs', 'n', 'tokens')}
    code('l_w', 'LLM への依頼を組む', {'msgs': L['msgs'], 'llm': S['llm'], 'ja': S['ja']}, {'write_body': 'string'}, '''
def main(msgs, llm, ja):
    return {'write_body': body(llm=llm, ja=ja, messages=json.loads(msgs))}
''', LOOP)
    http('l_hw', '② ローカル LLM が訳を書く（Mac）', '/write', ('l_w', 'write_body'), read=1800, parent=LOOP)
    code('l_r', '訳を取り出す', {'resp': ('l_hw', 'body'), **{k: S[k] for k in ('ja', 'scene', 'respect')}},
         {'check_body': 'string', 'km': 'string', 'reply': 'string', 'tokens': 'number'}, '''
def main(resp, ja, scene, respect):
    d = json.loads(resp)
    km = d.get('km') or ''
    pre = d.get('note') or d.get('error') or ''
    return {'check_body': body(ja=ja, km=km, scene=scene, respect=respect, pre_note=pre), 'km': km,
            'reply': d.get('reply') or '（空）', 'tokens': int(d.get('tokens') or 0)}
''', LOOP)
    http('l_hc', '③ 辞書で答え合わせ（Mac）', '/check', ('l_r', 'check_body'), parent=LOOP)
    code('l_d', '合格したかを読む', {'resp': ('l_hc', 'body'), 'msgs': L['msgs'], 'reply': ('l_r', 'reply'), 'km': ('l_r', 'km'),
                                     'n': L['n'], 'tokens': L['tokens'], 'got': ('l_r', 'tokens')},
         {'passed': 'string', 'km': 'string', 'note': 'string', 'next_msgs': 'string', 'n': 'number', 'tokens': 'number'}, '''
def main(resp, msgs, reply, km, n, tokens, got):
    d = json.loads(resp)
    ok = bool(d.get('passed'))
    m = json.loads(msgs)
    if not ok:
        m += [{'role': 'assistant', 'content': reply}, {'role': 'user', 'content': d.get('retry') or ''}]
    return {'passed': 'yes' if ok else 'no', 'km': km, 'note': '' if ok else (d.get('text') or ''),
            'next_msgs': json.dumps(m, ensure_ascii=False), 'n': int(n or 0) + 1, 'tokens': int(tokens or 0) + int(got or 0)}
''', LOOP)

    def assign(var, src):
        return {'input_type': 'variable', 'operation': 'over-write', 'value': list(src), 'variable_selector': [LOOP, var], 'write_mode': 'over-write'}
    node('l_set', '今の訳と依頼を入れ替える', 'assigner', {'version': '2', 'items': [
        assign('msgs', ('l_d', 'next_msgs')), assign('passed', ('l_d', 'passed')), assign('km', ('l_d', 'km')),
        assign('note', ('l_d', 'note')), assign('n', ('l_d', 'n')), assign('tokens', ('l_d', 'tokens'))]}, LOOP, h=86)
    code('c_out', '④ 訳を決める', {'passed': (LOOP, 'passed'), 'km': (LOOP, 'km'), 'note': (LOOP, 'note'), 'n': (LOOP, 'n'),
                                   'tokens': (LOOP, 'tokens'), 'llm': S['llm']},
         {'km': 'string', 'passed': 'string', 'note': 'string', 'attempts': 'number', 'tokens': 'number', 'llm': 'string'}, '''
def main(passed, km, note, n, tokens, llm):
    return {'km': km, 'passed': 'true' if passed == 'yes' else 'false', 'note': note, 'attempts': int(n or 0), 'tokens': int(tokens or 0), 'llm': llm}
''')
    outs = [('km', 'string'), ('passed', 'string'), ('note', 'string'), ('attempts', 'number'), ('tokens', 'number'), ('llm', 'string')]
    node('end', '終了（訳を返す）', 'end', {'outputs': [{'variable': v, 'value_selector': ['c_out', v], 'value_type': t} for v, t in outs]})

    for a, b in [('start', 'c_in'), ('c_in', 'h_look'), ('h_look', 'c_look'), ('c_look', LOOP), (LOOP, 'c_out'), ('c_out', 'end'),
                 (f'{LOOP}start', 'l_w'), ('l_w', 'l_hw'), ('l_hw', 'l_r'), ('l_r', 'l_hc'), ('l_hc', 'l_d'), ('l_d', 'l_set')]:
        edges.append((a, b, 'source'))
    place()
    typ = {n['id']: n['data']['type'] for n in nodes}
    inloop = {n['id'] for n in nodes if n.get('parentId') == LOOP}
    es = []
    for a, b, hd in edges:
        inside = a in inloop and b in inloop
        d = {'isInIteration': False, 'isInLoop': inside, 'sourceType': typ[a], 'targetType': typ[b]}
        if inside:
            d['loop_id'] = LOOP
        es.append({'data': d, 'id': f'{a}-{hd}-{b}-target', 'source': a, 'sourceHandle': hd, 'target': b, 'targetHandle': 'target',
                   'type': 'custom', 'zIndex': 1002 if inside else 0})
    return {
        'app': {'description': '日本語 → クメール語。公開版の辞書（gOpenKhmerDictionary）を引き、手元のローカル LLM に訳させ、辞書で答え合わせをする。'
                               'AWS の中継から来た依頼を、Mac の作業役がこの流れ図で処理する（T2）',
                'icon': '📖', 'icon_background': '#FDECB8', 'mode': 'workflow', 'name': 'gOpenKhmerDictionary T2（引く → ローカル LLM → 答え合わせ）',
                'use_icon_as_answer_icon': False},
        'dependencies': [], 'kind': 'app', 'version': '0.7.0',
        'workflow': {'conversation_variables': [], 'environment_variables': [],
                     'features': {'file_upload': {'enabled': False}, 'opening_statement': '', 'retriever_resource': {'enabled': False},
                                  'sensitive_word_avoidance': {'enabled': False}, 'speech_to_text': {'enabled': False}, 'suggested_questions': [],
                                  'suggested_questions_after_answer': {'enabled': False}, 'text_to_speech': {'enabled': False, 'language': '', 'voice': ''}},
                     'graph': {'edges': es, 'nodes': nodes, 'viewport': {'x': 40, 'y': 60, 'zoom': 0.7}}}}


# 図の並び（2段。ループの中は、ループの左上からの位置）
LOOP_AT, LOOP_SIZE = (0, 260), (2080, 300)
LAYOUT = {'start': (0, 0), 'c_in': (320, 0), 'h_look': (640, 0), 'c_look': (960, 0), LOOP: LOOP_AT, 'c_out': (1280, 0), 'end': (1600, 0),
          f'{LOOP}start': (24, 120), 'l_w': (100, 100), 'l_hw': (420, 100), 'l_r': (740, 100), 'l_hc': (1060, 100), 'l_d': (1380, 100), 'l_set': (1700, 100)}


def place() -> None:
    LAYOUT['c_out'], LAYOUT['end'] = (0, 660), (320, 660)
    for n in nodes:
        x, y = LAYOUT[n['id']]
        n['position'] = {'x': x, 'y': y}
        ax, ay = (x + LOOP_AT[0], y + LOOP_AT[1]) if n.get('parentId') == LOOP else (x, y)
        n['positionAbsolute'] = {'x': ax, 'y': ay}
        if n['id'] == LOOP:
            n['width'], n['height'] = LOOP_SIZE
            n['data']['width'], n['data']['height'] = LOOP_SIZE


def main() -> None:
    text = json.dumps(build(), ensure_ascii=False, indent=1) + '\n'   # YAML は JSON を含むので、JSON の形で書く（Dify はそのまま読む）
    if '--check' in sys.argv:
        same = OUT.exists() and OUT.read_text(encoding='utf-8') == text
        print('【OK】gopen_flow.yml は、道具の出力と同じ' if same else '【NG】gopen_flow.yml が古い。python3 T2/dify/flow_build.py で作り直す')
        sys.exit(0 if same else 1)
    OUT.write_text(text, encoding='utf-8')
    d = build()
    print(f"書いた: {OUT}（ノード {len(d['workflow']['graph']['nodes'])}・線 {len(d['workflow']['graph']['edges'])}）")


if __name__ == '__main__':
    main()
