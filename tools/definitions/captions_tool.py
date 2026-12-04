"""SRT for YouTube and ASS captions for burning in."""

from pathlib import Path


def _time(seconds: float, ass: bool = False) -> str:
    units = round(seconds * (100 if ass else 1000))
    per_second = 100 if ass else 1000
    whole, fraction = divmod(units, per_second)
    hours, rest = divmod(whole, 3600)
    minutes, secs = divmod(rest, 60)
    if ass:
        return f"{hours}:{minutes:02}:{secs:02}.{fraction:02}"
    return f"{hours:02}:{minutes:02}:{secs:02},{fraction:03}"


def write_srt(path: Path, timings: list[tuple[float, float, str]]) -> None:
    blocks = [f"{n}\n{_time(a)} --> {_time(b)}\n{text}\n"
              for n, (a, b, text) in enumerate(timings, 1)]
    path.write_text("\n".join(blocks), encoding="utf-8")


HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BackColour, Bold, BorderStyle, \
Outline, Shadow, Alignment, MarginL, MarginR, MarginV
Style: Caption,Arial,56,&H00FFFFFF,&H00000000,&H80000000,0,1,3,1,2,120,120,60

[Events]
Format: Layer, Start, End, Style, Text
"""


def _clean(text: str) -> str:
    return text.replace("\\", "/").replace("{", "(").replace("}", ")").replace("\n", " ")


def write_ass(path: Path, timings: list[tuple[float, float, str]]) -> None:
    lines = [f"Dialogue: 0,{_time(a, True)},{_time(b, True)},Caption,{_clean(text)}"
             for a, b, text in timings]
    path.write_text(HEADER + "\n".join(lines) + "\n", encoding="utf-8")
