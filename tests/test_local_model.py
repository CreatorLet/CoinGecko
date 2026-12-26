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

    def test_empty_verified_source_is_not_sent_to_model(self):
        candidate = {
            "network": "bsc",
            "address": "0x8888888888888888888888888888888888888888",
            "target_kind": "verified_contract",
        }
        scan_result = {
            "network": "bsc", "address": candidate["address"],
            "status": "screened", "review_gate": {"eligible": True},
            "_agent_source_files": [],
        }
        state = {
            "network": "bsc", "current": None, "candidates": [candidate],
            "next_index": 0, "processed_addresses": set(),
            "max_screened": 0, "cycle_screened": 0,
            "max_screened_per_day": 0, "daily_screened_count": 0,
            "review_limit": 0, "daily_review_count": 0, "review_count": 0,
            "minimum_exposure_usd": 500, "cycles_completed": 0,
            "records": [], "gecko_pass_complete": True, "sourcify_pass_complete": True,
        }
        with patch("hunter.scan_target", return_value=scan_result), \
             patch("hunter._save_autopilot_state"):
            result = hunter._screen_next_autopilot_candidate(state)
        self.assertEqual(result["status"], "candidate_batch_exhausted")
        self.assertIsNone(state["current"])
        self.assertEqual(state["records"][0]["status"], "skipped_empty_source")
        self.assertNotIn("_agent_source_files", state["records"][0])

    def test_missing_model_is_downloaded_automatically(self):
        with tempfile.TemporaryDirectory() as directory:
            model_file = Path(directory) / "downloaded.gguf"
            fake = types.SimpleNamespace(Llama=unittest.mock.Mock(return_value="downloaded-model"))

            def fake_download():
                model_file.write_bytes(b"model" * 100)
                return model_file

            with patch("local_model.model_path", return_value=model_file), \
                 patch("local_model.download_model", side_effect=fake_download) as download, \
                 patch.dict(sys.modules, {"llama_cpp": fake}):
                self.assertEqual(local_model.load_model(), "downloaded-model")
            download.assert_called_once_with()
            fake.Llama.assert_called_once()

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
