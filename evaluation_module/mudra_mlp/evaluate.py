"""Evaluate a saved MLP bundle on the trainer's untouched grouped test split.

Run from the repository root:
  python -m evaluation_module.mudra_mlp.evaluate \
    --csv evaluation_module/data/hand_landmarks.csv \
    --bundle artifacts/mudra_mlp.joblib \
    --out evaluation_module/evaluation/results

This script does not fit or tune a model. It reconstructs the exact deterministic
StratifiedGroupKFold train/validation/test split used by train.py, then evaluates
the saved bundle only on the test partition.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import tempfile

os.environ.setdefault("MPLCONFIGDIR", str(Path(tempfile.gettempdir()) / "nrityaguru-matplotlib"))
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.metrics import (accuracy_score, classification_report, confusion_matrix,
                             precision_recall_fscore_support, top_k_accuracy_score)
from sklearn.model_selection import StratifiedGroupKFold

from .catalogue import asamyuta_names, catalogue
from .features import hand_features
from .predict import load_bundle
from .train import SEED, load_dataset


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _split(labels: np.ndarray, groups: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    indices = np.arange(len(labels))
    outer = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=SEED)
    train_validation, test = next(outer.split(indices, labels, groups))
    inner = StratifiedGroupKFold(n_splits=4, shuffle=True, random_state=SEED + 1)
    train_relative, validation_relative = next(inner.split(
        train_validation, labels[train_validation], groups[train_validation]
    ))
    train = train_validation[train_relative]
    validation = train_validation[validation_relative]
    if (set(groups[train]) & set(groups[validation]) or
            set(groups[train]) & set(groups[test]) or
            set(groups[validation]) & set(groups[test])):
        raise RuntimeError("perceptual-hash groups overlap between train, validation and test")
    return train, validation, test


def evaluate(csv_path: Path, bundle_path: Path, output_dir: Path) -> dict:
    raw, labels, groups, dataset_info = load_dataset(csv_path, None)
    train_indices, validation_indices, test_indices = _split(labels, groups)
    bundle = load_bundle(bundle_path)
    model = bundle["pipeline"]
    fitted_mlp = model.named_steps.get("mlp")
    metadata = bundle["metadata"]
    model_classes = [str(label) for label in model.classes_]
    if model_classes != metadata.get("classes"):
        raise ValueError("model classes do not match the saved class mapping")
    if set(np.unique(labels)) != set(model_classes):
        raise ValueError("dataset-supported classes differ from the trained bundle; refusing mismatched evaluation")

    features = np.asarray([hand_features(row) for row in raw])
    y_test = labels[test_indices]
    test_features = features[test_indices]
    probabilities = model.predict_proba(test_features)
    predictions = np.asarray(model_classes, dtype=object)[np.argmax(probabilities, axis=1)]
    accuracy = float(accuracy_score(y_test, predictions))
    precision, recall, f1, support = precision_recall_fscore_support(
        y_test, predictions, labels=model_classes, zero_division=0
    )
    macro = precision_recall_fscore_support(y_test, predictions, labels=model_classes,
                                            average="macro", zero_division=0)
    weighted = precision_recall_fscore_support(y_test, predictions, labels=model_classes,
                                               average="weighted", zero_division=0)
    cm = confusion_matrix(y_test, predictions, labels=model_classes)
    report = classification_report(y_test, predictions, labels=model_classes,
                                   output_dict=True, zero_division=0)
    top3 = float(top_k_accuracy_score(y_test, probabilities, k=3, labels=model_classes)) if len(model_classes) >= 3 else None

    train_prediction = model.predict(features[train_indices])
    validation_prediction = model.predict(features[validation_indices])
    train_accuracy = float(accuracy_score(labels[train_indices], train_prediction))
    train_macro_f1 = float(precision_recall_fscore_support(
        labels[train_indices], train_prediction, labels=model_classes, average="macro", zero_division=0
    )[2])
    validation_accuracy = float(accuracy_score(labels[validation_indices], validation_prediction))
    validation_macro_f1 = float(precision_recall_fscore_support(
        labels[validation_indices], validation_prediction, labels=model_classes, average="macro", zero_division=0
    )[2])

    output_dir.mkdir(parents=True, exist_ok=True)
    report_frame = pd.DataFrame(report).transpose().rename_axis("class_or_average").reset_index()
    report_frame.to_csv(output_dir / "classification_report.csv", index=False)
    per_class = pd.DataFrame({
        "mudra": model_classes,
        "precision": precision,
        "recall": recall,
        "f1_score": f1,
        "test_samples": support.astype(int),
    })
    per_class.to_csv(output_dir / "per_class_metrics.csv", index=False)

    figure_size = max(10, min(24, len(model_classes) * 0.62))
    fig, ax = plt.subplots(figsize=(figure_size, figure_size * 0.82))
    image = ax.imshow(cm, interpolation="nearest", cmap="Blues")
    fig.colorbar(image, ax=ax, fraction=0.046, pad=0.04)
    ax.set(xticks=np.arange(len(model_classes)), yticks=np.arange(len(model_classes)),
           xticklabels=model_classes, yticklabels=model_classes,
           xlabel="Predicted mudra", ylabel="True mudra", title="MLP held-out test confusion matrix")
    plt.setp(ax.get_xticklabels(), rotation=60, ha="right", rotation_mode="anchor")
    if len(model_classes) <= 30:
        midpoint = cm.max() / 2 if cm.size else 0
        for row in range(cm.shape[0]):
            for column in range(cm.shape[1]):
                ax.text(column, row, str(cm[row, column]), ha="center", va="center",
                        color="white" if cm[row, column] > midpoint else "black", fontsize=7)
    fig.tight_layout()
    fig.savefig(output_dir / "confusion_matrix.png", dpi=180)
    plt.close(fig)

    all_catalogue_names = [item["name"] for item in catalogue()[0]]
    missing_classes = sorted(set(all_catalogue_names) - set(model_classes))
    observed_support = {name: int(value) for name, value in zip(model_classes, support)}
    catalogue_test_support = {name: observed_support.get(name, 0) for name in all_catalogue_names}
    confusions = []
    for row, true_name in enumerate(model_classes):
        for column, predicted_name in enumerate(model_classes):
            if row != column and cm[row, column] > 0:
                confusions.append({"true": true_name, "predicted": predicted_name,
                                   "count": int(cm[row, column])})
    confusions.sort(key=lambda item: item["count"], reverse=True)
    selected_validation = next((item for item in metadata.get("grid_results", [])
                                if item.get("hidden_layer_sizes") == metadata.get("best_config", {}).get("hidden_layer_sizes")
                                and item.get("alpha") == metadata.get("best_config", {}).get("alpha")), None)
    report_json = {
        "model": {"path": str(bundle_path), "sha256": _sha256(bundle_path),
                  "version": metadata.get("model_version"), "architecture": {
                      "type": "sklearn.neural_network.MLPClassifier",
                      "hidden_layer_sizes": metadata.get("best_config", {}).get("hidden_layer_sizes"),
                      "activation": "relu", "solver": "adam", "feature_count": len(metadata.get("feature_names", [])),
                      "feature_schema": metadata.get("feature_schema_version")}},
        "dataset": {"path": str(csv_path), "sha256": _sha256(csv_path),
                    "source_samples_after_training_filters": len(labels), "dataset_report": dataset_info},
        "split": {"method": "StratifiedGroupKFold, grouped by 64-bit perceptual hash",
                  "seed": SEED, "train_samples": len(train_indices),
                  "validation_samples": len(validation_indices), "test_samples": len(test_indices),
                  "train_groups": len(set(groups[train_indices])),
                  "validation_groups": len(set(groups[validation_indices])),
                  "test_groups": len(set(groups[test_indices])),
                  "test_groups_overlap_train_or_validation": False,
                  "validation_accuracy": validation_accuracy, "validation_macro_f1": validation_macro_f1,
                  "validation_macro_f1_recorded_during_model_selection": selected_validation.get("val_macro_f1") if selected_validation else None},
        "metrics": {"accuracy": accuracy, "top_3_accuracy": top3,
                    "macro_precision": float(macro[0]), "macro_recall": float(macro[1]), "macro_f1": float(macro[2]),
                    "weighted_precision": float(weighted[0]), "weighted_recall": float(weighted[1]),
                    "weighted_f1": float(weighted[2]),
                    "train_accuracy_descriptive_only": train_accuracy,
                    "train_macro_f1_descriptive_only": train_macro_f1,
                    "training_loss_final_epoch": (float(fitted_mlp.loss_curve_[-1])
                                                   if fitted_mlp is not None and getattr(fitted_mlp, "loss_curve_", None)
                                                   else None),
                    "training_loss_epochs": (len(fitted_mlp.loss_curve_)
                                             if fitted_mlp is not None and getattr(fitted_mlp, "loss_curve_", None)
                                             else None),
                    "validation_loss": None,
                    "loss_note": "The fitted sklearn MLP stores its final training loss. Validation loss was not recorded; model selection used validation macro F1."},
        "classes": {"trained_class_count": len(model_classes), "trained_classes": model_classes,
                    "full_catalogue_class_count": len(all_catalogue_names),
                    "unsupported_catalogue_classes": missing_classes,
                    "test_samples_per_class": catalogue_test_support},
        "confusion_pairs_top": confusions[:20],
        "limitations": ["Dataset has no performer/video identity; this grouped image holdout does not test new-dancer generalization.",
                        "Raw MLP scores are not calibrated probabilities.",
                        "Training and validation losses were not recorded."],
    }
    (output_dir / "metrics.json").write_text(json.dumps(report_json, indent=2), encoding="utf-8")
    print(f"Held-out test: {len(test_indices)} samples, {len(model_classes)} trained classes")
    print(f"Accuracy: {accuracy:.4f} | Top-3 accuracy: {top3:.4f}" if top3 is not None else f"Accuracy: {accuracy:.4f}")
    print(f"Macro P/R/F1: {macro[0]:.4f} / {macro[1]:.4f} / {macro[2]:.4f}")
    print(f"Weighted P/R/F1: {weighted[0]:.4f} / {weighted[1]:.4f} / {weighted[2]:.4f}")
    print(f"Train accuracy (descriptive): {train_accuracy:.4f} | Validation accuracy: {validation_accuracy:.4f}")
    print("\nPer-class test report:")
    print(pd.DataFrame(report).transpose().to_string(float_format=lambda value: f"{value:.3f}"))
    print(f"\nUnsupported catalogue classes ({len(missing_classes)}): {', '.join(missing_classes)}")
    print("\nLargest off-diagonal confusions:")
    for item in confusions[:10]:
        print(f"  {item['true']} → {item['predicted']}: {item['count']}")
    print(f"\nSaved classification_report.csv, per_class_metrics.csv, confusion_matrix.png and metrics.json to {output_dir}")
    return report_json


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--csv", type=Path, default=Path("evaluation_module/data/hand_landmarks.csv"))
    parser.add_argument("--bundle", type=Path, default=Path("artifacts/mudra_mlp.joblib"))
    parser.add_argument("--out", type=Path, default=Path("evaluation_module/evaluation/results"))
    args = parser.parse_args()
    evaluate(args.csv, args.bundle, args.out)


if __name__ == "__main__":
    main()
