#!/usr/bin/env python3
"""Check or merge a VKtory v1 index for the exact executable build."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys
from urllib.error import URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

ROOT = Path(__file__).resolve().parent
PUBLIC = ROOT / "docs" / "v1" / "index"
CATALOGUE = ROOT / "docs" / "catalogue.json"
LIMIT = 2 * 1024 * 1024
MAX_KEYS = 50_000
ISSUE_MAX_KEYS = 1_750
ISSUE_LIMIT = 256 * 1024
ISSUE_TIMEOUT = 10
ISSUE_URL = "https://api.github.com/repos/firefloc/vktory-shader-index/issues/{}"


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


def validate_manifest(obj):
    if not isinstance(obj, dict) or set(obj) != {"version", "title_id", "build", "keys"}:
        raise ValueError("le manifeste comporte des champs invalides")
    if type(obj["version"]) is not int or obj["version"] != 1:
        raise ValueError("version de manifeste invalide")
    pair = identity(obj)
    keys = obj["keys"]
    if (not isinstance(keys, list) or not 1 <= len(keys) <= MAX_KEYS
            or not all(hex_string(key, 32) for key in keys) or keys != sorted(set(keys))):
        raise ValueError("liste de clés invalide")
    return pair, set(keys)


def manifest(path):
    return validate_manifest(read_json(path))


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
    merge_keys(pair, keys, allowed)


def merge_keys(pair, keys, allowed):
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



class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def fetch_issue(number):
    request = Request(ISSUE_URL.format(number), headers={
        "Accept": "application/vnd.github+json", "User-Agent": "vktory-shader-index",
    })
    try:
        with build_opener(NoRedirect).open(request, timeout=ISSUE_TIMEOUT) as response:
            raw = response.read(ISSUE_LIMIT + 1)
        if len(raw) > ISSUE_LIMIT:
            raise ValueError("réponse GitHub trop volumineuse")
        return json.loads(raw.decode("utf-8"), object_pairs_hook=unique_pairs)
    except (URLError, OSError, UnicodeError, json.JSONDecodeError, RecursionError):
        raise ValueError("lecture de l’issue GitHub impossible") from None


def issue_payload(number, expected_sha256):
    if not isinstance(number, int) or isinstance(number, bool) or number <= 0:
        raise ValueError("numéro d’issue invalide")
    if not hex_string(expected_sha256, 64):
        raise ValueError("empreinte SHA-256 relue invalide")
    issue = fetch_issue(number)
    if (not isinstance(issue, dict) or issue.get("state") != "open"
            or "pull_request" in issue):
        raise ValueError("issue ouverte requise")
    title, body = issue.get("title"), issue.get("body")
    match = re.fullmatch(r"VKtory shader index: ([0-9a-f]{64})", title) if isinstance(title, str) else None
    if not match or not isinstance(body, str) or not body.startswith("```json\n"):
        raise ValueError("titre ou corps d’issue invalide")
    if body.endswith("```\n"):
        payload = body[8:-4]
    elif body.endswith("```"):
        payload = body[8:-3]
    else:
        raise ValueError("corps d’issue invalide")
    try:
        raw = payload.encode("utf-8")
        obj = json.loads(payload, object_pairs_hook=unique_pairs)
        pair, keys = validate_manifest(obj)
        canonical = json.dumps({"version": 1, "title_id": pair[0], "build": pair[1],
                                "keys": sorted(keys)}, separators=(",", ":")) + "\n"
        if payload != canonical or len(keys) > ISSUE_MAX_KEYS:
            raise ValueError("manifeste d’issue invalide")
        if hashlib.sha256(raw).hexdigest() != match.group(1) or match.group(1) != expected_sha256:
            raise ValueError("empreinte d’issue invalide")
    except (UnicodeError, json.JSONDecodeError, RecursionError):
        raise ValueError("manifeste d’issue invalide") from None
    return raw, pair, keys


def merge_issue(number, expected_sha256, allowed):
    _, pair, keys = issue_payload(number, expected_sha256)
    merge_keys(pair, keys, allowed)


def candidate_issue(number, expected_sha256, output):
    if not output.is_absolute():
        raise ValueError("chemin de sortie absolu requis")
    root = ROOT.resolve()
    lexical = Path(os.path.abspath(output))
    if lexical.is_relative_to(root) or output.resolve().is_relative_to(root):
        raise ValueError("sortie dans le dépôt interdite")
    raw, _, _ = issue_payload(number, expected_sha256)
    with output.open("xb") as stream:
        stream.write(raw)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("check")
    merge_args = sub.add_parser("merge")
    merge_args.add_argument("export", type=Path)
    issue_args = sub.add_parser("merge-issue")
    issue_args.add_argument("number", type=int)
    issue_args.add_argument("--sha256", required=True, help="empreinte SHA-256 relue")
    candidate_args = sub.add_parser("candidate-issue")
    candidate_args.add_argument("number", type=int)
    candidate_args.add_argument("--sha256", required=True)
    candidate_args.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == "candidate-issue":
            candidate_issue(args.number, args.sha256, args.output)
            return 0
        allowed = allowed_builds()
        if args.command == "merge":
            merge(args.export, allowed)
        elif args.command == "merge-issue":
            merge_issue(args.number, args.sha256, allowed)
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
