#!/usr/bin/env python3
"""gOpenKhmerDictionary: 日本語 → クメール語（会話・若者言葉・SNS・語りの文）を、手元の AI に訳させるための小さなスクリプト。

訳すのは、このスクリプトを呼ぶ AI 自身です。スクリプトは訳しません。翻訳の API もネットも使いません（Python の標準ライブラリだけ）。

  python3 tools/kh.py card                                   ← 訳す手順（AI はまずこれを読む）
  python3 tools/kh.py lookup --scene youth --respect くだけた --ja "この曲マジで神すぎる"
  python3 tools/kh.py check  --scene youth --respect くだけた --ja "この曲マジで神すぎる" --km "បទនេះឡូយកប់មែនទែន"
  python3 tools/kh.py lookup --file examples/文.jsonl         ← 2文以上は1行1文の JSONL
  python3 tools/kh.py check  --file 訳.jsonl --src examples/文.jsonl
  python3 tools/kh.py selftest                               ← 固定した出力と同じかを確かめる

lookup は、原文に当たった辞書の語（30語）・表の言い方（生き物・日本固有のもの・地名・若者言葉の、少しの見本）と、場面・敬意の決まり、文の型を出します。
check は、書いたクメール語の「確実な誤り」（口調・敬意・原文に無い人称・SNS の綴り・表の言い方を使っていない など）を止めます。点数は出しません。
"""
from __future__ import annotations
import argparse, json, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / 'data'
VERSION = (ROOT / 'VERSION').read_text(encoding='utf-8').strip() if (ROOT / 'VERSION').exists() else '?'
for _s in (sys.stdout, sys.stderr):
    if hasattr(_s, 'reconfigure'):
        _s.reconfigure(encoding='utf-8')

SCENES = ('drama', 'youth', 'sns', 'narration')
RESPECTS = ('くだけた', '普通', '丁寧')
KM = r'ក-៿'


# ---------------- 表を読む ----------------
def tsv(name: str) -> list[dict]:
    lines = (DATA / name).read_text(encoding='utf-8').splitlines()
    head = lines[0].split('\t')
    return [dict(zip(head, l.split('\t'))) for l in lines[1:] if l.strip()]


_CACHE: dict = {}


def table(name: str) -> list:
    if name not in _CACHE:
        if name.endswith('.jsonl'):
            rows = [json.loads(l) for l in (DATA / name).read_text(encoding='utf-8').splitlines() if l.strip()]
            for r in rows:
                r['_rx'] = re.compile(r['ja_regex'])
            _CACHE[name] = rows
        else:
            _CACHE[name] = tsv(name)
    return _CACHE[name]


def has_word(w: str, km: str) -> bool:
    """クメール語の文 km に、語 w が語として出るか（前が子音・脚、後ろが母音記号・脚なら、別の語の一部とみる）。
    クメール語は語の間に空白を置かないので、完全には分けられない。迷う所は「注意」（--ok で通せる行）にとどめる。"""
    return re.search(r'(?<![ក-ឳ្])' + re.escape(w) + r'(?![ា-៑្])', km) is not None


def to_sns(s: str) -> str:
    """標準の綴りを、SNS口語体の「必ずこの形」（核）の綴りに直す（គួរឱ្យស្រឡាញ់ → គួរអោយស្រលាញ់）。"""
    for r in sorted(table('words.tsv'), key=lambda r: -len(r['std'])):
        if r['level'] == '核' and r['std'] != '—' and len(r['std']) >= 2:
            s = s.replace(r['std'], r['km'])
    return s


def sns_std_in(std: str, km: str) -> bool:
    """SNS の核の語の標準の形が、訳に入っているか。3字以上の形は語の中でも当てる（គួរឱ្យស្រឡាញ់ の ឱ្យ・ស្រឡាញ់）。"""
    if std == 'ញ៉ាំ':
        return re.search(r'ញ៉ាំ(?!ង)', km) is not None  # ញ៉ាំង（〜させる）は別の語
    return std in km if len(std) >= 3 else has_word(std, km)


def flat(s: str) -> str:
    return re.sub(r'[\s«»!?！？។]', '', s)


# ---------------- 決まり ----------------
LABEL = {'drama': '口語体（会話・台詞）', 'youth': '若者の言い方（口語体に若者の語。綴りは標準）',
         'sns': 'SNS口語体（若者の言い方に、SNS の綴りを足す。コメント・チャットとして見せる文だけ）',
         'narration': '語りの文（ナレーション・説明の文。書き言葉を土台に、短く）'}
RESPECT_RULE = {
    'くだけた': '友だち・年下・家族に話す。ឯង（きみ）・អញ（おれ）は、原文にその人称があるときだけ。សូម は付けない。文末に ណា・ហ្នឹង など',
    '普通': '初対面・視聴者に話す。人称は ខ្ញុំ（私）・អ្នក（あなた）・ពួកអ្នក（みなさん）。ឯង・អញ・ហែង は使わない',
    '丁寧': '目上・先生・客に話す。ខ្ញុំបាទ（男性）・នាងខ្ញុំ（女性）・លោក・លោកស្រី。文末に បាទ（話し手が男性）／ចាស（女性）、頼むときは សូម。話し手の性別が分からなければ頼んだ人に聞き、聞けないときはどちらにしたかを伝える。動詞は敬語（下の表）。ឯង・អញ は使わない',
}


