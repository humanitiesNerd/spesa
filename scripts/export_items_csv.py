#!/usr/bin/env python3

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any

from scripts.enrich_items import load_manual_items
from scripts.identita import add_selection, select_records, selection_dir
from scripts.receipt_quality import (
    ITEM_QUALITY_FIELDS, build_inventory, frame_records, item_quality_fields,
    quality_summary, write_snapshot, read_parsed,
)
from scripts.receipt_groups import (
    DEFAULT_GROUPS_DIR,
    DEFAULT_TRANSCRIPTIONS_DIR,
    load_receipt_groups,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]
PARSED_DIR = PROJECT_ROOT / "parsed_receipts"
EXPORTS_DIR = PROJECT_ROOT / "exports"
OUTPUT_CSV = EXPORTS_DIR / "items.csv"


FIELDNAMES = [
    "receipt_id",
    "receipt_date",
    "receipt_time",
    "store_brand",
    "store_name",
    "store_address",
    "source_image_count",
    "primary_source_image",
    "line_index",
    "description_raw",
    "description_norm",
    "category",
    "quantity",
    "unit_price",
    "gross_amount",
    "discount_amount",
    "net_amount",
    "vat_rate",
    "parser_warning",
    "origin", "legacy_ids", "legacy_line_index", "row_type", "source_type",
    "payment_date", "competence_date", "function", "unit", "supporting_document",
    "support_date", "note", "status", "replaces_receipt_id", "expected_transaction_total",
    "editable_path", "editable_sha256",
    *ITEM_QUALITY_FIELDS,
]


def load_json(path: Path) -> dict[str, Any]:
    from scripts.identita import read_json
    return read_json(path)


def first_source_image_filename(receipt: dict[str, Any]) -> str:
    source_images = receipt.get("source_images") or []

    if not source_images:
        return ""

    first = source_images[0]

    if isinstance(first, dict):
        return str(first.get("filename") or "")

    return str(first)


def source_image_count(receipt: dict[str, Any]) -> int:
    source_images = receipt.get("source_images") or []

    if isinstance(source_images, list):
        return len(source_images)

    return 0


def flatten_receipt(receipt: dict[str, Any]) -> list[dict[str, Any]]:
    receipt_id = receipt.get("receipt_id", "")

    datetime_data = receipt.get("datetime") or {}
    store = receipt.get("store") or {}

    items = receipt.get("items") or []
    quality = item_quality_fields(receipt)
    rows: list[dict[str, Any]] = []

    entries = list(items)
    for discount in receipt.get("discounts") or []:
        if (discount.get("scope") != "receipt"
                or discount.get("applied_to_line_index") is not None
                or discount.get("amount", 0) >= 0):
            continue
        entries.append({
            **discount, "row_type": "receipt_discount", "source_type": "receipt_adjustment",
            "net_amount": discount["amount"], "discount_amount": discount["amount"],
            "description_raw": discount.get("description_raw") or "Sconto globale",
            "description_norm": "sconto_globale", "category": "sconti", "function": "sconti",
        })
    for item in entries:
        item = {**item, **item.get("details", {})}
        warnings = item.get("warnings") or []

        rows.append(
            {
                "receipt_id": receipt_id,
                "origin": receipt.get("origin", "ocr"),
                "legacy_ids": json.dumps(receipt.get("legacy_ids", []), ensure_ascii=False),
                "legacy_line_index": item.get("legacy_line_index"),
                "row_type": item.get("row_type", "item"),
                "source_type": item.get("source_type", "receipt"),
                "payment_date": item.get("payment_date", datetime_data.get("date")),
                "competence_date": item.get("competence_date", datetime_data.get("date")),
                "function": item.get("function"),
                "unit": item.get("unit"),
                "supporting_document": item.get("supporting_document"),
                "support_date": (receipt.get("support") or {}).get("date"),
                "note": item.get("note", receipt.get("note")),
                "status": item.get("status"),
                "replaces_receipt_id": item.get("replaces_receipt_id"),
                "expected_transaction_total": item.get("expected_transaction_total"),
                "editable_path": receipt.get("editable_path"),
                "editable_sha256": receipt.get("editable_sha256"),
                "receipt_date": datetime_data.get("date", ""),
                "receipt_time": datetime_data.get("time", ""),
                "store_brand": item.get("store_brand") or store.get("brand", ""),
                "store_name": item.get("store_name") or store.get("name", ""),
                "store_address": store.get("address", ""),
                "source_image_count": source_image_count(receipt),
                "primary_source_image": first_source_image_filename(receipt),
                "line_index": item.get("line_index", ""),
                "description_raw": item.get("description_raw", ""),
                "description_norm": item.get("description_norm", ""),
                "category": item.get("category", ""),
                "quantity": item.get("quantity", ""),
                "unit_price": item.get("unit_price", ""),
                "gross_amount": item.get("gross_amount", ""),
                "discount_amount": item.get("discount_amount", ""),
                "net_amount": item.get("net_amount", ""),
                "vat_rate": item.get("vat_rate", ""),
                "parser_warning": "; ".join(str(w) for w in warnings),
                **quality,
            }
        )

    return rows


