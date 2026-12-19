import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from ch_esr_validation_claim_audit.audit import audit, claims, evidence, prose

class AuditTests(unittest.TestCase):
    def test_claims(self):
        for subject in ('Swiss ESR', 'Switzerland ESR', 'CH ESR', 'ISR validation', 'QR-reference number'):
            self.assertEqual(claims('We validate ' + subject), (True, False))
            self.assertEqual(claims('We do not check ' + subject), (False, True))
        self.assertEqual(claims(prose('```\nvalidate CH ESR\n```\n~~~\ncheck ISR\n~~~')), (False, False))
        self.assertEqual(claims('We validate reference number'), (False, False))

    def test_evidence(self):
        for source in ('import stdnum.ch.esr\nstdnum.ch.esr.validate(x)', 'import stdnum.ch.esr as c\nc.is_valid(x)', 'from stdnum.ch import esr as c\nc.validate(x)', 'from stdnum.ch.esr import validate as v\nv(x)', 'validate_ch_esr(x)', 'is_valid_ch_esr(x)', 'check_ch_esr(x)', 'verify_ch_esr(x)', 'validate_swiss_esr(x)', 'validate_esr(x)'):
            self.assertTrue(evidence(source), source)
        for source in ('from stdnum.ch.esr import validate\nvalidate = other\nvalidate(x)', 'from stdnum.ch import esr as c\nc = other\nc.validate(x)', 'import stdnum.ch.uid\nstdnum.ch.uid.validate(x)', 'import stdnum.ca.bn as c\nc.validate(x)', 'from stdnum.ch.uid import validate as validate_esr\nvalidate_esr(x)', 'broken !'):
            self.assertFalse(evidence(source), source)

    def test_findings_and_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'README.md').write_text('We validate Swiss ESR.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            (root / 'tests').mkdir()
            (root / 'tests/test_sample.py').write_text('from stdnum.ch.esr import validate\nvalidate(x)\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            cmd = [sys.executable, '-m', 'ch_esr_validation_claim_audit', 'audit', temp]
            env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
            def run(*args):
                return subprocess.run(cmd + list(args), env=env, text=True, capture_output=True)
            finding = 'documented-ch-esr-validation-claim-false'
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run('--fail-on', finding).returncode, 1)
            self.assertEqual(run('--ignore', finding).returncode, 0)
            self.assertEqual(json.loads(run('--json', '--verbose').stdout)['findings'][0]['id'], finding)
            (root / 'README.md').write_text('It does not validate Swiss ESR.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            (root / 'app.py').write_text('from stdnum.ch.esr import is_valid\nis_valid(x)\n')
            self.assertEqual(audit(root)['findings'][0]['id'], 'documented-no-ch-esr-validation-claim-false')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            self.assertEqual(run('--bad').returncode, 1)
            self.assertEqual(subprocess.run([sys.executable, '-m', 'ch_esr_validation_claim_audit', 'audit', str(root / 'missing')], env=env, capture_output=True).returncode, 1)

    def test_self_audit_and_version(self):
        self.assertFalse(audit(ROOT)['findings'])
        self.assertEqual(claims(prose((ROOT / 'README.md').read_text())), (False, False))
        env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
        result = subprocess.run([sys.executable, '-m', 'ch_esr_validation_claim_audit', '--version'], env=env, text=True, capture_output=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, '0.1.0'))

@unittest.skipUnless(importlib.util.find_spec('stdnum'), 'python-stdnum not installed')
class LiveFacts(unittest.TestCase):
    def test_interface(self):
        from stdnum.ch import esr as m
        for name in ('validate', 'is_valid', 'compact', 'format', 'calc_check_digit'):
            self.assertTrue(callable(getattr(m, name)))
        for name in ('calc_check_digits', 'checksum', 'info', 'split', 'mask'):
            self.assertFalse(hasattr(m, name))

    def test_valid_compact_and_format(self):
        from stdnum.ch import esr as m
        full = '210000000003139471430009017'
        printed = '21 00000 00003 13947 14300 09017'
        for value, expected in ((printed, full), (full, full), ('18 78583', '1878583'), ('１８７８５８３', '1878583')):
            self.assertEqual(m.validate(value), expected)
            self.assertTrue(m.is_valid(value))
        for value, expected in (('000123', '123'), ('000', ''), (' 000 123 ', '123'), ('abc', 'abc'), ('', ''), ('12-3', '12-3'), ('12.3', '12.3'), ('12/3', '12/3')):
            self.assertEqual(m.compact(value), expected)
        for value, expected in (('21000000000313947143000901', '7'), ('187858', '3'), ('', '0'), ('123', '6')):
            self.assertEqual(m.calc_check_digit(value), expected)
        self.assertEqual(m.format('18 78583'), '00 00000 00000 00000 00018 78583')
        self.assertEqual(m.format(full), printed)
        self.assertEqual(m.format(''), '00 00000 00000 00000 00000 00000')
        self.assertEqual(m.format('0'), m.format(''))

    def test_errors(self):
        from stdnum.ch import esr as m
        from stdnum.exceptions import InvalidFormat, InvalidLength, InvalidChecksum
        for exc, values in ((InvalidChecksum, ('210000000003139471430009016', '1')), (InvalidFormat, ('', '0', '00', '0' * 27, 'abc', '21-00000-00003', '21.00000', '1878583x')), (InvalidLength, ('2100000000031394714300090170',))):
            for value in values:
                with self.subTest(value=value):
                    with self.assertRaises(exc):
                        m.validate(value)
                    self.assertFalse(m.is_valid(value))
