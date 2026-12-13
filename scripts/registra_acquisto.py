"""Registra un acquisto senza scontrino, scrivendo solo dopo la conferma."""
from datetime import date, datetime
from decimal import Decimal
import argparse

from scripts.editabili import amount, save_manual, text
from scripts.identita import ROOT


def ask(label, convert, default=""):
    while True:
        prompt = label + (f" [{default}]" if default else "") + ": "
        value = input(prompt).strip()
        if value == ":annulla":
            raise KeyboardInterrupt
        try:
            return convert(value or default)
        except ValueError as exc:
            print(f"Valore non valido: {exc}")


def iso(value):
    return datetime.strptime(value, "%d/%m/%Y").date().isoformat()


def quantity(value):
    if not value:
        return None
    n = amount(value, money=False)
    if n <= 0:
        raise ValueError("Occorre una quantità positiva")
    return str(n)


def article(index, paid):
    print(f"Articolo {index}")
    return {
        "line_index": index,
        "description_raw": ask("Descrizione", lambda v: text(v, "Descrizione")),
        "net_amount": str(ask("Importo", amount)),
        "quantity": ask("Quantità (facoltativa)", quantity),
        "unit": ask("Unità (facoltativa)", str),
        "competence_date": ask("Competenza", iso, date.fromisoformat(paid).strftime("%d/%m/%Y")),
        "note": ask("Note (facoltative)", str),
    }


def register(root=ROOT):
    print("Date gg/mm/aaaa. Per annullare in qualsiasi momento digitare :annulla.")
    paid = ask("Pagamento", iso, date.today().strftime("%d/%m/%Y"))
    vendor = ask("Venditore", lambda v: text(v, "Venditore"))
    total = ask("Totale pagato", amount)
    items = []
    while True:
        items.append(article(len(items) + 1, paid))
        if ask("Aggiungere un altro articolo? [s/N]", str.lower) != "s":
            break
    while True:
        print(f"{paid}  {vendor}")
        for i in items:
            print(i["line_index"], i["description_raw"], i["quantity"] or "", i["unit"],
                  i["competence_date"], i["net_amount"], i["note"])
        summed = sum(Decimal(i["net_amount"]) for i in items)
        print(f"Voci {summed:.2f} €   Pagato {total:.2f} €   Differenza {total - summed:.2f} €")
        if total != summed:
            print("Correggere le voci o il totale prima della conferma.")
        action = ask("Numero per correggere, + aggiunge, t totale, p pagamento/venditore, n annulla, s conferma", str.lower)
        if action == "n":
            return None
        if action == "s" and summed == total:
            return save_manual(root, {"vendor": vendor, "payment_date": paid,
                                      "total_amount": str(total), "items": items})
        if action == "p":
            paid = ask("Nuovo pagamento", iso)
            vendor = ask("Venditore", lambda v: text(v, "Venditore"), vendor)
            print("Verificare le competenze delle voci già inserite.")
        elif action == "t":
            total = ask("Totale pagato", amount)
        elif action == "+":
            items.append(article(len(items) + 1, paid))
        elif action.isdecimal() and 1 <= int(action) <= len(items):
            items[int(action) - 1] = article(int(action), paid)


def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    try:
        path = register()
    except (KeyboardInterrupt, EOFError):
        path = None
    print(path or "Registrazione annullata")


if __name__ == "__main__":
    main()
