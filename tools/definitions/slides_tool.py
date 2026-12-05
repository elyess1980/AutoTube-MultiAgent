"""Our own slides, drawn with Pillow: one picture per caption, items appear as they are said."""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from tools.definitions.text import plain

WIDTH, HEIGHT = 1920, 1080
TEXT, DARK = (240, 244, 250), (16, 24, 40)
# background, box, accent: one theme per section
THEMES = (
    ((16, 24, 40), (30, 45, 74), (255, 193, 7)),
    ((11, 33, 36), (22, 58, 62), (45, 212, 191)),
    ((31, 20, 44), (54, 36, 76), (196, 141, 255)),
    ((38, 21, 22), (68, 38, 40), (255, 138, 101)),
    ((14, 33, 22), (28, 60, 40), (134, 225, 108)),
    ((13, 28, 48), (24, 52, 86), (96, 184, 255)),
)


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


def _box(draw, box, text: str, theme, active: bool, size: int = 52) -> None:
    """The item being talked about now is filled with the accent colour."""
    _, fill, accent = theme
    draw.rounded_rectangle(box, radius=28, fill=accent if active else fill, outline=accent, width=5)
    _centered(draw, box, text, size, DARK if active else TEXT)


def _arrow(draw, start, end, color) -> None:
    (x0, y0), (x1, y1) = start, end
    length = max(1.0, ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5)
    dx, dy = (x1 - x0) / length, (y1 - y0) / length
    base = (x1 - 26 * dx, y1 - 26 * dy)
    draw.line((start, base), fill=color, width=10)
    draw.polygon([end, (base[0] - 20 * dy, base[1] + 20 * dx),
                  (base[0] + 20 * dy, base[1] - 20 * dx)], fill=color)


def _boxes(kind: str, variant: int, count: int) -> list[tuple[int, int, int, int]]:
    """Positions between y=280 and y=820."""
    if kind == "list" and variant % 2:  # grid
        return [(250 + (i % 2) * 730, 300 + (i // 2) * 260,
                 940 + (i % 2) * 730, 520 + (i // 2) * 260) for i in range(count)]
    if kind == "list":
        return [(520, 290 + i * 135, 1500, 395 + i * 135) for i in range(count)]
    if kind == "flow" and variant % 3 == 1:  # stairs
        step = (1620 - 400) // max(1, count - 1)
        return [(150 + i * step, 290 + i * 130, 550 + i * step, 420 + i * 130)
                for i in range(count)]
    if kind == "flow" and variant % 3 == 2:  # column
        return [(610, 280 + i * 142, 1310, 380 + i * 142) for i in range(count)]
    gap = 90
    width = min(620, (1760 - gap * (count - 1)) // count)
    first = (WIDTH - width * count - gap * (count - 1)) // 2
    return [(first + i * (width + gap), 390, first + i * (width + gap) + width, 690)
            for i in range(count)]


def _connect(draw, previous, box, color) -> None:
    if box[0] >= previous[2]:  # to the right
        y0, y1 = (previous[1] + previous[3]) // 2, (box[1] + box[3]) // 2
        if y1 == y0:
            _arrow(draw, (previous[2] + 15, y0), (box[0] - 10, y1), color)
        else:  # stairs: leave from the bottom, enter from the left
            x = (previous[0] + previous[2]) // 2
            draw.line(((x, previous[3] + 5), (x, y1)), fill=color, width=10)
            _arrow(draw, (x, y1), (box[0] - 8, y1), color)
    else:
        x = (box[0] + box[2]) // 2
        _arrow(draw, (x, previous[3] + 4), (x, box[1] - 4), color)


def draw_slide(path: Path, scene: dict, visible: int, section: int = 1, total: int = 1,
               variant: int = 0) -> None:
    """The bottom 250 pixels stay empty for the captions."""
    theme = THEMES[(section - 1) % len(THEMES)]
    background, fill, accent = theme
    image = Image.new("RGB", (WIDTH, HEIGHT), background)
    draw = ImageDraw.Draw(image)
    for part in range(total):  # progress through the video
        left = part * WIDTH // total
        draw.rectangle((left + 4, 0, (part + 1) * WIDTH // total - 4, 14),
                       fill=accent if part < section else fill)
    items, kind = scene["items"], scene["kind"]
    if kind == "statement" or not items:
        if variant % 2:
            draw.ellipse((1500, 90, 1860, 450), outline=fill, width=40)
            draw.ellipse((60, 560, 300, 800), fill=fill)
            draw.rectangle((200, 270, 224, 650), fill=accent)
            _centered(draw, (260, 220, 1700, 700), scene["title"], 104)
        else:
            draw.rectangle((810, 640, 1110, 652), fill=accent)
            _centered(draw, (160, 200, 1760, 620), scene["title"], 110)
    else:
        _centered(draw, (100, 60, 1820, 260), scene["title"], 82, accent)
        boxes = _boxes(kind, variant, len(items))
        for index, item in enumerate(items[:visible]):
            box = boxes[index]
            if kind == "flow" and index:
                _connect(draw, boxes[index - 1], box, accent)
            _box(draw, box, item, theme, index == visible - 1)
            if kind == "list":
                x, y = box[0] - 20, box[1] + 5
                draw.ellipse((x - 35, y - 35, x + 35, y + 35), fill=accent,
                             outline=background, width=5)
                _centered(draw, (x - 35, y - 35, x + 35, y + 35), str(index + 1), 40, DARK)
        if kind == "compare" and visible >= 2:
            _centered(draw, (915, 480, 1005, 600), "vs", 50, accent)
    image.save(path)


def draw_section(folder: Path, name: str, scenes: list[dict], captions: int,
                 section: int = 1, total: int = 1) -> list[str]:
    """One PNG per caption line; the scene's items are revealed progressively."""
    pictures = []
    for line in range(1, captions + 1):
        index = max(i for i, s in enumerate(scenes) if s["start"] <= line)
        scene = scenes[index]
        end = scenes[index + 1]["start"] if index + 1 < len(scenes) else captions + 1
        done, length = line - scene["start"] + 1, end - scene["start"]
        visible = -(-len(scene["items"]) * done // length)
        picture = f"{name}_{line:03}.png"
        draw_slide(folder / picture, scene, visible, section, total, section - 1 + index)
        pictures.append(picture)
    return pictures
