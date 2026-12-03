"""T2: Dify の流れ図の上を、赤い枠がノードの順に進む GIF を作る（記事の「実行の追跡」）。

元は snap_flow.js が撮った流れ図の全体（flow_snap/flow.png・2倍）と、ノードの位置（flow_nodes.json）。
進む順は、実際のテスト実行の順（お守りの文・Qwen3.6 は、ループを 2回まわって合格した）。
通ったノードは薄い緑にし、いまのノードは赤い枠と短い名前の札で示す。

    uv run --with pillow python T2/dify/make_step_gif.py 出力.gif
"""
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

H = Path(__file__).parent / 'flow_snap'
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path('step.gif')
OW = 1200
FPS = 10
CROP = (114, 120, 1405, 700)          # CSS の px（流れ図の全体が入る所）
RED, GREEN = (230, 30, 40), (40, 180, 90)
FONT = ImageFont.truetype('/System/Library/Fonts/ヒラギノ角ゴシック W6.ttc', 24)

d = json.loads((H / 'flow_nodes.json').read_text(encoding='utf-8'))
N = {n['id']: n for n in d['nodes']}
DPR = d['dpr']
S = OW / (CROP[2] - CROP[0])
OH = int((CROP[3] - CROP[1]) * S)


def rect(i):
    n = N[i]
    return ((n['x'] - CROP[0]) * S, (n['y'] - CROP[1]) * S, (n['x'] + n['w'] - CROP[0]) * S, (n['y'] + n['h'] - CROP[1]) * S)


LOOP = [('l_w', '依頼を組む'), ('l_hw', '② LLM が訳を書く'), ('l_r', '訳を取り出す'), ('l_hc', '③ 答え合わせ')]
STEPS = ([('start', '開始'), ('c_in', '依頼を組む'), ('h_look', '① 辞書を引く'), ('c_look', '依頼を取り出す')]
         + [(i, t + '（1回め）') for i, t in LOOP] + [('l_d', '不合格 → もう1回'), ('l_set', '訳と依頼を入れ替える')]
         + [(i, t + '（2回め）') for i, t in LOOP] + [('l_d', '合格')]
         + [('c_out', '④ 訳を決める'), ('end', '終了（訳を返す）')])

base = Image.open(H / 'flow.png').convert('RGB')
base = base.crop(tuple(int(v * DPR) for v in CROP)).resize((OW, OH), Image.LANCZOS)


def draw(cur, done, label, last=False):
    im = base.copy()
    ov = Image.new('RGBA', im.size, (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    for i in done:
        od.rounded_rectangle(rect(i), 10, fill=GREEN + (70,), outline=GREEN + (255,), width=3)
    im = Image.alpha_composite(im.convert('RGBA'), ov).convert('RGB')
    dr = ImageDraw.Draw(im)
    if cur:
        x1, y1, x2, y2 = cur
        dr.rounded_rectangle((x1 - 7, y1 - 7, x2 + 7, y2 + 7), 12, outline=RED, width=6)
        tw = dr.textlength(label, font=FONT)
        ly = y1 - 46 if y1 - 46 > 4 else y2 + 12
        lx = min(max(x1 - 7, 4), OW - tw - 28)
        dr.rounded_rectangle((lx, ly, lx + tw + 24, ly + 38), 8, fill=RED)
        dr.text((lx + 12, ly + 5), label, font=FONT, fill='white')
    return im


tmp = Path(tempfile.mkdtemp())
n = 0
done = []
prev = None
for k, (i, label) in enumerate(STEPS):
    r = rect(i)
    if prev:                                   # 前のノードから、すっと動く（2コマ）
        for a in (0.4, 0.75):
            mid = tuple(p + (q - p) * a for p, q in zip(prev, r))
            draw(mid, done, label).save(tmp / f'o{n:05d}.png'); n += 1
    for _ in range(4):                         # そのノードで止まる
        draw(r, done, label).save(tmp / f'o{n:05d}.png'); n += 1
    if i not in done:
        done.append(i)
    if i == 'l_set':                           # 2回めに入るので、ループの中の緑を消して、もう一度進むのを見せる
        done = [x for x in done if not x.startswith('l_')]
    prev = r
for _ in range(FPS * 2):                       # 最後は、全部緑で止める
    draw(None, done, '').save(tmp / f'o{n:05d}.png'); n += 1
print('コマ', n, '秒', n / FPS)
pal = tmp / 'pal.png'
subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-framerate', str(FPS), '-i', str(tmp / 'o%05d.png'),
                '-vf', 'palettegen=max_colors=128:stats_mode=diff', str(pal)], check=True)
subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-framerate', str(FPS), '-i', str(tmp / 'o%05d.png'), '-i', str(pal),
                '-lavfi', 'paletteuse=dither=none:diff_mode=rectangle', '-loop', '0', str(OUT)], check=True)
for j in (n // 5, n // 2, n - 1):
    shutil.copy(tmp / f'o{j:05d}.png', OUT.with_name(f'{OUT.stem}_見本{j}.png'))
shutil.rmtree(tmp)
print('書いた', OUT, round(OUT.stat().st_size / 1e6, 2), 'MB', OW, 'x', OH)
