"""Explicit app installs only. A benchmark cache cannot confer admission or opt-in."""
from dataclasses import dataclass
import hashlib
from importlib.util import find_spec
import json
import os
from pathlib import Path
import re

RECEIPT = "installation.json"


def inventory(folder):
    """Hash installed outputs, including converted weights and tokenizer metadata."""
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
        with path.open("rb") as stream:
            files[str(path.relative_to(folder))] = hashlib.file_digest(stream, "sha256").hexdigest()
    return files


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

    def receipt(self, folder):
        if not (folder / self.filename).is_file():
            raise ValueError("Expected model file missing")
        return dict(key=self.key, revision=self.revision, files=inventory(folder))

    def installed(self, home=None):
        """Menu check only. Check the full inventory again on actual load."""
        try:
            folder = self.path(home)
            return (not self.dependency or find_spec(self.dependency) is not None) and all(
                path.is_file() and not path.is_symlink()
                for path in (folder / RECEIPT, folder / self.filename))
        except (OSError, ValueError, ImportError):
            return False

    def verify(self, home=None):
        folder = self.path(home)
        receipt = folder / RECEIPT
        if receipt.is_symlink() or not receipt.is_file():
            raise ValueError("Missing model installation receipt")
        if json.loads(receipt.read_text(encoding="utf8")) != self.receipt(folder):
            raise ValueError("Installed model files changed since setup")
        return folder

    def load(self):
        """Load the selected translator locally, never substituting a different engine."""
        from local_subtitles import Apple, GGUF
        path = self.verify() / self.filename
        if self.key == "T1":
            return Apple(path)
        if self.key in ("T2", "T3", "T4", "T6", "T7"):
            return GGUF(path)
        raise ValueError("Unsupported translator")
