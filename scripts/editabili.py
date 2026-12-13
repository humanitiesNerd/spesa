"""Lettura, validazione e interpretazione dei due tipi di copia privata."""

from datetime import date
from decimal import Decimal, InvalidOperation
import sys

from scripts import parse_scontrino_raw as raw
from scripts.identita import (
    EDIT, EDIT_NAME, assign, editable_path, fingerprint, group_keys,
    read_json, registry, write_json,
)
from scripts.receipt_groups import load_receipt_groups


def amount(value, *, money=True):
    try:
        n = Decimal(str(value).replace(",", "."))
    except InvalidOperation as exc:
        raise ValueError(f"Valore numerico non valido: {value!r}") from exc
    if not n.is_finite() or (money and n.as_tuple().exponent < -2):
        raise ValueError(f"Importo non valido: {value!r}")
    return n


def text(value, field):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} mancante o non valido")
    return value


def manual_receipt(doc):
    paid = date.fromisoformat(text(doc.get("payment_date"), "payment_date")).isoformat()
    vendor = text(doc.get("vendor"), "vendor")
    expected = amount(doc.get("total_amount"))
    rows = doc.get("items")
    if not isinstance(rows, list) or not rows or not all(isinstance(r, dict) for r in rows):
        raise ValueError("Occorre almeno una voce manuale valida")
    items, indexes = [], set()
    total = Decimal(0)
    for i, row in enumerate(rows, 1):
        idx = row.get("line_index", i)
        if type(idx) is not int or idx < 0 or idx in indexes:
            raise ValueError(f"Indice manuale non valido o duplicato: {idx}")
        indexes.add(idx)
        description = text(row.get("description_raw"), "description_raw")
        competence = date.fromisoformat(text(row.get("competence_date"), "competence_date"))
        net = amount(row.get("net_amount"))
        total += net
        item = {k: row[k] for k in ("category", "description_norm", "function", "note",
                                    "status", "unit", "supporting_document", "legacy_line_index")
                if k in row}
        for field in ("unit", "note", "category", "description_norm", "function"):
            if item.get(field) is not None and not isinstance(item[field], str):
                raise ValueError(f"Voce {idx}: {field} non valido")
        if row.get("quantity") not in (None, ""):
            q = amount(row["quantity"], money=False)
            if q <= 0:
                raise ValueError("Quantità non positiva")
            item["quantity"] = float(q)
        items.append({
            **item, "line_index": idx, "description_raw": description,
            "gross_amount": float(net), "discount_amount": 0, "net_amount": float(net),
            "payment_date": paid, "competence_date": competence.isoformat(),
            "expected_transaction_total": float(expected), "warnings": [],
            "source_type": "manual_transaction",
        })
    if total != expected:
        raise ValueError(f"Totale manuale non riconciliato: {total} invece di {expected}")
    return {
        "receipt_id": doc["receipt_id"], "source_images": [],
        "store": {"name": vendor, "brand": doc.get("store_brand")},
        "datetime": {"date": paid, "time": None}, "document": {}, "payment": None,
        "items": items, "discounts": [], "unparsed_lines": [], "warnings": [],
        "totals": {"total_amount": float(expected), "calculated_total": float(total),
                   "gross_items_total": float(total), "discounts_total": 0},
        "validation": {"match_total": True},
    }


def save_manual(root, data, historical_id=None):
    manual_receipt({**data, "receipt_id": None})
    keys = [historical_id] if historical_id else []
    rid = assign(root, "manual", keys)
    path = root / EDIT / f"manual_{rid}.json"
    doc = {**data, "origin": "manual", "receipt_id": rid, "legacy_ids": keys}
    write_json(path, doc, create=True)
    return path


def validate_ocr(doc, path):
    lines = doc.get("raw_lines")
    if not isinstance(lines, list) or not all(isinstance(s, str) for s in lines):
        raise ValueError(f"{path}: raw_lines non valida")
    raw.warnings_from_input(doc, path)
    images = doc.get("source_images", [])
    if not isinstance(images, list) or not all(isinstance(i, (str, dict)) for i in images):
        raise ValueError(f"{path}: source_images non valido")


