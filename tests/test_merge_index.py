import json
import os
import shutil
from pathlib import Path
import subprocess
import tempfile
import unittest

import merge_index


class MergeGuardTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.old = Path.cwd()
        os.chdir(self.root)
        self.addCleanup(os.chdir, self.old)
        self.git('init', '-q')
        self.git('config', 'user.email', 'test@example.invalid')
        self.git('config', 'user.name', 'Test')
        self.git('config', 'commit.gpgsign', 'false')
        self.git('config', 'core.hooksPath', '/dev/null')
        self.title, self.build = '1234abcd', 'a' * 64
        self.path = Path('docs/v1/index') / self.title / (self.build + '.json')
        self.write('builds.json', [{'title_id': self.title, 'build': self.build}])
        self.write('docs/catalogue.json', [])
        self.base = self.commit()

    def git(self, *args):
        return subprocess.check_output(['git', *args], stderr=subprocess.DEVNULL).decode().strip()

    def write(self, path, value):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value, indent=2) + '\n')

    def proposal(self, keys=('1' * 32,)):
        self.write(self.path, {'version': 1, 'title_id': self.title, 'build': self.build, 'keys': list(keys)})
        self.write('docs/catalogue.json', [{'title_id': self.title, 'build': self.build, 'key_count': len(keys)}])

    def commit(self):
        self.git('add', '-A')
        self.git('commit', '-qm', 'test')
        return self.git('rev-parse', 'HEAD')

    def test_valid_addition_and_extension(self):
        self.proposal()
        first = self.commit()
        merge_index.validate(self.base, first)
        self.proposal(('1' * 32, '2' * 32))
        merge_index.validate(first, self.commit())

    def test_rejects_code_mode_malformed_and_unknown(self):
        for case in ('code', 'mode', 'malformed', 'unknown', 'summary'):
            with self.subTest(case=case):
                self.git('reset', '--hard', self.base)
                self.git('clean', '-fd')
                self.proposal()
                if case == 'code':
                    Path('evil.py').write_text('pass')
                elif case == 'mode':
                    self.path.chmod(0o755)
                elif case == 'malformed':
                    self.path.write_text('{')
                elif case == 'unknown':
                    self.path.unlink()
                    build, path = self.build, self.path
                    self.build = 'b' * 64
                    self.path = Path('docs/v1/index') / self.title / (self.build + '.json')
                    self.proposal()
                    self.build, self.path = build, path
                else:
                    self.write('docs/catalogue.json', [])
                head = self.commit()
                with self.assertRaises((ValueError, KeyError)):
                    merge_index.validate(self.base, head)

    @unittest.skipUnless(shutil.which("ssh-keygen"), "OpenSSH required")
    def test_attestation_requires_observed_delta_and_exact_revision(self):
        self.proposal()
        head = self.commit()
        pair, keys = merge_index.validate(self.base, head)
        certificate = self.root / "confirmed.json"
        certificate.write_bytes(self.path.read_bytes())
        identity = self.root / "verifier"
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(identity)], check=True)
        allowed = self.root / "allowed"
        allowed.write_text(merge_index.SIGNER + " " + identity.with_suffix(".pub").read_text())
        receipt = merge_index.attestation("123", self.base, head, pair, keys)
        signature = merge_index.sign(receipt, certificate, pair, keys, identity)
        merge_index.verify(receipt, signature, allowed)
        with self.assertRaises(subprocess.CalledProcessError):
            other = merge_index.attestation("124", self.base, head, pair, keys)
            merge_index.verify(other, signature, allowed)
        with self.assertRaises(ValueError):
            merge_index.sign(receipt, certificate, pair, {"2" * 32}, identity)

    def test_rejects_multiple_commits(self):
        self.proposal()
        self.commit()
        self.proposal(("1" * 32, "2" * 32))
        with self.assertRaises(ValueError):
            merge_index.validate(self.base, self.commit())

    def test_rejects_deletion_and_non_ancestor(self):
        self.proposal()
        first = self.commit()
        self.proposal(('2' * 32,))
        second = self.commit()
        with self.assertRaises(ValueError):
            merge_index.validate(first, second)
        with self.assertRaises(ValueError):
            merge_index.validate(second, first)
        with self.assertRaises(ValueError):
            merge_index.validate(first.upper(), second)


if __name__ == '__main__':
    unittest.main()
