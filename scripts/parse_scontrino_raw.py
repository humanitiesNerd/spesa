from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
import json
import re
import sys

from scripts.receipt_grammars.common import (
    PRICE_RE,
    UNIT_PRICE_RE,
    VAT_RE,
    DISCOUNT_AMOUNT_RE,
    TOTAL_RE,
    IVA_TOTAL_RE,
    PAYMENT_RE,
    DOCUMENT_RE,
    DATETIME_RE,
    PIVA_RE,
    WEIGHT_QTY_RE,
    SERVICE_RE,
)
from scripts.receipt_grammars.dok import DOK_INFO_LINE_RE


PROJECT_ROOT = Path(__file__).resolve().parents[1]
PARSED_DIR = PROJECT_ROOT / "parsed_receipts"


# Regex intenzionalmente piccole: riconoscono soltanto la forma testuale
# della riga. La semantica viene trasformata subito in dataclass dedicate.

ITEM_VAT_RE = rf"(?:{VAT_RE}|[A-Z]{{2}}\*)"

ITEM_RE = re.compile(
    rf"^(?P<desc>.+?)\s+(?P<iva>{ITEM_VAT_RE})\s+(?P<price>{PRICE_RE})$"
)

UNIT_QTY_RE = re.compile(
    rf"^(?P<qty>\d+(?:[.,]\d+)?)\s*x\s*(?P<unit>{UNIT_PRICE_RE})\s*EUR$",
    re.IGNORECASE,
)

# Alcuni OCR spostano IVA e importo sulla riga quantitativa e lasciano la
# descrizione sulla riga seguente:
#
#     3 x 0,150 EUR        22%  0,45
#     SHOPPERS
#
# Queste forme devono essere riconosciute prima di ITEM_RE, altrimenti la
# quantità viene scambiata per una descrizione prodotto.
UNIT_QTY_AMOUNT_RE = re.compile(
    rf"^(?P<qty>\d+(?:[.,]\d+)?)\s*x\s*"
    rf"(?P<unit>{UNIT_PRICE_RE})\s*EUR\s+"
    rf"(?P<iva>{ITEM_VAT_RE})\s+(?P<price>{PRICE_RE})$",
    re.IGNORECASE,
)

MISSING_UNIT_QTY_AMOUNT_RE = re.compile(
    rf"^[xX]\s*(?P<unit>{UNIT_PRICE_RE})\s*EUR\s+"
    rf"(?P<iva>{ITEM_VAT_RE})\s+(?P<price>{PRICE_RE})$",
    re.IGNORECASE,
)

WEIGHT_QTY_AMOUNT_RE = re.compile(
    rf"^(?P<weight>\d+(?:[.,]\d+)?)\s*[Kk][Gg]\s*x\s*"
    rf"(?P<unit>{UNIT_PRICE_RE})\s*EUR/[Kk][Gg]\s+"
    rf"(?P<iva>{ITEM_VAT_RE})\s+(?P<price>{PRICE_RE})$",
    re.IGNORECASE,
)

DISCOUNT_RE = re.compile(
    rf"^(?:\*\s*)?(?P<desc>Sconto promo|.+?)\s+"
    rf"(?P<iva>\d+%)\s+(?P<amount>{DISCOUNT_AMOUNT_RE})$",
    re.IGNORECASE,
)

RECEIPT_DISCOUNT_RE = re.compile(
    rf"^(?P<desc>.+?SCONTO.*?)\s+"
    rf"(?P<percentage>-?\d+(?:[.,]\d+)?%)\s+"
    rf"(?P<amount>{DISCOUNT_AMOUNT_RE})$",
    re.IGNORECASE,
)

ADDRESS_RE = re.compile(
    r"\b(via|viale|corso|piazza|piazzale|strada|contrada)\b",
    re.IGNORECASE,
)

STANDALONE_PRICE_RE = re.compile(rf"^(?P<price>{PRICE_RE})$")
PAYMENT_METHOD_ONLY_RE = re.compile(
    r"^Pagamento\s+(?P<method>.+?)\s*$",
    re.IGNORECASE,
)
PAYMENT_AMOUNT_LABEL_RE = re.compile(r"^Importo\s+pagato\s*$", re.IGNORECASE)


# Intestazioni fiscali o descrittive che non identificano il punto vendita.
# Sono trattate come righe generiche anche quando sono le prime dello scontrino.
GENERIC_STORE_HEADER_PATTERNS = (
    re.compile(r"^DOCUMENTO\s+COMMERCIALE$", re.IGNORECASE),
    re.compile(r"^DI\s+VENDITA\s+O\s+PRESTAZIONE$", re.IGNORECASE),
    re.compile(
        r"^DOCUMENTO\s+COMMERCIALE\s+DI\s+VENDITA\s+O\s+PRESTAZIONE$",
        re.IGNORECASE,
    ),
)


FILENAME_TIMESTAMP_RE = re.compile(r"(?P<date>\d{8})[_-]?(?P<time>\d{6})")

