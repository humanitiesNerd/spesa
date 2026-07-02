import json
from pathlib import Path

import pytest

from scripts.receipt_groups import (
    ReceiptGroupError,
    load_receipt_group,
    load_receipt_groups,
)


def write_transcription(path: Path) -> None:
    path.write_text(
        json.dumps({"raw_lines": ["PRODOTTO 22% 1,00"]}) + "\n",
        encoding="utf-8",
    )


def write_manifest(
    path: Path,
    *,
    receipt_id: str,
    fragments: list[object],
) -> None:
    path.write_text(
        json.dumps(
            {
                "receipt_id": receipt_id,
                "fragments": fragments,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


def test_registry_builds_indexes_and_marks_only_noncanonical_fragments_obsolete(
    tmp_path,
):
    groups_dir = tmp_path / "receipt_groups"
    transcriptions_dir = tmp_path / "trascrizioni"
    groups_dir.mkdir()
    transcriptions_dir.mkdir()

    for fragment_id in (
        "20260701_120000",
        "20260701_120005",
        "20260702_130000",
        "20260702_130005",
    ):
        write_transcription(transcriptions_dir / f"{fragment_id}.json")

    write_manifest(
        groups_dir / "20260701_120000.json",
        receipt_id="20260701_120000",
        fragments=["20260701_120000", "20260701_120005"],
    )
    write_manifest(
        groups_dir / "receipt-b.json",
        receipt_id="receipt-b",
        fragments=["20260702_130000", "20260702_130005"],
    )

    registry = load_receipt_groups(groups_dir, transcriptions_dir)

    assert registry.receipt_ids == {"20260701_120000", "receipt-b"}
    assert registry.fragment_ids == {
        "20260701_120000",
        "20260701_120005",
        "20260702_130000",
        "20260702_130005",
    }
    assert registry.fragment_to_receipt == {
        "20260701_120000": "20260701_120000",
        "20260701_120005": "20260701_120000",
        "20260702_130000": "receipt-b",
        "20260702_130005": "receipt-b",
    }
    assert registry.obsolete_fragment_ids == {
        "20260701_120005",
        "20260702_130000",
        "20260702_130005",
    }
    assert registry.get("receipt-b").manifest_path == (
        groups_dir / "receipt-b.json"
    ).resolve()


def test_registry_refuses_a_fragment_assigned_to_two_receipts(tmp_path):
    groups_dir = tmp_path / "receipt_groups"
    transcriptions_dir = tmp_path / "trascrizioni"
    groups_dir.mkdir()
    transcriptions_dir.mkdir()

    for fragment_id in ("shared", "top", "bottom"):
        write_transcription(transcriptions_dir / f"{fragment_id}.json")

    write_manifest(
        groups_dir / "first.json",
        receipt_id="first",
        fragments=["top", "shared"],
    )
    write_manifest(
        groups_dir / "second.json",
        receipt_id="second",
        fragments=["shared", "bottom"],
    )

    with pytest.raises(ReceiptGroupError, match="appartiene sia"):
        load_receipt_groups(groups_dir, transcriptions_dir)


def test_group_refuses_duplicate_fragment_ids_with_distinct_transcriptions(
    tmp_path,
):
    transcriptions_dir = tmp_path / "trascrizioni"
    transcriptions_dir.mkdir()
    write_transcription(transcriptions_dir / "first.json")
    write_transcription(transcriptions_dir / "second.json")

    manifest_path = tmp_path / "duplicate.json"
    write_manifest(
        manifest_path,
        receipt_id="duplicate",
        fragments=[
            {"id": "same", "transcription": "first.json"},
            {"id": "same", "transcription": "second.json"},
        ],
    )

    with pytest.raises(ReceiptGroupError, match="fragment_id duplicati"):
        load_receipt_group(manifest_path, transcriptions_dir)


def test_group_refuses_invalid_receipt_id(tmp_path):
    transcriptions_dir = tmp_path / "trascrizioni"
    transcriptions_dir.mkdir()
    write_transcription(transcriptions_dir / "first.json")
    write_transcription(transcriptions_dir / "second.json")

    manifest_path = tmp_path / "invalid.json"
    write_manifest(
        manifest_path,
        receipt_id="../../not-safe",
        fragments=["first", "second"],
    )

    with pytest.raises(ReceiptGroupError, match="receipt_id non valido"):
        load_receipt_group(manifest_path, transcriptions_dir)


def test_group_requires_at_least_two_fragments(tmp_path):
    transcriptions_dir = tmp_path / "trascrizioni"
    transcriptions_dir.mkdir()
    write_transcription(transcriptions_dir / "only.json")

    manifest_path = tmp_path / "too-short.json"
    write_manifest(
        manifest_path,
        receipt_id="too-short",
        fragments=["only"],
    )

    with pytest.raises(ReceiptGroupError, match="almeno due"):
        load_receipt_group(manifest_path, transcriptions_dir)


def test_group_requires_existing_transcriptions(tmp_path):
    transcriptions_dir = tmp_path / "trascrizioni"
    transcriptions_dir.mkdir()
    write_transcription(transcriptions_dir / "existing.json")

    manifest_path = tmp_path / "missing.json"
    write_manifest(
        manifest_path,
        receipt_id="missing",
        fragments=["existing", "not-there"],
    )

    with pytest.raises(ReceiptGroupError, match="Trascrizione non trovata"):
        load_receipt_group(manifest_path, transcriptions_dir)


def test_registry_is_empty_when_groups_directory_does_not_exist(tmp_path):
    registry = load_receipt_groups(
        tmp_path / "missing-groups",
        tmp_path / "trascrizioni",
    )

    assert len(registry) == 0
    assert registry.receipt_ids == set()
    assert registry.fragment_ids == set()
