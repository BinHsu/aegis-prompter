"""Build the optional pinned CPU-only GGUF loader in the active app virtual environment."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
from urllib.parse import urlsplit

VERSION = "0.3.38"
DIGEST = "0570c9736b5e2a239b651da18687238eeba7fc2369dcdfd8cbb009dc1321e23f"


# pip 25.3+ applies these only inside the isolated PEP 517 build.
BUILD_PINS = (
    "scikit-build-core==0.11.6", "pyproject-metadata==0.9.1", "packaging==25.0",
    "pathspec==0.12.1", "cmake==3.31.6", "ninja==1.11.1.4",
)
RUNTIME_PINS = ("diskcache==5.6.4", "jinja2==3.1.6", "MarkupSafe==3.0.4",
                "typing-extensions==4.16.0")


def cpu_config(source):
    """This release forces Metal on Apple Silicon, overriding command-line switches."""
    for flag in ("GGML_METAL", "GGML_METAL_EMBED_LIBRARY"):
        prefix = f'set({flag} "ON" CACHE BOOL'
        if source.count(prefix) != 1:
            raise ValueError("Unexpected CPU loader build configuration")
        source = source.replace(prefix, f'set({flag} "OFF" CACHE BOOL')
    return source


def prepare(archive):
    with archive.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != DIGEST:
            raise ValueError("Unexpected loader source checksum")
    with tarfile.open(archive) as source:
        source.extractall(archive.parent, filter="data")
    folder = archive.parent / f"llama_cpp_python-{VERSION}"
    config = folder / "CMakeLists.txt"
    config.write_text(cpu_config(config.read_text(encoding="utf8")), encoding="utf8")
    return folder


def main():
    if sys.prefix == sys.base_prefix:
        raise RuntimeError("Run with .venv/bin/python from the app directory")
    curl = ["curl", "-q", "--proto", "=https", "-fsSL"]
    metadata = json.loads(subprocess.check_output(
        curl + [f"https://pypi.org/pypi/llama-cpp-python/{VERSION}/json"]))
    url = next(file["url"] for file in metadata["urls"]
               if file["packagetype"] == "sdist" and file["digests"]["sha256"] == DIGEST)
    if urlsplit(url).hostname != "files.pythonhosted.org":
        raise ValueError("Unexpected loader source host")
    with tempfile.TemporaryDirectory() as tmp:
        archive = Path(tmp) / "source.tar.gz"
        subprocess.run(curl + [url, "-o", str(archive)], check=True)
        folder = prepare(archive)
        pip = [sys.executable, "-m", "pip", "install"]
        constraints = Path(tmp) / "build-constraints.txt"
        constraints.write_text("\n".join(BUILD_PINS) + "\n", encoding="utf8")
        subprocess.run(pip + list(RUNTIME_PINS), check=True)
        subprocess.run(pip + ["--build-constraint", str(constraints), "--no-cache-dir",
                              "--force-reinstall", "--no-deps", str(folder)], check=True)
    from llama_cpp import llama_supports_gpu_offload
    if llama_supports_gpu_offload():
        raise RuntimeError("The installed loader still offers GPU offload")
    print("CPU-only GGUF loader ready.")


if __name__ == "__main__":
    main()
