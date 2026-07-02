import csv
import json
from pathlib import Path

from scripts.export_items_csv import export_items_csv


def write_receipt(path: Path, receipt_id: str, description: str) -> None:
    path.write_text(
        json.dumps(
            {
                "receipt_id": receipt_id,
                "source_images": [{"filename": f"{receipt_id}.jpg"}],
                "store": {
                    "brand": "TEST",
                    "name": "Test Store",
                    "address": "Via Test",
                },
                "datetime": {"date": "2026-07-02", "time": "12:00:00"},
                "items": [
                    {
                        "line_index": 1,
                        "description_raw": description,
                        "description_norm": description.lower(),
                        "category": "test",
                        "quantity": 1,
                        "unit_price": 1.0,
                        "gross_amount": 1.0,
                        "discount_amount": 0.0,
                        "net_amount": 1.0,
                        "vat_rate": 22,
                        "warnings": [],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )


def read_csv_rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def test_export_ignores_obsolete_parsed_fragments(tmp_path, capsys):
    parsed_dir = tmp_path / "parsed_receipts"
    groups_dir = tmp_path / "receipt_groups"
    transcriptions_dir = tmp_path / "trascrizioni"
    output_csv = tmp_path / "exports" / "items.csv"
    for directory in (parsed_dir, groups_dir, transcriptions_dir):
        directory.mkdir()

    write_receipt(
        parsed_dir / "ordinary.parsed.json",
        "ordinary",
        "ORDINARY ITEM",
    )
    write_receipt(
        parsed_dir / "group-main.parsed.json",
        "group-main",
        "GROUP ITEM",
    )
    write_receipt(
        parsed_dir / "group-fragment.parsed.json",
        "group-fragment",
        "DUPLICATE ITEM",
    )
    (groups_dir / "group-main.json").write_text(
        json.dumps(
            {
                "receipt_id": "group-main",
                "fragments": ["group-main", "group-fragment"],
            }
        ),
        encoding="utf-8",
    )

    exported = export_items_csv(
        parsed_dir=parsed_dir,
        output_csv=output_csv,
        groups_dir=groups_dir,
        transcriptions_dir=transcriptions_dir,
    )

    rows = read_csv_rows(output_csv)
    assert exported == 2
    assert [row["receipt_id"] for row in rows] == ["group-main", "ordinary"]
    assert "DUPLICATE ITEM" not in {row["description_raw"] for row in rows}
    output = capsys.readouterr().out
    assert "group-fragment.parsed.json" in output
    assert "frammento raggruppato" in output


def test_export_without_a_groups_directory_keeps_previous_behavior(tmp_path):
    parsed_dir = tmp_path / "parsed_receipts"
    output_csv = tmp_path / "exports" / "items.csv"
    parsed_dir.mkdir()

    write_receipt(parsed_dir / "one.parsed.json", "one", "FIRST")
    write_receipt(parsed_dir / "two.parsed.json", "two", "SECOND")

    exported = export_items_csv(
        parsed_dir=parsed_dir,
        output_csv=output_csv,
        groups_dir=tmp_path / "missing-groups",
        transcriptions_dir=tmp_path / "missing-transcriptions",
    )

    assert exported == 2
    assert [row["receipt_id"] for row in read_csv_rows(output_csv)] == [
        "one",
        "two",
    ]
