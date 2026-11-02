"""Receipt-level coverage, independent of the presence of exported item rows."""

from __future__ import annotations

from collections import Counter, defaultdict
import argparse
import copy
import csv
from datetime import date
from decimal import Decimal
import hashlib
import json
from pathlib import Path

from scripts.receipt_groups import load_receipt_groups


PROJECT_ROOT = Path(__file__).resolve().parents[1]
IMAGE_EXTENSIONS = {".heic", ".heif", ".jpg", ".jpeg", ".png"}
ITEM_QUALITY_FIELDS = [
    "receipt_status", "receipt_match_total", "receipt_warning",
    "receipt_unparsed_line_count",
]


def unique(values):
    return list(dict.fromkeys(values))


def frame_records(frame) -> list[dict]:
    return frame.astype(object).where(frame.notna(), None).to_dict("records")


def assess_receipt(receipt: dict) -> dict:
    items = receipt.get("items") or []
    if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
        raise ValueError("Il campo items del parsed deve essere una lista di oggetti")
    receipt_warnings = receipt.get("warnings") or []
    for warnings in [receipt_warnings, *(item.get("warnings") or [] for item in items)]:
        if not isinstance(warnings, list) or not all(isinstance(w, str) for w in warnings):
            raise ValueError("Il campo warnings del parsed deve essere una lista di stringhe")
    for field in ("totals", "validation", "datetime"):
        if receipt.get(field) is not None and not isinstance(receipt[field], dict):
            raise ValueError(f"Il campo {field} del parsed deve essere un oggetto")
    item_warnings = unique(w for item in items for w in (item.get("warnings") or []))
    totals = receipt.get("totals") or {}
    printed = totals.get("total_amount")
    calculated = totals.get("calculated_total")
    matched = (receipt.get("validation") or {}).get("match_total")
    receipt_date = (receipt.get("datetime") or {}).get("date")
    issues = []
    if not items:
        issues.append("nessun_articolo")
    if printed is None:
        issues.append("totale_mancante")
    elif matched is not True:
        issues.append("totale_non_riconciliato")
    if not receipt_date:
        issues.append("data_mancante")
    else:
        try:
            date.fromisoformat(receipt_date)
        except (ValueError, TypeError):
            issues.append("data_non_valida")
    unparsed = receipt.get("unparsed_lines") or []
    if not isinstance(unparsed, list) or not all(isinstance(line, str) for line in unparsed):
        raise ValueError("Il campo unparsed_lines deve essere una lista di stringhe")
    return {
        "receipt_date": receipt_date,
        "item_count": len(items),
        "total_amount": printed,
        "calculated_total": calculated,
        "match_total": matched if isinstance(matched, bool) else None,
        "unparsed_line_count": len(unparsed),
        "receipt_warnings": receipt_warnings,
        "item_warnings": item_warnings,
        "issues": issues,
        "status": "da_rivedere" if issues else (
            "con_avvisi" if receipt_warnings or item_warnings or unparsed else "ok"
        ),
    }


def item_quality_fields(receipt: dict) -> dict:
    assessed = assess_receipt(receipt)
    return {
        "receipt_status": assessed["status"],
        "receipt_match_total": assessed["match_total"],
        "receipt_warning": "; ".join(unique(
            assessed["issues"] + assessed["receipt_warnings"]
        )),
        "receipt_unparsed_line_count": assessed["unparsed_line_count"],
    }


def read_parsed(path: Path) -> dict:
    receipt = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(receipt, dict):
        raise ValueError(f"{path}: il parsed deve essere un oggetto JSON")
    expected_id = path.name.removesuffix(".parsed.json")
    if receipt.get("receipt_id", expected_id) != expected_id:
        raise ValueError(f"{path}: receipt_id diverso dal nome del parsed")
    return receipt


def transcription_valid(path: Path) -> bool:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return False
    return (isinstance(data, dict) and isinstance(data.get("raw_lines"), list)
            and all(isinstance(line, str) for line in data["raw_lines"]))


