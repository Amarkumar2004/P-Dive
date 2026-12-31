"""Draw the film of the README: 60 seconds about P-Dive, with the same pets as in the program. It is an animation, not a recording.

Writes docs/images/demo.mp4 (all of it, no sound), docs/images/demo.gif (the same, for the README) and docs/images/pets.png.
usage: .venv/Scripts/python.exe tools/make_demo.py            everything
       .venv/Scripts/python.exe tools/make_demo.py 12.5 out.png     only the picture at that second
       .venv/Scripts/python.exe tools/make_demo.py gif              only the GIF
"""
from functools import lru_cache
import math
from multiprocessing import Pool
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from desktop.pets import COATS, MOVES, PETS, WEARS, picture  # noqa: E402

OUT = ROOT/"docs/images"
W, H, FPS, LONG = 1280, 720, 30, 60
INK, SNOW, MUTED, LINE = "#141414", "#fafafa", "#7b7b82", "#dcdce0"
FLOOR = 672                                     # the upper edge of the drawn taskbar


@lru_cache(None)
def font(size, bold=False):
    return ImageFont.truetype(str(Path(os.environ["WINDIR"])/"Fonts"/("segoeuib.ttf" if bold else "segoeui.ttf")), size)


def ease(x):
    x = min(1, max(0, x))
    return 1 - (1-x)**3


def hop(x):
    """From 1 (up) to 0 (on the ground), with one small bounce."""
    if x <= 0:
        return 1.0
    return 1 - (x/.55)**2 if x < .55 else .12*math.sin(math.pi*(x-.55)/.45) if x < 1 else 0.0


@lru_cache(None)
def shade(top, bottom):
    line = Image.new("RGB", (1, H))
    a, b = (tuple(int(c[i:i+2], 16) for i in (1, 3, 5)) for c in (top, bottom))
    line.putdata([tuple(round(p + (q-p)*y/H) for p, q in zip(a, b)) for y in range(H)])
    return line.resize((W, H))


def text(image, at, words, size, color, bold=False, anchor="mm", part=1.0):
    """part: how much of it can be seen, for fading in."""
    if part >= 1:
        ImageDraw.Draw(image).text(at, words, font=font(size, bold), fill=color, anchor=anchor)
    elif part > 0:
        layer = Image.new("L", image.size)
        ImageDraw.Draw(layer).text(at, words, font=font(size, bold), fill=round(255*part), anchor=anchor)
        image.paste(color, (0, 0), layer)


@lru_cache(300)
def plate(w, h, r, fill, edge, tail):
    """A rounded box with a soft shadow. tail: where the point of a speech bubble is, or None."""
    big = Image.new("RGBA", ((w+40)*2, (h+50)*2))
    for n in range(8, 0, -1):
        layer = Image.new("RGBA", big.size)
        ImageDraw.Draw(layer).rounded_rectangle(((20-n)*2, (24-n)*2, (20+w+n)*2, (24+h+n)*2), (r+n)*2, fill=(0, 0, 0, 5))
        big.alpha_composite(layer)
    draw = ImageDraw.Draw(big)
    draw.rounded_rectangle((40, 40, (20+w)*2, (20+h)*2), r*2, fill=fill, outline=edge, width=2 if edge else 0)
    if tail is not None:
        draw.polygon([((20+tail-11)*2, (20+h)*2-3), ((20+tail+11)*2, (20+h)*2-3), ((20+tail)*2, (20+h+13)*2)], fill=fill)
    return big.resize((w+40, h+50), Image.Resampling.LANCZOS)


def box(image, x, y, w, h, r=18, fill="#ffffff", edge=None, tail=None):
    made = plate(int(w), int(h), r, fill, edge, tail)
    image.paste(made, (int(x)-20, int(y)-20), made)


def pet(image, kind, state, t, x, ground, side, level=0, coat=0, wear="none", up=0.0):
    """Its feet stand on ground. up: pixels above it."""
    count, pause = MOVES[state]
    made = picture(kind, state, int(t*1000/pause) % count, side, level, coat, wear)
    image.paste(made, (round(x - side/2), round(ground - side*.985 - up)), made)


