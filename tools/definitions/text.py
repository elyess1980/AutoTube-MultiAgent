"""Models often write special hyphens and spaces that fonts cannot draw."""

# code points: hyphens and minus become "-", special spaces become " ", zero width is removed
PLAIN = {
    **dict.fromkeys((0x2010, 0x2011, 0x2012, 0x2212), "-"),
    **dict.fromkeys((0x00A0, 0x202F, 0x2009), " "),
    0x200B: None,
}


def plain(text: str) -> str:
    return text.translate(PLAIN)
