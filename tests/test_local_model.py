import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

import hunter
import local_model


class LocalModelRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.previous_model = local_model._MODEL
        local_model._MODEL = None

    def tearDown(self):
        local_model._MODEL = self.previous_model

    def test_model_loads_once_from_configured_gguf_path(self):
        with tempfile.TemporaryDirectory() as directory:
            model_file = Path(directory) / "tiny.gguf"
            model_file.write_bytes(b"model" * 100)
            fake = types.SimpleNamespace(Llama=unittest.mock.Mock(return_value="loaded-model"))
            with patch.dict(os.environ, {"HUNTER_LOCAL_MODEL_PATH": str(model_file)}), \
                 patch.dict(sys.modules, {"llama_cpp": fake}):
                self.assertEqual(local_model.load_model(), "loaded-model")
                self.assertEqual(local_model.load_model(), "loaded-model")
            fake.Llama.assert_called_once()
            self.assertEqual(fake.Llama.call_args.kwargs["n_gpu_layers"], -1)

    def test_local_review_does_not_require_deepseek_api_key(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "Vault.sol"
            source.write_text("contract Vault { function deposit() external {} }", encoding="utf-8")
            fake_response = {
                "choices": [{"message": {"content": "No qualifying unprivileged issue found."}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120},
            }
            with patch.dict(os.environ, {"HUNTER_LLM_BACKEND": "local"}, clear=False), \
                 patch.dict(os.environ, {"DEEPSEEK_API_KEY": ""}), \
                 patch("local_model.chat_completion", return_value=fake_response) as chat, \
                 patch("hunter.cache_get", return_value=(False, None)), \
                 patch("hunter.cache_set"):
                result = hunter.deepseek_review(
                    {"network": "bsc", "address": "0x1111111111111111111111111111111111111111"},
                    [], [source], max_chars=2000, max_output_tokens=1200, continuation_limit=0,
                )
            self.assertEqual(result["backend"], "local")
            self.assertEqual(result["cost_usd"], 0.0)
            self.assertEqual(result["usage"]["total_tokens"], 120)
            self.assertIn("No qualifying", result["assessment"])
            chat.assert_called_once()


if __name__ == "__main__":
    unittest.main()
