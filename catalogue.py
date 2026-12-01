#!/usr/bin/env python3
"""Check or merge a VKtory v1 index for the exact executable build."""
import argparse
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent
PUBLIC = ROOT / "docs" / "v1" / "index"
CATALOGUE = ROOT / "docs" / "catalogue.json"
LIMIT = 2 * 1024 * 1024
MAX_KEYS = 50_000


def unique_pairs(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("champ JSON dupliqué")
        result[key] = value
    return result


def read_json(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"{path.name} doit être un fichier ordinaire")
    with path.open("rb") as stream:
        raw = stream.read(LIMIT + 1)
    if len(raw) > LIMIT:
        raise ValueError("fichier supérieur à 2 Mio")
    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique_pairs)


def hex_string(value, length):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{%d}" % length, value)


def identity(obj):
    title, build = obj["title_id"], obj["build"]
    if not hex_string(title, 8) or title == "00000000" or not hex_string(build, 64):
        raise ValueError("identifiant de jeu ou empreinte BLAKE3 invalide")
    return title, build


def allowed_builds():
    entries = read_json(ROOT / "builds.json")
    if not isinstance(entries, list):
        raise ValueError("registre des versions invalide")
    allowed = set()
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != {"title_id", "build"}:
            raise ValueError("entrée de registre invalide")
        pair = identity(entry)
        if pair in allowed:
            raise ValueError("version dupliquée dans le registre")
        allowed.add(pair)
    return allowed


def manifest(path):
    obj = read_json(path)
    if not isinstance(obj, dict) or set(obj) != {"version", "title_id", "build", "keys"}:
        raise ValueError(f"{path.name} comporte des champs invalides")
    if type(obj["version"]) is not int or obj["version"] != 1:
        raise ValueError("version de manifeste invalide")
    pair = identity(obj)
    keys = obj["keys"]
    if (not isinstance(keys, list) or not 1 <= len(keys) <= MAX_KEYS
            or not all(hex_string(key, 32) for key in keys) or keys != sorted(set(keys))):
        raise ValueError("liste de clés invalide")
    return pair, set(keys)


def build_catalogue(allowed):
    entries = []
    if any(path.is_symlink() for path in (PUBLIC.parent.parent, PUBLIC.parent, PUBLIC)):
        raise ValueError("racine de publication invalide")
    if PUBLIC.exists():
        for directory in sorted(PUBLIC.iterdir()):
            if directory.is_symlink() or not directory.is_dir() or not hex_string(directory.name, 8):
                raise ValueError("répertoire de titre invalide")
            for path in sorted(directory.iterdir()):
                pair, keys = manifest(path)
                if pair not in allowed or pair != (directory.name, path.stem) or path.suffix != ".json":
                    raise ValueError("version hors registre ou chemin incompatible")
                entries.append({"title_id": pair[0], "build": pair[1], "key_count": len(keys)})
    return json.dumps(entries, indent=2) + "\n"


def merge(path, allowed):
    pair, keys = manifest(path)
    if pair not in allowed:
        raise ValueError("version hors registre")
    if CATALOGUE.is_symlink():
        raise ValueError("sommaire de publication invalide")
    title, build = pair
    output = PUBLIC / title / f"{build}.json"
    # Check every public path before following the target directory or reading an existing entry.
    build_catalogue(allowed)
    if output.exists():
        _, previous = manifest(output)
        keys |= previous
    if len(keys) > MAX_KEYS:
        raise ValueError("le total dépasserait 50 000 clés pour cette version")
    output.parent.mkdir(parents=True, exist_ok=True)
    data = {"version": 1, "title_id": title, "build": build, "keys": sorted(keys)}
    output.write_text(json.dumps(data, separators=(",", ":")) + "\n", encoding="utf-8")
    CATALOGUE.write_text(build_catalogue(allowed), encoding="utf-8")
    print(f"{output.relative_to(ROOT)} · {len(keys)} clés")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("check")
    merge_args = sub.add_parser("merge")
    merge_args.add_argument("export", type=Path)
    args = parser.parse_args()
    try:
        allowed = allowed_builds()
        if args.command == "merge":
            merge(args.export, allowed)
        else:
            actual = build_catalogue(allowed)
            if CATALOGUE.is_symlink() or CATALOGUE.read_text(encoding="utf-8") != actual:
                raise ValueError("docs/catalogue.json ne correspond pas aux index publiés")
            print("Catalogue VKtory valide.")
    except (OSError, ValueError, RecursionError) as error:
        print(f"Catalogue invalide. {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
