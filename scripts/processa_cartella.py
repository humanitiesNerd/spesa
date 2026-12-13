from pathlib import Path
import argparse
import sys
from scripts.identita import EDIT, ROOT, aliases, group_keys, registry, resolve
from scripts.editabili import prepare, process_copy, group_digest, read_json

from scripts.group_receipt_transcriptions import (
    DEFAULT_OUTPUT_DIR as DEFAULT_RECOMPOSED_DIR,
    compose_receipt_group,
)
from scripts.ocr_scontrino import TRANSCRIPTIONS_DIR
from scripts.processa_scontrino import (
    archive_paths,
    processa_scontrino,
    processa_trascrizione,
    trascrivi_scontrino,
)
from scripts.parse_scontrino_raw import PARSED_DIR
from scripts.enrich_items import load_manual_items
from scripts.receipt_quality import (
    build_inventory, frame_records, quality_summary, write_inventory_csv,
)
from scripts.receipt_groups import (
    DEFAULT_GROUPS_DIR,
    ReceiptGroup,
    load_receipt_groups,
)


SUPPORTED_EXTENSIONS = {".heic", ".heif", ".jpg", ".jpeg", ".png"}


def is_supported_image(path: Path) -> bool:
    return path.is_file() and path.suffix.lower() in SUPPORTED_EXTENSIONS


def parsed_output_path(image_path: Path, parsed_dir: Path = PARSED_DIR) -> Path:
    return parsed_dir / f"{image_path.stem}.parsed.json"


def grouped_parsed_output_path(
    receipt_id: str,
    parsed_dir: Path = PARSED_DIR,
) -> Path:
    return parsed_dir / f"{receipt_id}.parsed.json"


def build_images_by_id(images: list[Path]) -> dict[str, Path]:
    result: dict[str, Path] = {}

    for image in images:
        previous = result.get(image.stem)
        if previous is not None:
            raise ValueError(
                "Più immagini hanno lo stesso ID "
                f"{image.stem!r}: {previous.name}, {image.name}"
            )
        result[image.stem] = image

    return result


def image_for_fragment(
    group: ReceiptGroup,
    fragment_id: str,
    image_name: str | None,
    *,
    images_by_id: dict[str, Path],
    images_by_name: dict[str, Path],
) -> Path | None:
    if image_name is not None:
        return images_by_name.get(image_name)

    return images_by_id.get(fragment_id)


def group_image_paths(
    group: ReceiptGroup,
    *,
    images_by_id: dict[str, Path],
    images_by_name: dict[str, Path],
) -> list[Path | None]:
    return [
        image_for_fragment(
            group,
            fragment.fragment_id,
            fragment.image_name,
            images_by_id=images_by_id,
            images_by_name=images_by_name,
        )
        for fragment in group.fragments
    ]


