"""Rend une page bancaire enregistrée partageable : garde la structure, retire tes données.

Usage : python3 -I scripts/anonymize_page.py page.html --nom Brunet --nom Léo
Écrit page.anon.html à côté, puis liste ce qui reste à vérifier.
"""
import argparse
import html
import re
import sys
import unicodedata
from pathlib import Path


def plain(value: str) -> str:
    value = unicodedata.normalize("NFKD", value)
    return "".join(c for c in value if not unicodedata.combining(c)).casefold()


KEEP = {"class", "id", "name", "type", "role", "for", "colspan", "rowspan", "width", "height", "style", "lang"}


def anonymize(source: str, names: list[str]) -> str:
    out = re.sub(r"<!--.*?-->", "", source, flags=re.S)
    # Les scripts peuvent porter des jetons de session : on garde la balise, pas le contenu.
    out = re.sub(r"(<script\b[^>]*>).*?(</script>)", r"\1/* retiré */\2", out, flags=re.S | re.I)
    out = re.sub(r"(<style\b[^>]*>).*?(</style>)", r"\1\2", out, flags=re.S | re.I)
    # Valeurs des champs cachés : jetons et identifiants.
    out = re.sub(r'(<input\b[^>]*\bvalue=")[^"]*(")', r"\1X\2", out, flags=re.I)
    out = re.sub(r"[\w.+-]+@[\w-]+\.[\w.]+", "email@exemple.fr", out)
    out = re.sub(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b",
                 "00000000-0000-0000-0000-000000000000", out)
    # Longues suites de lettres et chiffres mêlés : jetons, références.
    out = re.sub(r"\b(?=[A-Za-z0-9_-]*\d)(?=[A-Za-z0-9_-]*[A-Za-z])[A-Za-z0-9_-]{16,}\b", "JETON", out)
    for name in names:
        variants = {name, name.upper(), name.capitalize(), plain(name), plain(name).upper(),
                    html.escape(name), name.encode("ascii", "xmlcharrefreplace").decode()}
        for variant in sorted(variants, key=len, reverse=True):
            out = re.sub(re.escape(variant), "DUPONT", out, flags=re.I)
    # Chaque chiffre devient 7, sauf dans les noms de balises et d'attributs (h1, pseudo-h3).
    def digits(part: str) -> str:
        return re.sub(r"\d", "7", part)

    def in_tag(match: re.Match) -> str:
        # class, id, type… décrivent la page, pas toi : ils restent intacts.
        return re.sub(
            r"""([\w:-]+)(\s*=\s*)("[^"]*"|'[^']*')""",
            lambda m: m.group(0) if m.group(1).lower() in KEEP else m.group(1) + m.group(2) + digits(m.group(3)),
            match.group(0),
        )

    pieces = re.split(r"(<[^>]*>)", out)
    return "".join(in_tag(re.match(r".*", p, re.S)) if p.startswith("<") else digits(p) for p in pieces)


def leftovers(text: str, names: list[str]) -> list[str]:
    visible = html.unescape(re.sub(r"<[^>]+>", " ", text))
    found = []
    for name in names:
        if plain(name) in plain(visible):
            found.append(f"nom encore présent : {name}")
    for street in re.findall(r"\b(?:rue|avenue|boulevard|chemin|allée|impasse|place)\s+[^\n<]{0,40}", visible, re.I):
        found.append(f"adresse possible : {street.strip()}")
    for title in re.findall(r"\b(?:M\.|MR|MME|Mme|Monsieur|Madame)\s+[A-ZÉÈ][\w'-]+(?:\s+[A-ZÉÈ][\w'-]+)?", visible):
        if "DUPONT" not in title:
            found.append(f"nom possible : {title}")
    return sorted(set(found))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("page", type=Path)
    parser.add_argument("--nom", action="append", default=[], help="nom ou prénom à masquer (répétable)")
    args = parser.parse_args()
    if not args.nom:
        parser.error("indique au moins ton nom : --nom Brunet --nom Léo")
    source = args.page.read_text(encoding="utf-8", errors="replace")
    result = anonymize(source, args.nom)
    target = args.page.with_name(args.page.stem + ".anon.html")
    target.write_text(result, encoding="utf-8")
    print(f"Écrit : {target}")
    warnings = leftovers(result, args.nom)
    if warnings:
        print("À vérifier ou masquer à la main avant d'envoyer :")
        for warning in warnings:
            print("  -", warning)
        return 1
    print("Rien de suspect détecté. Ouvre quand même le fichier et relis-le avant de l'envoyer.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
