import argparse
import json
from pathlib import Path

import pytest

from scripts.group_receipt_transcriptions import (
    GroupingError,
    compose_receipt_group,
    merge_two_raw_fragments,
    run,
)
from scripts.receipt_groups import load_receipt_group


LEFT_FRAGMENT = [
    "SUPERMERCATO ESEMPIO",
    "Via Esempio, 1",
    "DESCRIZIONE IVA Prezzo(€)",
    "PRODOTTO A 22% 1,00",
    "PRODOTTO B 4% 2,00",
    "PRODOTTO C 10% 3,00",
    "PRODOTTO D 22% 4,00",
    "PRODOTTO E 4% 5,00",
    "PRODOTTO F 10% 6,00",
]


RIGHT_FRAGMENT = [
    "SCRIZIONE IVA Prezzo(€)",
    "ODOTTO B 4% 2,00",
    "ODOTTO C 10% 3,00",
    "ODOTTO D 22% 4,00",
    "ODOTTO E 4% 5,00",
    "ODOTTO F 10% 6,00",
    "3 x 0,150 EUR 22% 0,45",
    "SHOPPERS",
    "TOTALE COMPLESSIVO 21,45",
    "di cui IVA 2,10",
    "Pagamento elettronico 21,45",
    "01-07-2026 12:30",
    "DOCUMENTO N. 0001-0001",
]


