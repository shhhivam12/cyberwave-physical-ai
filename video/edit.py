"""Cuts the filmed frames into the demo video, with captions, a voice and subtitles.

  python video/edit.py            the full video
  python video/edit.py --short    a half-minute cut for posts
  python video/edit.py --sound    keep the picture and only redo the sound

Run narrate.py first, and again after changing narration.json.

Needs the frames in cache/frames: open the app with ?film, start receive.py, load
film.js from it in the page and call take(...) with the names of the shots. The
Cyberwave stills are screenshots of a live.py run.
"""
import argparse
import functools
import json
import math
import multiprocessing
import pathlib
import re
import subprocess
import wave

import imageio_ffmpeg
import numpy as np
from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw, ImageFont

import narrate

HERE = pathlib.Path(__file__).parent
FRAMES, FONTS = HERE.parent / "cache" / "frames", HERE.parent / "cache" / "fonts"
LETTERS = HERE.parent / "web" / "public" / "fonts"
FPS, W, H = 30, 1920, 1080
FIELD, DEEP, WHITE, SOFT, LOST = (10, 71, 179), (7, 48, 126), (255, 255, 255), (201, 218, 250), (255, 106, 19)
FADE = 9  # frames
MARGIN = 96
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
LOUDNESS, PEAK = -16, 0.84  # LUFS, the usual level for the web, and the loudest a sample may be

# Cyberwave stills were taken about a second apart, so they play as a time-lapse. Seconds each one is held:
HOLD = [0.4] * 12 + [1.0, 1.6, 2.4] + [0.45] * 3 + [2.0, 0.45, 3.2] + [0.5, 0.5, 0.6, 0.5, 0.6, 1.0, 0.5, 0.6, 2.1]
# Which stills show alerts, which still to copy them from, and where they start on screen.
ALERTS, ZOOM = [(range(14, 18), 16, 700), (range(18, 20), 18, 596), (range(20, 21), 20, 492)], 1.55

# The robot dog: the wheelchair at the step, then the walk at natural speed.
DOG = [("stuck", 2.6)] + [(f"{k:02d}", 0.2) for k in range(27)] + [("27", 1.7)]

BUILDING = [
    ("number", 0.4, 8.3, (201, 201), "In a wheelchair", "of 202 rooms", "A real two-storey clinic, read from its 3D building model."),
    ("number", 8.7, 15.8, (201, 117), "One lift stops.", "of 202 rooms", "All 10 dental treatment rooms are out of reach."),
    ("number", 16.2, 20.9, (202, 202), "On foot", "of 202 rooms", "With the lift out, nothing changes."),
]
CYBERWAVE = [
    ("side", 0.2, 4.6, "Live in Cyberwave", "The scene lives there. Physics drives the chair through it, and every move is sent back as it happens."),
    ("side", 4.8, 9.7, "Stuck in the toilet door", "Cyberwave raises an alert that says why, and what fixing it might cost."),
    ("side", 9.9, 13.5, "Stopped by a step", "The pharmacy is out of reach too."),
    ("side", 13.7, 16.7, "Three rooms shut", "One narrow door, one step, one bench in the way."),
    ("side", 17.0, 23.6, "Fix all three", "The same drive through the repaired copy reaches 5 of 5 rooms."),
]
ROBOT = [
    ("side", 0.2, 2.6, "The step stops a person", "In a wheelchair, 2 of these 5 rooms are open."),
    ("side", 2.8, 9.7, "Not a robot dog", "It can reach all 5, before anyone fixes a thing. (Its steps follow the floor. Its balance is not simulated.)"),
]
FULL = [
    ("stuck", 0, 7.6, [("panel", 0.3, 3.7, "right", "This step is 25 mm high.", "About the width of your thumb."),
                       ("panel", 4.2, 7.6, "right", "Here, it might as well be a wall.", "The small front wheels cannot climb it.")]),
    ("title", 0, 3.4, []),
    ("building", 0, 21, BUILDING),
    ("door", 0.6, 6.4, [("over", 0.2, 1.6, "Now block one door.", ""), ("over", 1.9, 5.8, "7 rooms are lost.", "The map shows which doors matter most.")]),
    ("swarm", 0, 10.6, [("side", 0.3, 3.4, "Is the map right?", "A simulated chair and rider went to find out."),
                        ("count", 3.6, 10.6, 998, "of 1,000 trips arrived", "36 km, with riders, floors and pushes that change every time. It covered 198 of the 201 rooms. Sped up here.")]),
    ("ground", 0, 4.4, [("panel", 0.3, 4.4, "left", "Drive it yourself.", "It runs in the browser. Nothing to install.")]),
    ("seat", 0, 3.6, [("panel", 0.2, 3.6, "left", "Or sit in the chair.", "")]),
    ("upstairs", 1.4, 8.4, [("panel", 0.3, 7.0, "left", "Follow the dots to the dentist.", "Real room names, over every door.")]),
    ("cyberwave", 0, sum(HOLD), CYBERWAVE),
    ("dog", 0, sum(held for _, held in DOG), ROBOT),
    ("ramped", 0, 6.9, [("panel", 0.3, 6.9, "left", "Add a small ramp. Try again.", "Every fix can be tested before anyone builds it.")]),
    ("end", 0, 6.0, []),
]
SHORT = [
    ("stuck", 0, 7.0, FULL[0][3][:1] + [("panel", 4.2, 7.0, *FULL[0][3][1][3:])]),
    ("building", 5.2, 15.4, [("number", 0.2, 3.1, *BUILDING[0][3:]), ("number", 3.5, 10.2, *BUILDING[1][3:])]),
    ("swarm", 1.5, 8.5, [("count", 0.3, 7.0, *FULL[4][3][1][3:])]),
    ("dog", 0.8, 8.8, [("side", 0.1, 1.8, *ROBOT[0][3:]), ("side", 2.0, 8.0, *ROBOT[1][3:])]),
    ("ramped", 1.6, 6.9, [("panel", 0.2, 5.3, *FULL[10][3][0][3:])]),
    ("end", 0, 4.0, []),
]