def build_inventory(
    *, parsed_dir: Path, groups_dir: Path, transcriptions_dir: Path,
    originals_dir: Path | None = None, recomposed_dir: Path | None = None,
    manual_rows=(),
) -> list[dict]:
    root = parsed_dir.parent
    originals_dir = root / "scontrini_originali" if originals_dir is None else originals_dir
    recomposed_dir = root / "trascrizioni_ricomposte" if recomposed_dir is None else recomposed_dir
    registry = load_receipt_groups(
        groups_dir=groups_dir, transcriptions_dir=transcriptions_dir,
        require_transcriptions=False,
    )
    images = defaultdict(list)
    by_name = {}
    for path in sorted(originals_dir.glob("*")):
        if path.is_file() and path.suffix.lower() in IMAGE_EXTENSIONS:
            images[path.stem].append(path)
            by_name[path.name] = path
    raw = {p.stem: p for p in transcriptions_dir.glob("*.json")}
    recomposed = {p.stem: p for p in recomposed_dir.glob("*.json")}
    parsed = {p.name.removesuffix(".parsed.json"): p for p in parsed_dir.glob("*.parsed.json")}
    ids = (set(images) | set(raw) | set(parsed) | set(recomposed) | registry.receipt_ids)
    ids -= registry.obsolete_fragment_ids
    records = []
    for rid in sorted(ids):
        group = registry.by_receipt_id.get(rid)
        specs = group.fragments if group else ()
        image_sets = [
            ([by_name[f.image_name]] if f.image_name in by_name else [])
            if f.image_name else images[f.fragment_id]
            for f in specs
        ] if group else [images[rid]]
        transcription_paths = ([f.transcription_path for f in specs] if group
                               else [transcriptions_dir / f"{rid}.json"])
        source_issues = []
        if any(not paths for paths in image_sets):
            source_issues.append("immagine_mancante")
        if any(len(paths) > 1 for paths in image_sets):
            source_issues.append("immagini_duplicate")
        if any(not path.exists() for path in transcription_paths):
            source_issues.append("trascrizione_mancante")
        if any(path.exists() and not transcription_valid(path) for path in transcription_paths):
            source_issues.append("trascrizione_non_valida")
        if group and rid not in recomposed:
            source_issues.append("trascrizione_ricomposta_mancante")
        elif group and not transcription_valid(recomposed[rid]):
            source_issues.append("trascrizione_ricomposta_non_valida")
        parsed_error = None
        if rid in parsed:
            try:
                assessed = assess_receipt(read_parsed(parsed[rid]))
            except (ValueError, UnicodeDecodeError) as exc:
                assessed = assess_receipt({})
                assessed["issues"] = ["parsed_non_valido"]
                parsed_error = str(exc)
        else:
            assessed = assess_receipt({})
            assessed["issues"] = ["parsed_mancante"]
        assessed["issues"] = unique(source_issues + assessed["issues"])
        if assessed["issues"]:
            assessed["status"] = "da_rivedere"
        records.append({
            "receipt_id": rid, "role": "scontrino", **assessed,
            "automatic_status": assessed["status"],
            "source_images": [str(p) for paths in image_sets for p in paths],
            "expected_image_count": len(image_sets),
            "transcription_paths": [str(p) for p in transcription_paths],
            "transcription_count": sum(p.exists() for p in transcription_paths),
            "recomposed_path": str(recomposed[rid]) if rid in recomposed else None,
            "parsed_path": str(parsed[rid]) if rid in parsed else None,
            "parsed_error": parsed_error,
            "manual_receipt_ids": [], "support_for": [],
            "manual_total_verified": None, "item_receipt_ids": [rid],
        })
    return apply_manual_handling(records, manual_rows)


def supporting_id(value: str) -> str:
    name = Path(value).name
    return (name.removesuffix(".parsed.json") if name.endswith(".parsed.json")
            else Path(name).stem)


