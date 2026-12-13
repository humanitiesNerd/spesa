from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
import sys
import argparse

from scripts import ocr_scontrino as ocr
from scripts.editabili import logical_sources, prepare, process_copy, validate_ocr
from scripts.identita import EDIT, ROOT, add_selection, selected_paths, read_json, registry, aliases
from scripts.receipt_groups import load_receipt_groups

from scripts.ocr_scontrino import ocr_scontrino, save_transcription
from scripts.parse_scontrino_raw import (
    filename_timestamp,
    parse_transcription,
    save_parsed_receipt,
)


# I chiamanti storici passano alle tre funzioni soltanto il percorso.
# Nel coordinatore anche gli OCR nuovi devono rispettare le directory iniettate.
_folders = ContextVar("archivio_spesa", default=None)


@contextmanager
def archive_paths(transcriptions, parsed, groups, group=None):
    token = _folders.set((transcriptions, parsed, groups, group))
    try:
        yield
    finally:
        _folders.reset(token)


def trascrivi_scontrino(image_path: Path, *, repeat=False) -> dict:
    folders = _folders.get()
    folder = folders[0] if folders else ocr.TRANSCRIPTIONS_DIR
    path = folder / f"{image_path.stem}.json"
    if path.exists() and not repeat:
        data = read_json(path)
        validate_ocr(data, path)
        return {"ocr": data, "transcription_path": path}
    if not repeat:
        root = path.parent.parent
        existing = root / "parsed_receipts" / f"{image_path.stem}.parsed.json"
        if image_path.stem in aliases(registry(root)) or existing.is_file():
            raise ValueError(f"{path}: OCR mancante per scatto già elaborato, usare --ripeti-ocr")
    raw_data = dict(ocr_scontrino(image_path))
    raw_data.setdefault("receipt_id", image_path.stem)
    raw_data.setdefault(
        "source_images",
        [
            {
                "filename": image_path.name,
                "timestamp": filename_timestamp(image_path),
            }
        ],
    )

    validate_ocr(raw_data, image_path)
    transcription_path = save_transcription(raw_data, image_path, output_dir=folder)

    return {
        "ocr": raw_data,
        "transcription_path": transcription_path,
    }


def processa_trascrizione(transcription_path: Path) -> dict:
    path = transcription_path.resolve()
    if folders := _folders.get():
        _, parsed_dir, _, group = folders
        copy = prepare(parsed_dir.parent, path, group)
        return process_copy(copy, automatic=True, output_dir=parsed_dir, group=group)
    if path.parent.name == EDIT:
        return process_copy(path, automatic=True)
    if path.parent.name in {"trascrizioni", "trascrizioni_ricomposte"}:
        root = path.parent.parent
        source, group = next(logical_sources(root, [path]))
        return process_copy(prepare(root, source, group), automatic=True)
    parsed_data = parse_transcription(transcription_path)
    parsed_path = save_parsed_receipt(parsed_data, transcription_path)

    return {
        "parsed": parsed_data,
        "parsed_path": parsed_path,
    }


def processa_scontrino(image_path: Path) -> dict:
    folders = _folders.get()
    folder = folders[0] if folders else ocr.TRANSCRIPTIONS_DIR
    root = folders[1].parent if folders else folder.parent
    groups_dir = folders[2] if folders else root / "receipt_groups"
    groups = load_receipt_groups(groups_dir, folder, require_transcriptions=False)
    if image_path.stem in groups.fragment_ids or any(
        f.image_name == image_path.name for group in groups for f in group.fragments
    ):
        raise ValueError("Frammento di un gruppo: usare processa_cartella")
    db = registry(root)
    rid = aliases(db).get(image_path.stem, image_path.stem)
    source = folder / f"{image_path.stem}.json"
    if not source.exists() and (rid in db["receipts"] or
                                (root / "parsed_receipts" / f"{rid}.parsed.json").exists()):
        copy = root / EDIT / f"ocr_{rid}.json"
        if copy.exists():
            return {"transcription_path": source, **process_copy(copy, automatic=True)}
        raise ValueError("Trascrizione assente, OCR da richiedere esplicitamente")
    transcription_result = trascrivi_scontrino(image_path)
    parsing_result = processa_trascrizione(
        transcription_result["transcription_path"]
    )

    return {
        **transcription_result,
        **parsing_result,
    }


def main() -> None:
    from scripts.processa_cartella import is_supported_image, processa_cartella, print_summary
    parser = argparse.ArgumentParser(description="Elabora fotografie e relativi gruppi")
    add_selection(parser)
    args = parser.parse_args()
    paths = selected_paths(parser, args, lambda: sorted(
        p for p in (ROOT / "scontrini_originali").iterdir() if is_supported_image(p)))
    if not all(is_supported_image(p) for p in paths):
        parser.error("Immagine assente o formato non supportato")
    for folder in dict.fromkeys(p.parent for p in paths):
        results = processa_cartella(folder, selected_images=[p for p in paths if p.parent == folder])
        print_summary(results)
        if results["falliti"]:
            sys.exit(1)


if __name__ == "__main__":
    main()