def processa_cartella(
    input_dir: Path,
    *,
    groups_dir: Path | None = None,
    transcriptions_dir: Path | None = None,
    recomposed_dir: Path | None = None,
    parsed_dir: Path | None = None,
    selected_images: list[Path] | None = None,
    manual_paths: list[Path] | None = None,
) -> dict:
    manual_only = selected_images == [] and bool(manual_paths)
    if not input_dir.exists() and not manual_only:
        raise FileNotFoundError(f"Cartella non trovata: {input_dir}")

    if not input_dir.is_dir() and not manual_only:
        raise NotADirectoryError(f"Non è una cartella: {input_dir}")

    active_groups_dir = DEFAULT_GROUPS_DIR if groups_dir is None else groups_dir
    active_transcriptions_dir = (
        TRANSCRIPTIONS_DIR if transcriptions_dir is None else transcriptions_dir
    )
    active_recomposed_dir = (
        DEFAULT_RECOMPOSED_DIR if recomposed_dir is None else recomposed_dir
    )
    active_parsed_dir = PARSED_DIR if parsed_dir is None else parsed_dir

    root = active_parsed_dir.parent
    db = registry(root)
    lookup = aliases(db)
    folders = (active_transcriptions_dir, active_parsed_dir, active_groups_dir)
    selected = None if selected_images is None else {p.resolve() for p in selected_images}
    supports = {r["support"]["id"] for r in db["receipts"].values() if "support" in r}
    images = [] if manual_only else sorted(
        path
        for path in input_dir.iterdir()
        if is_supported_image(path) and path.stem not in supports
    )
    images_by_id = build_images_by_id(images)
    images_by_name = {image.name: image for image in images}

    groups = load_receipt_groups(
        groups_dir=active_groups_dir,
        transcriptions_dir=active_transcriptions_dir,
        require_transcriptions=False,
    )

    groups_with_images: list[tuple[ReceiptGroup, list[Path | None]]] = []
    grouped_image_paths: set[Path] = set()

    for group in groups:
        fragment_images = group_image_paths(
            group,
            images_by_id=images_by_id,
            images_by_name=images_by_name,
        )
        present_images = [
            image for image in fragment_images if image is not None
        ]
        if selected is not None and not any(p.resolve() in selected for p in present_images):
            continue
        if not present_images:
            continue

        groups_with_images.append((group, fragment_images))
        grouped_image_paths.update(present_images)

    results = {
        "processati": [],
        "saltati": [],
        "falliti": [],
    }

    for image_path in images:
        if image_path in grouped_image_paths:
            continue

        if selected is not None and image_path.resolve() not in selected:
            continue
        rid = lookup.get(image_path.stem)
        source = active_transcriptions_dir / f"{image_path.stem}.json"
        copy = root / EDIT / f"ocr_{rid}.json"
        if (not rid and parsed_output_path(image_path, active_parsed_dir).exists()
                and (not db["receipts"] or not source.exists())):
            results["saltati"].append(str(image_path))
            reason = "inizializzare con prepara_editabili" if source.exists() else "trascrizione mancante"
            print(f"SKIP {image_path}: archivio storico, {reason}")
            continue
        try:
            if source.exists():
                copy = prepare(root, source)
                result = process_copy(copy, automatic=True, output_dir=active_parsed_dir)
                result["transcription_path"] = source
            elif rid:
                result = process_copy(copy, automatic=True, output_dir=active_parsed_dir)
                result["transcription_path"] = source
            else:
                with archive_paths(*folders):
                    result = processa_scontrino(image_path)
            if result.get("reused"):
                results["saltati"].append(str(image_path))
                continue

            results["processati"].append({
                "tipo": "singolo",
                "input": str(image_path),
                "ocr": str(result["transcription_path"]),
                "parsed": str(result["parsed_path"]),
                "match_totale": result["parsed"]["validation"]["match_total"],
            })

            print(f"OK    {image_path}")

        except Exception as exc:
            results["falliti"].append({
                "tipo": "singolo",
                "input": str(image_path),
                "errore": str(exc),
            })

            print(f"FAIL  {image_path}: {exc}")

    for group, fragment_images in groups_with_images:
        try:
            rid = resolve(group_keys(group), lookup)
        except ValueError as exc:
            results["falliti"].append({"tipo": "gruppo", "input": str(group.manifest_path),
                                        "errore": str(exc)})
            print(exc)
            continue
        if (not rid and grouped_parsed_output_path(group.receipt_id, active_parsed_dir).exists()
                and (not db["receipts"] or not all(f.transcription_path.exists() for f in group.fragments))):
            results["saltati"].append(f"gruppo:{group.receipt_id}")
            print(f"SKIP {group.receipt_id}: archivio storico, inizializzare con prepara_editabili")
            continue

        missing_fragments = [
            fragment.fragment_id
            for fragment, image in zip(group.fragments, fragment_images)
            if image is None
        ]
        if missing_fragments:
            error = (
                "Immagini mancanti per i frammenti: "
                + ", ".join(missing_fragments)
            )
            results["falliti"].append({
                "tipo": "gruppo",
                "receipt_id": group.receipt_id,
                "input": str(group.manifest_path),
                "inputs": [
                    str(image) for image in fragment_images if image is not None
                ],
                "errore": error,
            })
            print(f"FAIL  gruppo {group.receipt_id}: {error}")
            continue

        complete_fragment_images = [
            image for image in fragment_images if image is not None
        ]

        try:
            transcription_paths: list[Path] = []

            for fragment, image_path in zip(
                group.fragments,
                complete_fragment_images,
            ):
                if fragment.transcription_path.exists():
                    print(
                        f"SKIP  {image_path} -> trascrizione già presente"
                    )
                else:
                    if rid and fragment.fragment_id in lookup:
                        raise ValueError(f"{fragment.fragment_id}: trascrizione mancante, OCR esplicito richiesto")
                    print(f"OCR   {image_path} -> gruppo {group.receipt_id}")
                    with archive_paths(*folders, group):
                        transcription_result = trascrivi_scontrino(image_path)
                    produced_path = Path(
                        transcription_result["transcription_path"]
                    )
                    if produced_path.resolve() != fragment.transcription_path.resolve():
                        raise RuntimeError(
                            "La trascrizione prodotta non coincide con quella "
                            f"dichiarata nel manifest: {produced_path} != "
                            f"{fragment.transcription_path}"
                        )

                transcription_paths.append(fragment.transcription_path)

            recomposed_path = active_recomposed_dir / f"{group.receipt_id}.json"
            known = None
            if recomposed_path.exists():
                known = read_json(recomposed_path).get("group_sha256")
                previous = root / EDIT / f"ocr_{rid}.json"
                if known is None and rid and previous.is_file():
                    known = read_json(previous).get("group_sha256")
            if known != group_digest(group):
                recomposed_path = compose_receipt_group(
                    group, originals_dir=input_dir, output_dir=active_recomposed_dir,
                )
            with archive_paths(*folders, group):
                parsed_result = processa_trascrizione(recomposed_path)
            if parsed_result.get("reused"):
                results["saltati"].append(f"gruppo:{group.receipt_id}")
                continue

            results["processati"].append({
                "tipo": "gruppo",
                "receipt_id": group.receipt_id,
                "input": str(group.manifest_path),
                "inputs": [str(image) for image in complete_fragment_images],
                "ocr": [str(path) for path in transcription_paths],
                "ricomposto": str(recomposed_path),
                "parsed": str(parsed_result["parsed_path"]),
                "match_totale": parsed_result["parsed"]["validation"]["match_total"],
            })
            print(f"OK    gruppo {group.receipt_id}")

        except Exception as exc:
            results["falliti"].append({
                "tipo": "gruppo",
                "receipt_id": group.receipt_id,
                "input": str(group.manifest_path),
                "inputs": [str(image) for image in complete_fragment_images],
                "errore": str(exc),
            })
            print(f"FAIL  gruppo {group.receipt_id}: {exc}")

    if manual_paths is None:
        manual_paths = sorted((root / EDIT).glob("manual_*.json")) if selected is None else []
    for path in dict.fromkeys(manual_paths):
        try:
            if path.resolve().parent != (root / EDIT).resolve() or not path.name.startswith("manual_"):
                raise ValueError(f"{path}: indicare una copia manuale di questo archivio")
            result = process_copy(path, automatic=True, output_dir=active_parsed_dir)
            if result["reused"]:
                results["saltati"].append(str(path))
            else:
                results["processati"].append({
                    "tipo": "manuale", "input": str(path), "parsed": str(result["parsed_path"]),
                    "match_totale": result["parsed"]["validation"]["match_total"],
                })
        except (ValueError, OSError) as exc:
            print(f"FAIL {path}: {exc}")
            results["falliti"].append({"tipo": "manuale", "input": str(path), "errore": str(exc)})

    results["qualita"] = build_inventory(
        parsed_dir=active_parsed_dir, groups_dir=active_groups_dir,
        transcriptions_dir=active_transcriptions_dir,
        originals_dir=input_dir, recomposed_dir=active_recomposed_dir,
        manual_rows=frame_records(load_manual_items(
            active_parsed_dir.parent / "data" / "manual_items.csv"
        )),
    )
    return results