def load_editable(path):
    match = EDIT_NAME.fullmatch(path.name)
    doc = read_json(path)
    if not match or match.groups() != (doc.get("origin"), doc.get("receipt_id")):
        raise ValueError(f"{path}: nome, origine e receipt_id incoerenti")
    if doc["origin"] == "manual":
        if any(k in doc for k in ("raw_lines", "source_images", "grouping")):
            raise ValueError("Campi fotografici incompatibili con una copia manuale")
        manual_receipt(doc)
    else:
        validate_ocr(doc, path)
        text(doc.get("source_sha256"), "source_sha256")
        text(doc.get("source_path"), "source_path")
        details = doc.get("details", [])
        if not isinstance(details, list):
            raise ValueError("Dettagli manuali non validi")
        for d in details:
            if (not isinstance(d, dict) or d.get("target") not in ("items", "discounts")
                    or not isinstance(d.get("fields"), dict) or not isinstance(d.get("match"), str)):
                raise ValueError("Rettifica manuale non valida")
            allowed = {"store_name", "store_brand", "category", "function", "description_norm",
                       "description_raw", "source_type", "status", "payment_date", "competence_date",
                       "legacy_line_index", "note", "supporting_document", "replaces_receipt_id",
                       "expected_transaction_total"}
            if not d["fields"].keys() <= allowed:
                raise ValueError("Campi non ammessi nella rettifica")
            for key in ("payment_date", "competence_date"):
                if key in d["fields"]:
                    date.fromisoformat(text(d["fields"][key], key))
    fingerprint(doc)
    return doc


def group_digest(group):
    return fingerprint([group.data, *[read_json(f.transcription_path) for f in group.fragments]])


def logical_sources(root, paths=None):
    groups = load_receipt_groups(root / "receipt_groups", root / "trascrizioni",
                                 require_transcriptions=False)
    members = {f.transcription_path.resolve() for g in groups for f in g.fragments}
    names = {key for g in groups for key in group_keys(g)}
    composed = {(root / "trascrizioni_ricomposte" / f"{g.receipt_id}.json").resolve(): g
                for g in groups}
    db = registry(root)
    supports = {r["support"]["id"] for r in db["receipts"].values() if "support" in r}
    if paths is None:
        paths = sorted(p.resolve() for p in (root / "trascrizioni").glob("*.json")
                       if p.resolve() not in members and p.stem not in names | supports)
        paths += sorted(composed)
    for path in paths:
        path = path.resolve()
        if path in composed:
            yield path, composed[path]
        elif path in members or path.stem in names | supports:
            raise ValueError(f"{path}: usare lo scontrino logico, non un frammento o supporto")
        elif path.parent != (root / "trascrizioni").resolve() or path.suffix != ".json":
            raise ValueError(f"{path}: trascrizione non riconosciuta")
        else:
            yield path, None


def prepare(root, source, group=None, *, support=None):
    data = read_json(source)
    validate_ocr(data, source)
    keys = group_keys(group) if group else [source.stem]
    if group:
        digest = group_digest(group)
        if (data.get("source_transcriptions") != [f.transcription_path.name for f in group.fragments]
                or data.get("group_sha256", digest) != digest):
            raise ValueError(f"{source}: ricomporre il gruppo aggiornato prima di proseguire")
    historical = data.get("receipt_id")
    if historical and historical not in keys:
        keys.append(text(historical, "receipt_id"))
    rid = assign(root, "ocr", keys, group=group, support=support)
    path = root / EDIT / f"ocr_{rid}.json"
    sha = fingerprint(data)
    if path.exists():
        doc = load_editable(path)
        if doc["source_sha256"] != sha:
            print(f"ATTENZIONE {rid}: fonte modificata, copia preservata", file=sys.stderr)
        return path
    previous = root / "parsed_receipts" / f"{rid}.parsed.json"
    if previous.is_file() and read_json(previous).get("editable_sha256"):
        raise ValueError(f"{rid}: copia già elaborata mancante. Recuperarla prima di proseguire")
    if not data.get("source_images"):
        photos = [p for p in (root / "scontrini_originali").glob("*") if p.stem == source.stem]
        data["source_images"] = raw.source_images_from_input(data, photos[0] if len(photos) == 1 else source)
    doc = {**data, "origin": "ocr", "receipt_id": rid, "legacy_ids": keys,
           "source_sha256": sha, "source_path": f"{source.parent.name}/{source.name}"}
    if group:
        doc["group_sha256"] = digest
    if support:
        doc["support"] = support
    write_json(path, doc, create=True)
    return path


