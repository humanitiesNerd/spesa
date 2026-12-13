"""Crea le sole copie mancanti dalle trascrizioni logiche."""
import argparse

from scripts.editabili import logical_sources, prepare
from scripts.identita import ROOT, add_selection, selected_paths


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    add_selection(parser)
    args = parser.parse_args()
    paths = selected_paths(parser, args, lambda: [])
    failed = False
    for source, group in logical_sources(ROOT, None if args.tutti else paths):
        try:
            print(prepare(ROOT, source, group))
        except (ValueError, OSError) as exc:
            print(f"Errore {source}: {exc}")
            failed = True
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
