"""Anteprima, installazione e ripristino di una migrazione locale esplicita."""

import argparse
from collections import defaultdict
import csv
from datetime import date
import hashlib
from pathlib import Path
import shutil
import tempfile

from scripts.editabili import (
    amount, load_editable, logical_sources, parse_editable, prepare, process_copy, save_manual,
)
from scripts.identita import (
    EDIT, ROOT, aliases, fingerprint, locked, read_json, registry, write_json,
)
from scripts.receipt_groups import validate_id
from scripts.receipt_quality import load_snapshot, write_inventory_csv, write_snapshot
from scripts.export_items_csv import export_items_csv
from scripts.enrich_items import enrich, load_manual_items

INPUTS = ("data", "trascrizioni", "trascrizioni_ricomposte", "receipt_groups")
TARGETS = (".spesa", EDIT, "parsed_receipts", "exports")
ARCHIVE = ".spesa_migrazioni"


def digest(path):
    if not path.is_file():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inventory(root, folders):
    return {str(p.relative_to(root)): digest(p) for name in folders
            for p in sorted((root / name).rglob("*")) if p.is_file() and p.name != "registro.lock"}


def copy_file(source, dest):
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, dest)
    if digest(source) != digest(dest):
        raise OSError(f"Copia non verificata: {dest}")


def replace_file(source, dest):
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as tmp:
        temp = Path(tmp.name)
    try:
        copy_file(source, temp)
        temp.replace(dest)
    finally:
        temp.unlink(missing_ok=True)


def csv_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def approved_rows(root, plan):
    path = root / "data/manual_items.csv"
    load_manual_items(path)
    rows = defaultdict(list)
    migrated = {}
    for row in csv_rows(path):
        rid = row["receipt_id"]
        key = f"{rid}:{row['line_index']}"
        if key in plan["rows"]:
            require(row["status"] == "ok" and fingerprint(row) == plan["rows"][key],
                    f"Riga discordante: {key}")
            require(key not in migrated, f"Riga duplicata: {key}")
            migrated[key] = fingerprint(row)
            rows[rid].append(row)
    require(migrated == plan["rows"], "Righe approvate mancanti")
    require(set(rows) == set(plan["cases"]), "Casi e righe non corrispondenti")
    return rows


def detail_fields(row):
    fields = {k: row[k] for k in (
        "description_norm", "category", "function", "source_type", "note", "status",
        "supporting_document", "store_name", "store_brand", "expected_transaction_total",
        "replaces_receipt_id") if row.get(k)}
    fields["legacy_line_index"] = int(row["line_index"])
    return fields


def transfer_photo(path, case, rows):
    doc = load_editable(path)
    require(fingerprint(doc["raw_lines"]) == case["lines_sha256"], f"Fonte variata: {path}")
    if case["type"] == "receipt_reconstruction":
        original = case["replace"]
        require(doc["raw_lines"].count(original) == 1, "Riga generica ambigua")
        pos = doc["raw_lines"].index(original)
        doc["raw_lines"][pos:pos+1] = case["lines"]
    parsed = parse_editable(path, doc)
    require(parsed["validation"]["match_total"] is True, f"Totale incoerente: {path}")
    require(amount(parsed["totals"]["total_amount"]) == amount(case["total"]), "Totale inatteso")
    doc["details"] = []
    for row in rows:
        net = amount(row["net_amount"])
        if case["type"] == "receipt_reconstruction":
            target = "items"
            matches = [i for i in parsed[target] if i["description_raw"] == row["description_raw"]
                       and amount(i["net_amount"]) == net]
            require(len(matches) == 1, "Articolo non identificato univocamente")
            if row.get("unit"):
                require(matches[0]["unit"] == row["unit"], "Unità discordante")
            if row["line_index"] in case.get("quantities", {}):
                expected = amount(case["quantities"][row["line_index"]], money=False)
                require(amount(matches[0]["quantity"], money=False) == expected, "Quantità discordante")
        elif case["type"] == "receipt_adjustment":
            target = "discounts"
            matches = [i for i in parsed[target] if i.get("scope") == "receipt"
                       and i.get("applied_to_line_index") is None and amount(i["amount"]) == net]
            require(len(matches) == 1, "Sconto non identificato univocamente")
        else:
            raise ValueError("Tipo di migrazione non riconosciuto")
        fields = detail_fields(row)
        fields.update(payment_date=case["payment_date"], competence_date=case["competence_date"])
        if target == "discounts":
            fields["description_raw"] = row["description_raw"]
        doc["details"].append({"target": target, "match": fingerprint(matches[0]), "fields": fields})
    write_json(path, doc)