# La ricomposizione automatica è intenzionalmente prudente: quattro coppie
# consecutive (importo, IVA) uguali, ai bordi dei due frammenti, sono richieste
# prima di eliminare una zona come sovrapposta.
MIN_OVERLAP_ANCHORS = 4
MAX_EDGE_GAP_ANCHORS = 2


@dataclass(frozen=True)
class QuantityLine:
    line_index: int
    raw_line: str
    quantity: float
    unit_price: float
    unit: str


@dataclass(frozen=True)
class QuantityAmountLine:
    line_index: int
    raw_line: str
    quantity: float
    unit_price: float
    unit: str
    vat_rate: int | None
    vat_code: str | None
    price: float
    quantity_inferred: bool = False


@dataclass(frozen=True)
class DiscountLine:
    line_index: int
    raw_line: str
    description_raw: str
    vat_rate: int
    amount: float


@dataclass(frozen=True)
class ReceiptDiscountLine:
    line_index: int
    raw_line: str
    description_raw: str
    percentage: float
    amount: float


@dataclass(frozen=True)
class ItemLine:
    line_index: int
    raw_line: str
    description_raw: str
    vat_rate: int | None
    vat_code: str | None
    price: float


@dataclass(frozen=True)
class ServiceLine:
    line_index: int
    raw_line: str
    description_raw: str
    price: float


@dataclass(frozen=True)
class TotalLine:
    line_index: int
    raw_line: str
    total: float


@dataclass(frozen=True)
class ItemAnchor:
    """Firma strutturale di una riga articolo usata per cucire i frammenti."""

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
class FragmentMergeResult:
    raw_lines: list[str]
    warnings: list[str]


class FragmentMergeError(ValueError):
    pass


ParsedLine = (
    QuantityLine
    | QuantityAmountLine
    | DiscountLine
    | ReceiptDiscountLine
    | ItemLine
    | ServiceLine
    | TotalLine
)
LineParser = Callable[[int, str], ParsedLine | None]


def euro_to_decimal(value: str) -> Decimal:
    normalized = value.strip()

    # Con la virgola assumiamo il formato italiano ed eliminiamo eventuali
    # separatori delle migliaia. Con il solo punto lo trattiamo come separatore
    # decimale, mantenendo compatibilità con trascrizioni non italianizzate.
    if "," in normalized:
        normalized = normalized.replace(".", "").replace(",", ".")

    try:
        return Decimal(normalized)
    except InvalidOperation as exc:
        raise ValueError(f"Importo non valido: {value!r}") from exc


def euro_to_float(value: str) -> float:
    return float(euro_to_decimal(value))


def euro_to_cents(value: str) -> int:
    cents = (euro_to_decimal(value) * 100).quantize(
        Decimal("1"),
        rounding=ROUND_HALF_UP,
    )
    return int(cents)


def vat_rate_to_int(value: str) -> int:
    normalized = value.removesuffix("%").replace(",", ".")
    return int(float(normalized))


def parse_item_vat(value: str) -> tuple[int | None, str | None]:
    normalized = value.strip().upper()

    if normalized.endswith("%"):
        return vat_rate_to_int(normalized), None

    return None, normalized


def normalize_vat_key(value: str) -> str:
    vat_rate, vat_code = parse_item_vat(value)

    if vat_rate is not None:
        return f"{vat_rate}%"

    return vat_code or "?"


def parse_datetime(date_value: str, time_value: str) -> str:
    parsed = datetime.strptime(f"{date_value} {time_value}", "%d-%m-%Y %H:%M")
    return parsed.isoformat(timespec="seconds")


def filename_timestamp(path: Path) -> str | None:
    match = FILENAME_TIMESTAMP_RE.search(path.name)

    if not match:
        return None

    value = f"{match.group('date')} {match.group('time')}"
    parsed = datetime.strptime(value, "%Y%m%d %H%M%S")
    return parsed.isoformat(timespec="seconds")


def receipt_id_from_input_path(path: Path) -> str:
    match = FILENAME_TIMESTAMP_RE.search(path.name)

    if match:
        return f"{match.group('date')}_{match.group('time')}"

    stem = path.stem
    if stem.endswith(".raw"):
        stem = stem.removesuffix(".raw")

    return stem


def output_stem_from_input_path(path: Path) -> str:
    stem = path.stem

    if stem.endswith(".raw"):
        stem = stem.removesuffix(".raw")

    return stem


def parse_total_line(line_index: int, line: str) -> TotalLine | None:
    match = TOTAL_RE.match(line)

    if not match:
        return None

    return TotalLine(
        line_index=line_index,
        raw_line=line,
        total=euro_to_float(match.group("total")),
    )


def parse_unit_quantity_line(line_index: int, line: str) -> QuantityLine | None:
    match = UNIT_QTY_RE.match(line)

    if not match:
        return None

    return QuantityLine(
        line_index=line_index,
        raw_line=line,
        quantity=euro_to_float(match.group("qty")),
        unit_price=euro_to_float(match.group("unit")),
        unit="unit",
    )