def print_rules(scene: str, respect: str) -> None:
    print(f'口調: {LABEL[scene]} ／ 敬意: {respect}')
    if scene == 'narration':
        # 語りの文（0.3.0 で足した。T1 のスライドの、日本を紹介する文の場面）。会話の決まりとは逆に、話し言葉の形を入れない
        print('- 改まった書き言葉で訳す。អត់・ហ្នឹង・ម៉េច・ចឹង・文末の ណា のような話し言葉を入れない')
        print('- 聞き手は視聴者。人称を言うときは ខ្ញុំ（私）・អ្នក（あなた）・យើង（聞き手を含む私たち）。ឯង・អញ・ហែង は使わない')
        print('- 人称を足さない: 原文が「私・あなた・私たち」を言っていなければ、訳にも入れない')
        print('- 1文を短くする。長い文は ។ で 2つに分ける。意味を変えない・語を足さない。普通の言葉は音写せず意味で訳す')
        return
    print('- ふだんの話し言葉で訳す。ពុំ・បច្ចុប្បន្ន・ការតាមដាន のような改まった語（文語）を使わない')
    print(f'- {RESPECT_RULE[respect]}')
    if respect != '丁寧':
        print('- 人称を足さない: 原文が「私・俺・あなた・私たち」を言っていなければ、訳にも入れない。相手に聞く文の「あなた」だけは足してよい')
    print('- 意味を変えない・語を足さない。普通の言葉は音写せず意味で訳す。過去のことなら បាន などを入れる')
    if scene == 'youth':
        rows = [r for r in table('words.tsv') if r['kind'] == '声' and (r['level'] in ('核', 'よく使う') or (r['level'] == '選べる' and respect == 'くだけた'))]
        print('- 若者の話し言葉の形（意味が合うときだけ使う）: ' + '・'.join(fmt_sns(r) for r in rows))
        print('- 誤りになること: SNS の綴り（ញុម・ពិរោះ・ស្រលាញ់・អោយ など、字だけを変えた形）。SNS のコメントとして見せる文なら --scene sns')
    if scene == 'sns':
        rows = table('words.tsv')
        for level, head in (('核', '必ずこの形'), ('よく使う', 'この形でよい'), ('選べる', 'くだけた相手だけ' if respect == 'くだけた' else None)):
            if head:
                print(f'- {head}: ' + '・'.join(fmt_sns(r) for r in rows if r['level'] == level))
        print('- SNS の語（意味が合うときに使う）: ' + '・'.join(f"{r['km']}（{short(r['ja'])}）" for r in rows if r['level'] == '語'))
        if respect == 'くだけた':
            print('- くだけた「私」は ញុម と書く（ខ្ញុំ・អញ ではない）')
        print('- 誤りになること: 打ち方の崩れ（ើ を េី、ោ を េា と打つ）・省きすぎ（ហើ・មោ・ជាមួ）・丁寧な相手への文。文末の ។ は付けない')


def short(ja: str) -> str:
    return ja.split('・')[0].split('（')[0]


def fmt_sns(r: dict) -> str:
    return f"{r['std']}→{r['km']}（{short(r['ja'])}）" if r['std'] != '—' else f"{r['km']}（{short(r['ja'])}）"


# ---------------- lookup ----------------
_KANJI = r'[一-鿿]'


def _terms(ja_cell: str) -> list[str]:
    """表の「日本語」の欄を、当てる語に分ける（〜で始まる文法の言い方と、括弧の中の説明は当てない）。"""
    cell = re.sub(r'(?<=[・])[^・（]（[^）]*）', '', ja_cell)   # 何（人・個）のように、1字に限定の説明が付いた語は当てない
    cell = re.sub(r'（[^）]*）', '', cell)
    return [t.strip() for t in cell.split('・') if t.strip() and not t.strip().startswith('〜')]


def _hit(term: str, ja: str) -> bool:
    stem = re.sub(r'(する|える|[るいくうすつぬむぶぐ])$', '', term) if re.search(_KANJI, term) else term
    if not stem:
        return False
    if len(stem) == 1:   # 漢字1字（私・何・声・愛）は、前後が漢字のときは別の語（可愛い・声優）
        return re.search(f'(?<!{_KANJI}){re.escape(stem)}(?!{_KANJI})', ja) is not None
    if re.fullmatch(r'[ぁ-ん]+', stem) and len(stem) < 3:   # ひらがな2字（そう・どう・なぜ）は、ほかの語の一部に当たりやすい
        return re.search(f'(?<![ぁ-ん]){re.escape(stem)}(?![ぁ-ん])', ja) is not None
    return stem in ja


def word_hits(ja: str) -> list[dict]:
    """第一版の30語のうち、日本語の意味が原文に出た語。"""
    return [r for r in table('words.tsv') if any(_hit(t, ja) for t in _terms(r['ja']))]


# ---- 表の言い方（data/terms.tsv。0.3.0 で足した。生き物・日本固有のもの・地名・若者言葉の、少しの見本） ----
_KATA = 'ァ-ヶー'


def _term_rx(t: str) -> str:
    """表の語を原文に当てる形。カタカナの語は、前後がカタカナでないときだけ当てる（トンボ は当て、コントンボール の中では当てない）。
    漢字1字の語は、前後が漢字でないときだけ。"""
    if re.fullmatch(f'[{_KATA}]+', t):
        return f'(?<![{_KATA}]){re.escape(t)}(?![{_KATA}])'
    if len(t) == 1 and re.match(_KANJI, t):
        return f'(?<!{_KANJI}){re.escape(t)}(?!{_KANJI})'
    return re.escape(t)