@functools.cache
def font(size, weight=800):
    return ImageFont.truetype(FONTS / f"{weight}.ttf", size)


def unpack_fonts():
    """The app's web fonts, in the format Pillow reads."""
    FONTS.mkdir(parents=True, exist_ok=True)
    for packed in LETTERS.glob("*.woff2"):
        face = TTFont(packed)
        face.flavor = None
        face.save(FONTS / f"{packed.stem.split('-')[-1]}.ttf")


def wrapped(pen, text, face, width):
    lines = [""]
    for word in text.split():
        tried = f"{lines[-1]} {word}".strip()
        lines = lines[:-1] + [tried] if pen.textlength(tried, face) <= width else lines + [word]
    return lines


def write(pen, x, y, text, size, width, colour=WHITE, weight=800, gap=1.18):
    for line in wrapped(pen, text, font(size, weight), width):
        pen.text((x, y), line, colour, font(size, weight))
        y += size * gap
    return y


def pill(pen, x, y, text, colour):
    face = font(27, 700)
    half = pen.textlength(text, face) / 2 + 18
    pen.rounded_rectangle((x - half, y - 25, x + half, y + 25), 25, colour)
    pen.text((x, y), text, WHITE, face, anchor="mm")


def symbol(pen, x, y, scale, colour=WHITE):
    """The wheelchair symbol from the app."""
    at = lambda points: [(x + px * scale, y + py * scale) for px, py in points]
    wide = round(3.6 * scale)
    pen.ellipse([*at([(15.5, 3)])[0], *at([(24.5, 12)])[0]], colour)
    arc = [(21.4 + 10.5 * math.cos(math.radians(a)), 32.1 + 10.5 * math.sin(math.radians(a))) for a in range(28, 236)]
    limbs = [(20, 14), (20, 29), (32, 29), (37, 40), (41, 40)], [(20, 20), (30, 20)]
    for limb in limbs:
        pen.line(at(limb), colour, wide)
    for px, py in at([*limbs[0], *limbs[1], *arc]):
        pen.ellipse((px - wide / 2, py - wide / 2, px + wide / 2, py + wide / 2), colour)


def caption(layer, item, t):
    pen, (kind, start, _, *words) = ImageDraw.Draw(layer), item
    if kind == "panel":
        side, big, small = words
        width = max(pen.textlength(big, font(58)), pen.textlength(small, font(36, 400))) + 80
        height = 172 if small else 122
        x, y = (MARGIN if side == "left" else W - MARGIN - width), H - 60 - height
        pen.rounded_rectangle((x, y, x + width, y + height), 22, DEEP)
        pen.text((x + 40, y + 24), big, WHITE, font(58))
        if small:
            pen.text((x + 40, y + 104), small, SOFT, font(36, 400))
    elif kind == "over":
        big, small = words
        write(pen, 1290, write(pen, 1290, 540, big, 76, 570) + 14, small, 38, 520, SOFT, 400, 1.32)
    elif kind == "side":
        big, small = words
        write(pen, MARGIN, write(pen, MARGIN, 330, big, 66, 400) + 18, small, 36, 400, SOFT, 400, 1.32)
    elif kind in ("number", "count"):
        if kind == "number":
            (a, b), top, of, small = words
            value = round(a + (b - a) * min(1, max(0, (t - start - 0.3) / 2.6)))
        else:
            b, of, small = words
            value, top = round(b * min(1, (t - start) / 3.4)), None
        colour = LOST if kind == "number" and a != b else WHITE
        if top:
            pen.text((MARGIN, 236), top, WHITE, font(54))
        pen.text((MARGIN - 8, 270), str(value), colour, font(230))
        y = write(pen, MARGIN, 540, of, 54, 470)
        write(pen, MARGIN, y + 22, small, 36, 430, SOFT, 400, 1.32)


