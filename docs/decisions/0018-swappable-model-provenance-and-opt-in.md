# 0018 — Swappable local models with disclosed provenance and explicit opt-in

- **Status:** accepted
- **Decided:** 2026-12-20 by the operator
- **Follows from:** R24, R43, R50, V57, V106, V115
- **Narrows:** [0012](0012-the-asr-model-is-whisper-large-v3-turbo-on-supply-chain-grounds.md) for eligible opt-in backends

The shipping configuration uses strictly non-PRC weights and loader packages. Prefer ungated artifacts and keep inference offline. Default selection, setup and model search must never select or download an opt-in backend.

Operators may explicitly configure local ASR or translation backends of any origin once the project publishes a complete AI-BOM entry and surfaces the active model and its provenance in the settings and beside the corresponding live output. Show `UNVERIFIED` when the runtime artifact cannot be matched to the disclosed revision and quantization. An unverified artifact cannot bypass opt-in admission requirements. Keep model labels outside the verbatim source transcript under R43 and ADR 0017.

## AI-BOM requirements

Each eligible backend needs a public row covering the following fields before admission. Cite the model and loader sources and the measurement evidence.

| Artifact and exact revision | License | Origin organization and country | Gating, token and terms obligations | Quantization and conversion provenance | Measured 16 GB RAM and swap impact | Offline guarantee and verification |
| --- | --- | --- | --- | --- | --- | --- |

Measure with the existing stack on a 16 GB Apple Silicon machine. For translation, include active ASR contention and compare V106 and V115. Runtime uses local artifacts only, with zero phone-home and zero cloud fallback. Any approved acquisition and gated authentication happen separately from inference.

## Provisional admission for testing

A complete AI-BOM row may substitute measured 48 GiB results for the 16 GB
column during screening. Record the host capacity, combined app and helper
peak footprint, swap change and the status **not yet confirmed on 16 GB**.
Stay below 7 GB combined footprint. Keep the backend behind explicit opt-in
and display that status until the pair passes on a real 16 GB M4 during a
video call. Keep all other disclosure, licence and offline checks in effect.

## Implementation boundary

The existing hard refusals in `src/transcriber.py` and `src/model_search.py` remain active until the swappable ASR implementation adds explicit opt-in enforcement and AI-BOM disclosure. ADR 0012 continues to govern the shipped default and remains the historical procurement record. This decision approves the interface and disclosure policy. Each backend needs its own evidence and admission.
