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
import re
import zipfile
import xml.etree.ElementTree as ET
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
XLSX_FILES = {
    "bharatanatyam_5000_additional_words.xlsx": ("additional_word_mudra_xlsx", 5000),
}
ORIGINAL_FILES = {
    "Bharatanatyam_Adjectives_Pronouns_Word_Mudra_Database_1000.csv": (
        "Bharatanatyam_Adjectives_Pronouns_Word_Mudra_Database_1000.xlsx, sheet 'Word-Mudra Database'"
    ),
    "bharatanatyam_5000_additional_words.xlsx": "bharatanatyam_5000_additional_words.xlsx, sheet 'Additional 5000 Words'",
}

# These are the spellings used in the supplied files for existing catalogue
# entries. Resolution always ends at a canonical ID present in mudras.json.
CSV_LABEL_ALIASES = {
    "shankha": "mudra_shanka",
    "alapadma": "mudra_allapadma",
    "kataka-mukha": "mudra_katakamukha",
    "mrigashirsha": "mudra_mrigasirsha",
    "pushpaputa": "mudra_puspaputa",
    "sarpashirsha": "mudra_sarpasirsha",
}


def _read_xlsx(path: Path, expected_rows: int) -> list[dict[str, str]]:
    """Read the simple two-column workbook without requiring an Excel package."""
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
          "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
          "p": "http://schemas.openxmlformats.org/package/2006/relationships"}
    with zipfile.ZipFile(path) as archive:
        workbook = ET.fromstring(archive.read("xl/workbook.xml"))
        sheet = next((node for node in workbook.findall("m:sheets/m:sheet", ns)
                      if node.attrib.get("name") == "Additional 5000 Words"), None)
        if sheet is None:
            raise ValueError(f"{path.name}: expected sheet 'Additional 5000 Words'")
        rel_id = sheet.attrib[f"{{{ns['r']}}}id"]
        rels = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
        target = next((node.attrib["Target"] for node in rels.findall("p:Relationship", ns)
                       if node.attrib.get("Id") == rel_id), None)
        if not target:
            raise ValueError(f"{path.name}: worksheet relationship is missing")
        sheet_path = target.lstrip("/") if target.startswith("/") else f"xl/{target}"
        if not sheet_path.startswith("xl/"):
            sheet_path = f"xl/{sheet_path}"
        strings = []
        if "xl/sharedStrings.xml" in archive.namelist():
            shared = ET.fromstring(archive.read("xl/sharedStrings.xml"))
            strings = ["".join(t.text or "" for t in item.findall(".//m:t", ns))
                       for item in shared.findall("m:si", ns)]
        root = ET.fromstring(archive.read(sheet_path))

        def value(cell: ET.Element) -> str:
            cell_type = cell.attrib.get("t")
            if cell_type == "inlineStr":
                return "".join(t.text or "" for t in cell.findall(".//m:t", ns))
            raw = cell.find("m:v", ns)
            if raw is None or raw.text is None:
                return ""
            return strings[int(raw.text)] if cell_type == "s" else raw.text

        rows = []
        for row in root.findall("m:sheetData/m:row", ns):
            cells = {}
            for cell in row.findall("m:c", ns):
                match = re.match(r"([A-Z]+)", cell.attrib.get("r", ""))
                if match:
                    col = match.group(1)
                    cells[col] = value(cell)
            if cells:
                rows.append((cells.get("A", "").strip(), cells.get("B", "").strip()))
    if not rows or rows[0] != ("Word", "Mudra"):
        raise ValueError(f"{path.name}: expected Word,Mudra headers")
    data = rows[1:]
    if len(data) != expected_rows:
        raise ValueError(f"{path.name}: expected {expected_rows} rows, found {len(data)}")
    if any(not word or not mudra for word, mudra in data):
        raise ValueError(f"{path.name}: word and mudra are required on every row")
    return [{"word": word, "mudra": mudra} for word, mudra in data]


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
                "id": f"map_csv_{digest}", "concept": concept, "mudra_id": mudra_id,
                "movement_id": None,
                "relationship_description": "Word-to-mudra association as supplied in the source workbook; not independently interpreted.",
                "interpretation_type": interpretation, "source_id": SOURCE_ID,
                "evidence_notes": (
                    f"Imported from user-supplied {provenance}; workbook mudra label: {supplied_label}. "
                    "Underlying methodology and traditional usage were not independently validated."
                ),
                "verification_status": "unverified",
            })
            seen_pairs.add(pair)
            inserted += 1
    for filename, (interpretation, expected_rows) in XLSX_FILES.items():
        for row in _read_xlsx(IMPORTS / filename, expected_rows):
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
                "relationship_description": "Word-to-mudra association as supplied in the source file; not independently interpreted.",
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
            "source_name": "User-supplied Bharatanatyam word-to-mudra datasets",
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
        "Contains word-to-mudra, verb-to-mudra, adjective, pronoun, and additional word associations transcribed from user-supplied CSVs and workbooks, including "
        "the Bharatanatyam_Adjectives_Pronouns_Word_Mudra_Database_1000.xlsx and bharatanatyam_5000_additional_words.xlsx workbooks. "
        "The dataset methodology and underlying sources were not supplied or independently checked. "
        "Mappings are source-cited to the supplied files but must not be treated as teacher-verified or canonical usage."
    )

    (SEED / "sources.json").write_text(json.dumps(sources, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (SEED / "mappings.json").write_text(json.dumps(mappings, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"source_rows_read": rows_read, "mapping_rows_added": inserted, "duplicates_skipped": skipped_existing}


if __name__ == "__main__":
    print(build())
