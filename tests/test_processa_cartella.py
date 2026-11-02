from pathlib import Path

import pytest

from scripts.processa_cartella import processa_cartella


@pytest.fixture(autouse=True)
def isolated_default_source_directories(tmp_path, monkeypatch):
    for name, directory in {
        "TRANSCRIPTIONS_DIR": "trascrizioni",
        "DEFAULT_RECOMPOSED_DIR": "trascrizioni_ricomposte",
        "DEFAULT_GROUPS_DIR": "receipt_groups",
    }.items():
        monkeypatch.setattr(f"scripts.processa_cartella.{name}", tmp_path / directory)


def test_processa_cartella_processes_supported_images(tmp_path, monkeypatch):
    input_dir = tmp_path / "input"
    parsed_dir = tmp_path / "parsed_receipts"
    input_dir.mkdir()
    parsed_dir.mkdir()

    image_path = input_dir / "20260529_120000.heic"
    image_path.write_bytes(b"fake image")

    def fake_processa_scontrino(path: Path) -> dict:
        return {
            "transcription_path": tmp_path / f"{path.stem}.json",
            "parsed_path": parsed_dir / f"{path.stem}.parsed.json",
            "parsed": {
                "validation": {
                    "match_total": True,
                },
            },
        }

    monkeypatch.setattr(
        "scripts.processa_cartella.PARSED_DIR",
        parsed_dir,
    )
    monkeypatch.setattr(
        "scripts.processa_cartella.processa_scontrino",
        fake_processa_scontrino,
    )

    results = processa_cartella(
        input_dir,
        groups_dir=tmp_path / "receipt_groups",
        parsed_dir=parsed_dir,
    )

    assert len(results["processati"]) == 1
    assert results["processati"][0]["input"] == str(image_path)
    assert results["processati"][0]["match_totale"] is True
    assert results["saltati"] == []
    assert results["falliti"] == []


def test_processa_cartella_skips_already_parsed_images(tmp_path, monkeypatch):
    input_dir = tmp_path / "input"
    parsed_dir = tmp_path / "parsed_receipts"
    input_dir.mkdir()
    parsed_dir.mkdir()

    image_path = input_dir / "20260529_120000.heic"
    image_path.write_bytes(b"fake image")

    existing_output = parsed_dir / "20260529_120000.parsed.json"
    existing_output.write_text("{}", encoding="utf-8")

    monkeypatch.setattr(
        "scripts.processa_cartella.PARSED_DIR",
        parsed_dir,
    )

    results = processa_cartella(
        input_dir,
        groups_dir=tmp_path / "receipt_groups",
        parsed_dir=parsed_dir,
    )

    assert results["processati"] == []
    assert results["saltati"] == [str(image_path)]
    assert results["falliti"] == []


def test_processa_cartella_ignores_unsupported_files(tmp_path, monkeypatch):
    input_dir = tmp_path / "input"
    parsed_dir = tmp_path / "parsed_receipts"
    input_dir.mkdir()
    parsed_dir.mkdir()

    unsupported_file = input_dir / "notes.txt"
    unsupported_file.write_text("not an image", encoding="utf-8")

    monkeypatch.setattr(
        "scripts.processa_cartella.PARSED_DIR",
        parsed_dir,
    )

    results = processa_cartella(
        input_dir,
        groups_dir=tmp_path / "receipt_groups",
        parsed_dir=parsed_dir,
    )

    assert results == {
        "processati": [],
        "saltati": [],
        "falliti": [],
        "qualita": [],
    }


def test_processa_cartella_records_failures(tmp_path, monkeypatch):
    input_dir = tmp_path / "input"
    parsed_dir = tmp_path / "parsed_receipts"
    input_dir.mkdir()
    parsed_dir.mkdir()

    image_path = input_dir / "20260529_120000.jpg"
    image_path.write_bytes(b"fake image")

    def fake_processa_scontrino(path: Path) -> dict:
        raise RuntimeError("fake OCR failure")

    monkeypatch.setattr(
        "scripts.processa_cartella.PARSED_DIR",
        parsed_dir,
    )
    monkeypatch.setattr(
        "scripts.processa_cartella.processa_scontrino",
        fake_processa_scontrino,
    )

    results = processa_cartella(
        input_dir,
        groups_dir=tmp_path / "receipt_groups",
        parsed_dir=parsed_dir,
    )

    assert results["processati"] == []
    assert results["saltati"] == []
    assert len(results["falliti"]) == 1
    assert results["falliti"][0]["input"] == str(image_path)
    assert results["falliti"][0]["errore"] == "fake OCR failure"


