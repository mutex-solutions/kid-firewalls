"""Environment precedence and loopback guardrails."""
import os
import unittest
from unittest.mock import patch

import console
import settings


class SettingsTests(unittest.TestCase):
    def test_default_config(self):
        self.assertEqual(settings.port('admin_port', {}), 18745)
        self.assertEqual(settings.port('device_port', {}), 18744)
        self.assertIsNone(settings.db_path({}))

    def test_invalid_overrides(self):
        for value in ('-1', '65536', '1.0', '0:80', 'all', ' 8080'):
            with self.assertRaises(ValueError):
                settings.port('admin_port', {'KIDFW_ADMIN_PORT': value})
        with self.assertRaises(ValueError):
            settings.db_path({'KIDFW_DB': 'state.db'})

    def test_explicit_flags_win(self):
        with patch.dict(os.environ, {'KIDFW_ADMIN_PORT': '23455', 'KIDFW_DB': '/example/demo.sqlite'}):
            self.assertEqual(console.parse_args([]).admin_port, 23455)
            self.assertEqual(console.parse_args([]).db, '/example/demo.sqlite')
            config = console.parse_args(['--admin-port', '0', '--db', 'other.sqlite'])
            self.assertEqual(config.admin_port, 0)
            self.assertEqual(config.db, 'other.sqlite')

    def test_isolated_listeners(self):
        a, b, c = console.make_servers()
        try:
            self.assertEqual(a.server_address[0], '127.0.0.1')
            self.assertEqual(b.server_address[0], '127.0.0.1')
            self.assertNotEqual(a.server_port, b.server_port)
        finally:
            a.server_close()
            b.server_close()
            c.close()
