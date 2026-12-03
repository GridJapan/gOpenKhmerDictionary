"""T2: Lambda に上げる zip を作る。

  python3 T2/build_zip.py            → T2/build/khmer_dictionary_lambda.zip

zip の中（一番上）: lambda_function.py・tools/kh.py・data/（表）・VERSION・LICENSE。
外の部品は入れない（Python の標準ライブラリだけで動く）。作った zip は Git に入れない。
"""
from __future__ import annotations

import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'T2' / 'build' / 'khmer_dictionary_lambda.zip'

files = [(ROOT / 'T2' / 'lambda_function.py', 'lambda_function.py'), (ROOT / 'tools' / 'kh.py', 'tools/kh.py'),
         (ROOT / 'VERSION', 'VERSION'), (ROOT / 'LICENSE', 'LICENSE')]
files += [(p, f'data/{p.name}') for p in sorted((ROOT / 'data').iterdir()) if p.is_file()]
OUT.parent.mkdir(exist_ok=True)
with zipfile.ZipFile(OUT, 'w', zipfile.ZIP_DEFLATED) as z:
    for src, name in files:
        z.write(src, name)
print(f'{OUT}（{len(files)}ファイル・{OUT.stat().st_size / 1024:.0f}KB）')
for _, name in files:
    print('  ', name)
