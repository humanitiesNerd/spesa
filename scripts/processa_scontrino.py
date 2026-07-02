from pathlib import Path
import json
import sys

from scripts.ocr_scontrino import ocr_scontrino, save_transcription
from scripts.parse_scontrino_raw import (
    filename_timestamp,
    parse_transcription,
    save_parsed_receipt,
)


def trascrivi_scontrino(image_path: Path) -> dict:
    raw_data = dict(ocr_scontrino(image_path))
    raw_data.setdefault("receipt_id", image_path.stem)
    raw_data.setdefault(
        "source_images",
        [
            {
                "filename": image_path.name,
                "timestamp": filename_timestamp(image_path),
            }
        ],
    )

    transcription_path = save_transcription(raw_data, image_path)

    return {
        "ocr": raw_data,
        "transcription_path": transcription_path,
    }


def processa_trascrizione(transcription_path: Path) -> dict:
    parsed_data = parse_transcription(transcription_path)
    parsed_path = save_parsed_receipt(parsed_data, transcription_path)

    return {
        "parsed": parsed_data,
        "parsed_path": parsed_path,
    }


def processa_scontrino(image_path: Path) -> dict:
    transcription_result = trascrivi_scontrino(image_path)
    parsing_result = processa_trascrizione(
        transcription_result["transcription_path"]
    )

    return {
        **transcription_result,
        **parsing_result,
    }


def main() -> None:
    if len(sys.argv) != 2:
        print("Uso: python scripts/processa_scontrino.py <path_scontrino>")
        sys.exit(1)

    image_path = Path(sys.argv[1])

    try:
        result = processa_scontrino(image_path)
    except Exception as exc:
        print(f"Errore: {exc}")
        sys.exit(1)

    print(json.dumps(result["parsed"], ensure_ascii=False, indent=2))

    print(f"\nOCR salvato in: {result['transcription_path']}")
    print(f"Parsed salvato in: {result['parsed_path']}")


if __name__ == "__main__":
    main()