def parse_weight_quantity_line(line_index: int, line: str) -> QuantityLine | None:
    match = WEIGHT_QTY_RE.match(line)

    if not match:
        return None

    return QuantityLine(
        line_index=line_index,
        raw_line=line,
        quantity=euro_to_float(match.group("weight")),
        unit_price=euro_to_float(match.group("unit")),
        unit="kg",
    )


def infer_quantity_from_amount(unit_price: float, price: float) -> float:
    if unit_price <= 0:
        return 1.0

    inferred = price / unit_price
    return round(inferred, 3)


def quantity_matches_amount(
    quantity: float,
    unit_price: float,
    price: float,
    *,
    tolerance: float = 0.02,
) -> bool:
    return abs((quantity * unit_price) - price) <= tolerance


def build_quantity_amount_line(
    *,
    line_index: int,
    line: str,
    quantity: float | None,
    unit_price: float,
    unit: str,
    vat: str,
    price: float,
) -> QuantityAmountLine:
    quantity_inferred = quantity is None

    if quantity is None or not quantity_matches_amount(quantity, unit_price, price):
        quantity = infer_quantity_from_amount(unit_price, price)
        quantity_inferred = True

    vat_rate, vat_code = parse_item_vat(vat)

    return QuantityAmountLine(
        line_index=line_index,
        raw_line=line,
        quantity=quantity,
        unit_price=unit_price,
        unit=unit,
        vat_rate=vat_rate,
        vat_code=vat_code,
        price=price,
        quantity_inferred=quantity_inferred,
    )


def parse_quantity_amount_line(
    line_index: int,
    line: str,
) -> QuantityAmountLine | None:
    match = UNIT_QTY_AMOUNT_RE.match(line)
    if match:
        return build_quantity_amount_line(
            line_index=line_index,
            line=line,
            quantity=euro_to_float(match.group("qty")),
            unit_price=euro_to_float(match.group("unit")),
            unit="unit",
            vat=match.group("iva"),
            price=euro_to_float(match.group("price")),
        )

    match = MISSING_UNIT_QTY_AMOUNT_RE.match(line)
    if match:
        return build_quantity_amount_line(
            line_index=line_index,
            line=line,
            quantity=None,
            unit_price=euro_to_float(match.group("unit")),
            unit="unit",
            vat=match.group("iva"),
            price=euro_to_float(match.group("price")),
        )

    match = WEIGHT_QTY_AMOUNT_RE.match(line)
    if match:
        return build_quantity_amount_line(
            line_index=line_index,
            line=line,
            quantity=euro_to_float(match.group("weight")),
            unit_price=euro_to_float(match.group("unit")),
            unit="kg",
            vat=match.group("iva"),
            price=euro_to_float(match.group("price")),
        )

    return None


def parse_discount_line(line_index: int, line: str) -> DiscountLine | None:
    match = DISCOUNT_RE.match(line)

    if not match:
        return None

    return DiscountLine(
        line_index=line_index,
        raw_line=line,
        description_raw=match.group("desc"),
        vat_rate=vat_rate_to_int(match.group("iva")),
        amount=euro_to_float(match.group("amount")),
    )


def parse_receipt_discount_line(
    line_index: int,
    line: str,
) -> ReceiptDiscountLine | None:
    match = RECEIPT_DISCOUNT_RE.match(line)

    if not match:
        return None

    percentage = float(
        match.group("percentage")
        .removesuffix("%")
        .replace(",", ".")
    )

    return ReceiptDiscountLine(
        line_index=line_index,
        raw_line=line,
        description_raw=match.group("desc").strip(),
        percentage=percentage,
        amount=euro_to_float(match.group("amount")),
    )


def parse_service_line(line_index: int, line: str) -> ServiceLine | None:
    match = SERVICE_RE.match(line)

    if not match:
        return None

    return ServiceLine(
        line_index=line_index,
        raw_line=line,
        description_raw=match.group("desc"),
        price=euro_to_float(match.group("price")),
    )


def parse_item_line(line_index: int, line: str) -> ItemLine | None:
    match = ITEM_RE.match(line)

    if not match:
        return None

    vat_rate, vat_code = parse_item_vat(match.group("iva"))

    return ItemLine(
        line_index=line_index,
        raw_line=line,
        description_raw=match.group("desc"),
        vat_rate=vat_rate,
        vat_code=vat_code,
        price=euro_to_float(match.group("price")),
    )


BODY_LINE_PARSERS: list[LineParser] = [
    parse_total_line,
    parse_quantity_amount_line,
    parse_unit_quantity_line,
    parse_weight_quantity_line,
    parse_discount_line,
    parse_receipt_discount_line,
    parse_service_line,
    parse_item_line,
]


ITEM_AREA_LINE_PARSERS: list[LineParser] = [
    parse_quantity_amount_line,
    parse_unit_quantity_line,
    parse_weight_quantity_line,
    parse_discount_line,
    parse_receipt_discount_line,
    parse_service_line,
    parse_item_line,
]


