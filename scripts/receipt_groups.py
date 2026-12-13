from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import re
from collections.abc import Iterator, Mapping


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_GROUPS_DIR = PROJECT_ROOT / "receipt_groups"
DEFAULT_TRANSCRIPTIONS_DIR = PROJECT_ROOT / "trascrizioni"

SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_.-]+$")


class ReceiptGroupError(ValueError):
    """Errore leggibile dall'utente nei registri degli scontrini."""


@dataclass(frozen=True)
class FragmentSpec:
    fragment_id: str
    transcription_path: Path
    image_name: str | None


@dataclass(frozen=True)
class ReceiptGroup:
    receipt_id: str
    fragments: tuple[FragmentSpec, ...]
    manifest_path: Path
    data: dict


@dataclass(frozen=True)
class ReceiptGroupRegistry:
    groups: tuple[ReceiptGroup, ...]

    def __iter__(self) -> Iterator[ReceiptGroup]:
        return iter(self.groups)

    def __len__(self) -> int:
        return len(self.groups)

    @property
    def by_receipt_id(self) -> Mapping[str, ReceiptGroup]:
        return {group.receipt_id: group for group in self.groups}

    @property
    def receipt_ids(self) -> set[str]:
        return set(self.by_receipt_id)

    @property
    def fragment_to_receipt(self) -> Mapping[str, str]:
        return {
            fragment.fragment_id: group.receipt_id
            for group in self.groups
            for fragment in group.fragments
        }

    @property
    def fragment_ids(self) -> set[str]:
        return set(self.fragment_to_receipt)

    @property
    def obsolete_fragment_ids(self) -> set[str]:
        """ID che non devono esistere come scontrini parsati autonomi."""
        return self.fragment_ids - self.receipt_ids

    def get(self, receipt_id: str) -> ReceiptGroup:
        try:
            return self.by_receipt_id[receipt_id]
        except KeyError as exc:
            raise ReceiptGroupError(
                f"Raggruppamento non trovato per receipt_id {receipt_id!r}."
            ) from exc


def validate_id(value: object, *, field_name: str) -> str:
    if not isinstance(value, str) or not value:
        raise ReceiptGroupError(
            f"Il registro deve contenere {field_name!r} non vuoto."
        )

    if SAFE_ID_RE.fullmatch(value) is None:
        raise ReceiptGroupError(f"{field_name} non valido: {value!r}")

    return value


def resolve_manifest_path(value: str | Path, groups_dir: Path) -> Path:
    candidate = Path(value)
    if candidate.exists():
        return candidate.resolve()

    if candidate.suffix.lower() == ".json":
        grouped_candidate = groups_dir / candidate.name
    else:
        grouped_candidate = groups_dir / f"{candidate.name}.json"

    return grouped_candidate.resolve()


def resolve_transcription_path(value: str, transcriptions_dir: Path) -> Path:
    candidate = Path(value)

    if candidate.is_absolute():
        return candidate

    if len(candidate.parts) > 1:
        project_candidate = PROJECT_ROOT / candidate
        if project_candidate.exists():
            return project_candidate

    return transcriptions_dir / candidate.name


def parse_fragment_spec(
    entry: object,
    transcriptions_dir: Path,
) -> FragmentSpec:
    if isinstance(entry, str):
        transcription_name = entry if entry.endswith(".json") else f"{entry}.json"
        fragment_id = validate_id(
            Path(transcription_name).stem,
            field_name="fragment_id",
        )
        return FragmentSpec(
            fragment_id=fragment_id,
            transcription_path=resolve_transcription_path(
                transcription_name,
                transcriptions_dir,
            ),
            image_name=None,
        )

    if not isinstance(entry, dict):
        raise ReceiptGroupError(
            "Ogni elemento di 'fragments' deve essere una stringa oppure un oggetto."
        )

    raw_id = entry.get("id")
    raw_transcription = entry.get("transcription")
    raw_image = entry.get("image")

    if raw_transcription is None and raw_id is None:
        raise ReceiptGroupError(
            "Un frammento oggetto deve contenere almeno 'id' o 'transcription'."
        )

    if raw_transcription is None:
        raw_transcription = f"{raw_id}.json"

    if not isinstance(raw_transcription, str) or not raw_transcription:
        raise ReceiptGroupError(
            "Il campo 'transcription' deve essere una stringa non vuota."
        )

    fragment_id = validate_id(
        str(raw_id) if raw_id is not None else Path(raw_transcription).stem,
        field_name="fragment_id",
    )

    if raw_image is not None and not isinstance(raw_image, str):
        raise ReceiptGroupError("Il campo 'image' deve essere una stringa.")

    return FragmentSpec(
        fragment_id=fragment_id,
        transcription_path=resolve_transcription_path(
            raw_transcription,
            transcriptions_dir,
        ),
        image_name=raw_image,
    )


