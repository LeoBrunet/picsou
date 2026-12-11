"""Compare le contenu de deux images Docker, fichier par fichier, sans les exécuter."""
import hashlib
import subprocess
import sys
import tarfile

# Écrits à chaque construction : ils diffèrent toujours et ne s'exécutent pas.
NOISE = (".pyc", ".log", "ld.so.cache", "/aux-cache")
NOISE_DIRS = ("var/log/", "var/cache/", "var/lib/dpkg/", "var/lib/apt/", "tmp/", "dev/", "proc/", "sys/")
GROUPS = [
    ("Code de Picsou", ("app/", "opt/sidecar-base/")),
    ("Bibliothèques Python", ("usr/local/lib/python",)),
    ("Navigateur", ("opt/playwright-browsers/", "opt/camoufox-cache/")),
    ("Système", ("",)),
]


def files(image):
    container = subprocess.check_output(["docker", "create", "--network", "none", image], text=True).strip()
    found = {}
    try:
        export = subprocess.Popen(["docker", "export", container], stdout=subprocess.PIPE)
        with tarfile.open(fileobj=export.stdout, mode="r|") as archive:
            for item in archive:
                name = item.name[2:] if item.name.startswith("./") else item.name
                if name.endswith(NOISE) or name.startswith(NOISE_DIRS):
                    continue
                if item.issym() or item.islnk():
                    found[name] = "lien " + item.linkname
                elif item.isfile():
                    digest = hashlib.sha256()
                    stream = archive.extractfile(item)
                    while chunk := stream.read(1 << 20):
                        digest.update(chunk)
                    found[name] = digest.hexdigest()
        if export.wait() != 0:
            raise SystemExit("docker export a échoué")
    finally:
        subprocess.run(["docker", "rm", container], stdout=subprocess.DEVNULL, check=False)
    return found


def group_of(name):
    return next(title for title, prefixes in GROUPS if name.startswith(prefixes))


def main(published, local):
    theirs, ours = files(published), files(local)
    differing = {}
    for name in sorted(theirs.keys() | ours.keys()):
        if theirs.get(name) != ours.get(name):
            kind = "absent ici" if name not in ours else "absent de la publiée" if name not in theirs else "différent"
            differing.setdefault(group_of(name), []).append(f"{name} ({kind})")
    for title, _ in GROUPS:
        items = differing.get(title, [])
        total = sum(group_of(n) == title for n in theirs)
        print(f"{'IDENTIQUE' if not items else 'DIFFERENT':10} {title} : {total} fichiers" + (f", {len(items)} écarts" if items else ""))
        for item in items[:8]:
            print("             ", item)
    return 1 if "Code de Picsou" in differing else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2]))
