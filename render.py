"""Turn an audit into pictures: the exclusion map and a captioned demo video."""
import imageio.v2 as imageio
import numpy as np
from PIL import Image, ImageDraw, ImageFont

import audit
import drive

SCALE = 4
INK, WALL = (28, 32, 38), (70, 78, 90)
OPEN, LOCKED, SOLID = (214, 232, 221), (240, 150, 120), (236, 236, 232)


def font(size):
    for path in ("/System/Library/Fonts/Helvetica.ttc", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default()


def plan(site):
    """Green: both visitors. Orange: only the walking visitor."""
    bodies = site["bodies"]
    walk, chair = audit.reachable(site, bodies["walking"]), audit.reachable(site, bodies["wheelchair"])
    px = np.full((*walk.shape, 3), SOLID, np.uint8)
    px[walk | chair] = OPEN
    px[audit.locked_out_area(site)] = LOCKED
    img = Image.fromarray(px.transpose(1, 0, 2)[::-1]).resize(
        (walk.shape[0] * SCALE, walk.shape[1] * SCALE), Image.NEAREST)
    draw = ImageDraw.Draw(img)
    k, h = SCALE / audit.CELL, img.height
    for name, x0, y0, x1, y1, height in audit.boxes(site):
        if x1 > x0 and y1 > y0:
            fill = WALL if height == site["wall_height"] else (150, 120, 95) if height > 0.2 else (225, 95, 45)
            draw.rectangle([x0 * k, h - y1 * k, x1 * k, h - y0 * k], fill=fill)
    reached = audit.access(site, bodies["wheelchair"])
    for name, (x, y) in site["destinations"].items():
        draw.text((x * k, h - y * k), name, font=font(22), fill=INK if name in reached else (150, 40, 15), anchor="mm")
    return img


def caption(frame, title, detail):
    img = Image.fromarray(frame)
    draw = ImageDraw.Draw(img, "RGBA")
    draw.rectangle([0, 0, img.width, 84], fill=(18, 22, 28, 225))
    draw.text((28, 14), title, font=font(28), fill=(255, 255, 255))
    draw.text((28, 50), detail, font=font(20), fill=(190, 200, 212))
    return np.asarray(img)


def card(lines):
    img = Image.new("RGB", (1280, 720), (18, 22, 28))
    draw = ImageDraw.Draw(img)
    y = 360 - 34 * (len(lines) - 1)
    for i, line in enumerate(lines):
        draw.text((640, y + i * 68), line, font=font(44 if i == 0 else 30), anchor="mm",
                  fill=(255, 255, 255) if i == 0 else (190, 200, 212))
    return [np.asarray(img)] * 75


def clip(site, room, title):
    chair, walking = site["bodies"]["wheelchair"], site["bodies"]["walking"]
    goal = site["destinations"][room]
    frames = []
    result = drive.drive(site, audit.route(site, chair, goal) or audit.route(site, walking, goal), frames)
    end = f"Arrived in {result['seconds']} s" if result["arrived"] else f"Stuck at the {result['blocked_by'].replace('_', ' ')}"
    shown = [caption(f, title, f"Going to: {room}") for f in frames[::2]]
    return shown + [caption(frames[-1], title, end)] * 45


if __name__ == "__main__":
    site = audit.load()
    chair = site["bodies"]["wheelchair"]
    best = audit.plans(site, chair)[-1]["fixes"]
    fixed = audit.apply(site, best)
    ramp = audit.apply(site, [f for f in best if f[0] != "remove_sill"] + [("ramp_sill", "pharmacy_door", 0)])
    plan(site).save("out/map_before.png")
    plan(ramp).save("out/map_ramp.png")
    plan(fixed).save("out/map_after.png")
    film = card(["Who does this building lock out?", "Same clinic. Same rooms. Two different bodies."])
    film += clip(site, "Lab", "As built")
    film += clip(site, "Toilet", "As built")
    film += clip(site, "Pharmacy", "As built")
    film += card(["The obvious fix: add a ramp", "A 1:12 slope for a 10 cm sill is 1.2 m long."])
    film += clip(ramp, "Pharmacy", "With the ramp")
    film += card(["The ramp blocks its own corridor", "So the search picks a different fix, then proves it."])
    for room in ("Lab", "Toilet", "Pharmacy"):
        film += clip(fixed, room, "After the chosen fixes")
    imageio.mimwrite("out/demo.mp4", film, fps=30, quality=7, macro_block_size=8)
    Image.fromarray(film[len(card([""])) + 60]).save("out/frame.png")
    print(f"{len(film) / 30:.0f} s of video")
