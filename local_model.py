"""Local GGUF inference for CoinGecko Hunter (llama.cpp backend).

The default checkpoint is a Q4_K_M GGUF. Model files are stored outside the
repository; set HUNTER_LOCAL_MODEL_PATH to a persistent Google Drive path in Colab.
"""
import os
from pathlib import Path
from threading import Lock

DEFAULT_REPO = "bartowski/Qwen2.5-Coder-7B-Instruct-abliterated-GGUF"
DEFAULT_FILENAME = "Qwen2.5-Coder-7B-Instruct-abliterated-Q4_K_M.gguf"
DEFAULT_MODEL_DIR = Path("/content/drive/MyDrive/CoinGecko/models")
_MODEL = None
_MODEL_LOCK = Lock()


def model_path():
    configured = os.getenv("HUNTER_LOCAL_MODEL_PATH", "").strip()
    if configured:
        return Path(configured).expanduser()
    return DEFAULT_MODEL_DIR / DEFAULT_FILENAME


def download_model():
    """Download the pinned GGUF checkpoint into the configured persistent path."""
    destination = model_path()
    if destination.is_file() and destination.stat().st_size > 100_000_000:
        return destination
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        from huggingface_hub import hf_hub_download
    except ImportError as exc:
        raise RuntimeError(
            "huggingface_hub is required. Install it with: pip install -U huggingface_hub"
        ) from exc
    downloaded = hf_hub_download(
        repo_id=os.getenv("HUNTER_LOCAL_MODEL_REPO", DEFAULT_REPO),
        filename=os.getenv("HUNTER_LOCAL_MODEL_FILENAME", DEFAULT_FILENAME),
        local_dir=str(destination.parent),
    )
    downloaded_path = Path(downloaded)
    if not downloaded_path.is_file() or downloaded_path.stat().st_size < 100_000_000:
        raise RuntimeError("Hugging Face download completed without a valid GGUF model file.")
    if downloaded_path != destination:
        if destination.exists():
            destination.unlink()
        downloaded_path.replace(destination)
    return destination


def load_model():
    """Load the GGUF once per Python process; GPU layers default to all layers."""
    global _MODEL
    with _MODEL_LOCK:
        if _MODEL is not None:
            return _MODEL
        path = model_path()
        if not path.is_file():
            auto_download = os.getenv("HUNTER_LOCAL_AUTO_DOWNLOAD", "1").strip().lower()
            if auto_download not in ("0", "false", "no", "off"):
                print(f"[Hunter local] Model missing at {path}; downloading the configured GGUF from Hugging Face.")
                try:
                    path = download_model()
                except Exception as exc:
                    raise RuntimeError(
                        f"Local model is missing at {path} and automatic download failed: {exc}. "
                        "In Colab, mount Google Drive, install huggingface_hub, then run the model download cell."
                    ) from exc
            if not path.is_file():
                raise RuntimeError(
                    f"Local model file not found: {path}. Run local_model.download_model() first "
                    "or set HUNTER_LOCAL_MODEL_PATH to an existing GGUF file."
                )
        try:
            from llama_cpp import Llama
        except ImportError as exc:
            raise RuntimeError(
                "llama-cpp-python is required. In Colab, run the local-model setup cell first."
            ) from exc
        n_ctx = int(os.getenv("HUNTER_LOCAL_CTX", "32768"))
        n_gpu_layers = int(os.getenv("HUNTER_LOCAL_GPU_LAYERS", "-1"))
        n_threads = int(os.getenv("HUNTER_LOCAL_THREADS", str(os.cpu_count() or 4)))
        n_batch = int(os.getenv("HUNTER_LOCAL_BATCH", "512"))
        _MODEL = Llama(
            model_path=str(path),
            n_ctx=max(2048, n_ctx),
            n_gpu_layers=n_gpu_layers,
            n_threads=max(1, n_threads),
            n_batch=max(64, n_batch),
            use_mmap=True,
            verbose=False,
        )
        return _MODEL


def chat_completion(messages, max_tokens=3000, temperature=0.1, response_format=None):
    """Return an OpenAI-compatible chat-completion result from local llama.cpp."""
    model = load_model()
    kwargs = {
        "messages": messages,
        "max_tokens": max(128, int(max_tokens)),
        "temperature": float(temperature),
        "top_p": 0.9,
    }
    if response_format:
        kwargs["response_format"] = response_format
    result = model.create_chat_completion(**kwargs)
    if not isinstance(result, dict) or not result.get("choices"):
        raise RuntimeError("Local model returned an invalid chat-completion response.")
    return result


def smoke_test():
    """Run a small deterministic inference check and return the model response."""
    result = chat_completion(
        [
            {"role": "system", "content": "You are a precise Solidity code assistant."},
            {"role": "user", "content": "Reply with exactly: LOCAL_MODEL_READY"},
        ],
        max_tokens=24,
        temperature=0.0,
    )
    message = result["choices"][0].get("message") or {}
    return str(message.get("content") or "").strip()


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Download and test Hunter local GGUF model")
    parser.add_argument("--download", action="store_true", help="Download the configured model")
    parser.add_argument("--test", action="store_true", help="Run a tiny local inference test")
    args = parser.parse_args()
    if args.download:
        print(f"Model saved to: {download_model()}")
    if args.test:
        print(smoke_test())
    if not args.download and not args.test:
        parser.print_help()
