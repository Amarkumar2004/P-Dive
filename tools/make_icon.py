"""Draw the P-Dive icon and the cover picture of the README. Run it again only after changing the drawing.

Writes desktop/p-dive.ico (window, exe and setup), docs/images/icon.png and docs/images/cover.png.
usage: .venv/Scripts/python.exe tools/make_icon.py
"""
import os
from pathlib import Path
import sys

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from desktop.pets import picture  # noqa: E402

N = 2048
CURSOR = ((0, 0), (0, 98), (24, 76), (42, 112), (60, 103), (42, 68), (74, 68))


def fade(top, bottom, size=(N, N)):
    line = Image.new("L", (1, size[1]))
    line.putdata([round(top + (bottom-top)*y/size[1]) for y in range(size[1])])
    return line.resize(size)


def cursor(x, y, scale, rim):
    points = [(x + (a-31)*scale, y + (b-55)*scale) for a, b in CURSOR]
    mask = Image.new("L", (N, N))
    draw = ImageDraw.Draw(mask)
    draw.polygon(points, fill=255)
    draw.line([*points, *points[:2]], fill=255, width=rim*2)
    for a, b in points:
        draw.ellipse((a-rim, b-rim, a+rim, b+rim), fill=255)
    return mask


def icon(small=False):
    """A white P with the mouse pointer in it, on black. Small sizes get thicker lines and no margin."""
    edge, corner = (16, 440) if small else (72, 440)
    plate = Image.new("L", (N, N))
    ImageDraw.Draw(plate).rounded_rectangle((edge, edge, N-edge, N-edge), corner, fill=255)
    grey = fade(56, 10)
    image = Image.merge("RGBA", (grey, grey, grey, plate))
    if not small:
        rim = Image.new("L", (N, N))
        ImageDraw.Draw(rim).rounded_rectangle((edge, edge, N-edge, N-edge), corner, outline=255, width=12)
        image.paste(Image.new("RGBA", (N, N), "white"), (0, 0), ImageChops.multiply(rim, fade(90, 0)))
    letter = Image.new("L", (N, N))
    draw = ImageDraw.Draw(letter)
    left, top, size, thick, foot = (430, 260, 1240, 235, 1800) if small else (520, 370, 1080, 190, 1700)
    draw.rounded_rectangle((left, top, left+size, top+size), size//2, fill=255)
    draw.rounded_rectangle((left, top, left+size//2, top+size//2), 90, fill=255, corners=(True, False, False, False))
    draw.rounded_rectangle((left, top, left+thick, foot), 90, fill=255)
    draw.ellipse((left+thick, top+thick, left+size-thick, top+size-thick), fill=0)
    middle = (left + size//2, top + size//2)
    letter = ImageChops.lighter(letter, cursor(*middle, *((4.6, 30) if small else (3.9, 22))))
    shade = ImageChops.offset(letter, 0, 26).filter(ImageFilter.GaussianBlur(40)).point(lambda v: v//2)
    image.paste(Image.new("RGBA", (N, N), "black"), (0, 0), ImageChops.multiply(shade, plate))
    image.paste(Image.new("RGBA", (N, N), "white"), (0, 0), letter)
    return image


def cover(mark):
    """1280 x 640, the size GitHub uses when somebody shares the link."""
    w, h = 2560, 1280
    grey = fade(44, 8, (w, h))
    image = Image.merge("RGB", (grey, grey, grey))
    fonts = Path(os.environ["WINDIR"])/"Fonts"
    draw = ImageDraw.Draw(image)
    logo = mark.resize((330, 330), Image.Resampling.LANCZOS)
    image.paste(logo, (148, 200), logo)
    draw.text((160, 560), "P-Dive", font=ImageFont.truetype(str(fonts/"segoeuib.ttf"), 190), fill="white")
    text = ImageFont.truetype(str(fonts/"segoeui.ttf"), 62)
    for n, line in enumerate(("Say or type what you want.", "It does it on your Windows PC.")):
        draw.text((168, 830 + n*84), line, font=text, fill="#d6d6da")
    draw.text((168, 1040), "Free  ·  Any language  ·  Your own API key", font=ImageFont.truetype(str(fonts/"segoeui.ttf"), 44), fill="#8e8e96")
    shots = Image.open(ROOT/"docs/images/p-dive.png").convert("RGB")
    for (left, x, y) in ((1372, 1770, 230), (40, 1210, 110)):           # settings behind, start page in front
        shot = shots.crop((left, 40, left+626, 940)).resize((690, 992), Image.Resampling.LANCZOS)
        mask = Image.new("L", (690*2, 992*2))
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, 690*2-1, 992*2-1), 60, fill=255)
        mask = mask.resize((690, 992), Image.Resampling.LANCZOS)
        shade = Image.new("L", (w, h))
        shade.paste(mask, (x, y+24))
        image.paste("black", (0, 0), shade.filter(ImageFilter.GaussianBlur(50)).point(lambda v: v*7//10))
        image.paste(shot, (x, y), mask)
    for kind, x, coat, wear in (("puppy", 1020, 0, "none"), ("fox", 1420, 4, "phones"), ("panda", 1800, 0, "glasses")):
        pet = picture(kind, "idle", 8, 420, 0, coat, wear)
        image.paste(pet, (x, 850), pet)
    return image.resize((w//2, h//2), Image.Resampling.LANCZOS)


def main():
    large, small = icon(), icon(small=True)
    sizes = {n: (small if n <= 48 else large).resize((n, n), Image.Resampling.LANCZOS) for n in (16, 20, 24, 32, 40, 48, 64, 128, 256)}
    sizes[256].save(ROOT/"desktop/p-dive.ico", sizes=[(n, n) for n in sizes], append_images=[i for n, i in sizes.items() if n != 256])
    large.resize((512, 512), Image.Resampling.LANCZOS).save(ROOT/"docs/images/icon.png", optimize=True)
    cover(large).save(ROOT/"docs/images/cover.png", optimize=True)


if __name__ == "__main__":
    main()
