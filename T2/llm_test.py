#!/usr/bin/env python3
"""T2: ローカル LLM を替えて、少ない文で訳させ、Dify の流れ図が最後まで動くか・答え合わせに合格するかを見る（小さな試し）。

  python3 T2/llm_test.py --llm q36,deepseek9b            ← T1 の例文から 4文（トンボ・お守り・ファイト・網走）
  python3 T2/llm_test.py --llm inkling2 --ids C04,B08     ← 文を選ぶ

訳は、Dify の流れ図（T2/dify/run_dify.py）で作る。AWS は通さない（中継は運ぶだけで、訳は同じ）。
結果は T2/tests_llm/結果.jsonl に 1文 1行で足していく（同じモデル・同じ文は、上書きせず残す）。
見るのは「流れ図が最後まで動いたか・合格したか・何回書かせたか・時間」だけ。訳の意味の良し悪しは、この試しでは決めない。
"""
from __future__ import annotations

import argparse
import datetime
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / 'dify'))
import run_dify  # noqa: E402

OUT = HERE / 'tests_llm' / '結果.jsonl'
for _s in (sys.stdout, sys.stderr):
    _s.reconfigure(encoding='utf-8')
ap = argparse.ArgumentParser()
ap.add_argument('--llm', required=True)
ap.add_argument('--ids', default='C04,B08,M38,C07')
a = ap.parse_args()
src = {r['id']: r for r in (json.loads(l) for l in (HERE.parent / 'T1' / '例文.jsonl').read_text(encoding='utf-8').splitlines() if l.strip())}
OUT.parent.mkdir(exist_ok=True)
for llm in a.llm.split(','):
    for i in a.ids.split(','):
        it = src[i]
        row = {'when': datetime.datetime.now().isoformat(timespec='seconds'), 'id': i, 'ja': it['ja'], 'scene': it['scene'], 'respect': it['respect'], 'llm': llm}
        try:
            r = run_dify.run(it['ja'], it['scene'], it['respect'], llm, user='gopen-t2-llm-test')
            row.update({k: r.get(k) for k in ('km', 'passed', 'note', 'attempts', 'tokens', 'seconds', 'difyRunId')})
        except Exception as e:
            row.update(error=f'{type(e).__name__}: {str(e)[:300]}')
        with OUT.open('a', encoding='utf-8') as f:
            f.write(json.dumps(row, ensure_ascii=False) + '\n')
        print(llm, i, row.get('passed'), row.get('attempts'), row.get('seconds'), (row.get('km') or row.get('error') or '')[:60], flush=True)
