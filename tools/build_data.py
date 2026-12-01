#!/usr/bin/env python3
"""data/ を作り直すスクリプト（作る人だけが使う。読み手は使わなくてよい）。
GridJapan の非公開の大きな辞書から、公開する表の行と列だけを写す（元の辞書は読むだけ）。
語の表は、第一版の30語だけ（元の辞書が選んだ一覧）。作業のメモ（ファイル名・日付・数え方）と用例の引用は落とす。
usage: python3 tools/build_data.py <元の辞書のフォルダ> <このリポジトリのフォルダ>
写したあと、python3 tools/kh.py selftest を流し、出力の違いを確かめてから --update する。
"""
import json, re, sys
from pathlib import Path

SRC = Path(sys.argv[1]) / 'tables'
MAN = Path(sys.argv[1]) / 'manual' / 'data'
OUT = Path(sys.argv[2]) / 'data'
OUT.mkdir(parents=True, exist_ok=True)


def rows(path: Path, ncols: int, stop: str | None = None, start: str | None = None):
    on = start is None
    for line in path.read_text(encoding='utf-8').splitlines():
        if start and line.startswith('## '):
            on = line.strip() == start
            continue
        if stop and line.startswith(stop):
            break
        if not on or not line.startswith('| '):
            continue
        cells = [c.strip() for c in line.strip().strip('|').split('|')]
        if len(cells) < ncols or set(cells[0]) <= set('- ') or cells[0] in ('クメール語', '意味'):
            continue
        yield cells


def clean(s: str) -> str:
    s = re.sub(r'〔[^〕]*〕', '', s)                                   # 〔スラング10サイト〕などの数
    s = re.sub(r'（[^（）]*(サイト|出典|YouTube|人）|書き手|20\d\d-\d\d)[^（）]*）', '', s)
    s = re.sub(r'（用例の読み:[^）]*）', '', s)
    s = re.sub(r'（用例[^。]*?の形）', '', s)
    s = re.sub(r'`?[\w/]*\.(md|py|tsv|jsonl?)`?\s*', '別の表', s)      # 社内のファイル名
    s = re.sub(r'\s*／\s*$', '', s)
    s = re.sub(r'（\s*）', '', s)
    s = re.sub(r'\s{2,}', ' ', s)
    return s.strip(' 。') + ('。' if s.strip().endswith('。') else '')


DROP = re.compile(r'母語の人は見ていない|数え|入れた|届かず|割合 ?\d|意味を決めたのは|確かさは低め|論文|コメント欄|娯楽の場|ほかの場|仕事・勉強の場|お笑い|集まる|多い$')


def note(s: str) -> str:
    """注意・説明の欄: 集め方や数の話の文と、長い用例の引用（コメントかもしれない）を落とす。"""
    s = re.sub(r'（[^（）]*\d+人[^（）]*）', '', s)
    out = []
    for part in clean(s).split('。'):
        part = part.strip()
        depth = 0
        for i, ch in enumerate(part):   # 入れ子の括弧を外した残り（〜にもなる）など）は、そこで切る
            depth += (ch == '（') - (ch == '）')
            if depth < 0:
                part = part[:i]
                break
        part = re.sub(r'[、（\s]+$', '', part)
        if len(part) < 2 or DROP.search(part):
            continue
        m = re.match(r'([\u1780-\u17ff\w …]+)＝', part)
        if m and len(re.sub(r'[^\u1780-\u17ff]', '', m.group(1))) > 10:
            continue
        out.append(part)
    return '。'.join(out) + ('。' if out else '')


def alt(s: str) -> str:
    return '・'.join(x for x in (clean(p).strip() for p in re.split(r'[／]', s)) if x and x != '—')


def write(name: str, head: list[str], data: list[list[str]]):
    with (OUT / name).open('w', encoding='utf-8') as f:
        f.write('\t'.join(head) + '\n')
        for r in data:
            f.write('\t'.join(c.replace('\t', ' ') for c in r) + '\n')
    print(name, len(data))


# 1. 第一版の語（30語）。元の辞書の「一覧_第一版の若者言葉30語.md」の表の順と数（YouTube の投稿者・Facebook の書き手）を使い、
#    語の中身（標準の形・日本語・段階・英語・種類・注意）は SNS口語体の表から取る
LIST = Path(sys.argv[1]) / 'docs' / '一覧_第一版の若者言葉30語.md'
picked = {}
for c in rows(LIST, 9, start='## 30語'):
    if c[0].isdigit():
        picked[c[1]] = (int(c[0]), c[5], c[6], c[7])   # 順・SNS での割合・YouTube・Facebook
snsrows = {c[0]: c for c in rows(SRC / 'SNS口語体.md', 9, start='## 表')}
missing = [k for k in picked if k not in snsrows]
assert not missing and len(picked) == 30, (missing, len(picked))
words = []
for km, (rank, share, yt, fb) in sorted(picked.items(), key=lambda kv: kv[1][0]):
    c = snsrows[km]
    words.append([str(rank), c[0], c[1], c[2], c[3], c[4], c[7], share, yt, fb, note(c[8])])
write('words.tsv', ['rank', 'km', 'std', 'ja', 'level', 'en', 'kind', 'share', 'youtube', 'facebook', 'note'], words)

# 4. 口語と文語の言い換え表。列: 意味・文語・口語・根拠
reg = [[c[0], c[1], c[2]] for c in rows(SRC / '口語と文語の言い換え表.md', 4)]
write('register.tsv', ['meaning', 'written', 'spoken'], reg)

# 5. 敬語表（出現数の節より前）。列: 意味・一般・丁寧・僧侶・王族
hon = [c[:5] for c in rows(SRC / '敬語表.md', 5, stop='## 出現数')]
write('honorifics.tsv', ['meaning', 'general', 'polite', 'monk', 'royal'], hon)

# 6. 文の型（自作のマニュアル）
keep = ('id', 'group', 'name', 'ja_mark', 'ja_regex', 'km_markers', 'spoken', 'written', 'note', 'hides')
with (OUT / 'patterns.jsonl').open('w', encoding='utf-8') as f:
    n = 0
    for l in (MAN / '文の型.jsonl').read_text(encoding='utf-8').splitlines():
        if l.strip():
            r = json.loads(l)
            r = {k: r[k] for k in keep if k in r}
            if r.get('note'):
                r['note'] = note(r['note'])
            f.write(json.dumps(r, ensure_ascii=False) + '\n'); n += 1
    print('patterns.jsonl', n)