def parse_known_body_line(line_index: int, line: str) -> ParsedLine | None:
    for parser in BODY_LINE_PARSERS:
        parsed = parser(line_index, line)

        if parsed is not None:
            return parsed

    return None


def parse_known_item_area_line(line_index: int, line: str) -> ParsedLine | None:
    for parser in ITEM_AREA_LINE_PARSERS:
        parsed = parser(line_index, line)

        if parsed is not None:
            return parsed

    return None


def is_items_header(line: str) -> bool:
    upper_line = line.upper()
    return "IVA" in upper_line and "PREZZO" in upper_line


def is_probable_receipt_body_line(line: str) -> bool:
    return is_items_header(line) or parse_known_body_line(-1, line) is not None


def is_summary_line(line: str) -> bool:
    normalized = re.sub(r"[\s-]+", "", line.upper())
    return (
        normalized.startswith("VALORESCONTI")
        or normalized.startswith("SUBTOTALE")
    )


def is_separator_line(line: str) -> bool:
    return bool(re.fullmatch(r"-{5,}", line.strip()))


def is_address_line(line: str) -> bool:
    return ADDRESS_RE.search(line) is not None


def normalize_metadata_line(line: str) -> str:
    """Normalizza gli spazi senza alterare il contenuto restituito nel JSON."""
    return " ".join(line.split())


def is_generic_store_header_line(line: str) -> bool:
    normalized = normalize_metadata_line(line)
    return any(
        pattern.fullmatch(normalized) is not None
        for pattern in GENERIC_STORE_HEADER_PATTERNS
    )


def is_structured_metadata_line(line: str) -> bool:
    """Riconosce righe di metadati che non sono parte del nome del negozio."""
    return (
        is_address_line(line)
        or PIVA_RE.match(line) is not None
        or DATETIME_RE.match(line) is not None
        or DOCUMENT_RE.match(line) is not None
        or IVA_TOTAL_RE.match(line) is not None
        or PAYMENT_RE.match(line) is not None
    )


def collect_header_lines(raw_lines: list[str]) -> list[str]:
    """Raccoglie le righe che precedono il corpo dello scontrino."""
    header_lines: list[str] = []

    for raw_line in raw_lines:
        line = raw_line.strip()

        if not line:
            continue

        if is_probable_receipt_body_line(line):
            break

        header_lines.append(line)

    return header_lines


def is_store_identity_candidate(line: str) -> bool:
    """Decide se una riga può contribuire all'identità del punto vendita."""
    if is_generic_store_header_line(line):
        return False

    if is_separator_line(line) or is_summary_line(line):
        return False

    if DOK_INFO_LINE_RE.match(line):
        return False

    if is_structured_metadata_line(line):
        return False

    return True


def extract_store_identity_candidates(header_lines: list[str]) -> list[str]:
    """Separa le possibili righe del negozio dalle altre righe di intestazione."""
    return [
        normalize_metadata_line(line)
        for line in header_lines
        if is_store_identity_candidate(line)
    ]


def empty_metadata() -> dict:
    return {
        "negozio": {
            "nome": None,
            "ragione_sociale": None,
            "indirizzo": None,
            "piva": None,
        },
        "data_ora": None,
        "numero_documento": None,
        "pagamento": None,
        "iva_totale": None,
    }


def source_images_from_input(data: dict, input_path: Path) -> list[dict]:
    source_images = data.get("source_images")

    if isinstance(source_images, list) and source_images:
        return source_images

    return [
        {
            "filename": input_path.name,
            "timestamp": filename_timestamp(input_path),
        }
    ]


def merge_source_images(
    inputs: Sequence[tuple[Path, dict]],
) -> list[dict]:
    merged: list[dict] = []
    seen: set[tuple[object, object]] = set()

    for input_path, data in inputs:
        for source in source_images_from_input(data, input_path):
            key = (source.get("filename"), source.get("timestamp"))
            if key in seen:
                continue

            seen.add(key)
            merged.append(source)

    return merged


def assign_store_identity(metadata: dict, header_lines: list[str]) -> None:
    """Assegna soltanto candidate non generiche ai campi del negozio."""
    candidates = extract_store_identity_candidates(header_lines)
    negozio = metadata["negozio"]

    if candidates:
        negozio["nome"] = candidates[0]

    if len(candidates) > 1:
        negozio["ragione_sociale"] = candidates[1]


def parse_split_payment(raw_lines: list[str], metadata: dict) -> None:
    """Gestisce footer OCR in cui metodo e importo sono distribuiti su più righe."""
    if metadata["pagamento"] is not None:
        return

    normalized_lines = [line.strip() for line in raw_lines]

    for index, line in enumerate(normalized_lines):
        method_match = PAYMENT_METHOD_ONLY_RE.match(line)
        if not method_match:
            continue

        method = method_match.group("method").strip()
        amount: float | None = None

        lookahead = normalized_lines[index + 1 : index + 7]
        saw_amount_label = False

        for candidate in lookahead:
            if PAYMENT_AMOUNT_LABEL_RE.match(candidate):
                saw_amount_label = True
                continue

            if not saw_amount_label:
                continue

            amount_match = STANDALONE_PRICE_RE.match(candidate)
            if amount_match:
                amount = euro_to_float(amount_match.group("price"))
                break

        if amount is not None:
            metadata["pagamento"] = {
                "metodo": method,
                "importo": amount,
            }
            return


