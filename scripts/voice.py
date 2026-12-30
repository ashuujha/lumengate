"""Speaks over the demo with a computer voice (Kokoro), and mixes it into docs/demo.mp4.

    pip install kokoro-onnx soundfile
    python scripts/voice.py FOLDER   # the folder holds kokoro-v1.0.onnx and voices-v1.0.bin

The times belong to the film that is in docs/ now. After a new film, set them again.
"""
import subprocess
import sys
from pathlib import Path

import numpy as np
import soundfile
from kokoro_onnx import Kokoro

LINES = [  # second it starts, what is said
    (0.4, "A student sells her exam notes. She wants thirty."),
    (3.9, "Ten classmates team up, for three each."),
    (8.3, "Until ten are in, anyone can leave."),
    (11.7, "Every one of these is a real transaction on Stellar's test network. The contract holds the money, and the seller gets nothing until the group is complete."),
    (25.4, "The tenth joins. All ten open the notes, and she has her thirty."),
    (31.7, "This is Lumengate."),
    (35.6, "Normally, every buyer pays full price."),
    (39.2, "Here, each new buyer pays the earlier ones back."),
    (44.5, "Seller on the left, buyer on the right."),
    (48.3, "You can also buy alone. The first buyer pays ten. The contract holds that money until the report arrives, and only then pays the seller."),
    (67.8, "Now somebody else buys, and four and a half comes straight back to you. So you share the link, not the file."),
    (79.6, "Five more people buy. With every one, the price falls for everybody, including those who already paid. The contract does the split, and nobody owns the contract."),
    (99.9, "You paid ten. It cost you two twenty nine."),
    (104.5, "Anybody can sell a PDF or a text."),
    (109.4, "You just share one link."),
    (112.9, "Buyers don't need a wallet or a seed phrase. A fingerprint opens a real Stellar account. In this film, the finger is simulated."),
    (126.4, "And no secret is stored."),
    (129.9, "What if the seller never delivers?"),
    (133.5, "The contract keeps the money."),
    (136.6, "Then the time limit passes,"),
    (139.7, "and the buyer takes everything back."),
    (147.6, "Here are ten attacks on the real contract. Anyone can run them on the site."),
    (157.9, "All ten are blocked."),
    (161.3, "For developers, it is one line of code."),
    (166.4, "Every number can be checked on the ledger."),
    (171.5, "Try it, at lumengate dot vercel dot app."),
]
RATE = 24000
FILM = Path(__file__).parent.parent / "docs" / "demo.mp4"


def main(folder: Path) -> None:
    speaker = Kokoro(str(folder / "kokoro-v1.0.onnx"), str(folder / "voices-v1.0.bin"))
    length = float(subprocess.check_output(
        ["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "stream=duration", "-of", "csv=p=0", str(FILM)]))
    track = np.zeros(int(length * RATE), np.float32)
    ends = [start for start, _ in LINES[1:]] + [length]
    for (start, words), end in zip(LINES, ends):
        room = end - start - 0.1
        for speed in (1.0, 1.08, 1.16, 1.24):
            sound, _ = speaker.create(words, voice="af_heart", speed=speed, lang="en-us")
            if len(sound) / RATE <= room:
                break
        else:
            sys.exit(f"Too long by {len(sound) / RATE - room:.1f} s: {words}")
        print(f"{start:6.1f}  {len(sound) / RATE:4.1f} of {room:4.1f} s at {speed}  {words}")
        at = int(start * RATE)
        track[at:at + len(sound)] += sound
    wav, new = folder / "voice.wav", folder / "spoken.mp4"
    soundfile.write(wav, track, RATE)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(FILM), "-i", str(wav), "-map", "0:v", "-map", "1:a", "-c:v", "copy",
                    "-af", "loudnorm=I=-16:TP=-1.5", "-ar", "48000", "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(new)], check=True)
    FILM.write_bytes(new.read_bytes())


if __name__ == "__main__":
    main(Path(sys.argv[1]))
