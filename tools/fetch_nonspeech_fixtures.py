"""Prepare pinned ASCEND speech and quiet backgrounds. No network during evaluation."""
import argparse
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PINS = {
    "CAiRE/ASCEND": ("737e9800ae31be9932ba8464c80366559bd28424",
                     ["main/test-00000-of-00001.parquet"]),
    "ivrit-ai/pyannote-segmentation-3.0": ("2a6b1347edb11dcf022a5b87162739a07232c90d",
                                          ["config.yaml", "pytorch_model.bin"]),
    "mlx-community/whisper-large-v3-turbo": ("a4aaeec0636e6fef84abdcbe3544cb2bf7e9f6fb",
                                            ["config.json", "weights.safetensors"]),
}


def prepare(home, replay_only=False):
    os.environ["HF_HOME"] = str(home)
    from huggingface_hub import hf_hub_download
    for repo, (revision, names) in PINS.items():
        if replay_only and repo.startswith("mlx-community/"):
            continue
        for name in names:
            path = Path(hf_hub_download(repo, name, token=False, revision=revision,
                                        repo_type="dataset" if repo.startswith("CAiRE/") else "model"))
        # Offline model loaders request main. Only populate this dedicated cache.
        refs = next(p for p in path.parents if p.name == "snapshots").parent / "refs"
        refs.mkdir(exist_ok=True)
        (refs / "main").write_text(revision)
    os.environ["HF_HUB_OFFLINE"] = "1"
    from huggingface_hub import constants
    constants.HF_HUB_OFFLINE = True
    import fetch_real_fixtures as speech
    speech.BAKEOFF_CACHE = str(home / "hub")
    if not replay_only:
        speech.fetch({"mixed": 40, "zh": 20, "en": 20}, 2, 15, 7)
    # Build into the cache first, leaving the tracked reference file untouched.
    import build_conversation_fixture as conversation
    import shutil
    conversation.BAKEOFF_CACHE = speech.BAKEOFF_CACHE
    conversation.OUT_ROOT = str(home / "conversation")
    conversation.build(60, 5, offline=True)
    original = ROOT / "fixtures/asr/conversation"
    if (home / "conversation/turns.tsv").read_bytes() != (original / "turns.tsv").read_bytes():
        raise ValueError("ASCEND timeline differs from tracked reference")
    for track in ("track_A.wav", "track_B.wav"):
        shutil.copyfile(home / "conversation" / track, original / track)


ESC_REV = "33c8ce9eb2cf0b1c2f8bcf322eb349b6be34dbb6"
# ESC-10 CC BY 3.0, original recordings CC0. Attribution in docs/asr-ai-bom.md.
ESC = {
    "1-100032-A-0.wav": "f40a849a2375c8c63312a73dd2dd6c74007301fcc21b4be2ece29a642831e3d8",
    "1-17367-A-10.wav": "d732acd2e0c7c40405968010f49f250740c86998fc416eff2ed5330fc8c89dea",
    "1-172649-A-40.wav": "23ad50d792907e1caa894e6e31bb623938ae0417606b830b433da11ca2ecb2f4",
}


def environmental(home):
    import hashlib
    import io
    import urllib.request
    import soundfile as sf
    from scipy.signal import resample_poly
    for name, digest in ESC.items():
        cached = home / name
        if cached.exists():
            data = cached.read_bytes()
        else:
            url = f"https://raw.githubusercontent.com/karoldvl/ESC-50/{ESC_REV}/audio/{name}"
            with urllib.request.urlopen(url, timeout=60) as response:
                data = response.read()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"SHA-256 mismatch for {name}")
        if not cached.exists():
            cached.write_bytes(data)
        audio, rate = sf.read(io.BytesIO(data))
        sf.write(ROOT / "fixtures/asr/nonspeech_real/real" / name,
                 resample_poly(audio, 16000, rate), 16000)


def backgrounds():
    import numpy as np
    import soundfile as sf
    import webrtcvad
    root = ROOT / "fixtures/asr"
    dest = root / "nonspeech_real"
    for label in ("real", "derived"):
        (dest / label).mkdir(parents=True, exist_ok=True)
    count = 0
    for path in sorted((root / "real").glob("*/*.wav")):
        audio, sr = sf.read(path, dtype="int16")
        assert sr == 16000
        frames = audio[:len(audio)//480*480].reshape(-1, 480)
        vad = webrtcvad.Vad(0)
        quiet = [not vad.is_speech(frame.tobytes(), sr) for frame in frames]
        spans = [frames[i:i+10].flatten() for i in range(len(frames)-9) if all(quiet[i:i+10])]
        if spans:
            clip = min(spans, key=lambda x: np.linalg.norm(x.astype(float)))
            sf.write(dest / "real" / f"room_{count}.wav", clip, sr)
            sf.write(dest / "derived" / f"loop_{count}.wav", np.tile(clip, 16), sr)
            count += 1
    if not count:
        raise RuntimeError("No quiet windows")
    print(f"{count} ASCEND quiet windows and loops.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hf-home", type=Path, default=ROOT / ".hf_cache-bench")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--backgrounds-only", action="store_true")
    mode.add_argument("--replay-only", action="store_true", help="Only public conversation and gate")
    args = parser.parse_args()
    if not args.backgrounds_only:
        prepare(args.hf_home.resolve(), args.replay_only)
    if not args.replay_only:
        backgrounds()
        environmental(args.hf_home)