@functools.cache
def log(clip):
    return json.loads((FRAMES / clip / "log.json").read_text())


def at_time(holds, t):
    """Which of a row of stills is on screen."""
    passed, k = 0, 0
    while k < len(holds) - 1 and passed + holds[k] <= t:
        passed, k = passed + holds[k], k + 1
    return k


def mount(image, still):
    """A picture of the Cyberwave window, on the right with rounded corners."""
    still = still.crop((still.width - 1300, 0, still.width, still.height))
    mask = Image.new("L", still.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, still.width - 1, still.height - 1), 22, 255)
    image.paste(still, (W - still.width - 48, (H - still.height) // 2), mask)


def card(clip, t):
    image = Image.new("RGB", (W, H), FIELD)
    pen = ImageDraw.Draw(image)
    if clip == "title":
        symbol(pen, 250, 330, 8.4)
        pen.text((720, 350), "Threshold", WHITE, font(210))
        pen.text((730, 620), "Which rooms can everyone really reach?", SOFT, font(56, 400))
    elif clip == "end":
        symbol(pen, MARGIN - 40, 90, 4.2)
        pen.text((MARGIN + 170, 118), "Threshold", WHITE, font(110))
        y = write(pen, MARGIN, 400, "Find the doors that shut people out. Before they do.", 104, 1650)
        y = write(pen, MARGIN, y + 60, "Built on Cyberwave, with physics by MuJoCo. A way to spot problems early, not a replacement for an access audit or for asking disabled people.", 36, 1500, SOFT, 400, 1.35)
        write(pen, MARGIN, y + 30, "Building: Medical-Dental Clinic, buildingSMART International, CC BY 4.0, converted and simplified. People and furniture: Kenney, CC0. Voice: computer-generated, with Kokoro.", 28, 1700, SOFT, 400, 1.35)
    elif clip == "dog":
        name = DOG[at_time([held for _, held in DOG], t)][0]
        mount(image, Image.open(FRAMES / "dog" / f"{name}.jpg"))
    else:
        k = at_time(HOLD, t)
        still = Image.open(FRAMES / "cyberwave" / f"{k:02d}.jpg")
        shown = next((v for v in ALERTS if k in v[0]), None)
        if shown:  # the alerts are small print on a phone, so show them larger where they stand
            _, source, top = shown
            alert = Image.open(FRAMES / "cyberwave" / f"{source:02d}.jpg").crop((1096, top, 1470, 797))
            alert = alert.resize((round(alert.width * ZOOM), round(alert.height * ZOOM)), Image.LANCZOS)
            still.paste(alert, (still.width - alert.width - 16, still.height - alert.height - 16))
        mount(image, still)
    return image


def picture(clip, t, captions, since):
    """One finished frame of a clip. `t` counts from the clip's own start, `since` from its cut."""
    if clip in ("title", "end", "cyberwave", "dog"):
        image = card(clip, t)
    else:
        number = min(len(log(clip)) - 1, round(t * FPS))
        image = Image.open(FRAMES / clip / f"{number:04d}.jpg").convert("RGB")
        marks = log(clip)[number]
        if clip in ("building", "swarm"):
            pen = ImageDraw.Draw(image)
            off = not marks["lift"]
            pill(pen, *marks["lift_at"], "Lift out of order" if off else "The only lift", LOST if off else DEEP)
            pill(pen, *marks["door_at"], "Front door", DEEP)
            if clip == "building":
                pill(pen, marks["teeth_at"][0], max(40, marks["teeth_at"][1]), "Dentists", LOST if off and marks["who"] == "wheelchair" else DEEP)
    for item in captions:
        _, start, end, *_ = item
        if start <= since < end:
            strength = min(1.0, (since - start) * FPS / FADE, (end - since) * FPS / FADE)
            layer = image.copy()
            caption(layer, item, since)
            image = Image.blend(image, layer, max(0.0, strength))
    return image


def finished(job):
    cuts, n = job
    now = n / FPS
    for k, (clip, first, last, captions) in enumerate(cuts):
        length = last - first
        if now < length or k == len(cuts) - 1:
            image = picture(clip, first + min(now, length), captions, now)
            if k and now * FPS < FADE:  # dissolve from the clip before
                before, a, b, _ = cuts[k - 1]
                image = Image.blend(picture(before, b, [], b - a), image, (now * FPS + 1) / (FADE + 1))
            return image.tobytes()
        now -= length


def lines(cuts, name):
    """The narration as (start, end, words, samples), with the sample rate."""
    begins, now = {}, 0
    for clip, first, last, _ in cuts:
        begins[clip], now = now, now + last - first
    words, out, rate = narrate.script(), [], None
    for clip, after, text in words[name]:
        with wave.open(str(narrate.spoken(words["voice"], words["speed"], text))) as sound:
            rate, samples = sound.getframerate(), np.frombuffer(sound.readframes(sound.getnframes()), "<i2")
        start = begins[clip] + after
        if out and start < out[-1][1]:
            raise SystemExit(f"This line starts before the last one ends: {text}")
        out.append((start, start + len(samples) / rate, text, samples))
    if out[-1][1] > now:
        raise SystemExit("The last line runs past the end of the video")
    return out, rate, now


CLOCK_COMMA = re.compile(r"(\d\d:\d\d:\d\d),(\d{3})")


def subtitles(said, file):
    """A separate file to upload beside the video. Inside it, some players would show them over the captions."""
    clock = lambda t: f"{int(t // 3600):02d}:{int(t // 60 % 60):02d}:{int(t % 60):02d},{int(t * 1000 % 1000):03d}"
    text = "\n".join(f"{k}\n{clock(start)} --> {clock(end)}\n{words}\n" for k, (start, end, words, _) in enumerate(said, 1))
    file.write_text(text)
    # The front page plays the video in a browser, which reads the same lines as WebVTT.
    file.with_suffix(".vtt").write_text("WEBVTT\n\n" + CLOCK_COMMA.sub(r"\1.\2", text))


def add_sound(silent, cuts, name, out):
    said, rate, length = lines(cuts, name)
    track = np.zeros(round(length * rate), "<i2")
    for start, _, _, samples in said:
        at = round(start * rate)
        track[at:at + len(samples)] = samples
    voice = silent.with_suffix(".wav")
    with wave.open(str(voice), "wb") as file:
        file.setparams((1, 2, rate, 0, "NONE", ""))
        file.writeframes(track.tobytes())
    subtitles(said, out.with_suffix(".srt"))
    heard = subprocess.run([FFMPEG, "-i", str(voice), "-af", "ebur128", "-f", "null", "-"], capture_output=True, text=True, check=True).stderr
    gain = LOUDNESS - float(re.findall(r"I:\s+(-?[\d.]+) LUFS", heard)[-1])
    subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-i", str(silent), "-i", str(voice), "-map", "0:v", "-map", "1:a",
                    "-c:v", "copy", "-af", f"volume={gain:.2f}dB,aresample=48000,alimiter=limit={PEAK}:level=false", "-c:a", "aac", "-b:a", "160k",
                    "-metadata:s:a:0", "language=eng", "-movflags", "+faststart", str(out)], check=True)


