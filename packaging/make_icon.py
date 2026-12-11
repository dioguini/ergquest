"""Gera packaging/ergquest.ico (o ícone do jogo): um círculo laranja com uma roda e um raio.

Só é preciso correr se se quiser mudar o ícone: `python packaging/make_icon.py` (precisa do Pillow).
"""
from pathlib import Path

from PIL import Image, ImageDraw

S = 256
img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
d.ellipse((8, 8, S - 8, S - 8), fill=(13, 21, 32, 255), outline=(255, 181, 71, 255), width=14)
# roda
c, r = S // 2, 70
d.ellipse((c - r, c - r, c + r, c + r), outline=(55, 214, 255, 255), width=12)
for k in range(6):
    import math
    a = math.pi * k / 3
    d.line((c, c, c + r * math.cos(a), c + r * math.sin(a)), fill=(55, 214, 255, 255), width=6)
# seta de subida (o declive)
d.polygon([(52, 196), (204, 92), (204, 196)], fill=(255, 181, 71, 230))
img.save(Path(__file__).with_name("ergquest.ico"), sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
