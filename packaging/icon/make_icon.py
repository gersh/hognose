"""Draws the app icon (a hog's nose, simply) and writes icon.png (1024px), hognose.ico for
Windows and, for macOS's iconutil, an iconset. python3 packaging/icon/make_icon.py OUT_DIR"""
import os, sys
from PIL import Image, ImageDraw

def draw(n):
    s = 4  # supersampled
    N = n * s
    im = Image.new('RGBA', (N, N), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    m = N * 0.06
    d.rounded_rectangle([m, m, N - m, N - m], radius=N * 0.22, fill=(46, 64, 92, 255))
    # the snout
    cx, cy, rx, ry = N / 2, N * 0.52, N * 0.34, N * 0.27
    d.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=(240, 160, 170, 255), outline=(200, 110, 125, 255), width=int(N * 0.025))
    # nostrils
    for dx in (-1, 1):
        nx = cx + dx * rx * 0.42
        d.ellipse([nx - N * 0.07, cy - N * 0.11, nx + N * 0.07, cy + N * 0.11], fill=(120, 50, 65, 255))
    return im.resize((n, n), Image.LANCZOS)

out = sys.argv[1]
os.makedirs(out, exist_ok=True)
big = draw(1024)
big.save(os.path.join(out, 'icon.png'))
draw(256).save(os.path.join(out, 'hognose.ico'), sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
iconset = os.path.join(out, 'hognose.iconset')
os.makedirs(iconset, exist_ok=True)
for size in (16, 32, 128, 256, 512):
    draw(size).save(os.path.join(iconset, f'icon_{size}x{size}.png'))
    draw(size * 2).save(os.path.join(iconset, f'icon_{size}x{size}@2x.png'))
print(out)