def transfer_manual(stage, historical, rows):
    first = rows[0]
    for field in ("payment_date", "store_name", "expected_transaction_total"):
        require(all(r[field] == first[field] for r in rows), f"Dati discordanti per {field}")
    doc = {
        "payment_date": first["payment_date"], "vendor": first["store_name"],
        "store_brand": first.get("store_brand"), "total_amount": first["expected_transaction_total"],
        "items": [{**detail_fields(r), "line_index": int(r["line_index"]),
                   "description_raw": r["description_raw"], "net_amount": r["net_amount"],
                   "competence_date": r["competence_date"], "quantity": r.get("quantity"),
                   "unit": r.get("unit")} for r in rows],
    }
    return save_manual(stage, doc, historical)


def convert(stage, plan, rows):
    cases = plan["cases"]
    done = set()
    for source, group in logical_sources(stage):
        key = source.stem
        case = cases.get(key)
        support = case.get("support") if case else None
        if support:
            sid = validate_id(support["id"], field_name="support")
            date.fromisoformat(support["date"])
            require(all(r["supporting_document"] == sid for r in rows[key]), "Supporto diverso")
            path = Path(support["path"])
            require(digest(path) == support["sha256"], "Supporto assente o diverso")
            copy_file(path, stage / ".spesa/supporti" / f"{sid}.json")
            support = {k: v for k, v in support.items() if k != "path"}
        path = prepare(stage, source, group, support=support)
        if case:
            transfer_photo(path, case, rows[key])
            done.add(key)
        process_copy(path)
    for key, case in cases.items():
        require(all(r["source_type"] == case["type"] for r in rows[key]), f"Tipo inatteso: {key}")
        if case["type"] == "manual_transaction":
            process_copy(transfer_manual(stage, key, rows[key]))
            done.add(key)
    require(done == set(cases), "Fonti dei casi non trovate")
    with locked(stage) as db:
        db["migrated"] = plan["rows"]
        db["plan_hash"] = fingerprint(plan)
        known = aliases(db)
        for path in (stage / "parsed_receipts").glob("*.parsed.json"):
            if path.name.removesuffix(".parsed.json") in known.values():
                continue
            require(path.name.removesuffix(".parsed.json") in known,
                    f"Parsed storico senza fonte: {path.name}")
            dest = stage / ".spesa/storico" / path.name
            dest.parent.mkdir(exist_ok=True)
            path.replace(dest)


def regenerate(stage, root):
    output = stage / "exports/items.csv"
    export_items_csv(parsed_dir=stage / "parsed_receipts", output_csv=output,
                     groups_dir=stage / "receipt_groups", transcriptions_dir=stage / "trascrizioni")
    snapshot = load_snapshot(output)
    for record in snapshot["receipts"]:
        for key in ("source_images", "transcription_paths"):
            record[key] = [s.replace(str(stage), str(root), 1) for s in record[key]]
        for key in ("parsed_path", "recomposed_path", "editable_path"):
            if record.get(key):
                record[key] = record[key].replace(str(stage), str(root), 1)
    write_snapshot(output, snapshot["receipts"])
    write_inventory_csv(stage / "exports/receipt_status.csv", snapshot["receipts"])
    enrich(argparse.Namespace(input=output, id=None, from_date=None, to_date=None,
                              date_basis="competence", preserva_mapping=True), root=stage)


def verify(stage, plan, rows):
    index = aliases(registry(stage))
    for name in ("items.csv", "items_enriched.csv"):
        path = stage / "exports" / name
        data = csv_rows(path)
        keys = {(r["receipt_id"], r["line_index"]) for r in data}
        require(len(keys) == len(data), f"Righe duplicate: {name}")
        require(load_snapshot(path)["inventory_complete"], "Inventario parziale")
        for key, case in plan["cases"].items():
            subset = [r for r in data if r["receipt_id"] == index[key]]
            total = sum(amount(r["net_amount"]) for r in subset)
            require(total == amount(case["total"]), f"Totale inatteso: {key}")
            require(not any(r["receipt_id"] == key for r in data), "Identità storica duplicata")
            for old in rows[key]:
                match = [r for r in subset if r["legacy_line_index"] == old["line_index"]]
                require(len(match) == 1, f"Riga persa o duplicata: {key}")
                row = match[0]
                for field in ("category", "description_norm", "function", "note", "status",
                              "source_type", "supporting_document", "payment_date", "competence_date"):
                    require(row[field] == case.get(field, old[field]), f"{key}: {field} discordante")
                require(amount(row["net_amount"]) == amount(old["net_amount"]), "Importo discordante")
            print(f"{name} {index[key]}: {total:.2f} EUR")
        print(f"{name}: {len(data)} righe, {sum(amount(r['net_amount']) for r in data):.2f} EUR")