def parse_structured_metadata(raw_lines: list[str], metadata: dict) -> None:
    """Estrae indirizzo, P. IVA, data, documento, IVA e pagamento."""
    for raw_line in raw_lines:
        line = raw_line.strip()

        if not line:
            continue

        negozio = metadata["negozio"]

        if negozio["indirizzo"] is None and is_address_line(line):
            negozio["indirizzo"] = line
            continue

        piva_match = PIVA_RE.match(line)
        if piva_match:
            negozio["piva"] = piva_match.group("piva")
            continue

        datetime_match = DATETIME_RE.match(line)
        if datetime_match:
            metadata["data_ora"] = parse_datetime(
                datetime_match.group("date"),
                datetime_match.group("time"),
            )
            continue

        document_match = DOCUMENT_RE.match(line)
        if document_match:
            metadata["numero_documento"] = document_match.group("number").strip()
            continue

        iva_total_match = IVA_TOTAL_RE.match(line)
        if iva_total_match:
            metadata["iva_totale"] = euro_to_float(iva_total_match.group("iva"))
            continue

        payment_match = PAYMENT_RE.match(line)
        if payment_match:
            metadata["pagamento"] = {
                "metodo": payment_match.group("method").strip(),
                "importo": euro_to_float(payment_match.group("amount")),
            }

    parse_split_payment(raw_lines, metadata)


def append_warning_once(warnings: list[str], warning: str) -> None:
    if warning not in warnings:
        warnings.append(warning)


def validate_store_metadata(metadata: dict, warnings: list[str]) -> None:
    """Produce warning senza trasformare candidate dubbie in valori validi."""
    negozio = metadata["negozio"]

    if negozio["nome"] is None and negozio["ragione_sociale"] is None:
        append_warning_once(warnings, "intestazione_negozio_mancante")

    # Mantiene la semantica precedente: il punto vendita è considerato
    # pienamente identificato solo con nome, indirizzo e partita IVA.
    if (
        negozio["nome"] is None
        or negozio["indirizzo"] is None
        or negozio["piva"] is None
    ):
        append_warning_once(warnings, "punto_vendita_non_identificato")


def parse_metadata(raw_lines: list[str]) -> tuple[dict, list[str]]:
    metadata = empty_metadata()
    warnings: list[str] = []

    header_lines = collect_header_lines(raw_lines)
    assign_store_identity(metadata, header_lines)
    parse_structured_metadata(raw_lines, metadata)
    validate_store_metadata(metadata, warnings)

    return metadata, warnings


def split_receipt_datetime(value: str | None) -> dict:
    if value is None:
        return {
            "date": None,
            "time": None,
        }

    parsed = datetime.fromisoformat(value)

    return {
        "date": parsed.date().isoformat(),
        "time": parsed.time().isoformat(timespec="minutes"),
    }


def build_item_from_service_line(parsed: ServiceLine) -> dict:
    return {
        "line_index": parsed.line_index,
        "description_raw": parsed.description_raw,
        "description_norm": None,
        "category": None,
        "quantity": 1.0,
        "unit_price": None,
        "unit": "service",
        "gross_amount": parsed.price,
        "discount_amount": 0.0,
        "net_amount": parsed.price,
        "vat_rate": None,
        "raw_lines": [parsed.raw_line],
        "warnings": [],
    }


def build_item_from_item_line(
    parsed: ItemLine,
    pending_qty: QuantityLine | None,
) -> dict:
    item = {
        "line_index": parsed.line_index,
        "description_raw": parsed.description_raw,
        "description_norm": None,
        "category": None,
        "quantity": 1.0,
        "unit_price": None,
        "gross_amount": parsed.price,
        "discount_amount": 0.0,
        "net_amount": parsed.price,
        "vat_rate": parsed.vat_rate,
        "raw_lines": [parsed.raw_line],
        "warnings": [],
    }

    if parsed.vat_code is not None:
        item["vat_code"] = parsed.vat_code

    if pending_qty is None:
        item["unit"] = "unit"
        return item

    item["line_index"] = pending_qty.line_index
    item["quantity"] = pending_qty.quantity
    item["unit_price"] = pending_qty.unit_price
    item["unit"] = pending_qty.unit
    item["raw_lines"] = [pending_qty.raw_line, parsed.raw_line]
    return item


