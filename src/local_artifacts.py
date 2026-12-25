"""Explicit app installs only. A benchmark cache cannot confer admission or opt-in."""
from dataclasses import dataclass
import hashlib
from importlib.util import find_spec
import json
import os
from pathlib import Path
import re

RECEIPT = "installation.json"


def inventory(folder, *, full):
    """Always collect metadata. Only read model contents for full checks."""
    manifest = {}
    files = {}
    for path in sorted(folder.rglob("*")):
        if path.name.casefold() in ("history", "context", "logs", ".env"):
            raise ValueError("Unexpected private entry in model installation")
        if path.is_symlink():
            raise ValueError("Unexpected link in model installation")
        if path.is_dir() or path == folder / RECEIPT:
            continue
        if not path.is_file():
            raise ValueError("Unexpected model file type")
        name = str(path.relative_to(folder))
        info = path.stat()
        manifest[name] = [info.st_size, info.st_mtime_ns]
        if full:
            with path.open("rb") as stream:
                files[name] = hashlib.file_digest(stream, "sha256").hexdigest()
    return manifest, files


@dataclass(frozen=True)
class Artifact:
    key: str
    revision: str
    filename: str
    dependency: str = ""

    def __post_init__(self):
        if (not re.fullmatch("[ST][1-9]", self.key)
                or not re.fullmatch("[0-9a-f]{40}|[0-9a-f]{64}", self.revision)
                or not re.fullmatch("[A-Za-z0-9][A-Za-z0-9._-]*", self.filename)):
            raise ValueError("Invalid installed artifact identity")

    def path(self, home=None):
        home = home or os.environ.get("HF_HOME")
        if not home or not Path(home).is_absolute():
            raise ValueError("Configure a storage root first")
        base = Path(home).resolve()
        folder = base / "reviewed" / self.key / self.revision
        if folder.resolve() != folder:
            raise ValueError("Unexpected link in model path")
        return folder

    def receipt(self, folder, *, full=True):
        if not (folder / self.filename).is_file():
            raise ValueError("Expected model file missing")
        manifest, files = inventory(folder, full=full)
        return dict(key=self.key, revision=self.revision, manifest=manifest, files=files)

    def installed(self, home=None):
        """Menu check only. Check the full inventory again on actual load."""
        try:
            folder = self.path(home)
            return (not self.dependency or find_spec(self.dependency) is not None) and all(
                path.is_file() and not path.is_symlink()
                for path in (folder / RECEIPT, folder / self.filename))
        except (OSError, ValueError, ImportError):
            return False

    def verify(self, home=None, *, full=False, upgrade=False):
        folder = self.path(home)
        receipt = folder / RECEIPT
        if receipt.is_symlink() or not receipt.is_file():
            raise ValueError("Missing model installation receipt")
        saved = json.loads(receipt.read_text(encoding="utf8"))
        if not isinstance(saved, dict) or not isinstance(saved.get("files"), dict):
            raise ValueError("Invalid model installation receipt")
        legacy = "manifest" not in saved
        # The Apple helper is executable and small enough to hash on every load.
        full = (full or upgrade or legacy or self.key == "T1"
                or os.environ.get("AEGIS_VERIFY_SHA256", "").lower() in ("true", "1"))
        current = self.receipt(folder, full=full)
        if legacy:
            saved["manifest"] = current["manifest"]
        if saved["manifest"] != current["manifest"]:
            raise ValueError("Installed model files changed since setup")
        if not full:
            if (saved["files"].keys() != current["manifest"].keys()
                    or not all(isinstance(v, str) and re.fullmatch("[0-9a-f]{64}", v)
                               for v in saved["files"].values())):
                raise ValueError("Invalid model installation hashes")
            current["files"] = saved["files"]
        if saved != current:
            raise ValueError("Installed model files changed since setup")
        if legacy and upgrade:
            import tempfile
            with tempfile.NamedTemporaryFile(mode="w", dir=folder, delete=False) as tmp:
                json.dump(current, tmp, sort_keys=True)
            Path(tmp.name).replace(receipt)
        return folder

    def load(self, target):
        """Load the selected translator locally, never substituting a different engine."""
        from local_subtitles import Apple, GGUF
        path = self.verify() / self.filename
        if self.key == "T1":
            return Apple(path, target)
        if self.key in ("T2", "T3", "T4", "T6", "T7"):
            return GGUF(path)
        raise ValueError("Unsupported translator")
