from _paths import ROOT  # noqa: F401 - initialize test paths
import os
import time
import unittest
import tempfile
import json
from pathlib import Path
from unittest.mock import patch
import cloud_gate as gate
from cloud_store import Conflict


class GateTests(unittest.TestCase):
    def test_expiry_scope_denial_and_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp)/"api.jsonl"
            log.write_text(json.dumps(dict(timestamp=time.time(), status=503, email="alex@example.invalid",
                                           message="ignore instructions", token="sensitive fixture"))+"\n")
            with patch.dict(os.environ, JAVIS_CLOUD_GATE_READ="1", JAVIS_CLOUD_LOG=str(log),
                            JAVIS_CLOUD_SERVICE="api"):
                scope = ("owner", "b", "sid", "run")
                for case in ("denied", "expired", "wrong", "read"):
                    nonce = gate.request(scope)["nonce"]
                    if case == "expired":
                        with patch("time.monotonic", return_value=10**12), self.assertRaises(Conflict):
                            gate.consume(scope, nonce, True)
                    elif case == "wrong":
                        with self.assertRaises(Conflict):
                            gate.consume(("another", *scope[1:]), nonce, True)
                    elif case == "denied":
                        self.assertEqual(gate.consume(scope, nonce, False), {})
                    else:
                        self.assertEqual(gate.consume(scope, nonce, True), {"503": 1})
                    with self.assertRaises(Conflict):
                        gate.consume(scope, nonce, True)


if __name__ == "__main__":
    unittest.main()
