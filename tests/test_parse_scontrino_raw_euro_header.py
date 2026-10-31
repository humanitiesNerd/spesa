import json
from pathlib import Path

import pytest

from scripts.parse_scontrino_raw import is_items_header, parse_raw_lines


FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "euro_header.raw.json"


@pytest.mark.parametrize(
    "header",
    ["DESCRIZIONE IVA EURO", "Descrizione   IVA    EURO"],
)
@pytest.mark.parametrize("total_label", ["TOTALE COMPLESSIVO", "Totale Complessivo"])
def test_euro_header_receipt_preserves_items_and_reconciles_total(header, total_label):
    raw_lines = json.loads(FIXTURE.read_text(encoding="utf-8"))["raw_lines"]
    raw_lines[1] = header
    raw_lines[-1] = f"{total_label} 3,50"

    parsed = parse_raw_lines(raw_lines)

    assert [item["description_raw"] for item in parsed["items"]] == [
        "PRODOTTO UNO",
        "PRODOTTO DUE",
    ]
    assert [item["net_amount"] for item in parsed["items"]] == [1.2, 2.3]
    assert parsed["items"][0]["raw_lines"] == ["PRODOTTO UNO 5% 1,20"]
    assert parsed["totals"]["total_amount"] == 3.5
    assert parsed["validation"]["match_total"] is True
    assert parsed["unparsed_lines"] == []
    assert "totale_mancante" not in parsed["warnings"]
    assert "totale_non_validato" not in parsed["warnings"]


@pytest.mark.parametrize("line", ["PRODOTTO IVA EURO 1,20", "IVA EURO"])
def test_euro_word_does_not_turn_an_arbitrary_line_into_a_header(line):
    assert is_items_header(line) is False
