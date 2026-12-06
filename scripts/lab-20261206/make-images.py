#!/usr/bin/env python3
# make-images.py — детерминированные тестовые изображения (нужен Pillow).
import sys, os
from PIL import Image, ImageDraw, ImageFont
outdir = sys.argv[1] if len(sys.argv) > 1 else "images"
os.makedirs(outdir, exist_ok=True)
def font(sz, bold=False):
    for p in (f"/usr/share/fonts/truetype/dejavu/DejaVuSans{'-Bold' if bold else ''}.ttf",):
        if os.path.exists(p):
            return ImageFont.truetype(p, sz)
    try:
        return ImageFont.load_default(size=sz)
    except TypeError:
        return ImageFont.load_default()
# 1) OCR-карточка
im = Image.new("RGB", (1200, 700), "white")
d = ImageDraw.Draw(im)
d.text((60, 90), "Щит 6кВ, ячейка 14", font=font(64, True), fill="black")
d.text((60, 220), "Проверка 06.12.2026", font=font(52), fill="black")
d.rectangle((50, 40, 1150, 640), outline="black", width=4)
d.text((60, 520), "Отделение ввода — работ", font=font(36), fill=(40, 40, 40))
im.save(f"{outdir}/card-ocr.png")
# 2) Техсхема: три блока и стрелки
im = Image.new("RGB", (1400, 500), "white")
d = ImageDraw.Draw(im)
labels = ["Трансформатор", "Шина 0,4 кВ", "Частотник"]
xs = [80, 560, 1040]
for x, lab in zip(xs, labels):
    d.rectangle((x, 180, x + 280, 300), outline="black", width=4)
    f = font(34)
    bb = d.textbbox((0, 0), lab, font=f)
    d.text((x + (280 - (bb[2] - bb[0])) // 2, 225), lab, font=f, fill="black")
for x1, x2 in ((360, 560), (840, 1040)):
    d.line((x1, 240, x2 - 20, 240), fill="black", width=5)
    d.polygon([(x2 - 20, 226), (x2, 240), (x2 - 20, 254)], fill="black")
d.text((60, 60), "Схема питания", font=font(44, True), fill="black")
im.save(f"{outdir}/diagram.png")
print("images done:", os.listdir(outdir))
