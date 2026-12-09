"""Classifier for double-hand (Samyuta) mudras.

MediaPipe often reports only ONE hand when two hands touch or interlock, so a sample is one
or two detected hands: left-most hand, right-most hand (zeros if absent), their wrist offset,
and a flag saying whether two were seen.

Train (from the repository root):
    python -m evaluation_module.mudra_mlp.two_hand --csv artifacts/hand_landmarks.csv --out artifacts
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import sklearn
from sklearn.metrics import accuracy_score, classification_report
from sklearn.model_selection import StratifiedGroupKFold

from .catalogue import canonical_record, catalogue_digest, dataset_mapping_digest
from .features import FeatureError, MIDDLE_MCP, WRIST, hand_features, validate_hand

SCHEMA = "two-hand-v1"
MODEL_VERSION = "two-hand-0.1-prototype"
BUNDLE_NAME = "mudra_two_hand.joblib"
THRESHOLD = 0.5


def two_hand_features(hands, *, mirror: bool = False) -> np.ndarray:
    """`hands` is a list of one or more (21, 3) landmark sets in pixel units."""
    points = [validate_hand(hand).copy() for hand in hands[:2]]
    if not points:
        raise FeatureError("no hand landmarks")
    if mirror:
        for p in points:
            p[:, 0] *= -1.0
    points.sort(key=lambda p: p[WRIST, 0])
    first = hand_features(points[0])
    if len(points) == 1:
        return np.concatenate([first, np.zeros_like(first), np.zeros(3), [0.0]])
    scale = np.mean([np.linalg.norm(p[MIDDLE_MCP] - p[WRIST]) for p in points])
    offset = (points[1][WRIST] - points[0][WRIST]) / scale
    return np.concatenate([first, hand_features(points[1]), offset, [1.0]])


def load_samples(csv_path: Path):
    import pandas as pd  # training only; the API server does not need it

    df = pd.read_csv(csv_path, low_memory=False)
    records = {name: canonical_record(str(name)) for name in df["label"].unique()}
    df = df[df["label"].map(lambda n: records[n]["category"] == "Samyuta Hasta") & (df["n_hands"] >= 1)]
    df = df.drop_duplicates(subset=["md5"])
    samples, labels, groups = [], [], []
    for _, row in df.iterrows():
        hands = [
            row[[f"h{k}_{axis}{i}" for i in range(21) for axis in "xyz"]].to_numpy(dtype=float)
            for k in range(min(2, int(row["n_hands"])))
        ]
        try:
            two_hand_features(hands)
        except FeatureError:
            continue
        samples.append(hands)
        labels.append(records[row["label"]]["name"])
        groups.append(str(row["phash"]))
    return samples, np.array(labels), np.array(groups)


def train(csv_path: Path, out_dir: Path) -> dict:
    from .train import SEED, make_pipeline

    samples, y, groups = load_samples(csv_path)
    X = np.array([two_hand_features(s) for s in samples])
    X_mirror = np.array([two_hand_features(s, mirror=True) for s in samples])
    # Near-identical photos (same perceptual hash) never cross the train/test boundary.
    splitter = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=SEED)
    tr, te = next(splitter.split(X, y, groups))
    pipe = make_pipeline((128, 64), 1e-3).fit(np.vstack([X[tr], X_mirror[tr]]), np.concatenate([y[tr], y[tr]]))
    pred = pipe.predict(X[te])
    metrics = {
        "test_accuracy": float(accuracy_score(y[te], pred)),
        "train_samples": int(len(tr)),
        "test_samples": int(len(te)),
        "per_class": classification_report(y[te], pred, output_dict=True, zero_division=0),
    }
    metadata = {
        "model_version": MODEL_VERSION,
        "feature_schema_version": SCHEMA,
        "classes": [str(label) for label in pipe.classes_],
        "catalogue_digest": catalogue_digest(),
        "dataset_mapping_digest": dataset_mapping_digest(),
        "runtime_versions": {"numpy": np.__version__, "scikit_learn": sklearn.__version__, "joblib": joblib.__version__},
        "trained_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "limitations": ["Static photos from one dataset; performer and webcam generalisation are untested."],
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    joblib.dump({"pipeline": pipe, "metadata": metadata}, out_dir / BUNDLE_NAME)
    (out_dir / "mudra_two_hand_metrics.json").write_text(
        json.dumps({"metrics": metrics, "metadata": metadata}, indent=2), encoding="utf-8"
    )
    return metrics


def load_bundle(path: Path | str) -> dict:
    """Only load files you trained yourself: joblib files can run code when loaded."""
    bundle = joblib.load(path)
    meta = bundle["metadata"]
    versions = {"numpy": np.__version__, "scikit_learn": sklearn.__version__, "joblib": joblib.__version__}
    if (
        meta.get("feature_schema_version") != SCHEMA
        or meta.get("runtime_versions") != versions
        or meta.get("catalogue_digest") != catalogue_digest()
        or meta.get("dataset_mapping_digest") != dataset_mapping_digest()
    ):
        raise ValueError("two-hand model does not match this code, catalogue or environment; retrain it")
    return bundle


def predict(bundle: dict, hands) -> tuple[str | None, float]:
    """(label, raw score); label is None when the score is below the threshold."""
    proba = bundle["pipeline"].predict_proba(two_hand_features(hands).reshape(1, -1))[0]
    best = int(np.argmax(proba))
    score = float(proba[best])
    return (str(bundle["pipeline"].classes_[best]) if score >= THRESHOLD else None), score


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("--csv", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    result = train(args.csv, args.out)
    print(f"two-hand test accuracy={result['test_accuracy']:.3f} on {result['test_samples']} held-out photos")
