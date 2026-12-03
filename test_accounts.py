import argparse
import hashlib
import json
import os
import tempfile
import unittest
from unittest import mock

import config_server
import ql_lynk


class AccountTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.config = os.path.join(self.tmp.name, "config.json")
        self.env = mock.patch.dict(os.environ, {"LYNK_TOKEN_FILE": os.path.join(self.tmp.name, "state.json")}, clear=True)
        self.env.start()
        self.addCleanup(self.env.stop)
        self.args = argparse.Namespace(token=None, device_id=None)

    def test_legacy_migration_and_rotation(self):
        with open(self.config, "w", encoding="utf-8") as f:
            json.dump({"refresh_token": "old", "device_id": "device"}, f)
        with mock.patch.object(config_server, "CONFIG_FILE", self.config), mock.patch.object(ql_lynk, "CONFIG_FILE", self.config):
            cfg = config_server.read_config()
            self.assertEqual(cfg["accounts"][0]["refresh_token"], "old")
            config_server.write_config(cfg)
            self.assertTrue(ql_lynk.save_account_token("config", "old", "old", "new")[0])
            self.assertEqual(config_server.read_config()["accounts"][0]["refresh_token"], "new")

    def test_environment_rotation_stays_per_account(self):
        accounts = [{"refresh_token": "one", "device_id": "d1"}, {"refresh_token": "two", "device_id": "d2"}]
        os.environ["LYNK_ACCOUNTS"] = json.dumps(accounts)
        result, source = ql_lynk.resolve_accounts({}, self.args)
        self.assertEqual(source, "env")
        self.assertEqual([a["device_id"] for a in result], ["d1", "d2"])
        self.assertTrue(ql_lynk.save_account_token(source, "one", "one", "new-one")[0])
        self.assertTrue(ql_lynk.save_account_token(source, "two", "two", "new-two")[0])
        self.assertTrue(ql_lynk.save_account_token(source, "one", "new-one", "newer-one")[0])
        state = ql_lynk.load_token_state()
        self.assertEqual(state[hashlib.sha256(b"one").hexdigest()], "newer-one")
        self.assertEqual(state[hashlib.sha256(b"two").hexdigest()], "new-two")

    def test_failure_does_not_stop_other_accounts(self):
        os.environ["LYNK_ACCOUNTS"] = json.dumps([{"refresh_token": "one", "device_id": "d1"}, {"refresh_token": "two", "device_id": "d2"}])
        with mock.patch("sys.argv", ["ql_lynk.py"]), mock.patch.object(ql_lynk, "run", side_effect=[2, 0]) as run:
            self.assertEqual(ql_lynk.main(), 1)
            self.assertEqual(run.call_count, 2)

    def test_duplicate_tokens_rejected(self):
        os.environ["LYNK_ACCOUNTS"] = json.dumps([{"refresh_token": "same", "device_id": "d1"}, {"refresh_token": "same", "device_id": "d2"}])
        with self.assertRaises(ValueError):
            ql_lynk.resolve_accounts({}, self.args)


if __name__ == "__main__":
    unittest.main()
