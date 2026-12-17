"""Iteration 2 export, step 7: comparison sheets of the round trip. Left: the review render of the same camera (Blender,
Freestyle lines, ship_i2.blend); right: i2_preview.py's render of the exported FBX files with the baked textures and the
Unreal material's outline (no Freestyle). Downscaled to 960 px wide tiles.

  python3 i2_sheet.py [--out DIR] [--renders DIR] [--review DIR]
"""
import argparse
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from i2_paths import OUT, WORK  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument('--out', default=os.path.join(OUT, 'sheets'))
ap.add_argument('--renders', default=os.path.join(OUT, 'renders'))
ap.add_argument('--review', default=os.path.join(WORK, 'ship2', 'renders'))
A = ap.parse_args()
os.makedirs(A.out, exist_ok=True)
FONT = '/usr/share/fonts/truetype/dejavu/DejaVuSans%s.ttf'
F = ImageFont.truetype(FONT % '-Bold', 26)
F2 = ImageFont.truetype(FONT % '', 20)
HEADS = ('Blender review render (approved look)', 'Unreal files: baked line textures + material outline')
SHEETS = {'sheet_unreal_whole.jpg': [('side', 'side'), ('q34', 'three-quarter'), ('q34_belly', 'belly'), ('bow_low', 'bow, low')],
          'sheet_unreal_closeups.jpg': [('close_flank', 'flank'), ('close_pod', 'gun pod'), ('gantry_side', 'gantry'),
                                        ('fan_close', 'fan')]}
W, BG, GAP, TOP = 960, (236, 238, 242), 12, 56


def fit(p, w):
    im = Image.open(p).convert('RGB')
    return im.resize((w, round(im.size[1] * w / im.size[0])), Image.LANCZOS)


for name, rows in SHEETS.items():
    tiles = [(fit(os.path.join(A.review, '%s_after_final.jpg' % s), W), fit(os.path.join(A.renders, '%s_baked.jpg' % s), W), lab)
             for s, lab in rows]
    H = TOP + sum(max(a.size[1], b.size[1]) + 8 for a, b, _ in tiles)
    S = Image.new('RGB', (2 * W + GAP, H), BG)
    d = ImageDraw.Draw(S)
    for c, h in enumerate(HEADS):
        d.text((c * (W + GAP) + 14, 14), h, fill=(20, 24, 34), font=F)
    y = TOP
    for a, b, lab in tiles:
        for c, im in enumerate((a, b)):
            x = c * (W + GAP)
            S.paste(im, (x, y))
            tw = d.textlength(lab, font=F2)
            d.rectangle([x + 8, y + 8, x + 24 + tw, y + 40], fill=(20, 24, 34))
            d.text((x + 16, y + 12), lab, fill=(255, 255, 255), font=F2)
        y += max(a.size[1], b.size[1]) + 8
    p = os.path.join(A.out, name)
    S.save(p, quality=88)
    print(p, S.size)
