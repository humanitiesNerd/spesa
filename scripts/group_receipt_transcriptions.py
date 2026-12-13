from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import json
from pathlib import Path
import re
import sys
from collections.abc import Sequence

from scripts.receipt_groups import (
    FragmentSpec,
    ReceiptGroup,
    ReceiptGroupError,
    load_receipt_group, load_receipt_groups,
    resolve_manifest_path,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TRANSCRIPTIONS_DIR = PROJECT_ROOT / "trascrizioni"
DEFAULT_ORIGINALS_DIR = PROJECT_ROOT / "scontrini_originali"
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "trascrizioni_ricomposte"
DEFAULT_GROUPS_DIR = PROJECT_ROOT / "receipt_groups"

MIN_OVERLAP_ANCHORS = 4
MAX_EDGE_GAP_ANCHORS = 2

# Per la ricomposizione non serve comprendere tutta la grammatica dello
# scontrino: bastano importo e IVA, che sono molto più stabili delle
# descrizioni OCR. La regex accetta sia aliquote percentuali sia codici come
# NS*.
PRICE_TOKEN = r"-?\d+(?:[.,]\d{2,3})"
VAT_TOKEN = r"(?:\d+(?:[.,]\d+)?%|[A-Z]{2}\*)"
ITEM_ANCHOR_RE = re.compile(
    rf"^(?P<prefix>.+?)\s+(?P<vat>{VAT_TOKEN})\s+(?P<amount>{PRICE_TOKEN})\s*$",
    re.IGNORECASE,
)

UNIT_QUANTITY_ONLY_RE = re.compile(
    r"^\d+(?:[.,]\d+)?\s*x\s*\d+(?:[.,]\d+)?\s*EUR\s*$",
    re.IGNORECASE,
)
WEIGHT_QUANTITY_ONLY_RE = re.compile(
    r"^\d+(?:[.,]\d+)?\s*kg\s*x\s*\d+(?:[.,]\d+)?\s*EUR/kg\s*$",
    re.IGNORECASE,
)

FILENAME_TIMESTAMP_RE = re.compile(r"(?P<date>\d{8})[_-]?(?P<time>\d{6})")
DATE_TIME_LINE_RE = re.compile(
    r"^\d{2}[-/]\d{2}[-/]\d{4}\s+\d{2}:\d{2}(?::\d{2})?\s*$"
)

PREFERRED_IMAGE_EXTENSIONS = (
    ".heic",
    ".heif",
    ".jpeg",
    ".jpg",
    ".png",
    ".webp",
    ".tif",
    ".tiff",
)


GroupingError = ReceiptGroupError


@dataclass(frozen=True)
class LoadedFragment:
    spec: FragmentSpec
    raw_lines: list[str]
    data: dict


@dataclass(frozen=True)
class ItemAnchor:
    anchor_index: int
    raw_line_index: int
    amount_cents: int
    vat_key: str

    @property
    def key(self) -> tuple[int, str]:
        return self.amount_cents, self.vat_key


@dataclass(frozen=True)
class FragmentOverlap:
    left_start: int
    right_start: int
    length: int


@dataclass(frozen=True)
class MergeStep:
    left_label: str
    right_label: str
    matched_anchors: int
    appended_from_line: int | None
    removed_left_footer_from_line: int | None


@dataclass(frozen=True)
class MergeResult:
    raw_lines: list[str]
    steps: list[MergeStep]
    warnings: list[str]


def euro_to_cents(value: str) -> int:
    normalized = value.strip()
    if "," in normalized:
        normalized = normalized.replace(".", "").replace(",", ".")

    try:
        amount = Decimal(normalized)
    except InvalidOperation as exc:
        raise GroupingError(f"Importo non valido: {value!r}") from exc

    return int((amount * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def normalize_vat_key(value: str) -> str:
    return re.sub(r"\s+", "", value.upper())


def filename_timestamp(value: str) -> str | None:
    match = FILENAME_TIMESTAMP_RE.search(value)
    if match is None:
        return None

    parsed = datetime.strptime(
        f"{match.group('date')} {match.group('time')}",
        "%Y%m%d %H%M%S",
    )
    return parsed.isoformat(timespec="seconds")


def is_items_header(line: str) -> bool:
    upper = line.upper()
    return "IVA" in upper and "PREZZ" in upper


def is_footer_start_line(line: str) -> bool:
    normalized = " ".join(line.strip().split())
    upper = normalized.upper()

    return (
        upper.startswith("TOTALE")
        or upper.startswith("DI CUI IVA")
        or upper.startswith("PAGAMENTO")
        or upper.startswith("IMPORTO PAGATO")
        or upper.startswith("DOCUMENTO N")
        or upper.startswith("*NS")
        or DATE_TIME_LINE_RE.fullmatch(normalized) is not None
    )


def first_footer_line_after(raw_lines: Sequence[str], raw_index: int) -> int | None:
    for index in range(raw_index + 1, len(raw_lines)):
        line = raw_lines[index].strip()
        if line and is_footer_start_line(line):
            return index
    return None


def first_footer_line(raw_lines: Sequence[str]) -> int | None:
    for index, raw_line in enumerate(raw_lines):
        if is_footer_start_line(raw_line):
            return index
    return None


def is_quantity_only_line(line: str) -> bool:
    return (
        UNIT_QUANTITY_ONLY_RE.fullmatch(line.strip()) is not None
        or WEIGHT_QUANTITY_ONLY_RE.fullmatch(line.strip()) is not None
    )


def extract_item_anchor(line_index: int, line: str) -> ItemAnchor | None:
    if is_footer_start_line(line):
        return None

    match = ITEM_ANCHOR_RE.fullmatch(line.strip())
    if match is None:
        return None

    return ItemAnchor(
        anchor_index=-1,
        raw_line_index=line_index,
        amount_cents=euro_to_cents(match.group("amount")),
        vat_key=normalize_vat_key(match.group("vat")),
    )


def extract_fragment_anchors(raw_lines: Sequence[str]) -> list[ItemAnchor]:
    anchors: list[ItemAnchor] = []
    in_items_area = False

    for line_index, raw_line in enumerate(raw_lines):
        line = raw_line.strip()
        if not line:
            continue

        if is_items_header(line):
            in_items_area = True
            continue

        if is_footer_start_line(line):
            break

        anchor = extract_item_anchor(line_index, line)
        if anchor is None:
            continue

        # Un frammento inferiore può iniziare dentro l'area articoli ed essere
        # privo dell'intestazione DESCRIZIONE / IVA / PREZZO.
        in_items_area = True

        if in_items_area:
            anchors.append(
                ItemAnchor(
                    anchor_index=len(anchors),
                    raw_line_index=anchor.raw_line_index,
                    amount_cents=anchor.amount_cents,
                    vat_key=anchor.vat_key,
                )
            )

    return anchors


def find_longest_contiguous_overlap(
    left: Sequence[ItemAnchor],
    right: Sequence[ItemAnchor],
) -> FragmentOverlap | None:
    if not left or not right:
        return None

    previous = [0] * (len(right) + 1)
    candidates: list[FragmentOverlap] = []
    best_length = 0

    for left_index, left_anchor in enumerate(left):
        current = [0] * (len(right) + 1)

        for right_index, right_anchor in enumerate(right):
            if left_anchor.key != right_anchor.key:
                continue

            length = previous[right_index] + 1
            current[right_index + 1] = length
            overlap = FragmentOverlap(
                left_start=left_index - length + 1,
                right_start=right_index - length + 1,
                length=length,
            )

            if length > best_length:
                best_length = length
                candidates = [overlap]
            elif length == best_length:
                candidates.append(overlap)

        previous = current

    if not candidates:
        return None

    # A parità di lunghezza, preferisce una corrispondenza vicina alla coda
    # del frammento superiore e alla testa di quello inferiore.
    return min(
        candidates,
        key=lambda overlap: (
            len(left) - (overlap.left_start + overlap.length),
            overlap.right_start,
        ),
    )


def validate_fragment_overlap(
    overlap: FragmentOverlap | None,
    left_anchors: Sequence[ItemAnchor],
    right_anchors: Sequence[ItemAnchor],
) -> FragmentOverlap:
    if overlap is None:
        raise GroupingError(
            "Nessuna sovrapposizione strutturale trovata fra i frammenti."
        )

    left_tail = len(left_anchors) - (overlap.left_start + overlap.length)
    right_prefix = overlap.right_start

    if overlap.length < MIN_OVERLAP_ANCHORS:
        raise GroupingError(
            "Sovrapposizione troppo corta per una ricomposizione sicura: "
            f"{overlap.length} firme articolo; ne servono almeno "
            f"{MIN_OVERLAP_ANCHORS}."
        )

    if left_tail > MAX_EDGE_GAP_ANCHORS or right_prefix > MAX_EDGE_GAP_ANCHORS:
        raise GroupingError(
            "La corrispondenza trovata non è ai bordi dei frammenti; "
            "la fusione sarebbe ambigua."
        )

    return overlap


def unique_suffix_start(
    right_lines: Sequence[str],
    right_anchors: Sequence[ItemAnchor],
    overlap: FragmentOverlap,
) -> int | None:
    last_overlap_anchor_index = overlap.right_start + overlap.length - 1
    last_overlap_anchor = right_anchors[last_overlap_anchor_index]
    next_anchor_index = last_overlap_anchor_index + 1

    if next_anchor_index < len(right_anchors):
        next_anchor = right_anchors[next_anchor_index]
        start = next_anchor.raw_line_index

        # Nella trascrizione normale una riga quantità può precedere l'anchor
        # descrizione/IVA/importo e deve essere inclusa nella parte nuova.
        previous_index = start - 1
        while previous_index > last_overlap_anchor.raw_line_index:
            candidate = right_lines[previous_index].strip()
            if not candidate:
                previous_index -= 1
                continue

            if is_quantity_only_line(candidate):
                start = previous_index
            break

        return start

    return first_footer_line_after(
        right_lines,
        last_overlap_anchor.raw_line_index,
    )


def merge_two_raw_fragments(
    left_lines: Sequence[str],
    right_lines: Sequence[str],
    *,
    left_label: str,
    right_label: str,
) -> tuple[list[str], MergeStep, list[str]]:
    left_anchors = extract_fragment_anchors(left_lines)
    right_anchors = extract_fragment_anchors(right_lines)

    # Consente un eventuale frammento finale contenente soltanto il footer.
    if not right_anchors:
        footer_start = first_footer_line(right_lines)
        if footer_start is None:
            raise GroupingError(
                f"{right_label}: il frammento non contiene né articoli né "
                "un footer riconoscibile."
            )

        if first_footer_line(left_lines) is not None:
            return (
                list(left_lines),
                MergeStep(
                    left_label=left_label,
                    right_label=right_label,
                    matched_anchors=0,
                    appended_from_line=None,
                    removed_left_footer_from_line=None,
                ),
                ["footer_duplicato_ignorato"],
            )

        return (
            [*left_lines, *right_lines[footer_start:]],
            MergeStep(
                left_label=left_label,
                right_label=right_label,
                matched_anchors=0,
                appended_from_line=footer_start,
                removed_left_footer_from_line=None,
            ),
            ["footer_aggiunto_da_frammento_separato"],
        )

    if not left_anchors:
        raise GroupingError(
            f"{left_label}: il risultato parziale non contiene firme articolo "
            "utilizzabili per allineare il frammento successivo."
        )

    overlap = validate_fragment_overlap(
        find_longest_contiguous_overlap(left_anchors, right_anchors),
        left_anchors,
        right_anchors,
    )

    suffix_start = unique_suffix_start(right_lines, right_anchors, overlap)
    right_has_unique_anchors = (
        overlap.right_start + overlap.length < len(right_anchors)
    )

    last_left_overlap_anchor = left_anchors[
        overlap.left_start + overlap.length - 1
    ]
    left_footer_start = first_footer_line_after(
        left_lines,
        last_left_overlap_anchor.raw_line_index,
    )

    removed_left_footer_from_line: int | None = None
    base_left = list(left_lines)

    if right_has_unique_anchors and left_footer_start is not None:
        # Il frammento destro prosegue con articoli nuovi: un eventuale footer
        # già presente nel risultato parziale non può restare in mezzo.
        base_left = list(left_lines[:left_footer_start])
        removed_left_footer_from_line = left_footer_start
    elif not right_has_unique_anchors and left_footer_start is not None:
        # Entrambi arrivano fino al footer: conserva quello già presente ed
        # evita di duplicarlo.
        suffix_start = None

    suffix = [] if suffix_start is None else list(right_lines[suffix_start:])

    return (
        [*base_left, *suffix],
        MergeStep(
            left_label=left_label,
            right_label=right_label,
            matched_anchors=overlap.length,
            appended_from_line=suffix_start,
            removed_left_footer_from_line=removed_left_footer_from_line,
        ),
        [
            "frammenti_ricomposti_automaticamente",
            f"sovrapposizione_verificata_{overlap.length}_righe",
        ],
    )


def append_unique(values: list[str], value: str) -> None:
    if value not in values:
        values.append(value)


def merge_raw_fragments(fragments: Sequence[LoadedFragment]) -> MergeResult:
    if len(fragments) < 2:
        raise GroupingError("Un raggruppamento deve contenere almeno due frammenti.")

    merged_lines = list(fragments[0].raw_lines)
    cumulative_label = fragments[0].spec.fragment_id
    steps: list[MergeStep] = []
    warnings: list[str] = []

    for fragment in fragments[1:]:
        merged_lines, step, step_warnings = merge_two_raw_fragments(
            merged_lines,
            fragment.raw_lines,
            left_label=cumulative_label,
            right_label=fragment.spec.fragment_id,
        )
        steps.append(step)
        cumulative_label = f"{cumulative_label}+{fragment.spec.fragment_id}"

        for warning in step_warnings:
            append_unique(warnings, warning)

    return MergeResult(raw_lines=merged_lines, steps=steps, warnings=warnings)


def load_fragment(spec: FragmentSpec) -> LoadedFragment:
    path = spec.transcription_path
    if not path.exists():
        raise GroupingError(f"Trascrizione non trovata: {path}")

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise GroupingError(f"JSON non valido in {path}: {exc}") from exc

    raw_lines = data.get("raw_lines")
    if not isinstance(raw_lines, list) or not all(
        isinstance(line, str) for line in raw_lines
    ):
        raise GroupingError(
            f"{path}: 'raw_lines' deve essere una lista di stringhe."
        )

    return LoadedFragment(spec=spec, raw_lines=raw_lines, data=data)


def infer_image_name(fragment_id: str, originals_dir: Path) -> str | None:
    matches = [
        path
        for path in originals_dir.glob(f"{fragment_id}.*")
        if path.is_file()
    ]
    if not matches:
        return None

    extension_rank = {
        extension: index
        for index, extension in enumerate(PREFERRED_IMAGE_EXTENSIONS)
    }
    matches.sort(
        key=lambda path: (
            extension_rank.get(path.suffix.lower(), len(extension_rank)),
            path.name,
        )
    )
    return matches[0].name


def collect_source_images(
    fragments: Sequence[LoadedFragment],
    originals_dir: Path,
) -> tuple[list[dict], list[str | None], list[str]]:
    result: list[dict] = []
    fragment_image_names: list[str | None] = []
    warnings: list[str] = []
    seen: set[str] = set()

    for fragment in fragments:
        embedded_sources = fragment.data.get("source_images")
        embedded_filename: str | None = None

        if isinstance(embedded_sources, list) and embedded_sources:
            for source in embedded_sources:
                if not isinstance(source, dict):
                    continue

                filename = source.get("filename")
                if not isinstance(filename, str):
                    continue

                if embedded_filename is None:
                    embedded_filename = filename

                if filename not in seen:
                    result.append(dict(source))
                    seen.add(filename)

        if embedded_filename is not None:
            fragment_image_names.append(embedded_filename)
            continue

        image_name = fragment.spec.image_name or infer_image_name(
            fragment.spec.fragment_id,
            originals_dir,
        )

        if image_name is None:
            append_unique(
                warnings,
                f"immagine_sorgente_non_trovata:{fragment.spec.fragment_id}",
            )
            image_name = fragment.spec.fragment_id

        fragment_image_names.append(image_name)

        if image_name not in seen:
            result.append(
                {
                    "filename": image_name,
                    "timestamp": filename_timestamp(image_name),
                }
            )
            seen.add(image_name)

    return result, fragment_image_names, warnings


def relative_display(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(PROJECT_ROOT.resolve()))
    except ValueError:
        return str(path)


def build_output(
    *,
    receipt_id: str,
    manifest_path: Path,
    fragments: Sequence[LoadedFragment],
    merge_result: MergeResult,
    originals_dir: Path,
) -> dict:
    source_images, fragment_image_names, source_warnings = collect_source_images(
        fragments,
        originals_dir,
    )

    return {
        "receipt_id": receipt_id,
        "source_images": source_images,
        "source_transcriptions": [
            fragment.spec.transcription_path.name
            for fragment in fragments
        ],
        "grouping": {
            "manifest": relative_display(manifest_path),
            "merge_warnings": merge_result.warnings,
            "source_warnings": source_warnings,
            "fragments": [
                {
                    "id": fragment.spec.fragment_id,
                    "transcription": fragment.spec.transcription_path.name,
                    "image": fragment_image_names[index],
                }
                for index, fragment in enumerate(fragments)
            ],
            "merge_steps": [
                {
                    "left": step.left_label,
                    "right": step.right_label,
                    "matched_anchors": step.matched_anchors,
                    "appended_from_line": step.appended_from_line,
                    "removed_left_footer_from_line": (
                        step.removed_left_footer_from_line
                    ),
                }
                for step in merge_result.steps
            ],
        },
        "raw_lines": merge_result.raw_lines,
        "warnings": ["documento_ricomposto_da_frammenti"],
    }


def build_argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Ricomponi trascrizioni OCR appartenenti allo stesso scontrino "
            "usando un registro esplicito in receipt_groups/."
        )
    )
    parser.add_argument(
        "manifest", nargs="*",
        help=(
            "Percorso del registro JSON oppure receipt_id. Se viene passato "
            "un ID, cerca receipt_groups/<ID>.json."
        ),
    )
    parser.add_argument(
        "--transcriptions-dir",
        type=Path,
        default=DEFAULT_TRANSCRIPTIONS_DIR,
        help=f"Directory delle trascrizioni individuali (default: {DEFAULT_TRANSCRIPTIONS_DIR})",
    )
    parser.add_argument(
        "--originals-dir",
        type=Path,
        default=DEFAULT_ORIGINALS_DIR,
        help=f"Directory delle immagini originali (default: {DEFAULT_ORIGINALS_DIR})",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help=f"Directory di output (default: {DEFAULT_OUTPUT_DIR})",
    )
    parser.add_argument(
        "--groups-dir",
        type=Path,
        default=DEFAULT_GROUPS_DIR,
        help=f"Directory dei registri (default: {DEFAULT_GROUPS_DIR})",
    )
    parser.add_argument("--tutti", action="store_true")
    return parser


def compose_receipt_group(
    group: ReceiptGroup,
    *,
    originals_dir: Path = DEFAULT_ORIGINALS_DIR,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
) -> Path:
    fragments = [load_fragment(spec) for spec in group.fragments]
    merge_result = merge_raw_fragments(fragments)
    output = build_output(
        receipt_id=group.receipt_id,
        manifest_path=group.manifest_path,
        fragments=fragments,
        merge_result=merge_result,
        originals_dir=originals_dir.resolve(),
    )

    output_dir = output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / f"{group.receipt_id}.json"
    from scripts.editabili import group_digest
    from scripts.identita import write_json
    output["group_sha256"] = group_digest(group)
    write_json(output_path, output)
    return output_path


def run(args: argparse.Namespace) -> Path:
    transcriptions_dir = args.transcriptions_dir.resolve()
    originals_dir = args.originals_dir.resolve()
    output_dir = args.output_dir.resolve()
    groups_dir = args.groups_dir.resolve()

    manifest_path = resolve_manifest_path(args.manifest, groups_dir)
    group = load_receipt_group(manifest_path, transcriptions_dir)
    return compose_receipt_group(
        group,
        originals_dir=originals_dir,
        output_dir=output_dir,
    )


def main() -> None:
    parser = build_argument_parser()
    args = parser.parse_args()

    if args.tutti == bool(args.manifest):
        parser.error("Indicare i manifesti oppure --tutti")
    groups = load_receipt_groups(args.groups_dir, args.transcriptions_dir,
                                 require_transcriptions=False)
    selected = list(groups) if args.tutti else []
    for name in args.manifest:
        path = resolve_manifest_path(name, args.groups_dir)
        group = groups.by_receipt_id.get(name)
        if group is None:
            group = load_receipt_group(path, args.transcriptions_dir)
        if group not in selected:
            selected.append(group)
    failed = False
    for group in selected:
        try:
            print(compose_receipt_group(group, originals_dir=args.originals_dir,
                                        output_dir=args.output_dir))
        except (GroupingError, OSError, ValueError) as exc:
            print(f"Errore {group.receipt_id}: {exc}", file=sys.stderr)
            failed = True
    if failed:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
