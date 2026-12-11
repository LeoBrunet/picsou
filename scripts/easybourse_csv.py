#!/usr/bin/env python3
"""Prépare l'historique d'opérations EasyBourse pour l'import CSV de Picsou (compte PEA manuel).

Usage : python3 -I scripts/easybourse_csv.py ~/Downloads/export.csv
Écrit export-picsou.csv à côté de l'original, qui n'est pas modifié.

Garde les achats et ventes de titres (avec ISIN), en ISO pour les dates et avec un point décimal.
Les frais sont l'écart entre montant brut et montant net. Les autres lignes (versements,
coupons, droits de garde…) sont comptées et listées par type, sans leurs montants : les espèces
du PEA se renseignent dans le champ « Liquidités » du compte.
"""

from __future__ import annotations

import csv
import datetime as dt
import sys
from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import Path

OUT_HEADER = ["Date", "Sens", "ISIN", "Nom", "Quantite", "Prix unitaire", "Frais", "Devise"]


def read_text(path: Path) -> str:
    raw = path.read_bytes()
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1")


def number(cell: str) -> Decimal | None:
    text = (cell or "").replace(" ", "").replace(" ", "").replace("€", "").strip()
    if not text:
        return None
    if "," in text:
        text = text.replace(".", "").replace(",", ".")
    try:
        return Decimal(text)
    except InvalidOperation:
        return None


def date(cell: str) -> dt.date | None:
    for fmt in ("%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d"):
        try:
            return dt.datetime.strptime((cell or "").strip(), fmt).date()
        except ValueError:
            continue
    return None


def side(operation: str) -> str | None:
    lower = operation.lower()
    if "achat" in lower or "souscription" in lower:
        return "Achat"
    if "vente" in lower or "rachat" in lower:
        return "Vente"
    return None


def norm(name: str) -> str:
    return "".join(ch for ch in name.lower() if ch.isalnum())


def convert(text: str) -> tuple[list[list[str]], Counter, list[str]]:
    rows = list(csv.reader(text.splitlines(), delimiter=";"))
    if not rows:
        raise SystemExit("Erreur : fichier vide.")
    header = [norm(h) for h in rows[0]]

    def col(*names: str) -> int:
        for name in names:
            if name in header:
                return header.index(name)
        raise SystemExit(f"Erreur : colonne introuvable ({names[0]}). En-têtes lus : {rows[0]}")

    c_date, c_name, c_isin = col("date"), col("valeur", "libelle"), col("codeisin", "isin")
    c_op, c_qty, c_price = col("operation"), col("quantite"), col("cours")
    c_gross, c_net = col("montantbrut"), col("montantnet")

    out, ignored, problems = [], Counter(), []
    for line_no, row in enumerate(rows[1:], start=2):
        if not any(cell.strip() for cell in row):
            continue
        row = row + [""] * (len(header) - len(row))
        operation = row[c_op].strip()
        sens = side(operation)
        isin = row[c_isin].strip().upper()
        if sens is None or not isin:
            ignored[operation or "(sans type)"] += 1
            continue
        day, qty, price = date(row[c_date]), number(row[c_qty]), number(row[c_price])
        if day is None or qty is None or price is None or qty == 0:
            problems.append(f"ligne {line_no} ({operation}) : date, quantité ou cours illisible")
            continue
        gross, net = number(row[c_gross]), number(row[c_net])
        fees = Decimal("0")
        if gross is not None and net is not None:
            fees = abs(abs(net) - abs(gross))
        out.append([day.isoformat(), sens, isin, " ".join(row[c_name].split()),
                    f"{abs(qty).normalize():f}", f"{price.normalize():f}", f"{fees.quantize(Decimal('0.01'))}", "EUR"])
    out.sort(key=lambda r: r[0])
    return out, ignored, problems


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__.strip().splitlines()[2], file=sys.stderr)
        return 2
    source = Path(sys.argv[1]).expanduser()
    out, ignored, problems = convert(read_text(source))
    target = source.with_name(source.stem + "-picsou.csv")
    with target.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, delimiter=";")
        writer.writerow(OUT_HEADER)
        writer.writerows(out)
    target.chmod(0o600)
    buys = sum(1 for r in out if r[1] == "Achat")
    print(f"{len(out)} opérations gardées ({buys} achats, {len(out) - buys} ventes) → {target}")
    for operation, count in ignored.most_common():
        print(f"  ignoré : {count} × {operation}")
    for problem in problems:
        print(f"  à vérifier : {problem}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