def build_item_from_quantity_amount_line(
    parsed: QuantityAmountLine,
    description_line_index: int,
    description_raw_line: str,
) -> dict:
    warnings: list[str] = []

    if parsed.quantity_inferred:
        warnings.append("quantita_inferita_da_importo_e_prezzo_unitario")

    item = {
        "line_index": parsed.line_index,
        "description_raw": description_raw_line,
        "description_norm": None,
        "category": None,
        "quantity": parsed.quantity,
        "unit_price": parsed.unit_price,
        "unit": parsed.unit,
        "gross_amount": parsed.price,
        "discount_amount": 0.0,
        "net_amount": parsed.price,
        "vat_rate": parsed.vat_rate,
        "raw_lines": [parsed.raw_line, description_raw_line],
        "warnings": warnings,
    }

    if parsed.vat_code is not None:
        item["vat_code"] = parsed.vat_code

    # L'indice della quantità resta quello canonico; l'argomento viene tenuto
    # esplicito per rendere evidente che la descrizione proviene dalla riga dopo.
    _ = description_line_index
    return item


def build_discount_from_discount_line(parsed: DiscountLine) -> dict:
    return {
        "line_index": parsed.line_index,
        "description_raw": parsed.description_raw,
        "vat_rate": parsed.vat_rate,
        "amount": parsed.amount,
        "raw_lines": [parsed.raw_line],
        "applied_to_line_index": None,
    }


def build_receipt_discount(parsed: ReceiptDiscountLine) -> dict:
    return {
        "line_index": parsed.line_index,
        "description_raw": parsed.description_raw,
        "vat_rate": None,
        "percentage": parsed.percentage,
        "amount": parsed.amount,
        "raw_lines": [parsed.raw_line],
        "applied_to_line_index": None,
        "scope": "receipt",
    }


def apply_discount_to_last_matching_item(
    discount: dict,
    items: list[dict],
    warnings: list[str],
) -> None:
    if items and items[-1]["vat_rate"] == discount["vat_rate"]:
        last_item = items[-1]

        last_item["discount_amount"] = round(
            last_item["discount_amount"] + discount["amount"],
            2,
        )
        last_item["net_amount"] = round(
            last_item["gross_amount"] + last_item["discount_amount"],
            2,
        )
        last_item["raw_lines"].append(discount["raw_lines"][0])

        discount["applied_to_line_index"] = last_item["line_index"]
    else:
        append_warning_once(warnings, "sconto_non_allocato")


def is_description_only_line(line: str) -> bool:
    """Riconosce una possibile descrizione che segue una riga quantità+totale."""
    if not re.search(r"[A-Za-zÀ-ÖØ-öø-ÿ]", line):
        return False

    if (
        is_items_header(line)
        or is_separator_line(line)
        or is_summary_line(line)
        or parse_total_line(-1, line) is not None
        or DATETIME_RE.match(line) is not None
        or DOCUMENT_RE.match(line) is not None
        or IVA_TOTAL_RE.match(line) is not None
        or PAYMENT_RE.match(line) is not None
        or PAYMENT_METHOD_ONLY_RE.match(line) is not None
        or PAYMENT_AMOUNT_LABEL_RE.match(line) is not None
    ):
        return False

    return parse_known_item_area_line(-1, line) is None


def flush_unresolved_quantity_amount(
    pending: QuantityAmountLine | None,
    warnings: list[str],
    unparsed_lines: list[str],
) -> None:
    if pending is None:
        return

    append_warning_once(warnings, "quantita_con_importo_senza_descrizione_successiva")
    unparsed_lines.append(pending.raw_line)


