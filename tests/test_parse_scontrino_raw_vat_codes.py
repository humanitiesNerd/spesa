import json
from pathlib import Path
import re

import pytest

from scripts.parse_scontrino_raw import parse_item_line, parse_raw_lines


FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def fixture_lines(name="price_vat_code.raw.json"):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))["raw_lines"]


@pytest.mark.parametrize("separator", [",", "."])
@pytest.mark.parametrize("rate", [10, 4])
def test_price_then_vat_code_uses_printed_legend_and_preserves_source(separator, rate):
    lines = fixture_lines()
    lines[8] = f"B: IVA {rate},00%"
    lines = [line.replace(",", separator) for line in lines]

    parsed = parse_raw_lines(lines)

    assert [item["description_raw"] for item in parsed["items"]] == [
        "PRODOTTO GENERICO",
        "SACCHETTO",
    ]
    assert [item["vat_code"] for item in parsed["items"]] == ["B", "A"]
    assert [item["vat_rate"] for item in parsed["items"]] == [rate, 22]
    assert [item["net_amount"] for item in parsed["items"]] == [2.4, 0.1]
    assert [item["line_index"] for item in parsed["items"]] == [2, 3]
    assert parsed["items"][0]["raw_lines"] == [lines[2]]
    assert parsed["items"][0]["warnings"] == []
    assert parsed["totals"]["total_amount"] == 2.5
    assert parsed["totals"]["vat_amount"] == 0.24
    assert parsed["payment"] == {"metodo": "ELETTRONICO", "importo": 2.5}
    assert parsed["datetime"] == {"date": "2026-08-30", "time": "12:18"}
    assert parsed["document"]["number"] == "0001-0002"
    assert parsed["validation"]["match_total"] is True
    assert parsed["unparsed_lines"] == []


@pytest.mark.parametrize(
    "legend, receipt_warning",
    [
        ([], None),
        (["L: XVI Ventilazione IVA"], None),
        (["L: IVA 4,00%", "L: IVA 10,00%"], "legenda_iva_ambigua:L"),
        (["L: IVA 4,50%"], "aliquota_iva_non_supportata:L"),
    ],
)
def test_missing_non_numeric_or_ambiguous_vat_keeps_code_without_guessing(
    legend, receipt_warning
):
    lines = [
        "DESCRIZIONE PREZZO(€) IVA",
        "VOCE GENERICA 2,00 L",
        "TOTALE COMPLESSIVO 2,00",
        *legend,
    ]

    parsed = parse_raw_lines(lines)

    assert len(parsed["items"]) == 1
    item = parsed["items"][0]
    assert item["vat_code"] == "L"
    assert item["vat_rate"] is None
    assert "aliquota_iva_non_determinata" in item["warnings"]
    assert parsed["validation"]["match_total"] is True
    if receipt_warning:
        assert receipt_warning in parsed["warnings"]


@pytest.mark.parametrize("separator", [",", "."])
def test_adjacent_offer_discount_is_counted_once_despite_tax_summary(separator):
    lines = [
        re.sub(r"(?<=\d)\.(?=\d)", separator, line)
        for line in fixture_lines("price_vat_code_discount.raw.json")
    ]

    parsed = parse_raw_lines(lines)

    assert len(parsed["items"]) == 1
    item = parsed["items"][0]
    assert item["gross_amount"] == 3.4
    assert item["discount_amount"] == -0.6
    assert item["net_amount"] == 2.8
    assert item["vat_code"] == "D"
    assert item["vat_rate"] == 4
    assert item["raw_lines"] == lines[2:4]
    assert len(parsed["discounts"]) == 1
    assert parsed["discounts"][0]["applied_to_line_index"] == 2
    assert parsed["totals"]["discounts_total"] == -0.6
    assert parsed["validation"]["match_total"] is True
    assert parsed["unparsed_lines"] == []
    assert "sconto_non_allocato" not in parsed["warnings"]


@pytest.mark.parametrize("intervening", [["RIGA NON INTERPRETATA"], [""]])
def test_offer_discount_is_not_assigned_across_an_unexplained_gap(intervening):
    parsed = parse_raw_lines([
        "DESCRIZIONE PREZZO(€) IVA",
        "PRODOTTO 3.40 D",
        *intervening,
        "SCONTO OFFERTA -0.60",
        "TOTALE COMPLESSIVO 2.80",
        "D: IVA 4.00%",
    ])

    assert parsed["items"][0]["net_amount"] == 3.4
    assert parsed["discounts"][0]["applied_to_line_index"] is None
    assert "sconto_non_allocato" in parsed["warnings"]
    assert "sconti_non_ancora_allocati_agli_articoli" in parsed["warnings"]


def test_offer_discount_without_a_preceding_item_stays_unallocated():
    parsed = parse_raw_lines([
        "DESCRIZIONE PREZZO(€) IVA",
        "SCONTO OFFERTA -0.60",
        "TOTALE COMPLESSIVO 0.00",
    ])

    assert parsed["items"] == []
    assert parsed["discounts"][0]["applied_to_line_index"] is None
    assert "sconto_non_allocato" in parsed["warnings"]
    assert parsed["validation"]["match_total"] is False


@pytest.mark.parametrize("separator", [",", "."])
@pytest.mark.parametrize(
    "quantity_line, quantity, unit_price, unit",
    [
        ("2 x 0,750 EUR", 2, 0.75, "unit"),
        ("0,500 kg x 3,000 EUR/kg", 0.5, 3, "kg"),
    ],
)
def test_quantity_line_can_precede_a_price_then_vat_code_item(
    separator, quantity_line, quantity, unit_price, unit
):
    lines = [
        "DESCRIZIONE PREZZO(€) IVA",
        quantity_line,
        "PRODOTTO 1,50 B",
        "TOTALE COMPLESSIVO 1,50",
        "B: IVA 10,00%",
    ]
    parsed = parse_raw_lines([line.replace(",", separator) for line in lines])

    item = parsed["items"][0]
    assert item["quantity"] == quantity
    assert item["unit_price"] == unit_price
    assert item["unit"] == unit
    assert item["line_index"] == 1
    assert len(item["raw_lines"]) == 2
    assert item["vat_rate"] == 10
    assert parsed["validation"]["match_total"] is True


@pytest.mark.parametrize(
    "date_line",
    ["30/08/26 12:18", "30/08/2026 12:18", "30/08/26 12:18 DOC. 0001-0002"],
)
def test_slash_dates_use_the_receipt_date(date_line):
    parsed = parse_raw_lines([date_line])

    assert parsed["datetime"] == {"date": "2026-08-30", "time": "12:18"}
    assert parsed["store"]["brand"] is None


@pytest.mark.parametrize("date_line", ["31/02/26 12:18", "30/08/26 25:18"])
def test_invalid_slash_date_is_warned_instead_of_replaced_by_filename_date(date_line):
    parsed = parse_raw_lines(
        [f"{date_line} DOC.0001-0002"],
        input_path=Path("20260830_121800.json"),
    )

    assert parsed["datetime"] == {"date": None, "time": None}
    assert "data_ora_non_valida" in parsed["warnings"]
    assert parsed["document"]["number"] == "0001-0002"


@pytest.mark.parametrize(
    "line", ["PRODOTTO -1.50 B", "PRODOTTO 1.50 IVA", "IVA 4.00% -0.60 D"]
)
def test_negative_or_non_item_rows_do_not_become_positive_purchase_items(line):
    assert parse_item_line(0, line) is None