def apply_manual_handling(records: list[dict], manual_rows) -> list[dict]:
    """Use approved rows; callers must also run the normal manual-input validation."""
    records = copy.deepcopy([r for r in records if r["role"] != "transazione_manuale"])
    for record in records:
        record["role"] = "scontrino"
        record["status"] = record.get("automatic_status", "non_verificato")
        record["manual_receipt_ids"] = []
        record["support_for"] = []
        record["manual_total_verified"] = None
        record["item_receipt_ids"] = [record["receipt_id"]]
        for key in ("manual_item_count", "manual_net_amount", "manual_expected_total",
                    "manual_payment_dates", "manual_competence_dates"):
            record.pop(key, None)
    indexed = {r["receipt_id"]: r for r in records}
    groups = defaultdict(list)
    for row in manual_rows:
        if str(row.get("status", "")).strip() == "ok":
            groups[str(row["receipt_id"])].append(row)
    owners = {}
    for mid, rows in groups.items():
        targets = {str(row["replaces_receipt_id"]).strip() for row in rows
                   if row.get("replaces_receipt_id")}
        if len(targets) > 1:
            raise ValueError(f"Ricostruzione {mid}: più scontrini sostituiti nello stesso gruppo")
        target = next(iter(targets), mid)
        if target in owners and owners[target] != mid:
            raise ValueError(f"Più ricostruzioni manuali sostituiscono {target}")
        owners[target] = mid
        if target not in indexed:
            record = {
                "receipt_id": target, "role": "scontrino" if targets else "transazione_manuale",
                **assess_receipt({}), "source_images": [],
                "expected_image_count": 0, "transcription_paths": [],
                "transcription_count": 0, "recomposed_path": None,
                "parsed_path": None, "manual_receipt_ids": [],
                "support_for": [], "manual_total_verified": None,
                "item_receipt_ids": [mid],
            }
            indexed[target] = record
            records.append(record)
        record = indexed[target]
        record["manual_receipt_ids"] = [mid]
        expected = {Decimal(str(row["expected_transaction_total"])) for row in rows
                    if row.get("expected_transaction_total") is not None}
        actual = sum(Decimal(str(row["net_amount"])) for row in rows)
        record["manual_item_count"] = len(rows)
        record["manual_net_amount"] = float(actual)
        record["manual_expected_total"] = float(next(iter(expected))) if len(expected) == 1 else None
        record["manual_payment_dates"] = unique(row.get("payment_date") for row in rows)
        record["manual_competence_dates"] = unique(row.get("competence_date") for row in rows)
        if not targets:
            # An adjustment of an existing receipt does not resolve its parser issues.
            if record["role"] != "transazione_manuale":
                continue
            record["issues"] = []
            record["status"] = "manuale"
        else:
            verified = (len(expected) == 1 and abs(actual - next(iter(expected))) < Decimal("0.01"))
            record["manual_total_verified"] = verified
            record["status"] = "gestito_manualmente" if verified else "da_rivedere"
            record["item_receipt_ids"] = [mid]
            if not verified:
                record["issues"] = unique(record["issues"] + ["ricostruzione_manuale_non_verificata"])
                continue
            for row in rows:
                support = row.get("supporting_document")
                sid = supporting_id(str(support)) if support else None
                if sid in indexed and sid not in {target, mid}:
                    indexed[sid]["role"] = "documento_supporto"
                    indexed[sid]["status"] = "documento_supporto"
                    indexed[sid]["support_for"] = unique(indexed[sid]["support_for"] + [target])
    return sorted(records, key=lambda r: r["receipt_id"])


def sidecar_path(items_csv: Path) -> Path:
    return items_csv.with_suffix(".quality.json")


def write_snapshot(items_csv: Path, records: list[dict], *, complete=True, filters=()) -> Path:
    path = sidecar_path(items_csv)
    data = {
        "schema_version": 1,
        "items_sha256": hashlib.sha256(items_csv.read_bytes()).hexdigest(),
        "inventory_complete": complete, "receipts": records, "filters": list(filters),
    }
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    write_inventory_csv(items_csv.with_suffix(".receipts.csv"), records)
    return path


