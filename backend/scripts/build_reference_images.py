"""Build one reference photo per mudra from the local Kaggle dataset (CC BY-SA 4.0).

Usage (from backend/):  python -m scripts.build_reference_images --dataset <class-folders dir>

PICKS were chosen by eye from candidate frames; they are not teacher-verified. To change a
photo, edit its file name here and run again. Mudras with no dataset folder can be covered by
placing your own <mudra_id>.jpg in data/assets/reference/ before running.
"""
import argparse
import json
import os
import re
from pathlib import Path

import cv2
import numpy as np

BACKEND = Path(__file__).resolve().parents[1]
OUT = BACKEND / "data" / "assets" / "reference"
SEED = BACKEND / "data" / "seed"

# dataset folder -> index among the eight candidate frames (see _candidates)
PICKS = {
    'Alapadmam(1)': 'Alapadmam_164.jpg',
    'Anjali(1)': 'Anjali_30.jpg',
    'Aralam(1)': 'Aralam_614.jpg',
    'Ardhachandran(1)': 'Ardhachandran_59.jpg',
    'Ardhapathaka(1)': 'Ardhapathaka_280.jpg',
    'Berunda(1)': 'Berunda  _132.jpg',
    'Bramaram(1)': 'Bramaram_244.jpg',
    'Chakra(1)': 'Chakra _203.jpg',
    'Chandrakala(1)': 'Chandrakala_131.jpg',
    'Chaturam(1)': 'Chaturam_119.jpg',
    'Garuda(1)': 'Garuda  _275.jpg',
    'Hamsapaksha(1)': 'Hamsapaksha_116.jpg',
    'Hamsasyam(1)': 'Hamsasyam_390.jpg',
    'Kangulam(1)': 'Kangulam_40.jpg',
    'Kapith(1)': 'Kapith_271.jpg',
    'Kapotham(1)': 'Kapotham_376.jpg',
    'Karkatta(1)': 'Karkatta _450.jpg',
    'Kartariswastika(1)': 'Kartariswastika _209.jpg',
    'Katakamukha_1': 'Katakamukha 1_365.jpg',
    'Katakavardhana(1)': 'Katakavardhana _531.jpg',
    'Katrimukha(1)': 'Katrimukha_346.jpg',
    'Khatva(1)': 'Khatva  _94.jpg',
    'Kilaka(1)': 'Kilaka  _152.jpg',
    'Kurma(1)': 'Kurma  _123.jpg',
    'Matsya(1)': 'Matsya  _526.jpg',
    'Mayura(1)': 'Mayura_218.jpg',
    'Mrigasirsha(1)': 'Mrigasirsha_214.jpg',
    'Mukulam(1)': 'Mukulam_248.jpg',
    'Mushti(1)': 'Mushti_376.jpg',
    'Nagabandha(1)': 'Nagabandha  _398.jpg',
    'Padmakosha(1)': 'Padmakosha_126.jpg',
    'Pasha(1)': 'Pasha  _376.jpg',
    'Pathaka(1)': 'Pathaka_436.jpg',
    'Pushpaputa(1)': 'Pushpaputa _0.jpg',
    'Sakata(1)': 'Sakata _110.jpg',
    'Samputa(1)': 'Samputa  _248.jpg',
    'Sarpasirsha(1)': 'Sarpasirsha_86.jpg',
    'Shanka(1)': 'Shanka _37.jpg',
    'Shivalinga(1)': 'Shivalinga _244.jpg',
    'Shukatundam(1)': 'Shukatundam_414.jpg',
    'Sikharam(1)': 'Sikharam_94.jpg',
    'Simhamukham(1)': 'Simhamukham_13.jpg',
    'Suchi(1)': 'Suchi_37.jpg',
    'Swastikam(1)': 'Swastika\u200bm _38.jpg',
    'Tamarachudam(1)': 'Tamarachudam_200.jpg',
    'Tripathaka(1)': 'Tripathaka_112.jpg',
    'Trishulam(1)': 'Trishulam_129.jpg',
    'Varaha(1)': 'Varaha  _466.jpg',
}


def build(dataset: Path) -> list[str]:
    OUT.mkdir(parents=True, exist_ok=True)
    mapping = json.loads((SEED / "dataset_mapping.json").read_text(encoding="utf-8"))
    for entry in mapping["class_folders"]:
        folder, mudra_id = entry["dataset_folder"], entry["mudra_id"]
        # The three Katakamukha folders share one catalogue entry; only _1 is listed in PICKS.
        if folder not in PICKS:
            continue
        source = dataset / folder / PICKS[folder]
        # np.fromfile/tofile: OpenCV's own file IO fails on some non-ASCII names on Windows.
        image = cv2.imdecode(np.fromfile(source, np.uint8), cv2.IMREAD_COLOR)
        if image is None:
            raise SystemExit(f"Could not read {source}")
        small = cv2.resize(image, (640, 480), interpolation=cv2.INTER_AREA)
        cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, 85])[1].tofile(OUT / f"{mudra_id}.jpg")

    # Point each seed record at its image, editing only that line so the file keeps its layout.
    path = SEED / "mudras.json"
    text = path.read_text(encoding="utf-8")
    missing = []
    for record in json.loads(text):
        mudra_id = record["id"]
        if not (OUT / f"{mudra_id}.jpg").is_file():
            missing.append(record["name"])
            continue
        pattern = r'("id":\s*"%s".*?"reference_image_path":\s*)(null|"[^"]*")' % re.escape(mudra_id)
        text = re.sub(pattern, lambda m: f'{m.group(1)}"reference/{mudra_id}.jpg"', text, count=1, flags=re.S)
    path.write_bytes(text.encode("utf-8"))
    return missing


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", default=os.environ.get("NRITYAGURU_DATASET_DIR"), required=False)
    args = parser.parse_args()
    if not args.dataset:
        parser.error("pass --dataset or set NRITYAGURU_DATASET_DIR")
    missing = build(Path(args.dataset))
    print(f"{len(list(OUT.glob('*.jpg')))} reference images; no image for: {', '.join(missing) or 'none'}")
