import argparse
import base64
from functools import lru_cache
import json
import hashlib
from pathlib import Path
import tempfile

from dotenv import load_dotenv
from openai import OpenAI
from PIL import Image, ImageOps
from pillow_heif import register_heif_opener

from scripts.identita import add_selection, selected_paths, write_json


@lru_cache(maxsize=1)
def get_openai_client() -> OpenAI:
    return OpenAI()


PROJECT_ROOT = Path(__file__).resolve().parents[1]
TRANSCRIPTIONS_DIR = PROJECT_ROOT / "trascrizioni"

OCR_MODEL = "gpt-4.1-mini"

OCR_PROMPT = """
Leggi questo scontrino.

NON interpretare le righe.
NON ricostruire quantità.
NON associare righe tra loro.
NON correggere abbreviazioni.
NON trasformare lo scontrino in lista articoli.

Devi solo trascrivere il testo visibile, riga per riga, nell’ordine esatto in cui appare sullo scontrino.

Restituisci SOLO JSON valido, senza markdown.

Formato:

{
  "raw_lines": [
    "prima riga visibile",
    "seconda riga visibile",
    "terza riga visibile"
  ]
}

Regole:
- Ogni elemento di raw_lines deve corrispondere a una riga fisica dello scontrino.
- Mantieni l’ordine dall’alto verso il basso.
- Mantieni numeri, virgole, simboli %, x, EUR, asterischi e codici come li leggi.
- Non unire righe diverse.
- Non dividere una stessa riga fisica in più elementi.
- Se una riga è parzialmente illeggibile, trascrivila comunque usando "[illeggibile]" solo per la parte non leggibile.
- Non aggiungere spiegazioni.
- Non aggiungere campi oltre a raw_lines.
"""


load_dotenv(PROJECT_ROOT / ".env")
register_heif_opener()

#client = get_openai_client()


def image_to_base64_jpeg(image_path: Path) -> str:
    with Image.open(image_path) as source_image:
        img = ImageOps.exif_transpose(source_image)

    with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tmp:
        jpeg_path = Path(tmp.name)

    img.convert("RGB").save(jpeg_path, "JPEG", quality=85)

    try:
        return base64.b64encode(jpeg_path.read_bytes()).decode("utf-8")
    finally:
        jpeg_path.unlink(missing_ok=True)


def ocr_scontrino(image_path: Path) -> dict:
    client = get_openai_client()
    if not image_path.exists():
        raise FileNotFoundError(f"File non trovato: {image_path}")

    b64 = image_to_base64_jpeg(image_path)

    response = client.responses.create(
        model=OCR_MODEL,
        input=[
            {
                "role": "user",
                "content": [
                    {
                        "type": "input_text",
                        "text": OCR_PROMPT,
                    },
                    {
                        "type": "input_image",
                        "image_url": f"data:image/jpeg;base64,{b64}",
                    },
                ],
            }
        ],
    )

    raw_json = response.output_text.strip()
    data = json.loads(raw_json)

    if "raw_lines" not in data:
        raise ValueError("Risposta OCR priva del campo 'raw_lines'")

    if not isinstance(data["raw_lines"], list):
        raise ValueError("Il campo 'raw_lines' non è una lista")

    return data


def save_transcription(data: dict, image_path: Path, *, output_dir=None) -> Path:
    folder = output_dir or TRANSCRIPTIONS_DIR
    folder.mkdir(exist_ok=True, parents=True)
    output_path = folder / f"{image_path.stem}.json"
    if output_path.exists():
        previous = output_path.read_bytes()
        archived = folder.parent / ".spesa/ocr" / image_path.stem
        archived.mkdir(mode=0o700, parents=True, exist_ok=True)
        saved = archived / f"{hashlib.sha256(previous).hexdigest()}.json"
        if not saved.exists():
            with saved.open("xb") as stream:
                stream.write(previous)
        if saved.read_bytes() != previous:
            raise OSError(f"Archivio OCR non verificato: {saved}")
    write_json(output_path, data)
    return output_path


def main():
    from scripts.processa_cartella import build_images_by_id, is_supported_image
    from scripts.processa_scontrino import trascrivi_scontrino
    parser = argparse.ArgumentParser(description="OCR delle sole foto prive di trascrizione")
    add_selection(parser)
    parser.add_argument("--ripeti-ocr", action="store_true",
                        help="Ripete a pagamento anche gli OCR già presenti")
    args = parser.parse_args()
    paths = selected_paths(parser, args, lambda: sorted(
        p for p in (PROJECT_ROOT / "scontrini_originali").iterdir() if is_supported_image(p)))
    build_images_by_id(paths)
    if not all(is_supported_image(p) for p in paths):
        parser.error("Immagine assente o formato non supportato")
    for path in paths:
        print(trascrivi_scontrino(path, repeat=args.ripeti_ocr)["transcription_path"])


if __name__ == "__main__":
    main()