def load_snapshot(items_csv: Path) -> dict | None:
    path = sidecar_path(items_csv)
    if not path.exists():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    if (not isinstance(data, dict) or data.get("schema_version") != 1
            or not isinstance(data.get("receipts"), list)
            or not isinstance(data.get("inventory_complete"), bool)):
        raise ValueError(f"{path}: resoconto qualità non valido")
    if data.get("items_sha256") != hashlib.sha256(items_csv.read_bytes()).hexdigest():
        raise ValueError(f"{path}: resoconto non corrispondente al CSV; rigenerare l'esportazione")
    ids = [r["receipt_id"] for r in data["receipts"]]
    if len(ids) != len(set(ids)):
        raise ValueError(f"{path}: scontrini duplicati nel resoconto")
    return data


def snapshot_or_partial(items_csv: Path, rows: list[dict]) -> dict:
    snapshot = load_snapshot(items_csv)
    if snapshot is not None:
        covered = {rid for record in snapshot["receipts"]
                   for rid in [record["receipt_id"], *record["item_receipt_ids"]]}
        missing = {str(row.get("receipt_id", "")) for row in rows} - covered
        if missing:
            raise ValueError(f"{sidecar_path(items_csv)}: documenti del CSV assenti dal resoconto: {sorted(missing)}")
        return snapshot
    records = []
    for rid in sorted({str(row.get("receipt_id", "")) for row in rows}):
        records.append({
            "receipt_id": rid, "role": "scontrino", "status": "non_verificato",
            "issues": ["inventario_sorgenti_non_disponibile"],
            "item_receipt_ids": [rid], "manual_receipt_ids": [],
            "support_for": [], "receipt_warnings": [], "item_warnings": [],
            "item_count": sum(str(row.get("receipt_id", "")) == rid for row in rows),
        })
    return {"receipts": records, "inventory_complete": False, "filters": []}


def selection_filter(rows, selected, *, stage, date_column, date_basis, from_date, to_date):
    missing_available = Counter(str(row.get("receipt_id", "")) for row in rows if not row.get(date_column))
    available = Counter(str(row.get("receipt_id", "")) for row in rows)
    included = Counter(str(row.get("receipt_id", "")) for row in selected)
    missing = {rid: min(count, available[rid] - included[rid])
               for rid, count in missing_available.items() if available[rid] > included[rid]}
    outside = {rid: count - included[rid] - missing.get(rid, 0) for rid, count in available.items()
               if count - included[rid] - missing.get(rid, 0) > 0}
    return {
        "stage": stage, "date_basis": date_basis,
        "from_date": from_date.isoformat() if from_date else None,
        "to_date": to_date.isoformat() if to_date else None,
        "input_rows": len(rows), "selected_rows": len(selected),
        "missing_date_rows": dict(missing), "outside_period_rows": outside,
    }


def write_inventory_csv(path: Path, records: list[dict]) -> None:
    fields = unique(key for record in records for key in record) or ["receipt_id", "status"]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for record in records:
            writer.writerow({key: json.dumps(value, ensure_ascii=False) if isinstance(value, (list, dict)) else value
                             for key, value in record.items()})


def quality_summary(records: list[dict], *, complete: bool) -> list[str]:
    counts = Counter(record["status"] for record in records)
    lines = [
        "Qualità e copertura dei dati",
        "Inventario completo delle fonti: " + ("sì" if complete else "NO — copertura non verificabile dal solo CSV"),
        f"Documenti censiti: {len(records)} (include supporti e transazioni manuali)",
    ]
    lines.extend(f"{status}: {count}" for status, count in sorted(counts.items()))
    return lines


