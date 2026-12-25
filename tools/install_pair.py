"""Prepare reviewed app models under the operator's chosen storage root, without selecting them."""
import argparse
import hashlib
from importlib.util import find_spec
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tools")]
import bootstrap
import model_search
import translation
from local_artifacts import RECEIPT
from fetch_nonspeech_fixtures import PINS
from fetch_screen_model import SOURCES
from prepare_asr_candidate import CANDIDATES
from screen_speech import CONVERTED

SWIFT = ROOT / "tools/apple_translation.swift"


def lookup(key):
    if key == "S1":
        return None
    for model, entry in model_search.LOCAL_ASR.items():
        if entry.artifact and entry.artifact.key == key and entry.complete():
            expected = CANDIDATES[CONVERTED[key]][0] if key in CONVERTED else SOURCES[key][0]
            if model != expected:
                raise ValueError("Speech registry does not match setup source")
            return entry.artifact
    for entry in translation.LOCAL_TRANSLATORS.values():
        if entry.artifact and entry.artifact.key == key:
            return entry.artifact
    raise ValueError(f"{key} has no admitted app entry")


def check_source(spec):
    if spec is None:
        return
    if spec.dependency and find_spec(spec.dependency) is None:
        raise RuntimeError(f"Install the reviewed {spec.dependency} package first")
    if spec.key in CONVERTED:
        _, revision, bits = CANDIDATES[CONVERTED[spec.key]]
        if bits != 8:
            raise ValueError("Unexpected conversion")
    elif spec.key == "T1":
        if not shutil.which("swiftc"):
            raise RuntimeError("Install the macOS developer tools first")
        revision = hashlib.sha256(SWIFT.read_bytes()).hexdigest()
    else:
        _, revision, name = SOURCES[spec.key]
        if name != spec.filename:
            raise ValueError("Unexpected model filename")
    if revision != spec.revision:
        raise ValueError("Registry and installer revision differ")


def whisper(home):
    from huggingface_hub import hf_hub_download
    repo = model_search.FAMILIES[-1]["example"]
    revision, names = PINS[repo]
    ref = home / "hub" / ("models--" + repo.replace("/", "--")) / "refs/main"
    if ref.exists() and ref.read_text().strip() != revision:
        raise ValueError("Existing Whisper revision differs. Use another storage root.")
    for name in names:
        hf_hub_download(repo, name, token=False, revision=revision, cache_dir=str(home / "hub"))
    ref.parent.mkdir(parents=True, exist_ok=True)
    if not ref.exists():
        with ref.open("x") as handle:
            handle.write(revision)


def stage(spec, temp):
    env = dict(os.environ, HF_HOME=str(temp), HF_HUB_DISABLE_IMPLICIT_TOKEN="1",
               HF_HUB_DISABLE_TELEMETRY="1")
    if spec.key in CONVERTED:
        name = CONVERTED[spec.key]
        subprocess.run([sys.executable, str(ROOT / "tools/prepare_asr_candidate.py"), name,
                        "--hf-home", str(temp), "--fetch"], env=env, check=True,
                       stdout=subprocess.DEVNULL)
        return temp / CANDIDATES[name][0].replace("/", "--")
    folder = temp / spec.key
    if spec.key == "T1":
        folder.mkdir()
        subprocess.run(["swiftc", "-O", str(SWIFT), "-o", str(folder / spec.filename)], check=True)
    else:
        from fetch_screen_model import fetch
        fetch(spec.key, home=temp)
    return folder


def install(home, spec):
    if spec is None:
        whisper(home)
        return
    target = spec.path(home)
    if target.exists():
        spec.verify(home, full=True, upgrade=True)
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as work:
        folder = stage(spec, Path(work))
        receipt = spec.receipt(folder)
        (folder / RECEIPT).write_text(json.dumps(receipt, sort_keys=True), encoding="utf8")
        folder.rename(target)


def model_home(root):
    """Resolve only the configured model subtree. Never inspect user settings or recordings."""
    home = Path(bootstrap.derive_paths(str(root))["models"])
    forbidden = {"history", "context", "logs", ".env", ".hf_cache-bench"}
    if not home.is_absolute() or forbidden.intersection(part.casefold() for part in home.parts):
        raise ValueError("Use a dedicated app storage root")
    resolved = home.resolve()
    if (forbidden.intersection(part.casefold() for part in resolved.parts)
            or resolved.parent.parent != home.parent.parent.resolve()):
        raise ValueError("Unexpected app model location")
    return resolved


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ids", nargs="+", help="One speech and/or one translation ID")
    parser.add_argument("--storage-root", required=True, type=Path)
    args = parser.parse_args()
    if len(args.ids) > 2 or len(set(key[:1] for key in args.ids)) != len(args.ids):
        parser.error("Choose at most one ID of each type")
    if len(args.ids) == 2:
        reason = translation.BLOCKED_PAIRS.get(tuple(sorted(args.ids)))
        if reason:
            parser.error(reason)
    home = model_home(args.storage_root)
    specs = [lookup(key) for key in args.ids]
    for spec in specs:
        check_source(spec)
    for key, spec in zip(args.ids, specs):
        install(home, spec)
        print(key, "installed. Selection and opt-in are unchanged.")


if __name__ == "__main__":
    main()