def test_processa_cartella_requires_existing_directory(tmp_path):
    missing_dir = tmp_path / "missing"

    with pytest.raises(FileNotFoundError):
        processa_cartella(missing_dir)


def test_processa_cartella_requires_directory(tmp_path):
    not_a_dir = tmp_path / "file.txt"
    not_a_dir.write_text("not a directory", encoding="utf-8")

    with pytest.raises(NotADirectoryError):
        processa_cartella(not_a_dir)


def write_group_manifest(groups_dir: Path, receipt_id: str, fragments: list[str]) -> Path:
    import json

    groups_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = groups_dir / f"{receipt_id}.json"
    manifest_path.write_text(
        json.dumps({"receipt_id": receipt_id, "fragments": fragments}),
        encoding="utf-8",
    )
    return manifest_path


def test_processa_cartella_processes_a_group_as_one_logical_receipt(
    tmp_path,
    monkeypatch,
):
    input_dir = tmp_path / "input"
    groups_dir = tmp_path / "receipt_groups"
    transcriptions_dir = tmp_path / "trascrizioni"
    recomposed_dir = tmp_path / "trascrizioni_ricomposte"
    parsed_dir = tmp_path / "parsed_receipts"
    for directory in (input_dir, transcriptions_dir, parsed_dir):
        directory.mkdir()

    first = input_dir / "20260701_123000.heic"
    second = input_dir / "20260701_123005.jpg"
    first.write_bytes(b"first")
    second.write_bytes(b"second")
    manifest_path = write_group_manifest(
        groups_dir,
        "20260701_123000",
        ["20260701_123000", "20260701_123005"],
    )

    calls: list[tuple[str, object]] = []

    def forbidden_single(path: Path) -> dict:
        raise AssertionError(f"frammento processato come singolo: {path}")

    def fake_trascrivi(path: Path) -> dict:
        calls.append(("ocr", path.name))
        output_path = transcriptions_dir / f"{path.stem}.json"
        output_path.write_text('{"raw_lines": []}', encoding="utf-8")
        return {"ocr": {"raw_lines": []}, "transcription_path": output_path}

    def fake_compose(group, *, originals_dir: Path, output_dir: Path) -> Path:
        calls.append(("compose", group.receipt_id))
        assert originals_dir == input_dir
        assert all(fragment.transcription_path.exists() for fragment in group.fragments)
        output_dir.mkdir(parents=True, exist_ok=True)
        output_path = output_dir / f"{group.receipt_id}.json"
        output_path.write_text('{"raw_lines": []}', encoding="utf-8")
        return output_path

    def fake_parse(path: Path) -> dict:
        calls.append(("parse", path.name))
        parsed_path = parsed_dir / "20260701_123000.parsed.json"
        parsed_path.write_text("{}", encoding="utf-8")
        return {
            "parsed": {"validation": {"match_total": True}},
            "parsed_path": parsed_path,
        }

    monkeypatch.setattr(
        "scripts.processa_cartella.processa_scontrino",
        forbidden_single,
    )
    monkeypatch.setattr(
        "scripts.processa_cartella.trascrivi_scontrino",
        fake_trascrivi,
    )
    monkeypatch.setattr(
        "scripts.processa_cartella.compose_receipt_group",
        fake_compose,
    )
    monkeypatch.setattr(
        "scripts.processa_cartella.processa_trascrizione",
        fake_parse,
    )

    results = processa_cartella(
        input_dir,
        groups_dir=groups_dir,
        transcriptions_dir=transcriptions_dir,
        recomposed_dir=recomposed_dir,
        parsed_dir=parsed_dir,
    )

    assert calls == [
        ("ocr", first.name),
        ("ocr", second.name),
        ("compose", "20260701_123000"),
        ("parse", "20260701_123000.json"),
    ]
    assert results["saltati"] == []
    assert results["falliti"] == []
    assert results["processati"] == [
        {
            "tipo": "gruppo",
            "receipt_id": "20260701_123000",
            "input": str(manifest_path.resolve()),
            "inputs": [str(first), str(second)],
            "ocr": [
                str(transcriptions_dir.resolve() / "20260701_123000.json"),
                str(transcriptions_dir.resolve() / "20260701_123005.json"),
            ],
            "ricomposto": str(recomposed_dir / "20260701_123000.json"),
            "parsed": str(parsed_dir / "20260701_123000.parsed.json"),
            "match_totale": True,
        }
    ]