def write_transcription(path: Path, raw_lines: list[str]) -> None:
    path.write_text(
        json.dumps({"raw_lines": raw_lines}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def test_merge_uses_structural_overlap_and_appends_only_unique_suffix():
    merged, step, warnings = merge_two_raw_fragments(
        LEFT_FRAGMENT,
        RIGHT_FRAGMENT,
        left_label="fragment-1",
        right_label="fragment-2",
    )

    assert merged == [
        *LEFT_FRAGMENT,
        "3 x 0,150 EUR 22% 0,45",
        "SHOPPERS",
        "TOTALE COMPLESSIVO 21,45",
        "di cui IVA 2,10",
        "Pagamento elettronico 21,45",
        "01-07-2026 12:30",
        "DOCUMENTO N. 0001-0001",
    ]

    assert "ODOTTO B 4% 2,00" not in merged
    assert merged.count("PRODOTTO B 4% 2,00") == 1

    assert step.left_label == "fragment-1"
    assert step.right_label == "fragment-2"
    assert step.matched_anchors == 5
    assert step.appended_from_line == 6
    assert step.removed_left_footer_from_line is None

    assert "frammenti_ricomposti_automaticamente" in warnings
    assert "sovrapposizione_verificata_5_righe" in warnings


def test_merge_rejects_an_overlap_that_is_too_short():
    left = [
        "DESCRIZIONE IVA Prezzo(€)",
        "PRODOTTO A 22% 1,00",
        "PRODOTTO B 4% 2,00",
    ]
    right = [
        "PRODOTTO A CORROTTO 22% 1,00",
        "PRODOTTO B CORROTTO 4% 2,00",
        "PRODOTTO C 10% 3,00",
    ]

    with pytest.raises(GroupingError, match="Sovrapposizione troppo corta"):
        merge_two_raw_fragments(
            left,
            right,
            left_label="fragment-1",
            right_label="fragment-2",
        )


def test_merge_can_append_a_footer_only_fragment():
    footer = [
        "TOTALE COMPLESSIVO 21,00",
        "Pagamento elettronico 21,00",
        "01-07-2026 12:30",
    ]

    merged, step, warnings = merge_two_raw_fragments(
        LEFT_FRAGMENT,
        footer,
        left_label="fragment-1",
        right_label="fragment-footer",
    )

    assert merged == [*LEFT_FRAGMENT, *footer]
    assert step.matched_anchors == 0
    assert step.appended_from_line == 0
    assert "footer_aggiunto_da_frammento_separato" in warnings



def test_compose_receipt_group_can_be_called_as_a_python_api(tmp_path):
    transcriptions_dir = tmp_path / "trascrizioni"
    originals_dir = tmp_path / "scontrini_originali"
    groups_dir = tmp_path / "receipt_groups"
    output_dir = tmp_path / "trascrizioni_ricomposte"

    for directory in (transcriptions_dir, originals_dir, groups_dir):
        directory.mkdir()

    write_transcription(
        transcriptions_dir / "20260701_123000.json",
        LEFT_FRAGMENT,
    )
    write_transcription(
        transcriptions_dir / "20260701_123005.json",
        RIGHT_FRAGMENT,
    )

    manifest_path = groups_dir / "20260701_123000.json"
    manifest_path.write_text(
        json.dumps(
            {
                "receipt_id": "20260701_123000",
                "fragments": [
                    {
                        "id": "20260701_123000",
                        "image": "20260701_123000.heic",
                    },
                    {
                        "id": "20260701_123005",
                        "image": "20260701_123005.heic",
                    },
                ],
            }
        ),
        encoding="utf-8",
    )

    group = load_receipt_group(manifest_path, transcriptions_dir)
    output_path = compose_receipt_group(
        group,
        originals_dir=originals_dir,
        output_dir=output_dir,
    )

    assert output_path == output_dir / "20260701_123000.json"
    output = json.loads(output_path.read_text(encoding="utf-8"))
    assert output["receipt_id"] == "20260701_123000"
    assert output["source_images"] == [
        {
            "filename": "20260701_123000.heic",
            "timestamp": "2026-07-01T12:30:00",
        },
        {
            "filename": "20260701_123005.heic",
            "timestamp": "2026-07-01T12:30:05",
        },
    ]


def test_compose_receipt_group_reports_a_missing_transcription(tmp_path):
    transcriptions_dir = tmp_path / "trascrizioni"
    groups_dir = tmp_path / "receipt_groups"
    output_dir = tmp_path / "trascrizioni_ricomposte"
    transcriptions_dir.mkdir()
    groups_dir.mkdir()

    write_transcription(
        transcriptions_dir / "20260701_123000.json",
        LEFT_FRAGMENT,
    )
    manifest_path = groups_dir / "20260701_123000.json"
    manifest_path.write_text(
        json.dumps(
            {
                "receipt_id": "20260701_123000",
                "fragments": [
                    "20260701_123000",
                    "20260701_123005",
                ],
            }
        ),
        encoding="utf-8",
    )

    group = load_receipt_group(
        manifest_path,
        transcriptions_dir,
        require_transcriptions=False,
    )

    with pytest.raises(GroupingError, match="Trascrizione non trovata"):
        compose_receipt_group(
            group,
            output_dir=output_dir,
        )

def test_run_reads_the_manifest_and_writes_a_recomposed_transcription(tmp_path):
    transcriptions_dir = tmp_path / "trascrizioni"
    originals_dir = tmp_path / "scontrini_originali"
    groups_dir = tmp_path / "receipt_groups"
    output_dir = tmp_path / "trascrizioni_ricomposte"

    for directory in (transcriptions_dir, originals_dir, groups_dir):
        directory.mkdir()

    write_transcription(
        transcriptions_dir / "20260701_123000.json",
        LEFT_FRAGMENT,
    )
    write_transcription(
        transcriptions_dir / "20260701_123005.json",
        RIGHT_FRAGMENT,
    )

    (originals_dir / "20260701_123000.heic").write_bytes(b"first")
    (originals_dir / "20260701_123005.jpeg").write_bytes(b"second")

    manifest_path = groups_dir / "20260701_123000.json"
    manifest_path.write_text(
        json.dumps(
            {
                "receipt_id": "20260701_123000",
                "fragments": [
                    "20260701_123000",
                    "20260701_123005",
                ],
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    output_path = run(
        argparse.Namespace(
            manifest=str(manifest_path),
            transcriptions_dir=transcriptions_dir,
            originals_dir=originals_dir,
            output_dir=output_dir,
            groups_dir=groups_dir,
        )
    )

    assert output_path == output_dir / "20260701_123000.json"

    output = json.loads(output_path.read_text(encoding="utf-8"))

    assert output["receipt_id"] == "20260701_123000"
    assert output["source_transcriptions"] == [
        "20260701_123000.json",
        "20260701_123005.json",
    ]
    assert output["source_images"] == [
        {
            "filename": "20260701_123000.heic",
            "timestamp": "2026-07-01T12:30:00",
        },
        {
            "filename": "20260701_123005.jpeg",
            "timestamp": "2026-07-01T12:30:05",
        },
    ]
    assert output["grouping"]["merge_steps"] == [
        {
            "left": "20260701_123000",
            "right": "20260701_123005",
            "matched_anchors": 5,
            "appended_from_line": 6,
            "removed_left_footer_from_line": None,
        }
    ]
    assert output["raw_lines"][-7:] == RIGHT_FRAGMENT[-7:]
    assert output["warnings"] == ["documento_ricomposto_da_frammenti"]
    assert output["grouping"]["merge_warnings"] == [
        "frammenti_ricomposti_automaticamente",
        "sovrapposizione_verificata_5_righe",
    ]
    assert output["grouping"]["source_warnings"] == []


def test_run_refuses_duplicate_transcriptions_in_the_manifest(tmp_path):
    transcriptions_dir = tmp_path / "trascrizioni"
    originals_dir = tmp_path / "scontrini_originali"
    groups_dir = tmp_path / "receipt_groups"
    output_dir = tmp_path / "trascrizioni_ricomposte"

    for directory in (transcriptions_dir, originals_dir, groups_dir):
        directory.mkdir()

    write_transcription(
        transcriptions_dir / "20260701_123000.json",
        LEFT_FRAGMENT,
    )

    manifest_path = groups_dir / "duplicate.json"
    manifest_path.write_text(
        json.dumps(
            {
                "receipt_id": "duplicate",
                "fragments": [
                    "20260701_123000",
                    "20260701_123000",
                ],
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    with pytest.raises(GroupingError, match="fragment_id duplicati"):
        run(
            argparse.Namespace(
                manifest=str(manifest_path),
                transcriptions_dir=transcriptions_dir,
                originals_dir=originals_dir,
                output_dir=output_dir,
                groups_dir=groups_dir,
            )
        )
