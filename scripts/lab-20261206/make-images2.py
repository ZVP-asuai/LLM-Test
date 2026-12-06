#!/usr/bin/env python3
# make-images2.py — доп. изображения для Vision suite (ТЗ §9): сложная техпанель + фото.
# В контейнере CT128: python3 make-images2.py /root/lab-20261206/images
# gauge-panel.png рисуется PIL; photo.jpg скачивается с picsum.photos (реальное фото).
import sys, os, urllib.request

def main(outdir):
    os.makedirs(outdir, exist_ok=True)
    from PIL import Image, ImageDraw, ImageFont
    im = Image.new("RGB", (900, 560), (245, 245, 240))
    d = ImageDraw.Draw(im)
    try:
        f = ImageFont.load_default(size=28)
        fb = ImageFont.load_default(size=20)
    except TypeError:
        f = fb = ImageFont.load_default()
    d.rectangle([20, 20, 880, 80], outline=(0, 0, 0), width=3)
    d.text((40, 40), "ПУЛЬТ ДИСПЕТЧЕРА N-3", font=f, fill=(0, 0, 0))
    rows = [("Температура трансформатора", "57 °C"), ("Ток фазы A", "12.4 А"),
            ("Напряжение шины", "398 В"), ("Статус", "АВТО")]
    y = 120
    for label, val in rows:
        d.text((40, y), label + ":", font=fb, fill=(30, 30, 30))
        d.text((560, y), val, font=fb, fill=(0, 60, 140))
        y += 60
    # красный треугольник аварийной сигнализации справа внизу
    d.polygon([(760, 420), (820, 420), (790, 360)], fill=(210, 30, 30))
    d.text((780, 435), "!", font=fb, fill=(210, 30, 30))
    d.text((40, 430), "Частота: 49.98 Гц", font=fb, fill=(30, 30, 30))
    d.text((40, 470), "Сигналов за сутки: 17", font=fb, fill=(30, 30, 30))
    im.save(f"{outdir}/gauge-panel.png")
    photo = f"{outdir}/photo.jpg"
    if not os.path.exists(photo):
        urllib.request.urlretrieve("https://picsum.photos/seed/ct128/900/640", photo)
    print("images ready:", os.listdir(outdir))

if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "images")