def apply_details(parsed, doc):
    # Le integrazioni approvate sono vincolate alla riga effettivamente interpretata.
    for detail in doc.get("details", []):
        target = detail["target"]
        if target not in ("items", "discounts"):
            raise ValueError("Destinatario della rettifica non valido")
        candidates = [i for i in parsed[target] if fingerprint(i) == detail["match"]]
        if len(candidates) != 1:
            raise ValueError(f"{doc['receipt_id']}: dettaglio manuale da verificare")
        candidates[0]["details"] = detail["fields"]


def parse_editable(path, doc):
    if doc["origin"] == "manual":
        parsed = manual_receipt(doc)
    else:
        parsed = raw.parse_raw_lines(
            doc["raw_lines"], path, source_images=raw.source_images_from_input(doc, path),
            initial_warnings=raw.warnings_from_input(doc, path), receipt_id=doc["receipt_id"],
        )
        apply_details(parsed, doc)
    for k in ("origin", "legacy_ids", "support", "source_path", "source_sha256",
              "source_transcriptions", "grouping", "note"):
        if k in doc:
            parsed[k] = doc[k]
    parsed.update(editable_path=f"{EDIT}/{path.name}", editable_sha256=fingerprint(doc))
    return parsed


def validate_links(entry, doc):
    rid = doc["receipt_id"]
    if entry["origin"] != doc["origin"] or entry.get("support") != doc.get("support"):
        raise ValueError(f"{rid}: origine o riferimento al supporto incoerente")
    ids = doc.get("legacy_ids", [])
    if not isinstance(ids, list) or not all(isinstance(k, str) and k in entry["aliases"] for k in ids):
        raise ValueError(f"{rid}: riferimenti storici incoerenti")


def process_copy(path, *, automatic=False, output_dir=None, group=None):
    root = path.resolve().parent.parent
    doc = load_editable(path)
    rid = doc["receipt_id"]
    db = registry(root)
    entry = db["receipts"].get(rid)
    if not entry or editable_path(root, rid, entry) != path.resolve():
        raise ValueError(f"{path}: copia assente dal registro o origine errata")
    validate_links(entry, doc)
    if entry.get("group"):
        if group is None:
            groups = load_receipt_groups(root / "receipt_groups", root / "trascrizioni",
                                         require_transcriptions=False)
            group = groups.get(entry["group"])
        if not all(f.transcription_path.is_file() for f in group.fragments):
            raise ValueError(f"{rid}: gruppo incompleto")
        if not set(group_keys(group)) <= set(entry["aliases"]) | {rid}:
            raise ValueError(f"{rid}: ricomporre e preparare il gruppo modificato")
    if output_dir is None:
        output_dir = root / "parsed_receipts"
    output = output_dir / f"{rid}.parsed.json"
    if automatic and output.is_file():
        saved = read_json(output)
        if (saved.get("receipt_id") == rid and saved.get("origin") == doc["origin"]
                and saved.get("editable_sha256") == fingerprint(doc)
                and isinstance(saved.get("items"), list) and isinstance(saved.get("validation"), dict)):
            return {"parsed_path": output, "parsed": saved, "reused": True}
    parsed = parse_editable(path, doc)
    raw.save_parsed_receipt(parsed, path, output_dir=output_dir)
    return {"parsed_path": output, "parsed": parsed, "reused": False}