def term_hits(ja: str, scene: str) -> list[tuple[dict, str]]:
    """表の言い方のうち、原文に出た語 [(行, 当たった日本語)]。若者言葉の行は、場面 youth・sns だけ。長い語を先に当て、その中の短い語は出さない。"""
    cands = []
    for r in table('terms.tsv'):
        if r['kind'] == '若者言葉' and scene not in ('youth', 'sns'):
            continue
        for t in r['ja'].split('・'):
            m = re.search(_term_rx(t), ja)
            if m:
                cands.append((m.start(), m.end(), r, t))
                break
    out, taken = [], []
    for a, b, r, t in sorted(cands, key=lambda c: -(c[1] - c[0])):
        if not any(x < b and a < y for x, y in taken):
            taken.append((a, b))
            out.append((a, r, t))
    return [(r, t) for _, r, t in sorted(out, key=lambda c: c[0])]


def norm_km(s: str) -> str:
    """比べるための形。空白・«»・見えない字を取り、足の字の ្ដ と ្ត を同じにする（見た目が同じで、どちらの綴りも使われている）。"""
    return re.sub(r'[\s«»\u200b\u200c\u200d]', '', s).replace('\u17d2\u178a', '\u17d2\u178f')


def term_notes(ja: str, km: str, scene: str) -> list[str]:
    """表の言い方（生き物・日本固有のもの・地名）を、訳が使っていないときの注意。若者言葉の行は見ない（言い方が文に合わせて変わる）。"""
    import difflib
    out, flat_km = [], norm_km(km)
    for r, t in term_hits(ja, scene):
        if r['kind'] == '若者言葉':
            continue
        want = norm_km(r['km'])
        if want in flat_km:
            continue
        part = ''
        if '«' not in r['km'] and len(want) >= 4:   # 表の語の字が欠けた形（語の半分以上の切れはしが訳に有る）
            m = difflib.SequenceMatcher(None, want, flat_km, autojunk=False).find_longest_match(0, len(want), 0, len(flat_km))
            if m.size >= 3 and m.size * 2 >= len(want):
                part = f'訳の中の {want[m.a:m.a + m.size]} は、この語の字が欠けた形に見える（表の語をそのまま書く）。'
        both = '«» の中の音写と、そのあとの説明の両方を、この順で入れる。' if '«' in r['km'] and ' ' in r['km'] else ''
        out.append(f"表の言い方を使っていない: {t} は {r['km']}。{both}{part}文に合わないと言えるときだけ、意味が同じ別の言い方にする")
    return out


def word_form(r: dict, scene: str, respect: str) -> str:
    """その場面・敬意で書く形。SNS の綴り（字だけを変えた形）は sns の場面だけ、「選べる」の形は くだけた 相手だけで使う。"""
    if r['std'] != '—' and ((scene != 'sns' and r['kind'] in ('楽', '古')) or (r['level'] == '選べる' and respect != 'くだけた')):
        return r['std']
    return r['km']


def register_hits(ja: str) -> list[dict]:
    ja = re.sub(r'どうぞ|どうも|何とか|なんとか', '', ja)  # どうぞ の どう は「どのように」ではない
    out = []
    for r in table('register.tsv'):
        for m in re.split(r'[・（）()]', r['meaning'].replace('〜', '')):
            m = m.strip()
            if len(m) >= 2 and (m in ja or (len(m) >= 3 and re.match(_KANJI, m) and m[1] not in 'にをがはでとものへ' and m[:2] in ja)):  # 体に気をつけて の「体に」だけでは当てない
                out.append(r)
                break
    return out


# 日本語の敬語の言い方 → 敬語の表の意味（表の見出しはふつうの言い方なので、敬語の原文に当たらなかった。2026-12-02 の試し）
# 謙譲語（申す・いただく）は自分の動作なので入れない（表の丁寧の語 មានប្រសាសន៍・ពិសា は相手の動作に使う）
JA_HONORIFIC = {'召し上が': '食べる', 'お休みにな': '寝る', 'いらっしゃ': '来る', 'おいでにな': '来る', 'お越し': '来る',
                'お見えにな': '来る', 'おっしゃ': '言う', '亡くな': '死ぬ', 'お掛け': '座る・いる', 'お座り': '座る・いる',
                'お召し': '食べる', 'さしあげ': '与える・差し上げる', '差し上げ': '与える・差し上げる', 'お宅': '家・住まい'}


def honorific_hits(ja: str) -> list[dict]:
    out = [r for r in table('honorifics.tsv') if any(k in ja and v == r['meaning'] for k, v in JA_HONORIFIC.items())]
    for r in table('honorifics.tsv'):
        if r in out:
            continue
        for m in re.split(r'[・（）]', r['meaning']):
            m = m.strip()
            stem = m[:1] if re.match(_KANJI, m) else m
            if m and len(stem) >= 1 and re.search(re.escape(stem) + ('' if stem == m else r'[^一-鿿]'), ja):
                out.append(r)
                break
    return [r for r in out if r['general'] != r['polite']]


def pattern_hits(ja: str) -> list[dict]:
    hits = [r for r in table('patterns.jsonl') if r['_rx'].search(ja)]
    hidden = {h for r in hits for h in r.get('hides') or []}
    return [r for r in hits if r['id'] not in hidden][:6]


