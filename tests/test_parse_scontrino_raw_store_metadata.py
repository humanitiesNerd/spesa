from scripts.parse_scontrino_raw import parse_metadata


def test_generic_fiscal_header_is_not_used_as_store_identity():
    metadata, warnings = parse_metadata(
        [
            "DOCUMENTO COMMERCIALE",
            "di vendita o prestazione",
            "DESCRIZIONE IVA Prezzo(€)",
        ]
    )

    assert metadata["negozio"]["nome"] is None
    assert metadata["negozio"]["ragione_sociale"] is None
    assert "intestazione_negozio_mancante" in warnings
    assert "punto_vendita_non_identificato" in warnings


def test_non_generic_header_lines_remain_store_candidates():
    metadata, warnings = parse_metadata(
        [
            "CONAD",
            "SUPERMERCATO ESEMPIO",
            "DESCRIZIONE IVA Prezzo(€)",
        ]
    )

    assert metadata["negozio"]["nome"] == "CONAD"
    assert metadata["negozio"]["ragione_sociale"] == "SUPERMERCATO ESEMPIO"
    assert "intestazione_negozio_mancante" not in warnings
    assert "punto_vendita_non_identificato" in warnings
