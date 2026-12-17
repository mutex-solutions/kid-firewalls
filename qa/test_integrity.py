"""State invariants with a synthetic fixed clock, no services or device I/O."""
import copy
import json
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
from coordinator import Coordinator, CoordinatorError, reference


class IntegrityTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / 'state.sqlite'
        self.base = reference.load_policy(ROOT / 'shared/contract/family-policy.json')
        self.now = datetime(2026, 12, 18, 15, 30, tzinfo=timezone.utc)
        self.c = self.open()
        self.addCleanup(lambda: self.c.close())

    def open(self):
        return Coordinator(self.base, db_path=self.path, wall_clock=lambda: self.now)

    def restart(self):
        self.c.close()
        self.c = self.open()

    def pair(self, label):
        platform = 'ios' if label.startswith('i') else 'android'
        code = self.c.invite(label, platform)['code']
        return self.c.pair(code, platform)['token']

    def test_restore_preserves_binding_and_survives_reopen(self):
        a, b = self.pair('Pixel 3'), self.pair('iPad Air')
        self.c.bulk_assign(['Pixel 3'], 'study', self.c.manage()['version'])
        self.c.request(a, 'facebook', 15)
        before = self.c.manage()
        cfg = self.c.export_config()
        cfg['profiles'][1]['policy']['services']['youtube'] = 'block'
        state = self.c.restore_config(cfg, before['version'])
        self.assertEqual(before['requests'], state['requests'])
        self.assertEqual(before['effective']['iPad Air'], state['effective']['iPad Air'])
        self.restart()
        self.assertEqual(state, self.c.manage())
        self.assertEqual(self.c.sync(a)['policy']['services']['youtube'], 'block')
        self.assertEqual(self.c.sync(b)['policy']['services']['youtube'], 'limit')
        self.assertEqual(self.c.request_status(a)['requests'][0]['status'], 'pending')
        self.assertEqual(self.c.request_status(b)['requests'], [])

    def test_restore_validation_and_storage_failure_are_atomic(self):
        self.pair('Pixel 6')
        cfg = self.c.export_config()
        before = self.c.manage()
        cfg['profiles'][0]['policy']['services']['facebook'] = 'block'
        bad = copy.deepcopy(cfg)
        bad['profiles'][-1]['schedule']['holidays'] = ['2026-02-30']
        with self.assertRaises(CoordinatorError):
            self.c.restore_config(bad, before['version'])
        self.assertEqual(self.c.manage(), before)
        with patch.object(self.c._store, 'save', side_effect=OSError('synthetic write failure')):
            with self.assertRaises(CoordinatorError):
                self.c.restore_config(cfg, before['version'])
        self.assertEqual(self.c.manage(), before)
        self.restart()
        self.assertEqual(self.c.manage(), before)

    def test_one_batch_wins_one_revision(self):
        labels = ['Pixel 3', 'iPhone 16', 'Pixel 6']
        for label in labels:
            self.pair(label)
        version = self.c.manage()['version']
        gate = threading.Barrier(2)

        def write(pid):
            gate.wait(timeout=5)
            try:
                self.c.bulk_assign(labels, pid, version)
                return 200
            except CoordinatorError as err:
                return err.status

        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(write, ['study', 'weekend'])), [200, 409])
        state = self.c.manage()
        self.assertEqual(state['version'], version + 1)
        self.assertEqual({d['targetRevision'] for d in state['devices']}, {version + 1})
        self.assertEqual(len({d['profileId'] for d in state['devices']}), 1)

    def test_previous_requests_never_follow_a_repaired_label(self):
        label = 'Pixel 3'
        for decision in ['approve', 'deny']:
            token = self.pair(label)
            self.assertFalse(self.c.request_status(token)['requests'])
            self.c.request(token, 'facebook', 1)
            state = self.c.manage()
            self.c.decide_request(state['requests'][0]['id'], decision, state['version'])
            self.restart()
            self.assertEqual(len(self.c.request_status(token)['requests']), 1)
            self.now += timedelta(seconds=61)
            self.assertEqual(self.c.request_status(token)['exceptions'], [])
            self.c.revoke(label)
            self.restart()
        self.assertEqual(len(self.c.manage()['requests']), 2)
        self.assertFalse(self.c.request_status(self.pair(label))['requests'])

    def test_maximum_valid_configuration_roundtrip(self):
        cfg = self.c.export_config()
        for i in range(1, 10):
            item = copy.deepcopy(cfg['profiles'][0])
            item.update(id='custom-' + str(i), name='Class ' + str(i))
            cfg['profiles'].append(item)
        for item in cfg['profiles']:
            item['schedule'] = {
                'holidays': [(self.now + timedelta(days=i)).date().isoformat() for i in range(60)],
                'windows': [dict(days=list(range(1, 8)), kind='holiday', service='instagram',
                                 start='10:%02d' % i, end='11:00', rule='block') for i in range(32)]
            }
        self.assertGreater(len(json.dumps(cfg)), 16384)
        self.c.restore_config(cfg, self.c.manage()['version'])
        self.restart()
        self.assertEqual(self.c.export_config(), cfg)