def lookup_one(it: dict, many: bool = False, brief: bool = False) -> None:
    ja, scene, respect = it['ja'], it['scene'], it['respect']
    if not many and not brief:
        print_rules(scene, respect)
    if re.search(r'(た|んだ|いだ|だった|ました|でした)[。！？!?」ー〜…ｗw]*$|た[、，]', ja):
        print('- 原文は過去のこと: បាន（〜した）・ធ្លាប់（〜したことがある）などを入れる。ហើយ は「もう」なので、原文に「もう」が無ければ足さない（表の言い方に入っている ហើយ（ស្លាប់ហើយ・ចប់ហើយ など）は、そのまま使う）')
    found = False
    th = term_hits(ja, scene)
    plain = [(r, t) for r, t in th if r['kind'] != '若者言葉']
    youth = [(r, t) for r, t in th if r['kind'] == '若者言葉']
    if plain:
        found = True
        print('表の言い方（この言い方を先に使う。«» の音写は、あとの説明ごと使う）:')
        for r, t in plain:
            note = f"　※{r['note']}" if r['note'] else ''
            print(f"- {t}: {r['km']}（{r['en']}）{note}"[:240])
    if youth:
        found = True
        print('若者言葉の訳し方（この言い方を先に使う。文に合わせて、強めの語や文末の語を足してよい）:')
        for r, t in youth:
            note = f"　※{r['note']}" if r['note'] else ''
            print(f"- {t}: {r['km']}（{r['en']}）{note}"[:240])
    hits = word_hits(ja) if scene != 'narration' else []   # 30語は若者・SNS の言い方なので、語りの文には出さない
    if hits:
        found = True
        print('辞書の語（2つのサイトで裏付けのある30語から。意味が合うときに使う）:')
        for h in hits:
            form = word_form(h, scene, respect)
            other = (f"（SNS の綴りは {h['km']}。sns の場面だけ）" if h['kind'] in ('楽', '古') and scene != 'sns' else f"（くだけた相手には {h['km']}）") if form != h['km'] else (f"（標準の形は {h['std']}）" if h['std'] != '—' else '')
            note = f"　※{h['note']}" if h['note'] else ''
            print(f"- {h['ja']}: {form}{other}（{h['en']}）{note}"[:240])
    rg = register_hits(ja)
    if rg:
        found = True
        print('言い換え（語りの文で使う／使わない）:' if scene == 'narration' else '言い換え（会話で使う／使わない）:')
        for r in rg[:3]:
            use, no = (r['written'], r['spoken']) if scene == 'narration' else (r['spoken'], r['written'])
            print(f"- {r['meaning']}: 使う → {use}　／　使わない → {no}")
    if respect == '丁寧':
        hn = honorific_hits(ja)
        monk = re.search(r'坊さん|僧|住職|和尚|お坊|師匠様', ja) or it.get('to') == '僧侶'
        if hn:
            found = True
            print('敬語（丁寧な相手には、右の語を使う）:' if not monk else '敬語（相手は僧侶。僧侶の列の語を使う）:')
            for r in hn:
                print(f"- {r['meaning']}: {r['general']} → {r['monk'] if monk else r['polite']}" + ('' if monk else f"（相手が僧侶なら {r['monk']}）"))
    pt = pattern_hits(ja)
    if pt:
        found = True
        print('文の型（原文に当たった型。この形で文を組む）:')
        for r in pt:
            note = f"　※{r['note']}" if r.get('note') else ''
            print(f"- {r['ja_mark']}: {(r.get('written') or r['spoken']) if scene == 'narration' else r['spoken']}{note}"[:230])
    if not found:
        print('辞書に手がかりなし: ' + ('先頭の決まり' if many else '上の決まり') + 'に沿って訳す（check は通常どおり使う）')


# ---------------- check ----------------
CASUAL = {'ឯង': 'អ្នក（丁寧なら លោក・លោកស្រី）', 'អញ': 'ខ្ញុំ（丁寧なら ខ្ញុំបាទ・នាងខ្ញុំ）', 'ហែង': 'អ្នក（丁寧なら លោក・លោកស្រី）'}
NOT_PERSON_BEFORE = ('ខ្លួន', 'ម្នាក់', 'ថ្ងៃនេះ', 'ឥឡូវ', 'ឥឡូវនេះ', 'ម្សិលមិញ', 'ស្អែក', 'យប់នេះ', 'ប៉ុណ្ណេះ', 'ប៉ុណ្ណឹង', 'មិញ')  # ខ្លួនឯង（自分）・ម្នាក់ឯង（一人で）・ថ្ងៃនេះឯង（今日こそ）
POLITE = ('បាទ', 'ចាស', 'ខ្ញុំបាទ', 'នាងខ្ញុំ', 'សូម')
POLITE_MARKS = POLITE + ('លោក', 'លោកស្រី', 'អ្នកស្រី')
WRITTEN = ('បច្ចុប្បន្ន', 'បរិភោគ', 'យ៉ាងដូចម្តេច', 'ដោយហេតុថា', 'ទោះជាយ៉ាងណាក៏ដោយ', 'ប្រសាសន៍', 'ថ្លែង', 'ប្រារព្ធ',
           'ឯកឧត្តម', 'លោកជំទាវ', 'កត់សម្គាល់', 'ជូនដំណឹង', 'ការតាមដាន')
PERSON_KM = {'ខ្ញុំបាទ': '私', 'នាងខ្ញុំ': '私', 'ខ្ញុំ': '私', 'អញ': '私', 'ញុម': '私', 'ពួកយើង': '私たち', 'យើង': '私たち',
             'ពួកអ្នក': 'あなた', 'អ្នក': 'あなた', 'ឯង': 'あなた', 'គាត់': '彼・彼女'}