def receipt_id_from_parsed_path(path: Path) -> str:
    return path.name.removesuffix(".parsed.json")


def export_items_csv(
    *,
    parsed_dir: Path = PARSED_DIR,
    output_csv: Path = OUTPUT_CSV,
    groups_dir: Path = DEFAULT_GROUPS_DIR,
    transcriptions_dir: Path = DEFAULT_TRANSCRIPTIONS_DIR,
    originals_dir: Path | None = None,
    recomposed_dir: Path | None = None,
    manual_items_csv: Path | None = None,
    ids: list[str] | None = None,
) -> int:
    registry = load_receipt_groups(
        groups_dir=groups_dir,
        transcriptions_dir=transcriptions_dir,
        require_transcriptions=False,
    )
    manual_path = (parsed_dir.parent / "data" / "manual_items.csv"
                   if manual_items_csv is None else manual_items_csv)
    inventory = build_inventory(
        parsed_dir=parsed_dir, groups_dir=groups_dir,
        transcriptions_dir=transcriptions_dir, originals_dir=originals_dir,
        recomposed_dir=recomposed_dir,
        manual_rows=frame_records(load_manual_items(manual_path)),
    )

    inventory = select_records(inventory, ids)
    if ids:
        output_csv = selection_dir(output_csv, inventory) / output_csv.name
    rows = []
    for path in sorted(parsed_dir.glob("*.parsed.json")):
        if receipt_id_from_parsed_path(path) in registry.obsolete_fragment_ids:
            print(f"SKIP {path}: parsed autonomo di un frammento raggruppato")
    for record in inventory:
        if not record.get("parsed_path") or record["role"] == "documento_supporto":
            continue
        receipt = read_parsed(Path(record["parsed_path"]))
        receipt["receipt_id"] = record["receipt_id"]
        receipt["legacy_ids"] = record.get("aliases", [])
        for row in flatten_receipt(receipt):
            row["receipt_status"] = record["status"]
            row["receipt_warning"] = "; ".join(dict.fromkeys(
                record["issues"] + record.get("receipt_warnings", [])))
            rows.append(row)

    output_csv.parent.mkdir(parents=True, exist_ok=True)
    with output_csv.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDNAMES)
        writer.writeheader()
        writer.writerows(rows)

    write_snapshot(output_csv, inventory, complete=not ids)
    print(f"Esportate {len(rows)} righe in {output_csv}")
    print("\n".join(quality_summary(inventory, complete=not ids)))
    return len(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description="Esporta tutti gli acquisti o solo quelli indicati")
    add_selection(parser, paths=False)
    args = parser.parse_args()
    if args.id and args.tutti:
        parser.error("--id esclude --tutti")
    export_items_csv(ids=args.id)


if __name__ == "__main__":
    main()