def print_summary(results: dict) -> None:
    print()
    print("Riepilogo")
    print("---------")
    print(f"Processati: {len(results['processati'])}")
    print(f"Saltati:    {len(results['saltati'])}")
    print(f"Falliti:    {len(results['falliti'])}")

    failed_total = [
        item
        for item in results["processati"]
        if item["match_totale"] is False
    ]

    if failed_total:
        print()
        print("Attenzione: scontrini processati ma con totale non validato:")
        for item in failed_total:
            print(f"- {item['input']}")
    if "qualita" in results:
        print()
        print("\n".join(quality_summary(results["qualita"], complete=True)))
        for receipt in results["qualita"]:
            if receipt["status"] == "da_rivedere":
                print(f"- {receipt['receipt_id']}: " + "; ".join(receipt["issues"]))


def main() -> None:
    parser = argparse.ArgumentParser(description="Elabora una cartella o una selezione di foto")
    parser.add_argument("percorsi", type=Path, nargs="*")
    parser.add_argument("--tutti", action="store_true")
    parser.add_argument("--manuali", type=Path, nargs="+")
    args = parser.parse_args()
    if args.tutti and (args.percorsi or args.manuali):
        parser.error("--tutti esclude la selezione esplicita")
    if not (args.tutti or args.percorsi or args.manuali):
        parser.error("Indicare cartella, foto, --manuali o --tutti")
    folder = ROOT / "scontrini_originali"
    images = None
    if args.tutti and not folder.exists():
        images = []
        args.manuali = sorted((ROOT / EDIT).glob("manual_*.json"))
    if len(args.percorsi) == 1 and args.percorsi[0].is_dir():
        folder = args.percorsi[0]
    elif not args.tutti:
        images = args.percorsi
        if images:
            folder = images[0].parent
            if any(not is_supported_image(p) or p.parent != folder for p in images):
                parser.error("Indicare foto esistenti della stessa cartella")
    results = processa_cartella(folder, selected_images=images, manual_paths=args.manuali)
    print_summary(results)
    if folder.resolve() == (ROOT / "scontrini_originali").resolve():
        quality_path = PARSED_DIR.parent / "exports" / "receipt_status.csv"
        write_inventory_csv(quality_path, results["qualita"])
        print(f"Inventario delle fonti salvato: {quality_path}")
    if results["falliti"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