PERSON_JA = {'私': ('私', 'わたし', '僕', 'ぼく', '俺', 'おれ', 'オレ', 'あたし', '自分', 'うち', 'ください', 'くださ', 'いただ', 'くれ',
                   'もらっ', 'もらえ', 'てほしい', 'いたし', 'させて', '伺', 'ましょうか', 'お待たせ', '申し訳', 'かしこまり', '承知'),
             '私たち': ('私たち', '私達', '僕ら', '僕たち', '俺たち', '俺ら', '我々', 'うちら', 'みんな', '皆', 'みなさん', 'うちの', '我が'),
             'あなた': ('あなた', '君', 'きみ', 'お前', 'おまえ', 'あんた', '先生', 'お客様', 'みなさん', '皆さん', 'さん', '様', 'ちゃん', 'くん',
                     'ください', 'くださ', 'いただ', 'ませ', 'どうぞ', 'でしょうか', 'ましょうか', 'お待たせ', 'ませんか'),
             '彼・彼女': ('彼', '彼女', 'あの人', 'この人', 'その人', 'あいつ', 'こいつ', 'さん', '様', 'ちゃん', 'くん')}
# អ្នក＋語 で「〜する人」になる名詞（អ្នកចម្រៀង 歌手・អ្នកគាំទ្រ 応援する人 など）。この អ្នក は「あなた」ではない（2026-12-02 の試し）
PERSON_NOUNS = ('ចម្រៀង', 'ចំរៀង', 'គាំទ្រ', 'គ្រូ', 'លក់', 'ទិញ', 'មើល', 'ស្តាប់', 'ស្ដាប់', 'ណា', 'ដទៃ', 'និយម', 'លេង', 'បើក', 'ជំនាញ', 'កាសែត',
                'នយោបាយ', 'ភូមិ', 'ជិតខាង', 'ស្រី', 'ម្តាយ', 'ម្ដាយ', 'ចូលរួម', 'ប្រើ', 'តាមដាន', 'ដំណើរ', 'ទេសចរ', 'សិល្បៈ', 'និពន្ធ', 'ថត', 'រាំ', 'ទាំង')
PAST_KM = ('បាន', 'ហើយ', 'រួច', 'ធ្លាប់', 'កាលពី', 'ពីមុន', 'ម្សិលមិញ', 'កាលនោះ', 'ពេលនោះ')
SPOKEN_ONLY = ('ហ្នឹង', 'ម៉េច', 'ចឹង', 'អញ្ចឹង', 'ម៉ង', 'ហ្អេស')  # 語りの文に入れない、話し言葉の形
LATIN_NAMES = {'facebook', 'tiktok', 'youtube', 'instagram', 'telegram', 'google', 'iphone', 'android', 'k-pop', 'kpop', 'netflix', 'online'}
LATIN_OK = {'ok', 'km', 'kg', 'cm', 'tv', 'ai', 'dj', 'mv', 'vs', 'sns', 'pc', 'cd', 'usb', 'wifi', 'vip', 'atm', 'gps', 'id'}
SNS_TYPING = (('េី', 'ើ'), ('េា', 'ោ'), ('ុី', '៊ី'), ('ំុ', 'ុំ'), ('ក៍', 'ក៏'), ('ក៌', 'ក៏'))
SNS_NG = ((r'ហើ(?!យ)', 'ហើយ'), (r'ជាមួ(?!យ)', 'ជាមួយ'), (r'(?<![ក-អ្])មោ(?![ក-អះ])', 'មក'), (r'(?<![្ក-អ])ងៃ', 'ថ្ងៃ'),
          (r'ស្លាញ់', 'ស្រលាញ់'), (r'អគុណ', 'អរគុណ'), (r'សំរាប់', 'សម្រាប់'), (r'ចំរៀង', 'ចម្រៀង'))


def is_question(ja: str) -> bool:
    return re.search(r'(?<![！!])[？?]', ja) is not None


def person_missing(p: str, ja: str) -> bool:
    if p == '私' and '私たち' not in ja and any(w in ja for w in PERSON_JA['私']):
        return False
    return not any(w in ja for w in PERSON_JA[p])


def persons(km: str) -> list[tuple[str, str]]:
    """訳にある人称の語（長い語から当てる。当てた所は消して、短い語が重ねて当たらないようにする）。"""
    out, rest = [], km
    for w in sorted(PERSON_KM, key=len, reverse=True):
        for m in list(re.finditer(re.escape(w), rest)):
            before, after = rest[:m.start()], rest[m.end():]
            if w in ('ឯង',) and before.endswith(NOT_PERSON_BEFORE):
                continue
            if w == 'អ្នក' and (after.lstrip().startswith('ដែល') or before.rstrip().endswith('មាន') or after.startswith(PERSON_NOUNS)):
                continue  # អ្នកដែល…（〜する人）・មានអ្នក…（〜する人がいる）・អ្នកចម្រៀង（歌手）のような「〜する人」の名詞
            if re.match(r'[ា-៑្]', after):
                continue  # 別の語の一部
            out.append((w, PERSON_KM[w]))
        rest = rest.replace(w, ' ' * len(w))
    return out


