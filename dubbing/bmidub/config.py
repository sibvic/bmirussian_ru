import copy
import tomllib
from pathlib import Path

DEFAULTS = {
    "asr": {
        "model": "large-v3",
        "device": "cuda",
        "compute_type": "int8_float16",
        "language": "ja",
        "beam_size": 5,
    },
    "separate": {
        "model": "model_bs_roformer_ep_317_sdr_12.9755.ckpt",
        "model_dir": "",
    },
    "segments": {
        "pad": 0.3,
        "min_logprob": -1.0,
        "max_no_speech": 0.6,
        "min_similarity": 0.5,
        "replace_logprob": -0.5,
        "max_duration": 12.0,
        "min_duration": 0.3,
        "min_uncovered": 0.6,
        "vad_threshold": 0.5,
    },
    "diarize": {
        "model": "speechbrain/spkrec-ecapa-voxceleb",
        "device": "cuda",
        "threshold": 0.6,
        "num_speakers": 0,
        "min_cluster_duration": 1.0,
        "min_embed_duration": 0.4,
        "reference_clips": 3,
    },
    "translate": {
        "base_url": "https://api.openai.com/v1",
        "model": "gpt-4.1",
        "api_key_env": "OPENAI_API_KEY",
        "json_mode": True,
        "temperature": 0.3,
        "batch_size": 30,
        "context_lines": 10,
        "letters_per_second": 12.0,
        "tolerance": 0.15,
        "notes": "",
    },
    "glossary": {},
}


def _merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


def load_config(*paths: Path | None) -> dict:
    """Defaults, then each existing TOML file in order (later wins)."""
    cfg = copy.deepcopy(DEFAULTS)
    for path in paths:
        if path and Path(path).is_file():
            with open(path, "rb") as f:
                cfg = _merge(cfg, tomllib.load(f))
    return cfg
