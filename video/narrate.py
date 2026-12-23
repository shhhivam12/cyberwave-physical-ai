"""Speaks the lines in narration.json, one sound file per line, for edit.py to place.

  cache/voice-env/bin/python video/narrate.py                    the voice named in narration.json
  cache/voice-env/bin/python video/narrate.py --voice bf_emma    try another one

The voice is Kokoro, an open model that runs on this computer. It needs the package
kokoro-onnx, and two files in cache/voice from that project's "model-files-v1.0"
release: kokoro-v1.0.onnx and voices-v1.0.bin.
"""
import argparse
import hashlib
import json
import pathlib
import wave

import numpy as np

HERE = pathlib.Path(__file__).parent
VOICE = HERE.parent / "cache" / "voice"
ACCENTS = {"a": "en-us", "b": "en-gb"}
LEVEL, QUIET, PEAK = 0.09, 0.01, 0.95  # how loud speech is on average, what counts as silence, the highest sample


def script():
    return json.loads((HERE / "narration.json").read_text())


def spoken(voice, speed, text):
    """Where the sound of one line is kept."""
    return VOICE / "lines" / f"{voice}-{hashlib.sha256(f'{speed}|{text}'.encode()).hexdigest()[:12]}.wav"


def level(sound):
    """Make every line equally loud."""
    speech = sound[np.abs(sound) > QUIET]
    return sound * min(LEVEL / np.sqrt(np.mean(speech**2)), PEAK / np.abs(sound).max())


def main():
    from kokoro_onnx import Kokoro

    words = script()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--voice", default=words["voice"])
    args = parser.parse_args()
    speaker = Kokoro(str(VOICE / "kokoro-v1.0.onnx"), str(VOICE / "voices-v1.0.bin"))
    (VOICE / "lines").mkdir(exist_ok=True)
    for text in dict.fromkeys(line[2] for cut in ("full", "short") for line in words[cut]):
        sound, rate = speaker.create(text, voice=args.voice, speed=words["speed"], lang=ACCENTS[args.voice[0]])
        with wave.open(str(spoken(args.voice, words["speed"], text)), "wb") as out:
            out.setparams((1, 2, rate, 0, "NONE", ""))
            out.writeframes((level(sound) * 32767).astype("<i2").tobytes())


if __name__ == "__main__":
    main()