def issues(it: dict) -> tuple[list[str], list[str]]:
    """must: 直す（--ok で通せない）。fix: 直すか、--ok "理由" で通す。"""
    ja, km, scene, respect = it['ja'], it['km'].strip(), it['scene'], it['respect']
    must, fix = [], []
    # 表の言い方（生き物・日本固有のもの・地名）を使っているか
    fix += term_notes(ja, km, scene)
    # 口調: 会話の文に文語の目印・言い換え表の文語の言い回し（語りの文は逆に、話し言葉の形を見る）
    if scene == 'narration':
        for w in SPOKEN_ONLY:
            if re.search(r'(?<!្)' + re.escape(w), km):   # 文末の語は前の語に付けて書くので、前の字では区切らない（脚の字の続きだけ外す）
                fix.append(f'{w} は話し言葉の形。語りの文では、書き言葉の形にする')
    for w in WRITTEN if scene != 'narration' else ():
        if w in km:
            must.append(f'{w} は改まった書き言葉（文語）。会話の言い方にする（言い換えは lookup の表）')
    if 'ពុំ' in km and scene != 'narration':
        must.append('ពុំ は文語の否定。会話では មិន・អត់')
    for r in table('register.tsv') if scene != 'narration' else ():
        for v in r['written'].split('・'):
            v = v.replace('〜', '').strip(' ?')
            if len(v) >= 6 and v in km and not any(w in v for w in WRITTEN) and not any(s.replace('〜', '') in km for s in r['spoken'].split('・') if len(s.replace('〜', '')) >= 6 and v in s):
                fix.append(f"{v}（{r['meaning']}）は文語の言い回し。会話では {r['spoken']}")
    # 敬意
    cas = [w for w, _ in persons(km) if w in CASUAL] + (['ហែង'] if 'ហែង' in km else [])
    pol = [w for w in POLITE if has_word(w, km)]
    if cas and pol:
        must.append(f"くだけた人称（{'・'.join(dict.fromkeys(cas))}）と丁寧の言い方（{'・'.join(pol)}）が同じ文にある。どちらかにそろえる")
    if respect in ('普通', '丁寧'):
        for w in dict.fromkeys(cas):
            must.append(f'{w} は友だち・年下にだけ使う。{respect}の相手には失礼になる → {CASUAL[w]}')
    ends_polite = re.sub(r'[\s?!？！។]+$', '', km).endswith(('បាទ', 'ចាស'))  # 文末の បាទ・ចាស は前の語にくっつけて書く
    if respect == '丁寧' and not ends_polite and not any(has_word(w, km) for w in POLITE) and not any(r['polite'] in km and r['polite'] != r['general'] for r in table('honorifics.tsv')):
        # លោក・លោកស្រី・លោកគ្រូ は呼び方で、それだけでは丁寧な文にならない（2026-12-02 の試し: 先生への質問が ទេ で終わって通っていた）
        fix.append('丁寧の目印が無い。文末に បាទ（男性）・ចាស（女性）を付ける。頼むときは សូム、動詞は敬語にする（相手を លោក と呼ぶだけでは足りない）')
    if respect == '丁寧':
        for r in honorific_hits(ja):
            if r['polite'] not in km and r['monk'] not in km and r['general'] in km and r['meaning'] not in ('私（話し手）', 'はい（返事）'):
                fix.append(f"「{r['meaning']}」がふつうの語 {r['general']} のまま。丁寧な相手には {r['polite']} を使う（相手が僧侶なら {r['monk']}）")
    if respect == 'くだけた' and scene != 'sns' and 'សូម' in km:
        fix.append('សូម が入っている。くだけた相手への頼みは、សូម を付けずに言うか、〜ផង・ជួយ〜 にする（ごめんは សុំទោស）')
    # 原文に無い人称
    if not (respect == '丁寧'):
        seen = {}
        for w, p in persons(km):
            if p == 'あなた' and is_question(ja):
                continue
            if p == '私' and scene == 'sns' and w == 'ញុម' and not person_missing('私', ja):
                continue
            if person_missing(p, ja):
                seen.setdefault(p, []).append(w)
        for p, ws in seen.items():
            fix.append(f"{'・'.join(dict.fromkeys(ws))}（{p}）が原文に無い。出来事を言う文なら、誰がしたかを足さない（足すと意味が変わる）")
    # 過去
    if re.search(r'(た|んだ|いだ|だった|ました|でした)[。！？!?」ー〜…ｗw]*$|た[、，]', ja) and not any(m in km for m in PAST_KM) \
            and not re.search(r'(しかった|たかった|ない|かった)[。！？!?ｗw]*$', ja):
        fix.append(f"原文は過去のことなのに、過去の目印（{'・'.join(PAST_KM[:5])} など）が無い。時がずれていないか見る")
    # 否定・数・問い（意味は見ないが、形で分かる落とし。2026-12-02 の試しで、わざと誤った訳が通ったため）
    ja_neg = re.sub(r'すみません|すいません|申し訳(ありません|ございません|ない)|(少な|危な|切な|せつな|もったいな|きたな|汚な|しょうがな|仕方な|間違いな|違いな)い|ないと|なければ|なきゃ|かもしれない|じゃない[？?]|ないかな|ない[？?]', '', ja)
    if re.search(r'(ない|ません|なかった|ず[、。に]|ずに|無い|ないで)', ja_neg) and not re.search(r'មិន|អត់|កុំ|គ្មាន|ពុំ|ទេ|ឥត|ឈប់', km):
        fix.append('原文は否定（〜ない・〜ません）なのに、訳に否定の語（មិន・អត់・កុំ・គ្មាន など）が無い。否定を落としていないか見る')
    KM_DIGITS = str.maketrans('០១២៣៤៥៦៧៨៩', '0123456789')
    nums_ja = re.findall(r'\d+', ja.translate(str.maketrans('０１２３４５６７８９', '0123456789')))
    nums_km = re.findall(r'\d+', km.translate(KM_DIGITS))
    lost = [n for n in dict.fromkeys(nums_ja) if n not in nums_km]
    if lost:
        fix.append(f"原文の数 {'・'.join(lost)} が訳に無い。数を書き替えていないか見る（クメール数字 ០〜៩ でも、算用数字でもよい）")
    if re.search(r'(?<![！!])[？?]', ja) and not re.search(r'[?？]|ទេ|អត់|ឬ|ណា|អី|អ្វី|ម៉េច|មិច|ប៉ុន្មាន|តើ|នៅ$|ហ្អេស|មែនទេ', km):
        fix.append('原文は問い（？）なのに、訳が問いの形になっていない（文末の ? ・ទេ・អត់・ឬ…នៅ・疑問の語が無い）')
    # 訳し残しの英字（若者・SNS は英語を混ぜる言い方があるので、大文字で始まる長い語＝名前のように書いた語だけを見る）
    words = [w for w in re.findall(r"[A-Za-z][A-Za-z'\-]+", km) if w.lower() not in ja.lower() and w.lower() not in LATIN_OK]
    if scene in ('youth', 'sns'):
        words = [w for w in words if w[0].isupper() and len(w) >= 5 and w.lower() not in LATIN_NAMES]
    if words:
        fix.append(f"英字の語 {'・'.join(dict.fromkeys(words))} が訳に入っている（原文に無い）。訳し残しならクメール語にする（日本の名前は、表の言い方か «» で囲んだ音写にする）")
    # 場面 youth: SNS の綴りを使わない
    if scene == 'youth':
        for r in table('words.tsv'):
            if r['kind'] in ('楽', '古') and r['std'] != '—' and r['km'] != 'នឹង' and has_word(r['km'], km):
                fix.append(f"{r['km']} は SNS の綴り。youth（声にする文・字幕）では {r['std']} と書く")
    # 場面 sns
    if scene == 'sns':
        if respect == '丁寧':
            must.append('SNS口語体は、丁寧な相手（目上・先生・客）には使わない。--scene drama で訳す')
        for r in table('words.tsv'):
            if r['level'] == '核' and r['std'] != '—' and sns_std_in(r['std'], km):
                fix.append(f"{r['std']} は標準の形。SNS口語体では {r['km']} と書く")
            if r['level'] == '選べる' and respect != 'くだけた' and r['std'] != '—' and has_word(r['km'], km):
                must.append(f"{r['km']} は、くだけた相手にだけ使う形。敬意「{respect}」では {r['std']} と書く")
        if 'ខ្ញុំ' not in km and re.search(r'(?<!្)ញ៉ុម|(?<!្)ញុំ|ខ្ងុំ', km):
            must.append('「私」のSNS口語体の形は ញុម（ញ៉ុម・ញុំ・ខ្ងុំ ではない）')
        if respect == 'くだけた' and 'ខ្ញុំ' in km:
            fix.append('ខ្ញុំ は標準の形。SNS口語体のくだけた「私」は ញុម と書く')
        if '។' in km:
            fix.append('។ を取る（SNS の書き込みは ។ を付けない）')
        for pat, good in SNS_NG:
            m = re.search(pat, km)
            if m:
                must.append(f'{m.group(0)} は型になっていない省き方。{good} と書く')
    for bad, good in SNS_TYPING:
        if bad in km:
            must.append(f'打ち方の崩れ: {bad} → {good}（機械が別の語として読む）')
    return list(dict.fromkeys(must)), list(dict.fromkeys(fix))