def parse_raw_lines(
    raw_lines: list[str],
    input_path: Path | None = None,
    source_images: list[dict] | None = None,
    initial_warnings: Iterable[str] = (),
) -> dict:
    if input_path is None:
        input_path = Path("test_receipt.raw.json")

    if source_images is None:
        source_images = [
            {
                "filename": input_path.name,
                "timestamp": filename_timestamp(input_path),
            }
        ]

    metadata, warnings = parse_metadata(raw_lines)
    for warning in initial_warnings:
        append_warning_once(warnings, warning)

    items: list[dict] = []
    discounts: list[dict] = []
    unparsed_lines: list[str] = []

    pending_qty: QuantityLine | None = None
    pending_quantity_amount: QuantityAmountLine | None = None
    total = None
    in_items_area = False

    for line_index, raw_line in enumerate(raw_lines):
        line = raw_line.strip()

        if not line or is_separator_line(line):
            continue

        if is_summary_line(line):
            continue

        if DOK_INFO_LINE_RE.match(line):
            continue

        if is_items_header(line):
            in_items_area = True
            continue

        parsed_total = parse_total_line(line_index, line)
        if parsed_total is not None:
            flush_unresolved_quantity_amount(
                pending_quantity_amount,
                warnings,
                unparsed_lines,
            )
            pending_quantity_amount = None
            total = parsed_total.total
            in_items_area = False
            continue

        if not in_items_area:
            continue

        parsed = parse_known_item_area_line(line_index, line)

        if pending_quantity_amount is not None:
            if parsed is None and is_description_only_line(line):
                items.append(
                    build_item_from_quantity_amount_line(
                        pending_quantity_amount,
                        line_index,
                        line,
                    )
                )
                pending_quantity_amount = None
                continue

            # Una nuova riga strutturata è iniziata senza che sia comparsa una
            # descrizione utilizzabile per quella precedente: non inventiamo
            # l'associazione.
            flush_unresolved_quantity_amount(
                pending_quantity_amount,
                warnings,
                unparsed_lines,
            )
            pending_quantity_amount = None

        if isinstance(parsed, QuantityAmountLine):
            if pending_qty is not None:
                append_warning_once(warnings, "quantita_sovrascritta_da_riga_quantita_importo")
                unparsed_lines.append(pending_qty.raw_line)
                pending_qty = None

            pending_quantity_amount = parsed
            continue

        if isinstance(parsed, QuantityLine):
            if pending_qty is not None:
                append_warning_once(warnings, "quantita_senza_articolo_successivo")
                unparsed_lines.append(pending_qty.raw_line)

            pending_qty = parsed
            continue

        if isinstance(parsed, DiscountLine):
            discount = build_discount_from_discount_line(parsed)
            apply_discount_to_last_matching_item(discount, items, warnings)
            discounts.append(discount)
            continue

        if isinstance(parsed, ReceiptDiscountLine):
            discounts.append(build_receipt_discount(parsed))
            continue

        if isinstance(parsed, ServiceLine):
            if pending_qty is not None:
                append_warning_once(warnings, "quantita_non_applicata_a_servizio")
                unparsed_lines.append(pending_qty.raw_line)
                pending_qty = None

            items.append(build_item_from_service_line(parsed))
            continue

        if isinstance(parsed, ItemLine):
            items.append(build_item_from_item_line(parsed, pending_qty))
            pending_qty = None
            continue

        unparsed_lines.append(line)

    if pending_qty is not None:
        append_warning_once(warnings, "quantita_senza_articolo_successivo")
        unparsed_lines.append(pending_qty.raw_line)

    flush_unresolved_quantity_amount(
        pending_quantity_amount,
        warnings,
        unparsed_lines,
    )

    gross_items_total = sum(item["gross_amount"] for item in items)
    discounts_total = sum(discount["amount"] for discount in discounts)
    calculated_total = round(gross_items_total + discounts_total, 2)

    match_total = total is not None and abs(calculated_total - total) < 0.01

    if total is None:
        append_warning_once(warnings, "totale_mancante")

    if total is not None and not match_total:
        append_warning_once(warnings, "totale_non_validato")

    if any(
        discount.get("scope", "item") == "item"
        and discount["applied_to_line_index"] is None
        for discount in discounts
    ):
        append_warning_once(warnings, "sconti_non_ancora_allocati_agli_articoli")

    return {
        "receipt_id": receipt_id_from_input_path(input_path),
        "source_images": source_images,
        "store": {
            "brand": metadata["negozio"]["nome"],
            "name": metadata["negozio"]["ragione_sociale"],
            "address": metadata["negozio"]["indirizzo"],
            "vat_number": metadata["negozio"]["piva"],
        },
        "datetime": split_receipt_datetime(metadata["data_ora"]),
        "document": {
            "number": metadata["numero_documento"],
        },
        "payment": metadata["pagamento"],
        "items": items,
        "discounts": discounts,
        "totals": {
            "total_amount": total,
            "vat_amount": metadata["iva_totale"],
            "gross_items_total": round(gross_items_total, 2),
            "discounts_total": round(discounts_total, 2),
            "calculated_total": calculated_total,
        },
        "validation": {
            "match_total": match_total,
        },
        "warnings": warnings,
        "unparsed_lines": unparsed_lines,
    }


# ---------------------------------------------------------------------------
# Ricomposizione dei frammenti
# ---------------------------------------------------------------------------


