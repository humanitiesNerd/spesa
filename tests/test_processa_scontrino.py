import json
from pathlib import Path

from scripts.parse_scontrino_raw import parse_transcription
from scripts.processa_scontrino import (
    processa_scontrino,
    processa_trascrizione,
    trascrivi_scontrino,
)


RAW_LINES = [
    "NEGOZIO ESEMPIO",
    "DESCRIZIONE IVA Prezzo(€)",
    "PRODOTTO 22% 1,00",
    "TOTALE COMPLESSIVO 1,00",
]


def test_trascrivi_scontrino_saves_ocr_without_parsing(tmp_path, monkeypatch):
    image_path = tmp_path / "20260702_120000.heic"
    image_path.write_bytes(b"fake image")
    transcriptions_dir = tmp_path / "trascrizioni"

    monkeypatch.setattr(
        "scripts.ocr_scontrino.TRANSCRIPTIONS_DIR",
        transcriptions_dir,
    )
    monkeypatch.setattr(
        "scripts.processa_scontrino.ocr_scontrino",
        lambda path: {"raw_lines": RAW_LINES},
    )

    result = trascrivi_scontrino(image_path)

    assert result["transcription_path"] == (
        transcriptions_dir / "20260702_120000.json"
    )
    saved = json.loads(result["transcription_path"].read_text(encoding="utf-8"))
    assert saved["receipt_id"] == "20260702_120000"
    assert saved["source_images"] == [
        {
            "filename": "20260702_120000.heic",
            "timestamp": "2026-07-02T12:00:00",
        }
    ]
    assert not list(tmp_path.glob("*.parsed.json"))


def test_processa_trascrizione_preserves_input_metadata(tmp_path, monkeypatch):
    transcription_path = tmp_path / "logical-receipt.json"
    parsed_dir = tmp_path / "parsed_receipts"
    transcription_path.write_text(
        json.dumps(
            {
                "receipt_id": "receipt-logico",
                "source_images": [
                    {"filename": "fragment-a.heic", "timestamp": None},
                    {"filename": "fragment-b.heic", "timestamp": None},
                ],
                "warnings": ["documento_ricomposto_da_frammenti"],
                "raw_lines": RAW_LINES,
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "scripts.parse_scontrino_raw.PARSED_DIR",
        parsed_dir,
    )

    result = processa_trascrizione(transcription_path)

    assert result["parsed_path"] == parsed_dir / "logical-receipt.parsed.json"
    assert result["parsed"]["receipt_id"] == "receipt-logico"
    assert result["parsed"]["source_images"] == [
        {"filename": "fragment-a.heic", "timestamp": None},
        {"filename": "fragment-b.heic", "timestamp": None},
    ]
    assert "documento_ricomposto_da_frammenti" in result["parsed"]["warnings"]


def test_processa_scontrino_combines_transcription_and_parsing(
    tmp_path,
    monkeypatch,
):
    image_path = tmp_path / "20260702_120000.jpg"
    image_path.write_bytes(b"fake image")
    transcription_path = tmp_path / "receipt.json"
    parsed_path = tmp_path / "receipt.parsed.json"
    calls: list[tuple[str, Path]] = []

    def fake_trascrivi(path: Path) -> dict:
        calls.append(("ocr", path))
        return {
            "ocr": {"raw_lines": RAW_LINES},
            "transcription_path": transcription_path,
        }

    def fake_processa(path: Path) -> dict:
        calls.append(("parse", path))
        return {
            "parsed": {"validation": {"match_total": True}},
            "parsed_path": parsed_path,
        }

    monkeypatch.setattr(
        "scripts.processa_scontrino.trascrivi_scontrino",
        fake_trascrivi,
    )
    monkeypatch.setattr(
        "scripts.processa_scontrino.processa_trascrizione",
        fake_processa,
    )

    result = processa_scontrino(image_path)

    assert calls == [("ocr", image_path), ("parse", transcription_path)]
    assert result["transcription_path"] == transcription_path
    assert result["parsed_path"] == parsed_path


def test_parse_transcription_is_reusable_without_cli(tmp_path):
    transcription_path = tmp_path / "20260702_120000.json"
    transcription_path.write_text(
        json.dumps({"raw_lines": RAW_LINES}),
        encoding="utf-8",
    )

    parsed = parse_transcription(transcription_path)

    assert parsed["receipt_id"] == "20260702_120000"
    assert parsed["validation"]["match_total"] is True
