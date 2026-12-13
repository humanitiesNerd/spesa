"""Registro locale delle identità e scritture atomiche nello stesso filesystem."""

from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile

ROOT = Path(__file__).resolve().parents[1]
EDIT = "trascrizioni_editabili"
REGISTRY = Path(".spesa/registro.json")
NUMBER = re.compile(r"S[0-9]{6,}")
EDIT_NAME = re.compile(r"(ocr|manual)_(S[0-9]{6,})\.json")


def unique_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Campo JSON duplicato: {key}")
        result[key] = value
    return result


def read_json(path: Path) -> dict:
    try:
        obj = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_fields)
    except ValueError as exc:
        raise ValueError(f"{path}: {exc}") from exc
    if not isinstance(obj, dict):
        raise ValueError(f"{path}: atteso un oggetto JSON")
    return obj


def fingerprint(obj) -> str:
    data = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def write_json(path: Path, obj: dict, *, create=False) -> None:
    data = json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        tmp = Path(out.name)
        try:
            out.write(data.encode("utf-8"))
            out.flush()
            os.fsync(out.fileno())
            if create:
                os.link(tmp, path)  # Nessuna sovrascrittura in caso di creazioni concorrenti.
            else:
                tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)


def aliases(db: dict) -> dict[str, str]:
    result = {}
    for rid, entry in db["receipts"].items():
        if not NUMBER.fullmatch(rid) or entry["origin"] not in ("ocr", "manual"):
            raise ValueError(f"Registro non valido: {rid}")
        for key in [rid, *entry["aliases"]]:
            if result.setdefault(key, rid) != rid:
                raise ValueError(f"Identità in conflitto per {key}: {result[key]}, {rid}")
    return result


def registry(root: Path) -> dict:
    path = root / REGISTRY
    if not path.exists():
        if any((root / EDIT).glob("*.json")):
            raise ValueError(f"{path}: registro mancante, recuperarlo prima di elaborare le copie")
        return {"last": 0, "receipts": {}, "migrated": {}}
    db = read_json(path)
    aliases(db)
    if db["last"] < max((int(r[1:]) for r in db["receipts"]), default=0):
        raise ValueError(f"Contatore incoerente in {path}")
    return db


@contextmanager
def locked(root):
    directory = (root / REGISTRY).parent
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (directory / "registro.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        db = registry(root)
        before = fingerprint(db)
        yield db
        if fingerprint(db) != before:
            aliases(db)
            write_json(root / REGISTRY, db)


def group_keys(group):
    keys = [group.receipt_id]
    for f in group.fragments:
        keys.extend([f.fragment_id, f.transcription_path.stem])
        if f.image_name:
            keys.append(Path(f.image_name).stem)
    return list(dict.fromkeys(keys))


def resolve(keys, index):
    ids = {index[k] for k in keys if k in index}
    if len(ids) > 1:
        raise ValueError(f"Identità in conflitto: {sorted(ids)} per {keys}")
    return next(iter(ids), None)


def assign(root, origin, keys, *, group=None, support=None):
    """Prenota un numero prima di creare il file. Un numero prenotato resta occupato."""
    with locked(root) as db:
        index = aliases(db)
        rid = resolve(keys, index)
        if rid is None:
            occupied = set(index) | set(keys)
            occupied.update(p.stem.split("_")[-1] for p in (root / EDIT).glob("*.json"))
            occupied.update(p.name.removesuffix(".parsed.json")
                            for p in (root / "parsed_receipts").glob("*.parsed.json"))
            occupied.update(p.stem for p in (root / "trascrizioni").glob("*.json"))
            while True:
                db["last"] += 1
                rid = f"S{db['last']:06d}"
                if rid not in occupied:
                    break
            db["receipts"][rid] = {"origin": origin, "aliases": [], "shots": []}
        entry = db["receipts"][rid]
        if not group and keys and rid in keys and rid not in entry["aliases"]:
            raise ValueError(f"{rid}: nome in conflitto con un progressivo assegnato")
        if not group and origin == "ocr" and entry["shots"] and keys[0] not in entry["shots"]:
            raise ValueError(f"{rid}: per aggiungere una foto usare un manifesto")
        if origin != entry["origin"]:
            raise ValueError(f"{rid}: conflitto fra origini")
        if entry.get("group") and (not group or entry["group"] != group.receipt_id):
            raise ValueError(f"{rid}: verificare il manifesto del gruppo {entry['group']}")
        entry["aliases"] = list(dict.fromkeys(entry["aliases"] + keys))
        if group:
            entry["group"] = group.receipt_id
            entry["shots"] = [Path(f.image_name).stem if f.image_name else f.fragment_id
                              for f in group.fragments]
        elif origin == "ocr":
            entry["shots"] = [keys[0]]
        supports = {r["support"]["id"] for r in db["receipts"].values() if "support" in r}
        if supports.intersection(keys):
            raise ValueError("Un documento di supporto non può diventare un acquisto")
        if support:
            if support["id"] in aliases(db) or support["id"] in supports:
                raise ValueError("Il documento di supporto è già un acquisto")
            entry["support"] = support
        return rid


def editable_path(root, rid, entry):
    return root / EDIT / f"{entry['origin']}_{rid}.json"


def add_selection(parser, *, paths=True):
    if paths:
        parser.add_argument("percorsi", type=Path, nargs="*")
    else:
        parser.add_argument("--id", nargs="+", help="Progressivi o identificativi storici")
    parser.add_argument("--tutti", action="store_true")


def selected_paths(parser, args, defaults):
    if bool(args.percorsi) == args.tutti:
        parser.error("Indicare uno o più percorsi oppure --tutti")
    return list(dict.fromkeys(p.resolve() for p in (defaults() if args.tutti else args.percorsi)))


def select_records(records, ids):
    if not ids:
        return records
    by_id = {}
    for r in records:
        for key in [r["receipt_id"], *r.get("aliases", []), *r["item_receipt_ids"]]:
            if by_id.setdefault(key, r) is not r:
                raise ValueError(f"Identificativo ambiguo: {key}")
    missing = set(ids) - by_id.keys()
    if missing:
        raise ValueError(f"Documenti assenti: {sorted(missing)}")
    chosen = {by_id[k]["receipt_id"] for k in ids}
    return [r for r in records if r["receipt_id"] in chosen]


def selection_dir(path, records):
    token = fingerprint(sorted(r["receipt_id"] for r in records))[:12]
    return path.parent / "selezioni" / token
