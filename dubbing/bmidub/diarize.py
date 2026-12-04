"""Label speakers by clustering per-segment voice embeddings."""
import re
from pathlib import Path
from typing import Callable

import numpy as np

from .audio import slice_audio, write_wav
from .project import Segment

UNKNOWN = "?"


def _normalize(x: np.ndarray) -> np.ndarray:
    return x / np.maximum(np.linalg.norm(x, axis=-1, keepdims=True), 1e-9)


def cluster(embeddings: np.ndarray, threshold: float, num_speakers: int = 0) -> np.ndarray:
    """Agglomerative clustering on cosine distance; returns labels 0..k-1."""
    if len(embeddings) == 0:
        return np.zeros(0, dtype=int)
    if len(embeddings) == 1:
        return np.zeros(1, dtype=int)
    from sklearn.cluster import AgglomerativeClustering

    if num_speakers:
        model = AgglomerativeClustering(n_clusters=min(num_speakers, len(embeddings)), metric="cosine", linkage="average")
    else:
        model = AgglomerativeClustering(n_clusters=None, metric="cosine", linkage="average", distance_threshold=threshold)
    return model.fit_predict(_normalize(embeddings))


def assign_speakers(
    segments: list[Segment],
    embed: Callable[[Segment], np.ndarray | None],
    cfg: dict,
    keep_existing: bool = True,
) -> None:
    targets = [s for s in segments if not (keep_existing and s.speaker)]
    embedded = []
    for seg in targets:
        if seg.duration >= cfg["min_embed_duration"]:
            vec = embed(seg)
            if vec is not None:
                embedded.append((seg, np.asarray(vec, dtype=np.float32).ravel()))
    core = [(s, v) for s, v in embedded if s.duration >= cfg["min_cluster_duration"]] or embedded
    if not core:
        for seg in targets:
            seg.speaker = UNKNOWN
        return

    labels = cluster(np.stack([v for _, v in core]), cfg["threshold"], cfg["num_speakers"])
    centroids = {lab: _normalize(np.mean([v for (_, v), l in zip(core, labels) if l == lab], axis=0))
                 for lab in set(labels.tolist())}

    order = {}
    for (seg, _), lab in sorted(zip(core, labels), key=lambda p: p[0][0].start):
        order.setdefault(lab, f"SPK{len(order) + 1}")

    by_id = {id(s): v for s, v in embedded}
    for seg in targets:
        vec = by_id.get(id(seg))
        if vec is None:
            seg.speaker = UNKNOWN
            continue
        sims = {lab: float(_normalize(vec) @ c) for lab, c in centroids.items()}
        seg.speaker = order[max(sims, key=sims.get)]


def safe_dirname(name: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")
    return cleaned or "_"


def export_reference_clips(segments: list[Segment], vocals: np.ndarray, out_dir: Path, per_speaker: int) -> None:
    """Save the longest clean clips of each speaker; later stages use them as voice references."""
    clean = [s for s in segments if s.speaker and s.speaker != UNKNOWN and not s.skip
             and not set(s.flags) & {"overlap", "low_conf", "no_speech", "mismatch"}]
    for speaker in sorted({s.speaker for s in clean}):
        best = sorted((s for s in clean if s.speaker == speaker), key=lambda s: -s.duration)[:per_speaker]
        folder = out_dir / safe_dirname(speaker)
        for seg in best:
            write_wav(folder / f"{seg.id}.wav", slice_audio(vocals, seg.start, seg.end))
            (folder / f"{seg.id}.txt").write_text(seg.ja, encoding="utf-8")


class SpeechBrainEmbedder:
    def __init__(self, cfg: dict, vocals: np.ndarray, cache_dir: Path):
        import torch
        from speechbrain.inference.speaker import EncoderClassifier
        from speechbrain.utils.fetching import LocalStrategy

        device = cfg["device"] if cfg["device"] != "cuda" or torch.cuda.is_available() else "cpu"
        self.torch = torch
        self.vocals = vocals
        self.model = EncoderClassifier.from_hparams(
            source=cfg["model"], savedir=str(cache_dir / cfg["model"].replace("/", "_")),
            run_opts={"device": device}, local_strategy=LocalStrategy.COPY,
        )

    def __call__(self, seg: Segment) -> np.ndarray | None:
        clip = slice_audio(self.vocals, seg.start, seg.end)
        if len(clip) == 0:
            return None
        with self.torch.no_grad():
            emb = self.model.encode_batch(self.torch.from_numpy(clip).unsqueeze(0))
        return emb.squeeze().cpu().numpy()