def film(cuts, silent):
    total = round(sum(last - first for _, first, last, _ in cuts) * FPS)
    encode = subprocess.Popen([FFMPEG, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                               "-c:v", "libx264", "-preset", "medium", "-crf", "25" if cuts is SHORT else "21", "-pix_fmt", "yuv420p", str(silent)], stdin=subprocess.PIPE)
    with multiprocessing.Pool(max(2, multiprocessing.cpu_count() // 2)) as pool:
        for data in pool.imap(finished, ((cuts, n) for n in range(total)), chunksize=6):
            encode.stdin.write(data)
    encode.stdin.close()
    if encode.wait():
        raise SystemExit("ffmpeg could not write the video")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--short", action="store_true")
    parser.add_argument("--sound", action="store_true")
    parser.add_argument("--still", type=float, nargs="+", help="save single frames at these seconds instead")
    args = parser.parse_args()
    unpack_fonts()
    cuts, name = (SHORT, "short") if args.short else (FULL, "full")
    if args.still:
        for second in args.still:
            Image.frombytes("RGB", (W, H), finished((cuts, round(second * FPS)))).save(FRAMES / f"still-{second:g}.jpg", quality=92)
        return
    silent, out = FRAMES.parent / f"silent-{name}.mp4", HERE / f"threshold-{'short' if args.short else 'demo'}.mp4"
    if not args.sound:
        film(cuts, silent)
    add_sound(silent, cuts, name, out)
    print(f"{out.name}: {sum(last - first for _, first, last, _ in cuts):.0f} s, {out.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