def test_processa_cartella_reuses_existing_fragment_transcriptions(
    tmp_path,
    monkeypatch,
):
    input_dir = tmp_path / "input"
    groups_dir = tmp_path / "receipt_groups"
    transcriptions_dir = tmp_path / "trascrizioni"
    recomposed_dir = tmp_path / "trascrizioni_ricomposte"
    parsed_dir = tmp_path / "parsed_receipts"
    for directory in (input_dir, transcriptions_dir, parsed_dir):
        directory.mkdir()

    first = input_dir / "first.jpg"
    second = input_dir / "second.jpg"
    first.write_bytes(b"first")
    second.write_bytes(b"second")
    write_group_manifest(groups_dir, "first", ["first", "second"])
    (transcriptions_dir / "first.json").write_text(
        '{"raw_lines": []}', encoding="utf-8"
    )

    ocr_calls: list[str] = []

    def fake_trascrivi(path: Path) -> dict:
        ocr_calls.append(path.stem)
        output_path = transcriptions_dir / f"{path.stem}.json"
        output_path.write_text('{"raw_lines": []}', encoding="utf-8")
        return {"transcription_path": output_path}

    def fake_compose(group, **kwargs) -> Path:
        output_path = recomposed_dir / "first.json"
        recomposed_dir.mkdir()
        output_path.write_text('{"raw_lines": []}', encoding="utf-8")
        return output_path

    monkeypatch.setattr(
        "scripts.processa_cartella.trascrivi_scontrino",
        fake_trascrivi,
    )
    monkeypatch.setattr(
        "scripts.processa_cartella.compose_receipt_group",
        fake_compose,
    )
    monkeypatch.setattr(
        "scripts.processa_cartella.processa_trascrizione",
        lambda path: {
            "parsed": {"validation": {"match_total": True}},
            "parsed_path": parsed_dir / "first.parsed.json",
        },
    )

    results = processa_cartella(
        input_dir,
        groups_dir=groups_dir,
        transcriptions_dir=transcriptions_dir,
        recomposed_dir=recomposed_dir,
        parsed_dir=parsed_dir,
    )

    assert ocr_calls == ["second"]
    assert len(results["processati"]) == 1
    assert results["falliti"] == []


def test_processa_cartella_fails_the_whole_group_when_an_image_is_missing(
    tmp_path,
    monkeypatch,
):
    input_dir = tmp_path / "input"
    groups_dir = tmp_path / "receipt_groups"
    transcriptions_dir = tmp_path / "trascrizioni"
    parsed_dir = tmp_path / "parsed_receipts"
    for directory in (input_dir, transcriptions_dir, parsed_dir):
        directory.mkdir()

    present = input_dir / "first.jpg"
    present.write_bytes(b"first")
    write_group_manifest(groups_dir, "first", ["first", "missing"])

    monkeypatch.setattr(
        "scripts.processa_cartella.processa_scontrino",
        lambda path: (_ for _ in ()).throw(AssertionError("must not run")),
    )
    monkeypatch.setattr(
        "scripts.processa_cartella.trascrivi_scontrino",
        lambda path: (_ for _ in ()).throw(AssertionError("must not run")),
    )

    results = processa_cartella(
        input_dir,
        groups_dir=groups_dir,
        transcriptions_dir=transcriptions_dir,
        parsed_dir=parsed_dir,
    )

    assert results["processati"] == []
    assert results["saltati"] == []
    assert len(results["falliti"]) == 1
    assert results["falliti"][0]["tipo"] == "gruppo"
    assert results["falliti"][0]["receipt_id"] == "first"
    assert results["falliti"][0]["errore"] == (
        "Immagini mancanti per i frammenti: missing"
    )


