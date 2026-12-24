"""Explicit benchmark-only prefetch and offline conversion, one public candidate per call."""
import argparse
import os
from pathlib import Path
import subprocess
import sys

CANDIDATES = {
    "breeze": ("MediaTek-Research/Breeze-ASR-25", "cffe7ccb404d025296a00758d0a33468bec3a9d0", None),
    "cohere": ("CohereLabs/cohere-transcribe-2.0", "e7a14c47621a0b2f905fe22e42f601ac0e218201", 8),
    "small": ("Qwen/Qwen3-ASR-0.6B", "5eb144179a02acc5e5ba31e748d22b0cf3e303b0", 8),
    "large": ("Qwen/Qwen3-ASR-1.7B", "7278e1e70fe206f11671096ffdd38061171dd6e5", 8),
}


def prepare(name, home, fetch):
    os.environ.update(HF_HOME=str(home), HF_HUB_DISABLE_TELEMETRY="1")
    from huggingface_hub import snapshot_download
    repo, revision, bits = CANDIDATES[name]
    source = snapshot_download(repo, token=False, revision=revision, local_files_only=not fetch,
                               allow_patterns=["*.json", "*.safetensors", "*.txt", "*.model", "*.jinja"])
    target = home / repo.replace("/", "--")
    command = [sys.executable, "-m", "mlx_audio.convert", "--model-domain", "stt",
               "--hf-path", source, "--mlx-path", str(target)]
    if bits:
        command.extend(["-q", "--q-bits", str(bits)])
    else:
        command.extend(["--dtype", "float16"])
    subprocess.run(command, check=True, env=dict(os.environ, HF_HUB_OFFLINE="1"))
    print(f"Run tools/bench_asr_backends.py --hf-home {home} --backend mlx-audio --model {target}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", choices=CANDIDATES)
    parser.add_argument("--hf-home", type=Path, default=Path(".hf_cache-bench"))
    parser.add_argument("--fetch", action="store_true", help="Permit public weight download")
    args = parser.parse_args()
    prepare(args.candidate, args.hf_home.resolve(), args.fetch)
