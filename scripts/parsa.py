"""Ripete il parsing delle copie indicate, anche a impronta invariata."""
import argparse

from scripts.editabili import process_copy
from scripts.identita import ROOT, EDIT, add_selection, selected_paths


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    add_selection(parser)
    args = parser.parse_args()
    paths = selected_paths(parser, args, lambda: sorted((ROOT / EDIT).glob("*.json")))
    failed = False
    for path in paths:
        try:
            print(process_copy(path)["parsed_path"])
        except (ValueError, OSError) as exc:
            print(f"Errore {path}: {exc}")
            failed = True
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