def test_processa_cartella_skips_an_already_parsed_group(tmp_path, monkeypatch):
    input_dir = tmp_path / "input"
    groups_dir = tmp_path / "receipt_groups"
    transcriptions_dir = tmp_path / "trascrizioni"
    parsed_dir = tmp_path / "parsed_receipts"
    for directory in (input_dir, transcriptions_dir, parsed_dir):
        directory.mkdir()

    (input_dir / "first.jpg").write_bytes(b"first")
    (input_dir / "second.jpg").write_bytes(b"second")
    write_group_manifest(groups_dir, "first", ["first", "second"])
    (parsed_dir / "first.parsed.json").write_text("{}", encoding="utf-8")

    monkeypatch.setattr(
        "scripts.processa_cartella.trascrivi_scontrino",
        lambda path: (_ for _ in ()).throw(AssertionError("must not run")),
    )

    results = processa_cartella(
        input_dir,
        groups_dir=groups_dir,
        transcriptions_dir=transcriptions_dir,
        parsed_dir=parsed_dir,
    )

    assert {key: value for key, value in results.items() if key != "qualita"} == {
        "processati": [],
        "saltati": ["gruppo:first"],
        "falliti": [],
    }
    assert len(results["qualita"]) == 1
    assert results["qualita"][0]["receipt_id"] == "first"
    assert results["qualita"][0]["status"] == "da_rivedere"


def test_processa_cartella_ignores_groups_unrelated_to_the_input_directory(
    tmp_path,
    monkeypatch,
):
    input_dir = tmp_path / "input"
    groups_dir = tmp_path / "receipt_groups"
    transcriptions_dir = tmp_path / "trascrizioni"
    parsed_dir = tmp_path / "parsed_receipts"
    for directory in (input_dir, transcriptions_dir, parsed_dir):
        directory.mkdir()

    image = input_dir / "ordinary.jpg"
    image.write_bytes(b"ordinary")
    write_group_manifest(groups_dir, "other", ["other", "other-2"])

    calls: list[Path] = []

    def fake_single(path: Path) -> dict:
        calls.append(path)
        return {
            "transcription_path": transcriptions_dir / "ordinary.json",
            "parsed_path": parsed_dir / "ordinary.parsed.json",
            "parsed": {"validation": {"match_total": True}},
        }

    monkeypatch.setattr(
        "scripts.processa_cartella.processa_scontrino",
        fake_single,
    )

    results = processa_cartella(
        input_dir,
        groups_dir=groups_dir,
        transcriptions_dir=transcriptions_dir,
        parsed_dir=parsed_dir,
    )

    assert calls == [image]
    assert results["processati"][0]["tipo"] == "singolo"
    assert results["falliti"] == []


def test_processa_cartella_does_not_create_a_partial_receipt_after_ocr_failure(
    tmp_path,
    monkeypatch,
):
    input_dir = tmp_path / "input"
    groups_dir = tmp_path / "receipt_groups"
    transcriptions_dir = tmp_path / "trascrizioni"
    parsed_dir = tmp_path / "parsed_receipts"
    for directory in (input_dir, transcriptions_dir, parsed_dir):
        directory.mkdir()

    (input_dir / "first.jpg").write_bytes(b"first")
    (input_dir / "second.jpg").write_bytes(b"second")
    write_group_manifest(groups_dir, "first", ["first", "second"])

    def failing_ocr(path: Path) -> dict:
        if path.stem == "second":
            raise RuntimeError("fake OCR failure")
        output_path = transcriptions_dir / "first.json"
        output_path.write_text('{"raw_lines": []}', encoding="utf-8")
        return {"transcription_path": output_path}

    monkeypatch.setattr(
        "scripts.processa_cartella.trascrivi_scontrino",
        failing_ocr,
    )
    monkeypatch.setattr(
        "scripts.processa_cartella.compose_receipt_group",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("composition must not run")
        ),
    )

    results = processa_cartella(
        input_dir,
        groups_dir=groups_dir,
        transcriptions_dir=transcriptions_dir,
        parsed_dir=parsed_dir,
    )

    assert results["processati"] == []
    assert len(results["falliti"]) == 1
    assert results["falliti"][0]["tipo"] == "gruppo"
    assert results["falliti"][0]["errore"] == "fake OCR failure"
    assert not list(parsed_dir.glob("*.parsed.json"))