def extract_item_anchor(line_index: int, line: str) -> ItemAnchor | None:
    """Estrae soltanto importo e IVA, senza fidarsi della descrizione OCR."""
    if parse_total_line(line_index, line) is not None:
        return None

    match = ITEM_RE.match(line)
    if not match:
        return None

    return ItemAnchor(
        anchor_index=-1,
        raw_line_index=line_index,
        amount_cents=euro_to_cents(match.group("price")),
        vat_key=normalize_vat_key(match.group("iva")),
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

        if parse_total_line(line_index, line) is not None:
            break

        anchor = extract_item_anchor(line_index, line)
        if anchor is None:
            continue

        # Consente anche frammenti tagliati esattamente dentro l'area articoli,
        # privi della riga DESCRIZIONE/IVA/PREZZO.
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

    # A parità di lunghezza preferisce la corrispondenza più vicina alla fine
    # del frammento sinistro e all'inizio di quello destro.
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
        raise FragmentMergeError(
            "Nessuna sovrapposizione strutturale trovata fra i frammenti."
        )

    left_tail = len(left_anchors) - (overlap.left_start + overlap.length)
    right_prefix = overlap.right_start

    if overlap.length < MIN_OVERLAP_ANCHORS:
        raise FragmentMergeError(
            "Sovrapposizione troppo corta per una ricomposizione automatica: "
            f"{overlap.length} righe strutturali."
        )

    if left_tail > MAX_EDGE_GAP_ANCHORS or right_prefix > MAX_EDGE_GAP_ANCHORS:
        raise FragmentMergeError(
            "La corrispondenza trovata non è ai bordi dei frammenti; "
            "la fusione automatica sarebbe ambigua."
        )

    return overlap


def is_footer_start_line(line: str) -> bool:
    return (
        parse_total_line(-1, line) is not None
        or IVA_TOTAL_RE.match(line) is not None
        or PAYMENT_RE.match(line) is not None
        or PAYMENT_METHOD_ONLY_RE.match(line) is not None
        or PAYMENT_AMOUNT_LABEL_RE.match(line) is not None
        or DATETIME_RE.match(line) is not None
        or DOCUMENT_RE.match(line) is not None
        or line.upper().startswith("*NS")
    )


def first_footer_line_after(raw_lines: Sequence[str], raw_index: int) -> int | None:
    for index in range(raw_index + 1, len(raw_lines)):
        line = raw_lines[index].strip()
        if line and is_footer_start_line(line):
            return index

    return None


def is_quantity_only_line(line: str) -> bool:
    return (
        parse_unit_quantity_line(-1, line) is not None
        or parse_weight_quantity_line(-1, line) is not None
    )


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

        # Nella forma OCR normale la quantità è la riga immediatamente prima
        # dell'anchor descrizione/IVA/importo e va mantenuta nella coda nuova.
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
) -> FragmentMergeResult:
    left_anchors = extract_fragment_anchors(left_lines)
    right_anchors = extract_fragment_anchors(right_lines)

    # Un frammento privo di articoli ma contenente il footer può essere appeso
    # senza deduplicare righe prodotto.
    if not right_anchors:
        footer_start = next(
            (
                index
                for index, raw_line in enumerate(right_lines)
                if is_footer_start_line(raw_line.strip())
            ),
            None,
        )

        if footer_start is None:
            raise FragmentMergeError(
                "Il secondo frammento non contiene né articoli né un footer riconoscibile."
            )

        return FragmentMergeResult(
            raw_lines=[*left_lines, *right_lines[footer_start:]],
            warnings=["footer_aggiunto_da_frammento_separato"],
        )

    overlap = validate_fragment_overlap(
        find_longest_contiguous_overlap(left_anchors, right_anchors),
        left_anchors,
        right_anchors,
    )

    suffix_start = unique_suffix_start(right_lines, right_anchors, overlap)
    suffix = [] if suffix_start is None else list(right_lines[suffix_start:])

    return FragmentMergeResult(
        raw_lines=[*left_lines, *suffix],
        warnings=[
            "frammenti_ricomposti_automaticamente",
            f"sovrapposizione_verificata_{overlap.length}_righe",
        ],
    )


def merge_raw_fragments(
    fragments: Sequence[Sequence[str]],
) -> FragmentMergeResult:
    if not fragments:
        raise FragmentMergeError("Nessun frammento da ricomporre.")

    merged_lines = list(fragments[0])
    warnings: list[str] = []

    for fragment in fragments[1:]:
        result = merge_two_raw_fragments(merged_lines, fragment)
        merged_lines = result.raw_lines

        for warning in result.warnings:
            append_warning_once(warnings, warning)

    return FragmentMergeResult(raw_lines=merged_lines, warnings=warnings)


def load_transcription(path: Path) -> dict:
    if not path.exists():
        raise FileNotFoundError(f"File non trovato: {path}")

    data = json.loads(path.read_text(encoding="utf-8"))
    raw_lines = data.get("raw_lines")

    if not isinstance(raw_lines, list) or not all(
        isinstance(line, str) for line in raw_lines
    ):
        raise ValueError(f"{path}: 'raw_lines' deve essere una lista di stringhe")

    return data


def main() -> None:
    if len(sys.argv) < 2:
        print(
            "Uso: python scripts/parse_scontrino_raw.py "
            "<trascrizione_raw_1.json> [<trascrizione_raw_2.json> ...]"
        )
        sys.exit(1)

    input_paths = [Path(value) for value in sys.argv[1:]]

    try:
        inputs = [(path, load_transcription(path)) for path in input_paths]

        if len(inputs) == 1:
            raw_lines = inputs[0][1]["raw_lines"]
            merge_warnings: list[str] = []
        else:
            merge_result = merge_raw_fragments(
                [data["raw_lines"] for _, data in inputs]
            )
            raw_lines = merge_result.raw_lines
            merge_warnings = merge_result.warnings

        first_input_path = inputs[0][0]
        parsed = parse_raw_lines(
            raw_lines,
            first_input_path,
            source_images=merge_source_images(inputs),
            initial_warnings=merge_warnings,
        )
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
        print(f"Errore: {exc}", file=sys.stderr)
        sys.exit(2)

    PARSED_DIR.mkdir(exist_ok=True)
    output_path = (
        PARSED_DIR
        / f"{output_stem_from_input_path(first_input_path)}.parsed.json"
    )

    output_path.write_text(
        json.dumps(parsed, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    print(json.dumps(parsed, ensure_ascii=False, indent=2))
    print(f"\nSalvato in: {output_path}")


if __name__ == "__main__":
    main()