def restore(root, backup):
    manifest = read_json(backup / "manifest.json")
    require(manifest["root"] == str(root), "Backup di un altro archivio")
    require(backup.parent == root / ARCHIVE, "Backup esterno all'archivio privato")
    for key, hashes in manifest["changes"].items():
        name = Path(key)
        require(not name.is_absolute() and ".." not in name.parts and name.parts[0] in TARGETS,
                f"Percorso non valido: {name}")
        require((root / key).resolve().is_relative_to(root), f"Percorso esterno: {name}")
        require(digest(root / key) in hashes, f"File cambiato dopo la migrazione: {key}")
        require(digest(backup / "prima" / key) == hashes[0], f"Backup non valido: {key}")
    for key, (old, new) in manifest["changes"].items():
        path = root / key
        if digest(path) == old:
            continue
        if old is not None:
            replace_file(backup / "prima" / key, path)
        else:
            dest = backup / "ritirati" / key
            dest.parent.mkdir(parents=True, exist_ok=True)
            path.replace(dest)
    for key, (old, _) in manifest["changes"].items():
        require(digest(root / key) == old, f"Ripristino incompleto: {key}")
    print(f"Ripristino completato da {backup}")


def migrate(root, plan, apply=False):
    current = registry(root)
    if current.get("plan_hash") == fingerprint(plan):
        approved_rows(root, plan)
        print("Piano già applicato. Nessuna riscrittura.")
        return
    require(not current["receipts"] and not list((root / EDIT).glob("*.json")),
            "Migrazione iniziale: registro o copie già presenti, verificare prima di procedere")
    before = inventory(root, INPUTS + TARGETS)
    rows = approved_rows(root, plan)
    with tempfile.TemporaryDirectory(prefix="spesa-") as directory:
        stage = Path(directory)
        for folder in (*INPUTS, "parsed_receipts"):
            if (root / folder).exists():
                shutil.copytree(root / folder, stage / folder)
        (stage / "scontrini_originali").symlink_to(root / "scontrini_originali")
        convert(stage, plan, rows)
        regenerate(stage, root)
        verify(stage, plan, rows)
        after = inventory(stage, TARGETS)
        changes = {k: [before.get(k), after.get(k)] for k in sorted(
            set(after) | {k for k in before if k.startswith("parsed_receipts/")})
            if before.get(k) != after.get(k)}
        if not apply:
            print(f"Anteprima: {len(changes)} file interessati. Archivio invariato.")
            return
        base = root / ARCHIVE
        base.mkdir(mode=0o700, exist_ok=True)
        backup = Path(tempfile.mkdtemp(prefix="backup-", dir=base))
        for key in before:
            copy_file(root / key, backup / "prima" / key)
        for case in plan["cases"].values():
            if support := case.get("support"):
                copy_file(Path(support["path"]), backup / "supporti" / f"{support['id']}.json")
        require(inventory(backup / "prima", INPUTS + TARGETS) == before, "Backup incompleto")
        write_json(backup / "piano.json", plan)
        write_json(backup / "manifest.json", {"root": str(root), "changes": changes, "before": before})
        require(inventory(root, INPUTS + TARGETS) == before, "Archivio cambiato, ripetere l'anteprima")
        require(all((root / key).resolve().is_relative_to(root) for key in changes),
                "Destinazione esterna alla radice")
        print(f"Backup verificato: {backup}", flush=True)
        try:
            for key, (old, new) in changes.items():
                target = root / key
                require(digest(target) == old, f"File cambiato: {key}")
                if new is None:
                    dest = backup / "originali" / key
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    target.replace(dest)
                else:
                    replace_file(stage / key, target)
            for key, (_, new) in changes.items():
                require(digest(root / key) == new, f"File installato non verificato: {key}")
            verify(root, plan, rows)
        except (Exception, KeyboardInterrupt):
            restore(root, backup)
            raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--piano", type=Path)
    mode.add_argument("--ripristina", type=Path)
    parser.add_argument("--applica", action="store_true")
    args = parser.parse_args()
    if args.ripristina:
        if args.applica:
            parser.error("--applica è riservato alla migrazione")
        restore(ROOT, args.ripristina.resolve())
    else:
        migrate(ROOT, read_json(args.piano), args.applica)


if __name__ == "__main__":
    main()
