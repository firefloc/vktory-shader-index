import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import catalogue


class CatalogueTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.public = self.root / "docs" / "v1" / "index"
        self.summary = self.root / "docs" / "catalogue.json"
        locations = patch.multiple(catalogue, ROOT=self.root, PUBLIC=self.public, CATALOGUE=self.summary)
        locations.start()
        self.addCleanup(locations.stop)
        self.title = "1234abcd"
        self.build = "a" * 64
        self.allowed = {(self.title, self.build)}
        self.export = self.root / "export.json"

    def write_export(self, keys, **fields):
        data = {"version": 1, "title_id": self.title, "build": self.build, "keys": keys}
        self.export.write_text(json.dumps({**data, **fields}), encoding="utf-8")

    def test_merge_is_cumulative_and_deduplicated(self):
        self.write_export(["1" * 32, "2" * 32])
        catalogue.merge(self.export, self.allowed)
        self.write_export(["2" * 32, "3" * 32])
        catalogue.merge(self.export, self.allowed)
        pair, keys = catalogue.manifest(self.public / self.title / f"{self.build}.json")
        self.assertEqual(pair, (self.title, self.build))
        self.assertEqual(keys, {digit * 32 for digit in "123"})
        self.assertEqual(json.loads(self.summary.read_text()), [
            {"title_id": self.title, "build": self.build, "key_count": 3},
        ])

    def test_invalid_export_cannot_publish(self):
        for keys, fields in [
            (["1" * 32], {"unexpected": True}),
            (["1" * 32], {"version": True}),
            (["1" * 32], {"build": "b" * 64}),
            (["1" * 32], {"title_id": "00000000"}),
            (["1" * 32] * 2, {}),
            (["2" * 32, "1" * 32], {}),
            (["1" * 31 + "Z"], {}),
        ]:
            with self.subTest(keys=keys, fields=fields):
                self.write_export(keys, **fields)
                with self.assertRaises(ValueError):
                    catalogue.merge(self.export, self.allowed)
                self.assertFalse(self.public.exists())

    def test_payload_and_duplicate_json_fields_are_rejected(self):
        self.export.write_bytes(b" " * (catalogue.LIMIT + 1))
        with self.assertRaises(ValueError):
            catalogue.manifest(self.export)
        self.export.write_text('{"version":1,"version":1}', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "dupliqué"):
            catalogue.manifest(self.export)

    def test_rejects_mismatched_paths_and_links(self):
        self.write_export(["1" * 32])
        folder = self.public / self.title
        folder.mkdir(parents=True)
        wrong = folder / ("b" * 64 + ".json")
        wrong.write_bytes(self.export.read_bytes())
        with self.assertRaisesRegex(ValueError, "chemin incompatible"):
            catalogue.build_catalogue(self.allowed)
        wrong.unlink()
        (folder / f"{self.build}.json").symlink_to(self.export)
        with self.assertRaisesRegex(ValueError, "fichier ordinaire"):
            catalogue.merge(self.export, self.allowed)

    def issue(self, **fields):
        data = {"version": 1, "title_id": self.title, "build": self.build, "keys": ["1" * 32]}
        data.update(fields)
        payload = json.dumps(data, separators=(",", ":")) + "\n"
        return {"state": "open", "title": "VKtory shader index: " + hashlib.sha256(payload.encode()).hexdigest(),
                "body": "```json\n" + payload + "```\n"}

    def test_candidate_export_is_exclusive_and_outside_checkout(self):
        issue = self.issue()
        with tempfile.TemporaryDirectory() as external:
            output = Path(external) / "candidate.json"
            with patch.object(catalogue, "fetch_issue", return_value=issue):
                with self.assertRaises(ValueError):
                    catalogue.candidate_issue(7, "0" * 64, output)
                self.assertFalse(output.exists())
                catalogue.candidate_issue(7, issue["title"][-64:], output)
                self.assertEqual(output.read_text(), issue["body"][8:-4])
                with self.assertRaises(FileExistsError):
                    catalogue.candidate_issue(7, issue["title"][-64:], output)
                with self.assertRaises(ValueError):
                    catalogue.candidate_issue(7, issue["title"][-64:], self.root / "candidate.json")
                link = Path(external) / "checkout"
                link.symlink_to(self.root, target_is_directory=True)
                with self.assertRaises(ValueError):
                    catalogue.candidate_issue(7, issue["title"][-64:], link / "candidate.json")
        self.assertFalse(self.public.exists())
        self.assertFalse(self.summary.exists())

    def test_merge_reviewed_issue(self):
        issue = self.issue()
        with patch.object(catalogue, "fetch_issue", return_value=issue):
            catalogue.merge_issue(7, issue["title"][-64:], self.allowed)
        self.assertEqual(catalogue.manifest(self.public / self.title / f"{self.build}.json")[1], {"1" * 32})

    def test_edited_issue_cannot_replace_reviewed_payload(self):
        reviewed = self.issue()
        edited = self.issue(keys=["2" * 32])
        with patch.object(catalogue, "fetch_issue", return_value=edited):
            with self.assertRaisesRegex(ValueError, "empreinte"):
                catalogue.merge_issue(7, reviewed["title"][-64:], self.allowed)
        self.assertFalse(self.public.exists())

    def test_reviewed_digest_must_be_lowercase_sha256(self):
        with patch.object(catalogue, "fetch_issue") as fetch:
            for digest in ("A" * 64, "a" * 63, "g" * 64):
                with self.subTest(digest=digest), self.assertRaises(ValueError):
                    catalogue.merge_issue(7, digest, self.allowed)
            fetch.assert_not_called()

    def test_issue_rejections_do_not_write(self):
        good = self.issue()
        cases = [
            {**good, "title": "VKtory shader index: " + "0" * 64},
            {**good, "body": good["body"] + "extra"},
            self.issue(build="b" * 64),
            {**good, "state": "closed"},
            {**good, "pull_request": {}},
            self.issue(keys=[f"{n:032x}" for n in range(1751)]),
            self.issue(keys=["1" * 32, "1" * 32]),
        ]
        for issue in cases:
            with self.subTest(case=cases.index(issue)):
                with patch.object(catalogue, "fetch_issue", return_value=issue):
                    with self.assertRaises(ValueError):
                        catalogue.merge_issue(7, issue["title"][-64:], self.allowed)
                self.assertFalse(self.public.exists())

    def test_issue_rejects_noncanonical_json_and_duplicate_fields(self):
        for payload in ['{"version":1,"version":1}\n',
                        json.dumps({"keys": ["1" * 32], "build": self.build,
                                    "title_id": self.title, "version": 1}, separators=(",", ":")) + "\n"]:
            issue = {"state": "open", "title": "VKtory shader index: " + hashlib.sha256(payload.encode()).hexdigest(),
                     "body": "```json\n" + payload + "```"}
            with patch.object(catalogue, "fetch_issue", return_value=issue):
                with self.assertRaises(ValueError):
                    catalogue.merge_issue(7, issue["title"][-64:], self.allowed)

    def test_empty_catalogue(self):
        self.assertEqual(catalogue.build_catalogue(set()), "[]\n")
