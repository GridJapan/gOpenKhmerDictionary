"""T2: record_trace.js で撮ったコマ（trace_frames/）から、記事の「実行の追跡」の GIF を作る。

場面は 4つ。場面ごとに、字が読めるように画面の一部を切り出し、赤丸・赤矢印・上の帯の説明文を描く。
コマは撮った時刻どおりに並べる（静止画を切り替えるのではなく、動いている所をそのまま見せる）。

    uv run --with pillow python T2/dify/make_trace_gif.py 出力.gif
"""
import bisect
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

H = Path(__file__).parent / 'trace_frames'
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path('trace.gif')
OW, OH = 1200, 675            # GIF の大きさ
BAND = 92                     # 上の帯の高さ
FPS = 10
FONT = ImageFont.truetype('/System/Library/Fonts/ヒラギノ角ゴシック W6.ttc', 30)
FONT_S = ImageFont.truetype('/System/Library/Fonts/ヒラギノ角ゴシック W6.ttc', 22)
RED = (230, 30, 40)
NAVY = (29, 53, 87)

d = json.loads((H / 'marks.json').read_text(encoding='utf-8'))
frames, DPR = d['frames'], d['dpr']
ts = [f['t'] for f in frames]
t0 = ts[0]
M = {m['scene']: m for m in d['marks']}
rel = lambda t: t - t0

PANEL = (450, 50, 990)        # 右のパネルの切り出し（CSS の x・y・幅。高さは 16:9 から。実行開始のボタンまで入る）
CANVAS = (20, 150, 700)       # 図の 2段め（ループの段）の切り出し


def crop_of(c):
    x, y, w = c
    h = w * (OH - BAND) / OW
    return x, y, w, h


def to_out(c, bx):
    """CSS の箱を、切り出したあとの GIF の座標に直す。"""
    x, y, w, h = crop_of(c)
    s = OW / w
    return ((bx['x'] - x) * s, (bx['y'] - y) * s + BAND, bx['w'] * s, bx['h'] * s)


def ellipse(dr, cx, cy, rx, ry):
    for k in range(5):
        dr.ellipse((cx - rx - k, cy - ry - k, cx + rx + k, cy + ry + k), outline=RED)


def arrow(dr, x1, y1, x2, y2):
    dr.line((x1, y1, x2, y2), fill=RED, width=7)
    import math
    a = math.atan2(y2 - y1, x2 - x1)
    for s in (-0.5, 0.5):
        dr.line((x2, y2, x2 - 30 * math.cos(a + s), y2 - 30 * math.sin(a + s)), fill=RED, width=7)


# 場面: (始め, 終わり, 速さ, 切り出し, 説明, 小さい説明, 印を描く関数)
form, run, res, trc = M['form'], M['running'], M['result'], M['trace']
tRun, tDone = rel(d['tRun']), rel(d['tDone'])


def pick(boxes, xmin=-1e9, xmax=1e9):
    """同じ字が図とパネルの両方に当たるので、x の範囲で 1つ選ぶ（パネルは x が 1040 より右）。"""
    return [b for b in boxes if xmin <= b['x'] <= xmax][0]


def mark_form(dr):
    x, y, w, h = to_out(PANEL, pick(form['boxes']['input']))
    ellipse(dr, x + w / 2, y + h / 2, w / 2 + 22, h / 2 + 16)
    x2, y2, w2, h2 = to_out(PANEL, pick(form['boxes']['start']))
    ellipse(dr, x2 + w2 / 2, y2 + h2 / 2, w2 / 2 + 18, h2 / 2 + 14)
    arrow(dr, x2 - 170, y2 + h2 / 2, x2 - 30, y2 + h2 / 2)


def mark_run(dr):
    bx = dict(pick(run['boxes']['write'], 0, 1040))
    bx.update(x=bx['x'] - 30, y=bx['y'] - 14, w=180, h=70)      # 字の箱から、ノードの箱へ広げる
    x, y, w, h = to_out(CANVAS, bx)
    ellipse(dr, x + w / 2, y + h / 2, w / 2 + 30, h / 2 + 26)
    arrow(dr, x + w + 170, y - 110, x + w + 20, y - 6)


