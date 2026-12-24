"""Anonymous benchmark-only downloads. No model code or operator settings."""
import os
from pathlib import Path

PINS = {
    "tencent/Hy-MT2-1.8B-GGUF": "6c541cd9ceb0f6ae60efb2c29fb597a498203db1",
    "Helsinki-NLP/opus-mt-en-zh": "68e1208cb5c05563fa24b83785b660c65ba7b047",
    "Helsinki-NLP/opus-mt-zh-en": "badebd2bdd4cdfde141a969df82a0f2c4e3b1dfe",
    "tencent/Hy-MT2-1.8B": "2518b5470cae9c6752518a7b2d2cdbebcde2e622",
}


def prepare_audio(home):
    from huggingface_hub import hf_hub_download
    import build_conversation_fixture as corpus
    import soundfile as sf
    for repo, revision, files in [
        ("CAiRE/ASCEND", "737e9800ae31be9932ba8464c80366559bd28424", [corpus.SPLIT_FILE]),
        ("ivrit-ai/pyannote-segmentation-3.0", "2a6b1347edb11dcf022a5b87162739a07232c90d",
         ["pytorch_model.bin", "config.yaml"]),
        ("mlx-community/whisper-large-v3-turbo", "a4aaeec0636e6fef84abdcbe3544cb2bf7e9f6fb",
         ["config.json", "weights.safetensors"]),
    ]:
        for name in files:
            path = Path(hf_hub_download(repo, name, token=False, revision=revision,
                                        repo_type="dataset" if repo == corpus.DATASET else "model"))
        refs = next(p for p in path.parents if p.name == "snapshots").parent / "refs"
        refs.mkdir(exist_ok=True)
        (refs / "main").write_text(revision)
    corpus.OUT_ROOT = str(home / "conversation")
    corpus.BAKEOFF_CACHE = str(home / "hub")
    corpus.build(3, 5, offline=True)
    pcm, sr = sf.read(home / "conversation/track_A.wav", frames=45*16000, dtype="int16")
    assert sr == 16000 and len(pcm) == 45*sr
    sf.write(home / "translation.wav", pcm, sr)


def fetch():
    home = Path(".hf_cache-bench").resolve()
    os.environ.update(HF_HOME=str(home), HF_HUB_DISABLE_TELEMETRY="1")
    from huggingface_hub import snapshot_download
    for repo, revision in PINS.items():
        patterns = ["*Q4_K_M.gguf"] if repo.endswith("GGUF") else [
            "*.json", "*.spm", "*.safetensors", "*.jinja", "*.txt"]
        snapshot_download(repo, revision=revision, token=False, allow_patterns=patterns,
                          local_dir=home / repo.split("/")[-1])
        print(repo, "ready", flush=True)
    prepare_audio(home)


if __name__ == "__main__":
    fetch()