def check_one(it: dict) -> bool:
    must, fix = issues(it)
    ok_reason = (it.get('ok') or '').strip()
    head = f"[{it.get('id', '-')}] " if it.get('id') else ''
    if not must and (not fix or ok_reason):
        print(f"{head}【OK】{it['km'].strip()}" + (f'（注意を通した理由: {ok_reason}）' if fix else ''))
        return True
    print(f"{head}【直す】{it['km'].strip()}")
    for m in must:
        print(f'  - 直す（--ok では通せない）: {m}')
    for m in fix:
        print(f'  - 注意（直す。文に合わないと言えるときだけ --ok "理由" で通せる）: {m}')
    return False


# ---------------- まとめて・入口 ----------------
def load(path: str) -> list[dict]:
    rows = [json.loads(l) for l in Path(path).read_text(encoding='utf-8').splitlines() if l.strip()]
    for r in rows:
        r.setdefault('respect', '普通')
        if r.get('scene') not in SCENES and 'ja' in r:
            sys.exit(f"scene は {'・'.join(SCENES)} のどれか（{r.get('id')}）")
    return rows


CARD = """【訳す手順カード】日本語 → クメール語（gOpenKhmerDictionary 版 {v}）
これは、あなた（AI）が自分で訳すための手順です。翻訳の API・ネットは使いません。スクリプトは辞書を引くことと、確かめることだけをします。
1. 場面 --scene: drama＝会話・台詞／youth＝若者の言い方（綴りは標準。声にする文・字幕）／sns＝SNS のコメント・チャットとして見せる文／
   narration＝語りの文（日本を紹介する動画のナレーションなど）。
   敬意 --respect: くだけた＝友だち・家族／普通＝初対面・視聴者／丁寧＝目上・客。分からなければ、頼んだ人に聞く。
2. lookup: python3 tools/kh.py lookup --scene youth --respect くだけた --ja "原文"（日本語のまま引く。英語に訳さない）
3. 出た決まり・表の言い方・文の型で、クメール語を1つ書く。「表の言い方」に出た語は、その言い方を、字を落とさずにそのまま使う。
   原文に無い主語を足さない。意味を変えない・語を足さない。
   普通の言葉は音写せず意味で訳す（名前の音写は «» で囲む）。過去なら បាន など。
4. check: 同じ引数に --km "訳" を足す。【OK】ならその訳を返す。【直す】なら直して check し直す。
   「注意」の行は、文に合わないと言えるときだけ --ok "理由" で通す。「直す（--ok では通せない）」の行は必ず直す。
   2回直しても【直す】が消えなければ、最後の訳に「未確認」と付けて先へ進み、終わりにまとめて伝える。
5. 2文以上は --file でまとめる。lookup --file 文.jsonl（1行1文 {{"id","scene","respect","ja"}}）。
   check --file 訳.jsonl --src 文.jsonl（訳.jsonl は1行1文 {{"id","km"}}。通すなら "ok":"理由" も）。
6. この辞書は小さい（2つのサイトで裏付けのある若者の言い方 30語・表の言い方の見本 11語・文の型 83）。表に無い語は、あなたの知識で訳す。
   訳の良し悪しは、カンボジアの学生さんたちに確かめてもらっている途中です。大事な文は、クメール語の分かる人に見てもらってください。
"""


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest='cmd', required=True)
    sub.add_parser('card')
    for name in ('lookup', 'check'):
        s = sub.add_parser(name)
        s.add_argument('--scene', choices=SCENES)
        s.add_argument('--respect', choices=RESPECTS, default='普通')
        s.add_argument('--ja')
        s.add_argument('--file')
        if name == 'lookup':
            s.add_argument('--brief', action='store_true', help='場面と敬意の決まりを出さない（同じ場面・敬意で2回め以降に引くとき）')
        if name == 'check':
            s.add_argument('--km')
            s.add_argument('--ok', default='')
            s.add_argument('--src')
    st = sub.add_parser('selftest')
    st.add_argument('--update', action='store_true')
    a = p.parse_args()

    if a.cmd == 'card':
        print(CARD.format(v=VERSION))
        return
    if a.cmd == 'selftest':
        sys.exit(selftest(a.update))
    if a.cmd == 'lookup':
        if a.file:
            items = load(a.file)
            combos = list(dict.fromkeys((i['scene'], i['respect']) for i in items))
            mark = {c: 'ABCDEFGHIJ'[k] if k < 10 else str(k) for k, c in enumerate(combos)}
            for sc, rs in combos:
                print(f'## 決まり {mark[(sc, rs)]}（{sc}・{rs} の文はこれに従う）')
                print_rules(sc, rs)
                print()
            for it in items:
                print(f"## {it['id']}: {it['ja']} ［{it['scene']}・{it['respect']} → 決まり {mark[(it['scene'], it['respect'])]}］")
                lookup_one(it, many=True)
                print()
        else:
            if not (a.scene and a.ja):
                sys.exit('--scene と --ja が要ります')
            lookup_one({'scene': a.scene, 'respect': a.respect, 'ja': a.ja}, brief=a.brief)
        return
    # check
    if a.file:
        if not a.src:
            sys.exit('--file には --src（原文の JSONL）が要ります')
        src = {r['id']: r for r in load(a.src)}
        tr = [json.loads(l) for l in Path(a.file).read_text(encoding='utf-8').splitlines() if l.strip()]
        n_ok = 0
        for t in tr:
            if t['id'] not in src:
                print(f"[{t['id']}] 原文が --src に無い")
                continue
            n_ok += check_one({**src[t['id']], 'km': t['km'], 'ok': t.get('ok', '')})
        print(f'\nまとめ: {len(tr)}文のうち OK {n_ok}・直す {len(tr) - n_ok}')
        sys.exit(0 if n_ok == len(tr) else 1)
    if not (a.scene and a.ja and a.km):
        sys.exit('--scene・--ja・--km が要ります')
    sys.exit(0 if check_one({'scene': a.scene, 'respect': a.respect, 'ja': a.ja, 'km': a.km, 'ok': a.ok}) else 1)


# ---------------- 固定した出力との照合 ----------------
def selftest(update: bool) -> int:
    import contextlib, io
    cases = load(str(ROOT / 'tests' / 'cases.jsonl'))
    got = {}
    for c in cases:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            lookup_one(c)
            if c.get('km'):
                check_one(c)
        got[c['id']] = buf.getvalue()
    path = ROOT / 'tests' / 'expected.json'
    if update:
        path.write_text(json.dumps({'version': VERSION, 'out': got}, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
        print(f'固定した出力を書き直しました（{len(got)}件・版 {VERSION}）')
        return 0
    want = json.loads(path.read_text(encoding='utf-8'))['out']
    bad = [k for k in got if got[k] != want.get(k)]
    print(f"selftest: {len(got)}件中 {len(got) - len(bad)}件 同じ" + (f"・違う: {'・'.join(bad)}" if bad else ''))
    return 1 if bad else 0


if __name__ == '__main__':
    main()