def mark_res(dr):
    x, y, w, h = to_out(PANEL, pick(res['boxes']['text'], 1040))
    ellipse(dr, x + w / 2, y + h / 2 + 40, w / 2 + 26, h / 2 + 80)
    tx, ty, tw, th = to_out(PANEL, pick(res['boxes']['tab'], 1040))
    arrow(dr, tx - 150, ty + th / 2, tx - 14, ty + th / 2)


def mark_trc(dr):
    row = [b for b in trc['boxes']['loop'] if b['x'] > 1040 and b['w'] > 100][0]
    sec = trc['boxes']['sec'][0]
    bx = {'x': row['x'] - 40, 'y': row['y'] - 6, 'w': sec['x'] + sec['w'] - row['x'] + 60, 'h': row['h'] + 12}
    x, y, w, h = to_out(PANEL, bx)
    ellipse(dr, x + w / 2, y + h / 2, w / 2 + 20, h / 2 + 16)
    arrow(dr, x - 190, y + h / 2 + 60, x - 30, y + h / 2 + 8)


SCENES = [
    (rel(form['t']) - 5.0, tRun + 0.3, 1.6, PANEL, '① 日本語の文を入れて「実行開始」', '場面・敬意・訳すモデル（Qwen3.6）も選ぶ', mark_form),
    (tRun + 0.3, tDone - 0.15, 1.0, CANVAS, '② ノードが左から順に実行される', '緑のチェック＝終わった　青い枠＝実行中（いまはローカル LLM が訳を書いている）', mark_run),
    (rel(res['t']) - 0.6, rel(res['t']) + 3.4, 1.0, PANEL, '③「結果」タブに、訳と合否', 'km＝訳　true＝答え合わせに合格　2＝書かせた回数', mark_res),
    (rel(trc['t']) - 0.8, rel(trc['t']) + 4.6, 1.0, PANEL, '④「実行追跡」タブに、ノードごとの時間', 'LLM のループが 5.7秒（5.663 s）。ほかのノードはミリ秒', mark_trc),
]


def frame_at(t):
    i = max(0, min(bisect.bisect_right(ts, t + t0) - 1, len(frames) - 1))
    return H / frames[i]['name']


def render(path, crop, title, sub, marker):
    im = Image.open(path).convert('RGB')
    x, y, w, h = crop_of(crop)
    im = im.crop((int(x * DPR), int(y * DPR), int((x + w) * DPR), int((y + h) * DPR))).resize((OW, OH - BAND), Image.LANCZOS)
    out = Image.new('RGB', (OW, OH), 'white')
    out.paste(im, (0, BAND))
    dr = ImageDraw.Draw(out)
    dr.rectangle((0, 0, OW, BAND), fill=NAVY)
    dr.text((24, 12), title, font=FONT, fill='white')
    dr.text((26, 54), sub, font=FONT_S, fill=(220, 232, 240))
    marker(dr)
    return out


tmp = Path(tempfile.mkdtemp())
n = 0
for a, b, speed, crop, title, sub, marker in SCENES:
    k = 0
    while True:
        t = a + k * speed / FPS
        if t > b:
            break
        render(frame_at(t), crop, title, sub, marker).save(tmp / f'o{n:05d}.png')
        n += 1
        k += 1
    for _ in range(int(FPS * 0.8)):                # 場面の終わりで少し止める
        render(frame_at(b), crop, title, sub, marker).save(tmp / f'o{n:05d}.png')
        n += 1
print('コマ', n, '秒', n / FPS)
pal = tmp / 'pal.png'
subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-framerate', str(FPS), '-i', str(tmp / 'o%05d.png'),
                '-vf', 'palettegen=max_colors=128:stats_mode=diff', str(pal)], check=True)
subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-framerate', str(FPS), '-i', str(tmp / 'o%05d.png'), '-i', str(pal),
                '-lavfi', 'paletteuse=dither=none:diff_mode=rectangle', '-loop', '0', str(OUT)], check=True)
for i in (0, n // 4, n // 2, 2 * n // 3, 3 * n // 4):
    shutil.copy(tmp / f'o{i:05d}.png', OUT.with_name(f'{OUT.stem}_見本{i}.png'))
shutil.rmtree(tmp)
print('書いた', OUT, round(OUT.stat().st_size / 1e6, 2), 'MB')