@lru_cache(None)
def mark(side):
    return Image.open(OUT/"icon.png").convert("RGBA").resize((side, side), Image.Resampling.LANCZOS)


# The scenes. t counts from the start of each.

def opening(t):
    image = shade("#2c2c2c", "#080808").copy()
    size = max(2, round(150*ease(t/.7)))
    image.paste(mark(size), (W//2 - size//2, 150 - size//2), mark(size))
    text(image, (W//2, 290), "P-Dive", 92, "#ffffff", True, part=ease((t-.4)/.6))
    text(image, (W//2, 372), "Say or type what you want. It does it on your Windows PC.", 31, "#d6d6da", part=ease((t-1)/.7))
    for n, kind in enumerate(PETS):
        age = t - 1.6 - n*.28
        if age > 0:
            up = hop(age/.7)*420
            pet(image, kind, "held" if up > 60 else "happy" if age < 2 else "idle", t + n*.4, 190 + n*180, 660, 190, up=up)
    return image


def choosing(t):
    image = shade("#ffffff", "#eceef2").copy()
    text(image, (W//2, 92), "Choose your pet", 58, INK, True, part=ease(t/.5))
    text(image, (W//2, 156), "6 animals, 5 colours each, with glasses, cap, headphones, bow, crown or flower", 27, MUTED, part=ease((t-.4)/.6))
    things = list(WEARS)
    for n, kind in enumerate(PETS):
        x, y = 260 + n % 3*380, 420 + n//3*240
        turn = max(0, int((t - 1.4 - n*.12)/1.35))
        fresh = t - 1.4 - n*.12 - turn*1.35
        box(image, x-160, y-212, 320, 222, 26, edge=LINE)
        pet(image, kind, "happy" if 0 < fresh < .5 and turn else "idle", t + n*.5, x, y-6, 200, coat=turn % 5, wear=things[(turn + n*(turn > 0)) % 7])
    return image


def teaching(t):
    image = shade("#ffffff", "#eceef2").copy()
    text(image, (W//2, 88), "Give it a name and say it five times", 52, INK, True, part=ease(t/.5))
    begin, every = 1.2, 1.55
    n = math.floor((t - begin)/every)
    age = t - begin - n*every
    said = min(5, max(0, n + (age >= .75)))
    speaking = 0 <= n < 5 and age < .75
    state = "happy" if said == 5 or 0 <= n < 5 and .75 <= age < 1.2 else "listen" if t > .8 else "idle"
    pet(image, "puppy", state, t, W//2, 540, 350, level=2 if speaking else 0)
    if speaking:
        side = -1 if n % 2 == 0 else 1
        x, y = W//2 + side*380 - 125, 250 + n % 3*42 - round(12*ease(age/.2))
        box(image, x, y, 250, 70, 34, INK)
        text(image, (x+125, y+34), "\"Hey Cherry\"", 30, "#ffffff", True)
    draw = ImageDraw.Draw(image)
    for k in range(5):
        x, full = W//2 + (k-2)*64, k < said
        draw.ellipse((x-20, 572, x+20, 612), fill=INK if full else SNOW, outline=INK if full else "#b9b9bf", width=2)
        if full:
            draw.line([(x-8, 592), (x-2, 599), (x+9, 585)], fill="#ffffff", width=4, joint="curve")
        else:
            text(image, (x, 591), str(k+1), 19, MUTED, True)
    text(image, (W//2, 662), "Compared on your PC only. No recording is kept.", 25, MUTED, part=ease((t-1)/.6))
    return image


NOTE = "Shopping list\nMilk\nBread\nApples\nTea"


@lru_cache(None)
def desk():
    image = shade("#c9d6e6", "#eef1f6").copy()
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, FLOOR, W, H), fill="#f3f4f7")
    draw.line((0, FLOOR, W, FLOOR), fill="#d6d9e0")
    for n, color in enumerate(("#4a4d57", "#8a8e9a", "#b1b5c0", "#6a6e7a")):
        draw.rounded_rectangle((W//2 - 92 + n*48, FLOOR+8, W//2 - 60 + n*48, FLOOR+40), 8, fill=color)
    text(image, (W-24, FLOOR+24), "10:30", 17, "#4a4d57", anchor="rm")
    text(image, (24, FLOOR+24), "Animation. The real speed depends on your AI service.", 15, "#6d717d", anchor="lm")
    return image


def spoken(image, words, part=1.0):
    """What the user says, as a black bubble."""
    shown = words[:max(1, round(len(words)*min(1, part)))]
    wide = int(font(27).getlength(words)) + 56
    box(image, 40, 34, wide + 60, 62, 30, INK)
    text(image, (68, 64), "You", 19, "#a9a9b2", True, "lm")
    text(image, (116, 64), shown, 27, "#ffffff", anchor="lm")


def bubble(image, words, x=1120, buttons=False):
    wide = max(int(font(23).getlength(words)) + 56, 190)
    left, high = min(x - wide//2, W - 24 - wide), 118 if buttons else 62
    top = FLOOR - 214 - high
    box(image, left, top, wide, high, 28, SNOW, LINE, tail=x-left)
    text(image, (left+28, top+31), words, 23, INK, anchor="lm")
    if buttons:
        box(image, left+26, top+58, 84, 42, 20, INK)
        text(image, (left+68, top+78), "Yes", 20, "#ffffff", True)
        box(image, left+122, top+58, 76, 42, 20, "#ffffff", LINE)
        text(image, (left+160, top+78), "No", 20, INK, True)


def pointer(image, x, y):
    """P-Dive's own pointer, as in engines/overlay."""
    draw = ImageDraw.Draw(image)
    shape = [(x + a*1.25, y + b*1.25) for a, b in ((3, 3), (3, 25), (9, 20), (14, 30), (18, 28), (13, 18), (21, 18))]
    draw.polygon(shape, fill=INK)
    draw.line([*shape, *shape[:2]], fill="#ffffff", width=2)
    draw.rectangle((x+30, y+26, x+94, y+48), fill=INK)
    text(image, (x+62, y+36), "P-Dive", 14, "#ffffff", True)


def notepad(image, letters, grown=1.0):
    w, h = round(560*(.9 + .1*grown)), round(400*(.9 + .1*grown))
    x, y = 420 - w//2, 360 - h//2
    box(image, x, y, w, h, 12, "#ffffff", LINE)
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((x+1, y+1, x+w-1, y+44), 11, fill="#eef0f4", corners=(True, True, False, False))
    text(image, (x+18, y+23), "Notepad", 17, INK, anchor="lm")
    for n, sign in enumerate(("\u2013", "\u25a1", "\u00d7")):
        text(image, (x + w - 104 + n*38, y+22), sign, 20, "#4a4d57")
    for n, line in enumerate(NOTE[:letters].split("\n")):
        text(image, (x+30, y + 82 + n*50), line, 29 if n else 32, INK, not n, "lm")


def between(a, b, part):
    part = ease(part)
    return a[0] + (b[0]-a[0])*part, a[1] + (b[1]-a[1])*part


def working(t):
    """The pet lands, hears an order, does it and says so."""
    image = desk().copy()
    if t >= 11:
        notepad(image, int(max(0, t-13)*9), ease((t-11)/.3))
    up = hop(t/.8)*500
    level = 2 if int(t*7) % 3 else 1
    state = ("held" if up > 60 else "idle" if t < 2.8 else "happy" if 3.6 < t < 4.1 else "listen" if t < 7.6 else "think" if t < 9.4
             else "work" if t < 18 else "happy" if t < 21 else "idle")
    pet(image, "puppy", state, t, 1120, FLOOR+4, 205, level, up=up)
    if 1 < t < 2.8:
        bubble(image, "I am Cherry.")
    if 2.8 <= t < 4.4:
        spoken(image, "Hey Cherry", (t-2.8)/.5)
    elif 4.4 <= t < 20:
        spoken(image, "Open Notepad and write a shopping list", (t-4.4)/2.4)
    if 9.4 <= t < 12:
        bubble(image, "Open Notepad")
    elif 12 <= t < 18:
        bubble(image, "Type the shopping list")
    elif 18.2 <= t < 21.4:
        bubble(image, "Done. The list is in Notepad.")
    if 9.6 <= t < 18:
        start, icon, page = (1000, 420), (W//2 - 78, FLOOR+16), (300, 250)
        pointer(image, *(between(start, icon, (t-9.6)/1.1) if t < 11.6 else between(icon, page, (t-11.6)/.9)))
    return image


def asking(t):
    image = desk().copy()
    spoken(image, "Delete old-photos.zip", t/.9)
    box(image, 200, 200, 470, 300, 14, "#ffffff", LINE)
    draw = ImageDraw.Draw(image)
    for n, name in enumerate(("holiday.jpg", "letter.docx", "old-photos.zip", "music")):
        y = 228 + n*64
        if n == 2 and t > 1.6:
            draw.rounded_rectangle((214, y-8, 656, y+46), 10, fill="#e7e8ed")
        draw.rounded_rectangle((230, y, 262, y+36), 6, fill="#aeb3c0")
        text(image, (282, y+18), name, 23, INK, anchor="lm")
    pet(image, "puppy", "listen" if t < 1.2 else "ask", t, 1120, FLOOR+4, 205, 1)
    if t > 1.5:
        bubble(image, "Shall I move old-photos.zip to the Recycle Bin?", buttons=True)
        text(image, (436, 572), "It asks before risky steps", 34, INK, True, part=ease((t-2)/.6))
    return image


def ending(t):
    image = shade("#2c2c2c", "#080808").copy()
    image.paste(mark(110), (W//2 - 55, 60), mark(110))
    text(image, (W//2, 232), "P-Dive", 74, "#ffffff", True)
    text(image, (W//2, 306), "Free   \u00b7   Any language   \u00b7   Your own API key", 29, "#d6d6da", part=ease((t-.3)/.6))
    text(image, (W//2, 366), "github.com/Amarkumar2004/P-Dive", 31, "#ffffff", True, part=ease((t-.8)/.6))
    for n, kind in enumerate(PETS):
        pet(image, kind, "happy", t + n*.13, 190 + n*180, 660, 190, coat=(n*2 + 1) % 5, wear=list(WEARS)[1:][n])
    return image


SCENES = (0, opening), (6, choosing), (16.5, teaching), (27, working), (48.8, asking), (55, ending)


def frame(at):
    """The picture at this second. The scenes fade into each other."""
    now = max(n for n, (start, _) in enumerate(SCENES) if start <= at)
    start, scene = SCENES[now]
    image = scene(at - start)
    if now and at - start < .4:
        before, old = SCENES[now-1]
        image = Image.blend(old(start - before), image, (at-start)/.4)
    return image


def _raw(at):
    return frame(at).tobytes()


# OpenCV cannot be told how large the film may be, and makes it far too large for a repository. Windows itself can do it.
SQUEEZE = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
[void][Windows.Storage.StorageFile, Windows.Storage, ContentType=WindowsRuntime]
[void][Windows.Media.Transcoding.MediaTranscoder, Windows.Media.Transcoding, ContentType=WindowsRuntime]
[void][Windows.Media.MediaProperties.MediaEncodingProfile, Windows.Media.MediaProperties, ContentType=WindowsRuntime]
$tasks = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 }
function Wait-For($job, $type) {
    $as = $tasks | Where-Object { $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } | Select-Object -First 1
    $task = $as.MakeGenericMethod($type).Invoke($null, @($job)); $task.Wait(); $task.Result }
$from = Wait-For ([Windows.Storage.StorageFile]::GetFileFromPathAsync($env:FILM_FROM)) ([Windows.Storage.StorageFile])
$folder = Wait-For ([Windows.Storage.StorageFolder]::GetFolderFromPathAsync((Split-Path $env:FILM_TO))) ([Windows.Storage.StorageFolder])
$to = Wait-For ($folder.CreateFileAsync((Split-Path $env:FILM_TO -Leaf), 'ReplaceExisting')) ([Windows.Storage.StorageFile])
$profile = [Windows.Media.MediaProperties.MediaEncodingProfile]::CreateMp4('HD720p')
$profile.Video.Bitrate = 500000
$profile.Audio = $null
$ready = Wait-For ([Windows.Media.Transcoding.MediaTranscoder]::new().PrepareFileTranscodeAsync($from, $to, $profile)) ([Windows.Media.Transcoding.PrepareTranscodeResult])
if (-not $ready.CanTranscode) { throw $ready.FailureReason }
$as = $tasks | Where-Object { $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncActionWithProgress`1' } | Select-Object -First 1
$as.MakeGenericMethod([double]).Invoke($null, @($ready.TranscodeAsync())).Wait()
"""


def squeeze(path, to):
    done = subprocess.run(["powershell.exe", "-NoProfile", "-Command", SQUEEZE], capture_output=True, text=True, timeout=150,
                          env={**os.environ, "FILM_FROM": str(path), "FILM_TO": str(to)})
    if done.returncode or not to.exists() or not to.stat().st_size:
        raise SystemExit("Windows could not make the film smaller: " + done.stderr[-600:])
    return to


def film(pool):
    import cv2
    import numpy as np
    path = Path(tempfile.mkdtemp())/"large.mp4"
    out = cv2.VideoWriter(str(path), cv2.CAP_MSMF, cv2.VideoWriter_fourcc(*"H264"), FPS, (W, H))
    if not out.isOpened():
        raise SystemExit("Windows offers no H.264 writer")
    for raw in pool.imap(_raw, (n/FPS for n in range(LONG*FPS)), 20):
        out.write(np.frombuffer(raw, np.uint8).reshape(H, W, 3)[:, :, ::-1])
    out.release()
    try:
        return squeeze(path, OUT/"demo.mp4")
    finally:
        path.unlink(missing_ok=True)
        path.parent.rmdir()


def _small(at):
    return frame(at).resize((720, 405), Image.Resampling.LANCZOS)


def palette(images):
    """256 colours for these pictures. Small things count too, or the wide background takes all of the colours."""
    import numpy as np
    dots = np.concatenate([np.asarray(i).reshape(-1, 3) for i in images]) & 0xFC
    colors, count = np.unique(dots, axis=0, return_counts=True)
    dots = np.repeat(colors, np.ceil(count**.5).astype(int), axis=0)
    return Image.fromarray(dots[None].astype("uint8")).quantize(256, Image.Quantize.MEDIANCUT)


def moving(pool):
    """The same film as a GIF, because GitHub plays that inside the README. Every scene has its own colours."""
    path, rate = OUT/"demo.gif", 10
    images, done = pool.map(_small, [n/rate for n in range(LONG*rate)], 10), []
    starts = [round(start*rate) for start, _ in SCENES] + [LONG*rate]
    for begin, end in zip(starts, starts[1:]):
        colors = palette(images[begin+4:end:12])
        done += [i.quantize(palette=colors, dither=Image.Dither.NONE) for i in images[begin:end]]
    done[0].save(path, save_all=True, append_images=done[1:], duration=1000//rate, loop=0, optimize=False, disposal=1)
    return path


def family():
    """Every pet in every colour, with something else on in each row."""
    side, path = 150, OUT/"pets.png"
    image = Image.new("RGB", (side*6 + 60, side*5 + 50), SNOW)
    for x, kind in enumerate(PETS):
        for y in range(len(COATS[kind])):
            made = picture(kind, "idle", 8, side, 0, y, list(WEARS)[(x + 2*y) % 7 if y else 0])
            image.paste(made, (30 + x*side, 20 + y*side), made)
    image.quantize(256).save(path, optimize=True)
    return path


def main():
    if len(sys.argv) == 3:
        frame(float(sys.argv[1])).save(sys.argv[2])
        return
    if sys.argv[1:] == ["gif"]:
        with Pool(4) as pool:
            moving(pool)
        return
    with Pool(max(2, min(6, (os.cpu_count() or 4)//2))) as pool:
        for path in (family(), film(pool), moving(pool)):
            print(f"{path.relative_to(ROOT)}: {path.stat().st_size/1e6:.1f} MB")


if __name__ == "__main__":
    main()