def write_analysis_quality(output_dir: Path, snapshot: dict, rows, selected, selection: dict) -> str:
    available = Counter(str(row.get("receipt_id", "")) for row in rows)
    included = Counter(str(row.get("receipt_id", "")) for row in selected)
    history = snapshot["filters"] + [selection]
    records = copy.deepcopy(snapshot["receipts"])
    for record in records:
        ids = unique([record["receipt_id"], *record["item_receipt_ids"]])
        record["rows_in_input"] = sum(available[rid] for rid in ids)
        record["rows_in_analysis"] = sum(included[rid] for rid in ids)
        record["excluded_missing_date_rows"] = sum(f["missing_date_rows"].get(rid, 0) for f in history for rid in ids)
        record["excluded_outside_period_rows"] = sum(f["outside_period_rows"].get(rid, 0) for f in history for rid in ids)
        record["analysis_membership"] = (
            "supporto_incluso_da_rivedere" if record["role"] == "documento_supporto" and record["rows_in_analysis"] else
            "documento_supporto" if record["role"] == "documento_supporto" else
            "incluso" if record["rows_in_analysis"] else
            "escluso_data_mancante" if record["excluded_missing_date_rows"] else
            "fuori_periodo" if record["excluded_outside_period_rows"] else "senza_righe_nel_csv"
        )
    lines = quality_summary(records, complete=snapshot["inventory_complete"])
    lines.append("L'inventario descrive i parsed salvati al momento dell'esportazione.")
    for entry in history:
        lines.append(
            f"Filtro {entry['stage']} ({entry['date_basis']}, "
            f"{entry['from_date'] or 'inizio'} -> {entry['to_date'] or 'fine'}): "
            f"{entry['selected_rows']}/{entry['input_rows']} righe incluse; "
            f"senza data={sum(entry['missing_date_rows'].values())}; "
            f"fuori periodo={sum(entry['outside_period_rows'].values())}"
        )
    lines.append("Le date mancanti non sono attribuibili al periodo richiesto.")
    lines.append("I totali non riconciliati non vengono esclusi automaticamente.")
    if not selected:
        previous = sorted(path.name for path in output_dir.glob("*")
                          if path.suffix in {".csv", ".png"} and path.name != "receipt_status.csv")
        if previous:
            lines.append("Nessuna riga analizzabile: questi file preesistenti non sono stati rigenerati: " + ", ".join(previous))
    for record in records:
        if record["status"] != "ok" or record["analysis_membership"] != "incluso":
            problems = unique(record.get("issues", []) + record.get("receipt_warnings", []) + record.get("item_warnings", []))
            lines.append(f"- {record['receipt_id']}: {record['status']}; {record['analysis_membership']}; "
                         f"righe incluse={record['rows_in_analysis']}; "
                         f"righe non interpretate={record.get('unparsed_line_count', 'non verificato')}; "
                         + "; ".join(problems))
    output_dir.mkdir(parents=True, exist_ok=True)
    write_inventory_csv(output_dir / "receipt_status.csv", records)
    text = "\n".join(lines) + "\n"
    (output_dir / "data_quality.txt").write_text(text, encoding="utf-8")
    return text


def main() -> None:
    from scripts.enrich_items import load_manual_items

    parser = argparse.ArgumentParser(
        description="Controlla i documenti salvati senza eseguire OCR o rigenerare i dati."
    )
    parser.add_argument("--project-root", type=Path, default=PROJECT_ROOT)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    root = args.project_root
    records = build_inventory(
        parsed_dir=root / "parsed_receipts", groups_dir=root / "receipt_groups",
        transcriptions_dir=root / "trascrizioni",
        manual_rows=frame_records(load_manual_items(root / "data/manual_items.csv")),
    )
    output = args.output if args.output is not None else root / "exports/receipt_status.csv"
    write_inventory_csv(output, records)
    print("\n".join(quality_summary(records, complete=True)))
    for record in records:
        if record["status"] == "da_rivedere":
            print(f"- {record['receipt_id']}: " + "; ".join(record["issues"]))
    print(f"Inventario salvato: {output}")


if __name__ == "__main__":
    main()
