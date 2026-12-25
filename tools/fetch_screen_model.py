"""Fetch a single pinned public benchmark artifact. No app configuration or model code."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
from urllib.parse import quote

HOME = Path(__file__).resolve().parents[1] / ".hf_cache-bench"
CURL = ["curl", "-q", "--proto", "=https", "--retry", "2", "--speed-limit", "5000",
        "--speed-time", "45", "-fsSL"]

SOURCES = {
    'S3': ('CohereLabs/cohere-transcribe-2.0-nano',
           'd99838e261282b5198596c33d7a106ca66230ff0',
           'model.safetensors'),
    'S4': ('mlx-community/nemotron-3.5-asr-streaming-0.6b',
           'e550040c0478027ed679b2b6b0d055502c103663',
           'model.safetensors'),
    'S5': ('mlx-community/Voxtral-Mini-4B-Realtime-2602-4bit',
           'fdebf7b2af834a1db4b8a3c99ab7480b333adf9e',
           'model.safetensors'),
    'S9': ('mlx-community/Fun-ASR-Nano-2512',
           'a7bc96fceaafce39ed6748e0c0fa9a9508b67f86',
           'model.safetensors'),
    'T2': ('google/gemma-4-E2B-it-qat-q4_0-gguf',
           '675cff42a74c774d6cb76f76d8eacb49b48c9b93',
           'gemma-4-E2B_q4_0-it.gguf'),
    'T3': ('mistralai/Ministral-3-3B-Instruct-2512-GGUF',
           'eb599d408350ea2bb60452cb86be7c7b2fc28227',
           'Ministral-3-3B-Instruct-2512-Q4_K_M.gguf'),
    'T4': ('bartowski/microsoft_Phi-4-mini-instruct-GGUF',
           '7ff82c2aaa4dde30121698a973765f39be5288c0',
           'microsoft_Phi-4-mini-instruct-Q4_K_M.gguf'),
    'T5': ('google/madlad400-3b-mt',
           'fa184c675da0b5c9e1c8694fccd4e12e2d422094',
           'model-q4k.gguf'),
    'T6': ('tencent/Hy-MT2-1.8B-GGUF',
           '6c541cd9ceb0f6ae60efb2c29fb597a498203db1',
           'Hy-MT2-1.8B-Q4_K_M.gguf'),
    'T7': ('unsloth/Qwen3.5-2B-GGUF',
           'f6d5376be1edb4d416d56da11e5397a961aca8ae',
           'Qwen3.5-2B-Q4_K_M.gguf'),
    'T8': ('mlx-community/Qwen3.5-4B-4bit',
           '0e7ffd5c629ef7719d4cbc04069232580bfa9d9c',
           'model.safetensors'),
}


def destination(folder, name):
    """Refuse remote names that leave the benchmark directory."""
    path = folder / name
    if (Path(name).is_absolute() or ".." in Path(name).parts or
            not path.resolve().is_relative_to(folder.resolve()) or path.is_symlink()):
        raise ValueError("Unexpected file path in model metadata")
    return path


def verify(path, metadata):
    if path.stat().st_size != metadata["size"]:
        raise ValueError(f"Wrong size for {path.name}")
    if "lfs" in metadata:
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if digest != metadata["lfs"]["sha256"]:
            raise ValueError(f"Checksum mismatch for {path.name}")


def fetch(key, home=None):
    home = HOME if home is None else home
    repo, revision, weight = SOURCES[key]
    folder = home / key
    if home.is_symlink() or folder.is_symlink():
        raise ValueError("Expected a local benchmark cache")
    metadata = json.loads(subprocess.check_output(
        CURL + [f"https://huggingface.co/api/models/{repo}/revision/{revision}?blobs=true"]))
    if metadata["sha"] != revision:
        raise ValueError("Hub returned another revision")
    files = {item["rfilename"]: item for item in metadata["siblings"]}
    if weight not in files:
        raise FileNotFoundError(f"Missing {weight} at pinned revision")
    for name, item in sorted(files.items(), key=lambda pair: pair[1]["size"]):
        if name != weight and (weight.endswith(".gguf") or name.startswith("tests/") or
                               not name.endswith((".json", ".model", ".txt", ".jinja"))):
            continue
        path = destination(folder, name)
        if path.exists():
            verify(path, item)
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        url = f"https://huggingface.co/{repo}/resolve/{revision}/{quote(name)}"
        print(key, name, item["size"], flush=True)
        with tempfile.TemporaryDirectory(dir=path.parent) as temp:
            part = Path(temp) / "download"
            subprocess.run(CURL + [url, "-o", str(part)], check=True)
            verify(part, item)
            part.replace(path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", choices=sorted(SOURCES))
    fetch(parser.parse_args().candidate)
