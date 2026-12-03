"""T2: 辞書を引き、ローカル LLM に訳させ、答え合わせをする（Mac の側の処理の本体）。

  python3 T2/engine.py --llm q36 --scene narration --respect 普通 "受験の前に、神社でお守りを買いました。"
  python3 T2/engine.py --health                     ← どのローカル LLM が動いているかを見る

流れ（1文）:
  1. 辞書を引く（tools/kh.py の lookup。ヒントのカード）
  2. ローカル LLM に「ヒントのカード ＋ 原文」を渡し、クメール語の訳を 1行書かせる
  3. 辞書で答え合わせをする（tools/kh.py の check）。【OK】なら終わり
  4. 【直す】なら、指摘をそのまま LLM に渡して書き直させる（2回まで）。最後まで通らなければ、最後の訳と指摘を返す

この処理は Mac（ローカル LLM が動いている PC）だけで動く。AWS の中継（relay/）は、依頼を受け付けてここへ渡すだけ。
Python の標準ライブラリだけで動く。訳したモデルの名前は、返す値の llm・model に残す。
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'tools'))
import kh  # noqa: E402

# 訳を書かせるローカル LLM（OpenAI 互換の口。gLocalLLMManager の管理ウィンドウで動かす物）。
# 考えてから答えるモデル（DeepSeek 9B・Inkling 2 Mini）は、考える分で出力が切れないよう、上限を大きくし、temperature を送らない
MODELS = {
    'q36': {'label': 'Qwen3.6-35B-A3B froggeric MLX 8bit', 'url': os.environ.get('KH_T2_Q36_URL', 'http://127.0.0.1:58371/v1'),
            'model': os.environ.get('KH_T2_Q36_MODEL', 'froggeric8'),
            'max_tokens': 2048, 'temperature': 0.2},
    'deepseek9b': {'label': 'DeepSeek-V4-Pro Qwen3.5-9B heretic i1-Q4_K_M', 'url': 'http://127.0.0.1:8220/v1', 'model': 'deepseek9b',
                   'max_tokens': 8000, 'temperature': None},
    'inkling2': {'label': 'Inkling 2 Mini Uncensored AD-Q4_K', 'url': 'http://127.0.0.1:8230/v1', 'model': 'inkling2',
                 'max_tokens': 16000, 'temperature': None},
    'q38orca': {'label': 'Qwen3.8-27B orcarouter MLX 8bit', 'url': 'http://127.0.0.1:8210/v1', 'model': 'q38orca8',
                'max_tokens': 8000, 'temperature': None},
    'flashnext': {'label': 'Qwen3.8 Flash Next IQ3_XXS', 'url': 'http://127.0.0.1:58381/v1', 'model': 'qwenflash_iq3xxs',
                  'max_tokens': 8000, 'temperature': None, 'effort': 'low'},
}
DEFAULT_LLM = os.environ.get('KH_T2_LLM', 'q36')
MAX_FIX = 2            # 【直す】のあと、書き直させる回数の上限
LLM_TIMEOUT = int(os.environ.get('KH_T2_LLM_TIMEOUT', '1800'))
LLM_KEY = os.environ.get('KH_T2_LLM_KEY', '')  # LAN 越しに呼ぶときだけ（同じ Mac の中なら要らない）

SYSTEM = ('あなたは、日本語の文をクメール語に訳す翻訳者です。訳す前に、辞書の出力（場面と敬意の決まり・表の言い方・文の型）が渡されます。'
          'その決まりに従い、表の言い方が有れば、その言い方を使ってください。原文に有ることだけを訳し、語を足さないでください。'
          '返事は、クメール語の訳文だけを 1行で書きます（説明・注・日本語・ローマ字の読みは書かない）。')
_KHMER = re.compile(r'[ក-៿]')
_JAPANESE = re.compile(r'[ぁ-んァ-ヶ一-龯]')
_OTHER_SCRIPT = re.compile(r'[\u0E00-\u0EFF\u1000-\u109F\uAC00-\uD7AF\u0900-\u097F]')  # タイ・ラオ・ミャンマー・ハングル・デーヴァナーガリー（2026-12-03 に Qwen3.6 がタイ語の เค็ม を混ぜた）
_LATIN_WORD = re.compile(r'[A-Za-z]{3,}')


class EngineError(Exception):
    pass


def _capture(fn, *a, **k):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        r = fn(*a, **k)
    return r, buf.getvalue()


def lookup(ja: str, scene: str, respect: str) -> str:
    return _capture(kh.lookup_one, {'scene': scene, 'respect': respect, 'ja': ja})[1]


def check(ja: str, km: str, scene: str, respect: str) -> tuple[bool, str]:
    ok, out = _capture(kh.check_one, {'scene': scene, 'respect': respect, 'ja': ja, 'km': km, 'ok': ''})
    return bool(ok), out


def call_llm(llm: str, messages: list[dict]) -> tuple[str, dict]:
    """ローカル LLM を 1回呼ぶ。(返事の本文, usage)"""
    cfg = MODELS[llm]
    body = {'model': cfg['model'], 'messages': messages, 'max_tokens': cfg['max_tokens'], 'stream': False}
    if cfg.get('temperature') is not None:
        body['temperature'] = cfg['temperature']
    if cfg.get('effort'):
        body['reasoning_effort'] = cfg['effort']
    headers = {'Content-Type': 'application/json', **({'Authorization': f'Bearer {LLM_KEY}'} if LLM_KEY else {})}
    req = urllib.request.Request(f"{cfg['url']}/chat/completions", json.dumps(body).encode('utf-8'), headers)
    try:
        with urllib.request.urlopen(req, timeout=LLM_TIMEOUT) as r:
            d = json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise EngineError(f"{cfg['label']} が失敗を返しました: HTTP {e.code} {e.read()[:200].decode('utf-8', 'replace')}") from None
    except (urllib.error.URLError, OSError, TimeoutError) as e:
        raise EngineError(f"{cfg['label']}（{cfg['url']}）につながりません（{type(e).__name__}）。ローカルLLM管理ウィンドウで、このモデルを動かしてください") from None
    content = str(d['choices'][0]['message'].get('content') or '')
    return re.sub(r'<think>.*?</think>', '', content, flags=re.S), d.get('usage') or {}


def extract(reply: str, ja: str) -> tuple[str, str]:
    """返事から、クメール語の訳文を 1行取り出す。(訳, だめな理由。よければ '')"""
    line = next((s.strip() for s in reply.splitlines() if _KHMER.search(s)), '')
    if not line:
        return '', 'クメール文字の訳文が返っていません（返事が空か、考える途中で切れた）'
    line = re.sub(r'^[^ក-៿«"“(（\d]*[:：]\s*', '', line).strip().strip('"“”「」『』`').strip()
    if _JAPANESE.search(line):
        return line, '訳文に日本語の文字が混ざっています。クメール語だけで書いてください'
    other = _OTHER_SCRIPT.findall(line)
    if other:
        return line, f"訳文に、クメール文字でない文字（タイ文字など: {''.join(other[:8])}）が混ざっています。クメール語だけで書いてください"
    stray = [w for w in _LATIN_WORD.findall(line) if w.lower() not in ja.lower()]
    if stray:
        return line, f"訳文に、原文に無い英字の語が混ざっています（{'・'.join(stray[:3])}）。クメール語で書いてください"
    return line, ''


def first_messages(ja: str, look: str) -> list[dict]:
    """1回めに LLM へ送る依頼（決まりの文 ＋ ヒントのカード ＋ 原文）"""
    return [{'role': 'system', 'content': SYSTEM},
            {'role': 'user', 'content': f'【辞書の出力】\n{look}\n【原文】\n{ja}\n\nクメール語の訳文だけを 1行で返してください。'}]


def fix_request(note: str) -> str:
    """答え合わせに通らなかったとき、LLM に送る書き直しの依頼（指摘をそのまま渡す）"""
    return f'その訳は、まだ使えません。次の指摘に従って直してください。\n\n{note}\n\n直したクメール語の訳文だけを 1行で返してください。'


def write(llm: str, messages: list[dict], ja: str) -> dict:
    """LLM に 1回書かせ、訳文を取り出す（Dify の流れ図の 1段）。{reply, km, note, tokens}"""
    if llm not in MODELS:
        raise EngineError(f"llm は {'・'.join(MODELS)} のどれか")
    reply, usage = call_llm(llm, messages)
    km, note = extract(reply, ja)
    return {'reply': reply.strip() or '（空）', 'km': km, 'note': note, 'tokens': usage.get('completion_tokens') or 0}


def translate(ja: str, scene: str, respect: str = '普通', llm: str | None = None) -> dict:
    """1文を訳す。返す値: km（訳）・passed（答え合わせに合格したか）・note（最後の指摘）・attempts（書かせた回数）・llm・model・seconds・tokens"""
    llm = llm or DEFAULT_LLM
    if llm not in MODELS:
        raise EngineError(f"llm は {'・'.join(MODELS)} のどれか")
    if scene not in kh.SCENES or respect not in kh.RESPECTS:
        raise EngineError(f"scene は {'・'.join(kh.SCENES)}、respect は {'・'.join(kh.RESPECTS)} のどれか")
    t0 = time.time()
    look = lookup(ja, scene, respect)
    messages = first_messages(ja, look)
    km, note, passed, tokens, n = '', '', False, 0, 0
    for n in range(1, MAX_FIX + 2):
        reply, usage = call_llm(llm, messages)
        tokens += usage.get('completion_tokens') or 0
        km, note = extract(reply, ja)
        if not note:
            passed, out = check(ja, km, scene, respect)
            if passed:
                note = ''
                break
            note = out.strip()
        messages += [{'role': 'assistant', 'content': reply.strip() or '（空）'}, {'role': 'user', 'content': fix_request(note)}]
    return {'ja': ja, 'scene': scene, 'respect': respect, 'km': km, 'passed': passed, 'note': note, 'attempts': n,
            'llm': llm, 'model': MODELS[llm]['label'], 'seconds': round(time.time() - t0, 1), 'tokens': tokens, 'version': kh.VERSION}


def health() -> dict:
    """どのローカル LLM が答えるかを見る（モデルの一覧を聞くだけ。訳さない）"""
    out = {}
    for k, cfg in MODELS.items():
        try:
            with urllib.request.urlopen(f"{cfg['url']}/models", timeout=3) as r:
                out[k] = r.status == 200
        except Exception:
            out[k] = False
    return out


if __name__ == '__main__':
    for _s in (sys.stdout, sys.stderr):
        _s.reconfigure(encoding='utf-8')
    ap = argparse.ArgumentParser(description='辞書を引き、ローカル LLM に訳させ、答え合わせをする（Mac の側）')
    ap.add_argument('ja', nargs='?')
    ap.add_argument('--scene', choices=kh.SCENES, default='narration')
    ap.add_argument('--respect', choices=kh.RESPECTS, default='普通')
    ap.add_argument('--llm', choices=list(MODELS), default=DEFAULT_LLM)
    ap.add_argument('--health', action='store_true')
    a = ap.parse_args()
    if a.health:
        print(json.dumps(health(), ensure_ascii=False))
        sys.exit(0)
    if not a.ja:
        sys.exit('訳す文を書いてください')
    try:
        print(json.dumps(translate(a.ja, a.scene, a.respect, a.llm), ensure_ascii=False, indent=1))
    except EngineError as e:
        sys.exit(str(e))
