"""whole-ship before / after sheets for iteration 2"""
from PIL import Image, ImageDraw, ImageFont
import os, sys
R = WORK + '/ship2/renders/'
OUT = sys.argv[1] if len(sys.argv) > 1 else '/mnt/project-files/AirshipKit2/whole/'
TAG = sys.argv[2] if len(sys.argv) > 2 else 'final'
os.makedirs(OUT, exist_ok=True)
F = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', 26)
F2 = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 20)


def tile(p, W, H):
    im = Image.open(p).convert('RGB')
    r = min(W / im.size[0], H / im.size[1])
    im = im.resize((int(im.size[0] * r), int(im.size[1] * r)), Image.LANCZOS)
    t = Image.new('RGB', (W, H), (205, 212, 224))
    t.paste(im, ((W - im.size[0]) // 2, (H - im.size[1]) // 2))
    return t


def sheet(rows, heads, path, W=960, H=540, labels=None):
    top = 56
    ncol = len(heads)
    S = Image.new('RGB', (ncol * W + (ncol - 1) * 12, top + len(rows) * (H + 8)), (236, 238, 242))
    d = ImageDraw.Draw(S)
    for c, h in enumerate(heads):
        d.text((c * (W + 12) + 14, 14), h, fill=(20, 24, 34), font=F)
    for r, row in enumerate(rows):
        for c, p in enumerate(row):
            if p is None:
                continue
            S.paste(tile(p, W, H), (c * (W + 12), top + r * (H + 8)))
            if labels:
                lab = labels[r] if isinstance(labels[r], str) else labels[r][c]
                tw = d.textlength(lab, font=F2)
                d.rectangle([c * (W + 12) + 8, top + r * (H + 8) + 8, c * (W + 12) + 24 + tw, top + r * (H + 8) + 40],
                            fill=(20, 24, 34))
                d.text((c * (W + 12) + 16, top + r * (H + 8) + 12), lab, fill=(255, 255, 255), font=F2)
    S.save(path, quality=88)
    print(path, S.size)


BA = ['side', 'side_stbd', 'q34', 'q34_belly', 'q34_bow', 'stern_q34']
sheet([(R + f'{s}_before_{TAG}.jpg', R + f'{s}_after_{TAG}.jpg') for s in BA],
      ['Round 3 (now)', 'Iteration 2: jetpack detail kit, yellow and rust'], OUT + 'sheet_whole_before_after.jpg',
      W=960, H=470, labels=BA)
CL = [('close_flank', 'close_pod'), ('q34_stbd', 'q34_belly_aft'), ('bow_low', 'gantry_side'), ('transom', 'fan_close')]
sheet([(R + f'{a}_after_{TAG}.jpg', R + f'{b}_after_{TAG}.jpg') for a, b in CL], ['Iteration 2: closer views', ''],
      OUT + 'sheet_whole_closeups.jpg', labels=[list(p) for p in CL])
