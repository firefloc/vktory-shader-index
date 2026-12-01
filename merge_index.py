#!/usr/bin/env python3
"""Validate and attest a catalogue-only commit using local Git objects."""
import argparse
import base64
import binascii
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import NamedTemporaryFile

import catalogue

SHA = re.compile(r"[0-9a-f]{40}\Z")
PATH = re.compile(rb"docs/v1/index/([0-9a-f]{8})/([0-9a-f]{64})\.json\Z")
SUMMARY = b"docs/catalogue.json"
REPOSITORY = "firefloc/vktory-shader-index"
NAMESPACE = "shader-index-v1@vktory"
SIGNER = "vktory-index-verifier"


def git(*args):
    result = subprocess.run(["git", *args], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=False)
    if result.returncode:
        raise ValueError("objet ou commande Git invalide")
    return result.stdout


def tree(commit, prefix):
    raw = git("ls-tree", "-r", "-z", "--full-tree", commit, "--", prefix)
    entries = {}
    for record in raw.split(b"\0"):
        if not record:
            continue
        metadata, path = record.split(b"\t", 1)
        mode, kind, oid = metadata.split(b" ")
        entries[path] = (mode, kind, oid)
    return entries


def blob(entry):
    if entry[0:2] != (b"100644", b"blob"):
        raise ValueError("mode de fichier interdit")
    oid = entry[2].decode("ascii")
    size = int(git("cat-file", "-s", oid))
    if size > catalogue.LIMIT:
        raise ValueError("objet trop volumineux")
    raw = git("cat-file", "blob", oid)
    if len(raw) != size:
        raise ValueError("taille d’objet incohérente")
    return raw


def parse(raw):
    return json.loads(raw.decode("utf-8"), object_pairs_hook=catalogue.unique_pairs)


def validate(base, head):
    if not SHA.fullmatch(base) or not SHA.fullmatch(head):
        raise ValueError("SHA de commit invalide")
    for sha in (base, head):
        if git("cat-file", "-t", sha).strip() != b"commit":
            raise ValueError("commit requis")
    if git("rev-list", "--parents", "--max-count=1", head).split() != [head.encode(), base.encode()]:
        raise ValueError("un seul commit directement au-dessus de la base est requis")
    changes = git("diff", "--no-renames", "--name-status", "-z", base, head, "--").split(b"\0")
    if changes[-1] != b"" or len(changes) != 5:
        raise ValueError("deux fichiers modifiés sont requis")
    changes = dict(zip(changes[1::2], changes[0::2]))
    paths = [path for path in changes if path != SUMMARY]
    if len(changes) != 2 or changes.get(SUMMARY) != b"M" or len(paths) != 1:
        raise ValueError("modifications hors catalogue")
    path = paths[0]
    match = PATH.fullmatch(path)
    if not match or match[1] == b"00000000" or changes[path] not in (b"A", b"M"):
        raise ValueError("chemin ou modification d’index interdit")
    before = tree(base, "docs/v1/index/")
    after = tree(head, "docs/v1/index/")
    base_summary = tree(base, "docs/catalogue.json")
    head_summary = tree(head, "docs/catalogue.json")
    blob(base_summary[SUMMARY])
    proposed_summary = blob(head_summary[SUMMARY])
    registry = parse(blob(tree(base, "builds.json")[b"builds.json"]))
    if not isinstance(registry, list):
        raise ValueError("registre invalide")
    allowed = set()
    for entry in registry:
        if not isinstance(entry, dict) or set(entry) != {"title_id", "build"}:
            raise ValueError("registre invalide")
        pair = catalogue.identity(entry)
        if pair in allowed:
            raise ValueError("registre dupliqué")
        allowed.add(pair)
    entries = []
    old_keys = set()
    for item_path, entry in sorted(before.items()):
        item_match = PATH.fullmatch(item_path)
        if not item_match or item_match[1] == b"00000000":
            raise ValueError("chemin de base invalide")
        pair, keys = catalogue.validate_manifest(parse(blob(entry)))
        expected = tuple(part.decode("ascii") for part in item_match.groups())
        if pair != expected or pair not in allowed:
            raise ValueError("identité de base invalide")
        if item_path == path:
            old_keys = keys
        else:
            entries.append({"title_id": pair[0], "build": pair[1], "key_count": len(keys)})
    pair, keys = catalogue.validate_manifest(parse(blob(after[path])))
    expected = tuple(part.decode("ascii") for part in match.groups())
    if pair != expected or pair not in allowed or not old_keys < keys:
        raise ValueError("identité ou ajout de clés invalide")
    entries.append({"title_id": pair[0], "build": pair[1], "key_count": len(keys)})
    entries.sort(key=lambda item: (item["title_id"], item["build"]))
    if proposed_summary != (json.dumps(entries, indent=2) + "\n").encode():
        raise ValueError("sommaire incorrect")
    return pair, keys - old_keys


def attestation(pr, base, head, pair, keys):
    if not re.fullmatch(r"[1-9][0-9]{0,9}", pr):
        raise ValueError("numéro de PR invalide")
    digest = hashlib.sha256(json.dumps(sorted(keys), separators=(",", ":")).encode()).hexdigest()
    data = {"version": 1, "repository": REPOSITORY, "pull_request": int(pr),
            "base": base, "head": head, "title_id": pair[0], "build": pair[1], "delta_sha256": digest}
    return (json.dumps(data, separators=(",", ":"), sort_keys=True) + "\n").encode()


def sign(receipt, candidate, pair, keys, signing_key):
    verified_pair, verified_keys = catalogue.manifest(candidate)
    if verified_pair != pair or not keys <= verified_keys:
        raise ValueError("clés sans observation confirmée")
    result = subprocess.run(["ssh-keygen", "-Y", "sign", "-f", str(signing_key), "-n", NAMESPACE],
                            input=receipt, stdout=subprocess.PIPE, check=True)
    return base64.b64encode(result.stdout).decode("ascii")


def verify(receipt, signature, allowed_signers):
    if not allowed_signers.is_file():
        raise ValueError("aucun vérificateur de confiance inscrit")
    if len(signature) > 4096:
        raise ValueError("signature trop volumineuse")
    raw = base64.b64decode(signature, validate=True)
    with NamedTemporaryFile() as f:
        f.write(raw)
        f.flush()
        subprocess.run(["ssh-keygen", "-Y", "verify", "-f", str(allowed_signers), "-I", SIGNER,
                        "-n", NAMESPACE, "-s", f.name], input=receipt, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for name in ("sign", "verify"):
        command = commands.add_parser(name)
        command.add_argument("pr")
        command.add_argument("base")
        command.add_argument("head")
    commands.choices["sign"].add_argument("--confirmed", required=True, type=Path)
    commands.choices["sign"].add_argument("--signing-key", required=True, type=Path)
    commands.choices["verify"].add_argument("--signature", required=True)
    commands.choices["verify"].add_argument("--allowed-signers", required=True, type=Path)
    args = parser.parse_args()
    try:
        pair, keys = validate(args.base, args.head)
        receipt = attestation(args.pr, args.base, args.head, pair, keys)
        if args.action == "sign":
            print(sign(receipt, args.confirmed, pair, keys, args.signing_key))
        else:
            verify(receipt, args.signature, args.allowed_signers)
            print("Attestation et contrôle de fusion validés.")
    except (ValueError, KeyError, RecursionError, OSError, binascii.Error, subprocess.CalledProcessError) as error:
        # git() never includes data from a contributed file in an exception.
        print(f"Contrôle de fusion refusé. {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