def read_manifest_data(manifest_path: Path) -> dict:
    if not manifest_path.exists():
        raise ReceiptGroupError(f"Registro non trovato: {manifest_path}")

    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ReceiptGroupError(
            f"JSON non valido in {manifest_path}: {exc}"
        ) from exc

    if not isinstance(data, dict):
        raise ReceiptGroupError("Il registro deve contenere un oggetto JSON.")

    return data


def load_receipt_group(
    manifest_path: Path,
    transcriptions_dir: Path = DEFAULT_TRANSCRIPTIONS_DIR,
    *,
    require_transcriptions: bool = True,
) -> ReceiptGroup:
    manifest_path = manifest_path.resolve()
    transcriptions_dir = transcriptions_dir.resolve()
    data = read_manifest_data(manifest_path)

    receipt_id = validate_id(data.get("receipt_id"), field_name="receipt_id")
    fragments_data = data.get("fragments")

    if not isinstance(fragments_data, list) or len(fragments_data) < 2:
        raise ReceiptGroupError(
            "'fragments' deve contenere almeno due elementi."
        )

    fragments = tuple(
        parse_fragment_spec(entry, transcriptions_dir)
        for entry in fragments_data
    )

    fragment_ids = [fragment.fragment_id for fragment in fragments]
    if len(set(fragment_ids)) != len(fragment_ids):
        raise ReceiptGroupError("Il registro contiene fragment_id duplicati.")

    transcription_paths = [
        fragment.transcription_path.resolve()
        for fragment in fragments
    ]
    if len(set(transcription_paths)) != len(transcription_paths):
        raise ReceiptGroupError("Il registro contiene trascrizioni duplicate.")

    if require_transcriptions:
        for fragment in fragments:
            if not fragment.transcription_path.exists():
                raise ReceiptGroupError(
                    f"Trascrizione non trovata: {fragment.transcription_path}"
                )

    return ReceiptGroup(
        receipt_id=receipt_id,
        fragments=fragments,
        manifest_path=manifest_path,
        data=data,
    )


def load_receipt_groups(
    groups_dir: Path = DEFAULT_GROUPS_DIR,
    transcriptions_dir: Path = DEFAULT_TRANSCRIPTIONS_DIR,
    *,
    require_transcriptions: bool = True,
) -> ReceiptGroupRegistry:
    groups_dir = groups_dir.resolve()
    transcriptions_dir = transcriptions_dir.resolve()

    if not groups_dir.exists():
        return ReceiptGroupRegistry(groups=())

    groups = tuple(
        load_receipt_group(
            manifest_path,
            transcriptions_dir,
            require_transcriptions=require_transcriptions,
        )
        for manifest_path in sorted(groups_dir.glob("*.json"))
    )

    by_receipt_id: dict[str, Path] = {}
    fragment_owners: dict[str, tuple[str, Path]] = {}

    for group in groups:
        previous_manifest = by_receipt_id.get(group.receipt_id)
        if previous_manifest is not None:
            raise ReceiptGroupError(
                f"receipt_id {group.receipt_id!r} dichiarato sia in "
                f"{previous_manifest} sia in {group.manifest_path}."
            )
        by_receipt_id[group.receipt_id] = group.manifest_path

        for fragment in group.fragments:
            previous_owner = fragment_owners.get(fragment.fragment_id)
            if previous_owner is not None:
                previous_receipt_id, previous_path = previous_owner
                raise ReceiptGroupError(
                    f"Il frammento {fragment.fragment_id!r} appartiene sia a "
                    f"{previous_receipt_id!r} ({previous_path}) sia a "
                    f"{group.receipt_id!r} ({group.manifest_path})."
                )

            fragment_owners[fragment.fragment_id] = (
                group.receipt_id,
                group.manifest_path,
            )

    for fragment_id, (owner_receipt_id, owner_path) in fragment_owners.items():
        canonical_path = by_receipt_id.get(fragment_id)
        if canonical_path is not None and fragment_id != owner_receipt_id:
            raise ReceiptGroupError(
                f"L'ID {fragment_id!r} è sia receipt_id in {canonical_path} "
                f"sia frammento di {owner_receipt_id!r} ({owner_path})."
            )

    # Anche i nomi espliciti di foto e trascrizioni fanno parte della relazione.
    owners = dict(by_receipt_id)
    for group in groups:
        for fragment in group.fragments:
            names = {fragment.fragment_id, fragment.transcription_path.stem}
            if fragment.image_name:
                names.add(Path(fragment.image_name).stem)
            for name in names:
                owner = owners.setdefault(name, group.manifest_path)
                if owner != group.manifest_path:
                    raise ReceiptGroupError(f"Fonte {name!r} in conflitto fra {owner} e {group.manifest_path}")
        shots = [Path(f.image_name).stem if f.image_name else f.fragment_id for f in group.fragments]
        if len(set(shots)) != len(shots):
            raise ReceiptGroupError(f"{group.receipt_id}: scatti duplicati")
    return ReceiptGroupRegistry(groups=groups)
