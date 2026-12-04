"""Our own slides, drawn with Pillow: one picture per caption, items appear as they are said."""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from tools.definitions.text import plain

WIDTH, HEIGHT = 1920, 1080
BACKGROUND, BOX, ACCENT, TEXT = (16, 24, 40), (30, 45, 74), (255, 193, 7), (240, 244, 250)


def _font(size: int):
    for name in ("arialbd.ttf", "DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def _wrap(draw, text: str, font, width: int) -> str:
    lines = [""]
    for word in text.split():
        candidate = f"{lines[-1]} {word}".strip()
        if lines[-1] and draw.textlength(candidate, font=font) > width:
            lines.append(word)
        else:
            lines[-1] = candidate
    return "\n".join(lines)


def _centered(draw, box, text: str, size: int, color=TEXT) -> None:
    left, top, right, bottom = box
    text = plain(text)
    while True:
        font = _font(size)
        wrapped = _wrap(draw, text, font, right - left - 40)
        x0, y0, x1, y1 = draw.multiline_textbbox((0, 0), wrapped, font=font, align="center")
        if (x1 - x0 <= right - left - 30 and y1 - y0 <= bottom - top - 20) or size <= 24:
            break
        size -= 4
    position = ((left + right - x1 - x0) / 2, (top + bottom - y1 - y0) / 2)
    draw.multiline_text(position, wrapped, font=font, fill=color, align="center")


def _box(draw, box, text: str, size: int = 52) -> None:
    draw.rounded_rectangle(box, radius=28, fill=BOX, outline=ACCENT, width=5)
    _centered(draw, box, text, size)


def draw_slide(path: Path, scene: dict, visible: int) -> None:
    """The bottom 250 pixels stay empty for the captions."""
    image = Image.new("RGB", (WIDTH, HEIGHT), BACKGROUND)
    draw = ImageDraw.Draw(image)
    items, kind = scene["items"], scene["kind"]
    if kind == "statement" or not items:
        draw.rectangle((810, 640, 1110, 652), fill=ACCENT)
        _centered(draw, (160, 200, 1760, 620), scene["title"], 110)
    else:
        _centered(draw, (100, 60, 1820, 260), scene["title"], 82, ACCENT)
        count = len(items)
        for index, item in enumerate(items[:visible]):
            if kind == "list":
                top = 310 + index * 130
                _box(draw, (460, top, 1460, top + 105), item)
                continue
            gap = 90
            width = min(620, (1760 - gap * (count - 1)) // count)
            left = (WIDTH - width * count - gap * (count - 1)) // 2 + index * (width + gap)
            _box(draw, (left, 390, left + width, 690), item)
            if kind == "flow" and index:
                tip = left - 10
                draw.line((tip - gap + 25, 540, tip - 20, 540), fill=ACCENT, width=12)
                draw.polygon([(tip, 540), (tip - 30, 515), (tip - 30, 565)], fill=ACCENT)
        if kind == "compare" and visible >= 2:
            _centered(draw, (915, 480, 1005, 600), "vs", 50, ACCENT)
    image.save(path)


def draw_section(folder: Path, name: str, scenes: list[dict], captions: int) -> list[str]:
    """One PNG per caption line; the scene's items are revealed progressively."""
    pictures = []
    for line in range(1, captions + 1):
        index = max(i for i, s in enumerate(scenes) if s["start"] <= line)
        scene = scenes[index]
        end = scenes[index + 1]["start"] if index + 1 < len(scenes) else captions + 1
        done, length = line - scene["start"] + 1, end - scene["start"]
        visible = -(-len(scene["items"]) * done // length)
        picture = f"{name}_{line:03}.png"
        draw_slide(folder / picture, scene, visible)
        pictures.append(picture)
    return pictures
