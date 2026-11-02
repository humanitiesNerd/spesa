import csv
from datetime import date
import json
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

import scripts.analyze_spending as analysis
import scripts.enrich_items as enrichment
from scripts.export_items_csv import export_items_csv
from scripts.processa_cartella import processa_cartella, print_summary
from scripts.receipt_quality import (
    apply_manual_handling, build_inventory, frame_records, load_snapshot,
    sidecar_path, snapshot_or_partial,
)


def write_csv(path, rows, fields=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = fields or list(rows[0])
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def receipt(root, rid, *, amount=2, total=2, matched=True, receipt_date="2026-08-01", empty=False):
    originals = root / "scontrini_originali"
    raw = root / "trascrizioni"
    parsed = root / "parsed_receipts"
    for directory in (originals, raw, parsed):
        directory.mkdir(exist_ok=True)
    (originals / f"{rid}.heic").write_bytes(b"synthetic image, never used by OCR")
    (raw / f"{rid}.json").write_text('{"raw_lines": ["SYNTHETIC"]}')
    item = {
        "line_index": 1, "description_raw": "SYNTHETIC PRODUCT",
        "description_norm": "product", "category": "test", "function": "test",
        "quantity": 1, "unit_price": amount, "gross_amount": amount,
        "discount_amount": 0, "net_amount": amount, "vat_rate": 10,
        "warnings": [], "raw_lines": ["SYNTHETIC PRODUCT"],
    }
    data = {
        "receipt_id": rid, "datetime": {"date": receipt_date, "time": "12:00"},
        "items": [] if empty else [item],
        "totals": {"total_amount": total, "calculated_total": 0 if empty else amount},
        "validation": {"match_total": matched}, "warnings": [], "unparsed_lines": [],
    }
    path = parsed / f"{rid}.parsed.json"
    path.write_text(json.dumps(data))
    return path


def manual_file(root, *, status="ok", expected=9):
    row = {
        "receipt_id": "manual-detail", "line_index": 1,
        "payment_date": "2026-08-01", "competence_date": "2026-08-01",
        "description_raw": "MANUAL DETAIL", "description_norm": "manual_detail",
        "category": "test", "function": "test", "quantity": 1,
        "gross_amount": 9, "discount_amount": 0, "net_amount": 9,
        "source_type": "receipt_reconstruction", "replaces_receipt_id": "replaced",
        "supporting_document": "scontrini_originali/support.heic",
        "expected_transaction_total": expected, "status": status,
    }
    path = root / "data" / "manual_items.csv"
    write_csv(path, [row])
    return path


def export(root):
    output = root / "exports" / "items.csv"
    export_items_csv(
        parsed_dir=root / "parsed_receipts", output_csv=output,
        groups_dir=root / "receipt_groups", transcriptions_dir=root / "trascrizioni",
    )
    return output


def index(snapshot):
    return {record["receipt_id"]: record for record in snapshot["receipts"]}


def run_enrichment(root, monkeypatch, *, start=None, end=None):
    mapping = root / "data" / "product_mapping.csv"
    write_csv(mapping, [
        {"pattern": name, "description_norm": name.lower(), "category": "test", "function": "test"}
        for name in ["SYNTHETIC PRODUCT", "MANUAL DETAIL"]
    ])
    for key, path in {
        "ITEMS_CSV": root / "exports" / "items.csv",
        "MAPPING_CSV": mapping, "OUTPUT_CSV": root / "exports" / "items_enriched.csv",
        "MANUAL_ITEMS_CSV": root / "data" / "manual_items.csv",
        "QUANTITY_OVERRIDES_CSV": root / "missing-overrides.csv",
    }.items():
        monkeypatch.setattr(enrichment, key, path)
    monkeypatch.setattr(enrichment, "parse_args", lambda: SimpleNamespace(
        from_date=start, to_date=end, date_basis="competence",
    ))
    enrichment.main()
    return enrichment.output_path_for_period(start, end, "competence")


def run_analysis(input_csv, output_dir, monkeypatch, *, start=None, end=None):
    monkeypatch.setattr(analysis, "parse_args", lambda: SimpleNamespace(
        input=input_csv, output_dir=output_dir, from_date=start, to_date=end,
        date_basis="competence", function_name=None,
    ))
    analysis.main()
    return pd.read_csv(output_dir / "receipt_status.csv").set_index("receipt_id")


def test_export_retains_empty_receipts_and_receipt_level_failure_without_item_warnings(tmp_path):
    receipt(tmp_path, "empty", empty=True, matched=False)
    receipt(tmp_path, "mismatch", amount=2, total=7, matched=False)
    receipt(tmp_path, "undated", receipt_date=None)

    output = export(tmp_path)
    items = pd.read_csv(output).set_index("receipt_id")
    records = index(load_snapshot(output))

    assert set(items.index) == {"mismatch", "undated"}
    assert set(records) == {"empty", "mismatch", "undated"}
    assert records["empty"]["item_count"] == 0
    assert records["empty"]["status"] == "da_rivedere"
    assert "nessun_articolo" in records["empty"]["issues"]
    assert not items.loc["mismatch", "receipt_match_total"]
    assert "totale_non_riconciliato" in items.loc["mismatch", "receipt_warning"]
    assert pd.isna(items.loc["mismatch", "parser_warning"])
    assert "data_mancante" in items.loc["undated", "receipt_warning"]
    assert output.with_suffix(".receipts.csv").exists()


def test_inventory_includes_photo_only_transcription_only_and_parsed_only_documents(tmp_path):
    receipt(tmp_path, "photo-only")
    receipt(tmp_path, "raw-only")
    receipt(tmp_path, "parsed-only")
    (tmp_path / "parsed_receipts/photo-only.parsed.json").unlink()
    (tmp_path / "trascrizioni/photo-only.json").unlink()
    (tmp_path / "parsed_receipts/raw-only.parsed.json").unlink()
    (tmp_path / "scontrini_originali/raw-only.heic").unlink()
    (tmp_path / "scontrini_originali/parsed-only.heic").unlink()
    (tmp_path / "trascrizioni/parsed-only.json").unlink()

    records = index(load_snapshot(export(tmp_path)))

    assert set(records) == {"photo-only", "raw-only", "parsed-only"}
    assert "parsed_mancante" in records["photo-only"]["issues"]
    assert "trascrizione_mancante" in records["photo-only"]["issues"]
    assert "immagine_mancante" in records["raw-only"]["issues"]
    assert "parsed_mancante" in records["raw-only"]["issues"]
    assert records["parsed-only"]["match_total"] is True
    assert records["parsed-only"]["status"] == "da_rivedere"


def test_group_has_one_inventory_record_and_keeps_missing_fragment_visible(tmp_path):
    receipt(tmp_path, "group")
    groups = tmp_path / "receipt_groups"
    groups.mkdir()
    (groups / "group.json").write_text(json.dumps({
        "receipt_id": "group", "fragments": ["group", "missing-fragment"],
    }))
    records = index(load_snapshot(export(tmp_path)))

    assert list(records) == ["group"]
    assert records["group"]["expected_image_count"] == 2
    assert "immagine_mancante" in records["group"]["issues"]
    assert "trascrizione_mancante" in records["group"]["issues"]
    assert "trascrizione_ricomposta_mancante" in records["group"]["issues"]


@pytest.mark.parametrize("status,handled", [("ok", True), ("todo", False)])
def test_only_approved_reconciled_reconstruction_resolves_receipt_and_support(tmp_path, status, handled):
    receipt(tmp_path, "replaced", empty=True, matched=False, total=9)
    receipt(tmp_path, "support", empty=True, matched=False)
    manual_file(tmp_path, status=status)

    records = index(load_snapshot(export(tmp_path)))

    assert (records["replaced"]["status"] == "gestito_manualmente") is handled
    assert (records["support"]["role"] == "documento_supporto") is handled
    assert "nessun_articolo" in records["replaced"]["issues"]


def test_invalid_manual_total_does_not_hide_problem_or_replace_previous_export(tmp_path):
    receipt(tmp_path, "replaced", empty=True, matched=False)
    output = export(tmp_path)
    previous_csv = output.read_bytes()
    previous_report = sidecar_path(output).read_bytes()
    manual_file(tmp_path, expected=99)

    with pytest.raises(ValueError, match="Totale manuale non riconciliato"):
        export(tmp_path)

    assert output.read_bytes() == previous_csv
    assert sidecar_path(output).read_bytes() == previous_report


def test_withdrawing_manual_approval_restores_open_status(tmp_path):
    receipt(tmp_path, "replaced", empty=True, matched=False, total=9)
    receipt(tmp_path, "support", empty=True, matched=False)
    path = manual_file(tmp_path)
    snapshot = load_snapshot(export(tmp_path))
    manual_file(tmp_path, status="todo")

    records = apply_manual_handling(snapshot["receipts"], frame_records(enrichment.load_manual_items(path)))

    assert {r["status"] for r in records} == {"da_rivedere"}
    assert {r["role"] for r in records} == {"scontrino"}


def test_changed_csv_rejects_stale_quality_report(tmp_path):
    receipt(tmp_path, "one")
    output = export(tmp_path)
    output.write_text(output.read_text() + "\n")

    with pytest.raises(ValueError, match="non corrispondente al CSV"):
        load_snapshot(output)


def test_report_cannot_omit_a_receipt_present_in_its_csv(tmp_path):
    receipt(tmp_path, "one")
    output = export(tmp_path)
    report = load_snapshot(output)
    report["receipts"] = []
    sidecar_path(output).write_text(json.dumps(report))

    with pytest.raises(ValueError, match="assenti dal resoconto"):
        snapshot_or_partial(output, [{"receipt_id": "one"}])


def test_source_defects_are_visible_even_if_parsed_total_matches(tmp_path):
    receipt(tmp_path, "one")
    (tmp_path / "scontrini_originali/one.jpg").write_bytes(b"duplicate")
    (tmp_path / "trascrizioni/one.json").write_text('{"raw_lines": "invalid"}')

    record = index(load_snapshot(export(tmp_path)))["one"]

    assert record["match_total"] is True
    assert "immagini_duplicate" in record["issues"]
    assert "trascrizione_non_valida" in record["issues"]
    assert record["status"] == "da_rivedere"


def test_invalid_parsed_is_in_diagnostic_inventory_but_stops_item_export(tmp_path):
    path = receipt(tmp_path, "broken")
    output = export(tmp_path)
    previous = output.read_bytes()
    path.write_text("{invalid JSON")

    records = build_inventory(
        parsed_dir=tmp_path / "parsed_receipts", groups_dir=tmp_path / "receipt_groups",
        transcriptions_dir=tmp_path / "trascrizioni",
    )

    assert records[0]["issues"] == ["parsed_non_valido"]
    assert records[0]["parsed_error"]
    with pytest.raises(ValueError):
        export(tmp_path)
    assert output.read_bytes() == previous


def test_manual_adjustment_does_not_resolve_an_unreconciled_receipt(tmp_path):
    receipt(tmp_path, "replaced", amount=8, total=9, matched=False)
    path = manual_file(tmp_path)
    rows = list(csv.DictReader(path.open()))
    rows[0].update(receipt_id="replaced", replaces_receipt_id="",
                   source_type="receipt_adjustment", net_amount="1", expected_transaction_total="1")
    write_csv(path, rows)

    record = index(load_snapshot(export(tmp_path)))["replaced"]

    assert record["status"] == "da_rivedere"
    assert record["item_receipt_ids"] == ["replaced"]


def test_legacy_csv_does_not_claim_complete_source_coverage(tmp_path, monkeypatch, capsys):
    receipt(tmp_path, "one")
    output = export(tmp_path)
    sidecar_path(output).unlink()
    enriched = run_enrichment(tmp_path, monkeypatch)
    records = run_analysis(enriched, tmp_path / "analysis", monkeypatch)

    assert load_snapshot(enriched)["inventory_complete"] is False
    assert records.loc["one", "status"] == "non_verificato"
    assert "copertura non verificabile" in capsys.readouterr().out


def test_end_to_end_quality_survives_enrichment_and_analysis_and_manual_support_is_not_counted(tmp_path, monkeypatch):
    good_path = receipt(tmp_path, "good", amount=3, total=3)
    good = json.loads(good_path.read_text())
    good["unparsed_lines"] = ["RIGA AMMINISTRATIVA"]
    good_path.write_text(json.dumps(good))
    receipt(tmp_path, "mismatch", amount=2, total=7, matched=False)
    receipt(tmp_path, "empty", empty=True, matched=False)
    receipt(tmp_path, "undated", amount=1, total=1, receipt_date=None)
    receipt(tmp_path, "replaced", amount=1, total=9, matched=False)
    receipt(tmp_path, "support", amount=8, total=8)
    manual_file(tmp_path)
    export(tmp_path)

    enriched = run_enrichment(tmp_path, monkeypatch)
    data = pd.read_csv(enriched).set_index("receipt_id")
    records = run_analysis(enriched, tmp_path / "analysis", monkeypatch)

    assert "support" not in data.index
    assert "replaced" not in data.index
    assert data.loc["manual-detail", "net_amount"] == 9
    assert data.loc["manual-detail", "receipt_status"] == "gestito_manualmente"
    assert "totale_non_riconciliato" in data.loc["mismatch", "receipt_warning"]
    assert records.loc["mismatch", "analysis_membership"] == "incluso"
    assert records.loc["mismatch", "status"] == "da_rivedere"
    assert records.loc["empty", "analysis_membership"] == "senza_righe_nel_csv"
    assert records.loc["undated", "excluded_missing_date_rows"] == 1
    assert records.loc["undated", "analysis_membership"] == "escluso_data_mancante"
    assert records.loc["replaced", "rows_in_analysis"] == 1
    assert records.loc["replaced", "status"] == "gestito_manualmente"
    assert records.loc["support", "analysis_membership"] == "documento_supporto"
    assert records.loc["good", "status"] == "con_avvisi"
    assert "righe non interpretate=1" in (tmp_path / "analysis/data_quality.txt").read_text()
    report = pd.read_csv(tmp_path / "analysis/spesa_per_tipo_fonte.csv")
    assert report["net_amount"].sum() == 14  # 3 + 2 + 9; no support or undated row.


def test_period_export_preserves_upstream_missing_dates_and_does_not_replace_full_export(tmp_path, monkeypatch):
    receipt(tmp_path, "inside", receipt_date="2026-08-01")
    receipt(tmp_path, "outside", receipt_date="2026-07-31")
    receipt(tmp_path, "undated", receipt_date=None)
    export(tmp_path)
    full = run_enrichment(tmp_path, monkeypatch)
    original = full.read_bytes()
    report_original = sidecar_path(full).read_bytes()

    filtered = run_enrichment(tmp_path, monkeypatch, start=date(2026, 8, 1), end=date(2026, 8, 1))
    records = run_analysis(filtered, tmp_path / "analysis", monkeypatch)

    assert full.read_bytes() == original
    assert sidecar_path(full).read_bytes() == report_original
    assert records.loc["inside", "rows_in_analysis"] == 1
    assert records.loc["outside", "analysis_membership"] == "fuori_periodo"
    assert records.loc["undated", "excluded_missing_date_rows"] == 1
    assert records.loc["undated", "rows_in_input"] == 0


def test_empty_period_still_writes_inventory_and_missing_date_exclusions(tmp_path, monkeypatch):
    receipt(tmp_path, "empty", empty=True, matched=False)
    receipt(tmp_path, "undated", receipt_date=None)
    export(tmp_path)
    enriched = run_enrichment(tmp_path, monkeypatch, start=date(2026, 9, 1))
    directory = tmp_path / "analysis"
    directory.mkdir()
    (directory / "spesa_per_categoria.csv").write_text("previous output")
    records = run_analysis(enriched, tmp_path / "analysis", monkeypatch)

    assert records.loc["empty", "status"] == "da_rivedere"
    assert records.loc["undated", "excluded_missing_date_rows"] == 1
    assert (tmp_path / "analysis/data_quality.txt").exists()
    assert "senza data=1" in (tmp_path / "analysis/summary.txt").read_text()
    assert "non sono stati rigenerati: spesa_per_categoria.csv" in (directory / "summary.txt").read_text()


def test_folder_reports_existing_problem_without_repeating_ocr(tmp_path, monkeypatch, capsys):
    receipt(tmp_path, "old-empty", empty=True, matched=False)
    monkeypatch.setattr("scripts.processa_cartella.processa_scontrino", lambda path: pytest.fail("OCR must not run"))
    results = processa_cartella(
        tmp_path / "scontrini_originali", parsed_dir=tmp_path / "parsed_receipts",
        transcriptions_dir=tmp_path / "trascrizioni", groups_dir=tmp_path / "receipt_groups",
        recomposed_dir=tmp_path / "trascrizioni_ricomposte",
    )
    print_summary(results)

    assert len(results["saltati"]) == 1
    assert [r["receipt_id"] for r in results["qualita"]] == ["old-empty"]
    assert results["qualita"][0]["status"] == "da_rivedere"
    assert "old-empty: nessun_articolo" in capsys.readouterr().out
