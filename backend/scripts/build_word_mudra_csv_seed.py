"""Add user-supplied word/mudra datasets to the curated seed bundle.

Usage (from repo root):
    python backend/scripts/build_word_mudra_csv_seed.py

The source files are retained under backend/data/seed/imports/. Imported
associations are source-cited to those files but are not teacher-verified.
"""
from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

from app.repositories.knowledge_repository import normalize_concept

ROOT = Path(__file__).resolve().parents[1]
SEED = ROOT / "data" / "seed"
IMPORTS = SEED / "imports"
SOURCE_ID = "src_user_bharatanatyam_word_mudra_csv"
FILES = {
    "Bharatanatyam_Word_Mudra_Database_1000.csv": ("word_mudra_csv", 1000),
    "Bharatanatyam_Verbs_Word_Mudra_Database_1000.csv": ("verb_mudra_csv", 1000),
    "cc.csv": ("word_mudra_csv", 199),
    "Bharatanatyam_Adjectives_Pronouns_Word_Mudra_Database_1000.csv": (
        "adjective_pronoun_word_mudra_xlsx", 1000,
    ),
}
ORIGINAL_FILES = {
    "Bharatanatyam_Adjectives_Pronouns_Word_Mudra_Database_1000.csv": (
        "Bharatanatyam_Adjectives_Pronouns_Word_Mudra_Database_1000.xlsx, sheet 'Word-Mudra Database'"
    ),
}

# These are the spellings used in the supplied files for existing catalogue
# entries. Resolution always ends at a canonical ID present in mudras.json.
CSV_LABEL_ALIASES = {
    "alapadma": "mudra_allapadma",
    "kataka-mukha": "mudra_katakamukha",
    "mrigashirsha": "mudra_mrigasirsha",
    "pushpaputa": "mudra_puspaputa",
}


def _read(path: Path, expected_rows: int) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != ["word", "mudra"]:
            raise ValueError(f"{path.name}: expected exactly word,mudra columns")
        rows = list(reader)
    if len(rows) != expected_rows:
        raise ValueError(f"{path.name}: expected {expected_rows} rows, found {len(rows)}")
    for index, row in enumerate(rows, start=2):
        if not row["word"].strip() or not row["mudra"].strip():
            raise ValueError(f"{path.name}:{index}: word and mudra are required")
    return rows


def build() -> dict[str, int]:
    mudras = json.loads((SEED / "mudras.json").read_text(encoding="utf-8"))
    sources = json.loads((SEED / "sources.json").read_text(encoding="utf-8"))
    mappings = json.loads((SEED / "mappings.json").read_text(encoding="utf-8"))
    catalogue_ids = {row["id"] for row in mudras}
    aliases: dict[str, str] = {}
    for mudra in mudras:
        for label in [mudra["name"], *mudra.get("alternate_names", [])]:
            for variant in label.split("/"):
                normalized = normalize_concept(variant.strip())
                if normalized:
                    previous = aliases.get(normalized)
                    if previous is not None and previous != mudra["id"]:
                        raise ValueError(f"Ambiguous catalogue alias: {variant.strip()}")
                    aliases[normalized] = mudra["id"]
    aliases.update({normalize_concept(name): mudra_id for name, mudra_id in CSV_LABEL_ALIASES.items()})

    existing_pairs = {
        (normalize_concept(row["concept"]), row.get("mudra_id")) for row in mappings
    }
    for row in mappings:
        if row["id"].startswith("map_csv_"):
            row["verification_status"] = "unverified"
    seen_pairs = set(existing_pairs)
    inserted = 0
    skipped_existing = 0
    rows_read = 0
    for filename, (interpretation, expected_rows) in FILES.items():
        for row in _read(IMPORTS / filename, expected_rows):
            rows_read += 1
            word = row["word"].strip()
            supplied_label = row["mudra"].strip()
            concept = normalize_concept(word)
            mudra_id = aliases.get(normalize_concept(supplied_label))
            if not concept or len(concept) > 120:
                raise ValueError(f"Invalid concept in {filename}: {word!r}")
            if mudra_id not in catalogue_ids:
                raise ValueError(f"Unknown catalogue mudra label in {filename}: {supplied_label!r}")
            pair = (concept, mudra_id)
            if pair in seen_pairs:
                skipped_existing += 1
                continue
            provenance = ORIGINAL_FILES.get(filename, filename)
            digest = hashlib.sha256(f"{filename}\0{concept}\0{mudra_id}".encode("utf-8")).hexdigest()[:32]
            mappings.append({
                "id": f"map_csv_{digest}",
                "concept": concept,
                "mudra_id": mudra_id,
                "movement_id": None,
                "relationship_description": "Word-to-mudra association as supplied in the CSV; not independently interpreted.",
                "interpretation_type": interpretation,
                "source_id": SOURCE_ID,
                "evidence_notes": (
                    f"Imported from user-supplied {provenance}; CSV mudra label: {supplied_label}. "
                    "Underlying methodology and traditional usage were not independently validated."
                ),
                "verification_status": "unverified",
            })
            seen_pairs.add(pair)
            inserted += 1

    source = next((row for row in sources if row["id"] == SOURCE_ID), None)
    if source is None:
        source = {
            "id": SOURCE_ID,
            "source_name": "User-supplied Bharatanatyam word-to-mudra CSV files",
            "source_url": None,
            "source_type": "user_supplied_dataset",
            "author_or_organization": "Supplied by the NrityaGuru project owner",
            "publication_date": None,
            "access_date": "2026-10-31",
            "license_or_usage_notes": "Provided for internal project ingestion; reuse and redistribution rights were not independently specified.",
            "reliability_notes": "",
        }
        sources.append(source)
    source["reliability_notes"] = (
        "Contains word-to-mudra, verb-to-mudra, adjective, and pronoun pairs transcribed from user-supplied CSVs and "
        "the Bharatanatyam_Adjectives_Pronouns_Word_Mudra_Database_1000.xlsx workbook. "
        "The dataset methodology and underlying sources were not supplied or independently checked. "
        "Mappings are source-cited to the CSVs but must not be treated as teacher-verified or canonical usage."
    )

    (SEED / "sources.json").write_text(json.dumps(sources, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (SEED / "mappings.json").write_text(json.dumps(mappings, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"csv_rows_read": rows_read, "mapping_rows_added": inserted, "duplicates_skipped": skipped_existing}


if __name__ == "__main__":
    print(build())
