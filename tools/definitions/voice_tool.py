"""Local voice with Piper: one WAV per section and the exact timing of each sentence."""

import re
import wave
from pathlib import Path

from tools.definitions.http import ToolError
from tools.definitions.text import plain

ROOT = Path(__file__).resolve().parents[2]
MAX_CAPTION_WORDS = 14


def split_sentences(text: str) -> list[str]:
    """Sentences, with long ones cut into caption-sized pieces."""
    pieces = []
    for sentence in re.split(r"(?<=[.!?])\s+", " ".join(plain(text).split())):
        words = sentence.split()
        parts = -(-len(words) // MAX_CAPTION_WORDS)
        size = -(-len(words) // parts) if parts else 0
        pieces += [" ".join(words[i:i + size]) for i in range(0, len(words), size or 1)]
    return pieces


def load_voice(name: str, models_dir: Path = ROOT / "models"):
    from piper import PiperVoice  # heavy import, only when voice is needed

    model = models_dir / f"{name}.onnx"
    if not model.exists():
        raise ToolError(f"voice model missing: {model}")
    return PiperVoice.load(model)


def make_voice(voice, text: str, wav_path: Path) -> list[tuple[float, float, str]]:
    """Write the WAV and return (start, end, caption) for each piece."""
    pieces = split_sentences(text)
    if not pieces:
        raise ToolError("nothing to say")
    timings, position, audio, params = [], 0.0, [], None
    partial = wav_path.with_suffix(".part.wav")
    for piece in pieces:
        with wave.open(str(partial), "wb") as out:
            voice.synthesize_wav(piece, out)
        with wave.open(str(partial), "rb") as part:
            params = part.getparams()
            frames = part.readframes(part.getnframes())
            seconds = part.getnframes() / part.getframerate()
        timings.append((position, position + seconds, piece))
        position += seconds
        audio.append(frames)
    partial.unlink()
    with wave.open(str(wav_path), "wb") as out:
        out.setparams(params)
        out.writeframes(b"".join(audio))
    return timings
