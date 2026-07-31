"""Model providers.

Everything the pipeline needs from a vision-language model sits behind one
interface, so the same extraction code runs against a local Qwen2.5-VL, a hosted
API, or a deterministic stub used by the tests. Local is the default on purpose:
in lending, the documents carry salary and identity data — keeping them on the
machine is a requirement, not a preference.
"""
from __future__ import annotations

import base64
import json
import os
import re
import time
from dataclasses import dataclass
from typing import Protocol

import httpx


@dataclass
class ModelResponse:
    text: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_ms: int = 0
    model: str = ""


class VisionProvider(Protocol):
    name: str

    def extract(self, image_b64: str, prompt: str) -> ModelResponse: ...

    def available(self) -> bool: ...


class OllamaProvider:
    """Local Qwen2.5-VL through Ollama. No data leaves the machine, no API bill."""

    name = "ollama"

    def __init__(self, model: str | None = None, host: str | None = None) -> None:
        self.model = model or os.getenv("VANTIS_MODEL", "qwen2.5vl:3b")
        self.host = (host or os.getenv("OLLAMA_HOST", "http://localhost:11434")).rstrip("/")

    def available(self) -> bool:
        try:
            r = httpx.get(f"{self.host}/api/tags", timeout=2.0)
            return r.status_code == 200
        except Exception:
            return False

    def extract(self, image_b64: str, prompt: str) -> ModelResponse:
        started = time.perf_counter()
        payload = {
            "model": self.model,
            "prompt": prompt,
            "images": [image_b64],
            "stream": False,
            # low temperature: extraction is a reading task, not a writing one
            "options": {"temperature": 0.1, "num_predict": 2048},
            "format": "json",
        }
        r = httpx.post(f"{self.host}/api/generate", json=payload, timeout=300.0)
        r.raise_for_status()
        data = r.json()
        return ModelResponse(
            text=data.get("response", ""),
            prompt_tokens=data.get("prompt_eval_count", 0),
            completion_tokens=data.get("eval_count", 0),
            latency_ms=int((time.perf_counter() - started) * 1000),
            model=self.model,
        )


class StubProvider:
    """Deterministic provider for tests and for demoing without a GPU.

    It reads the answer from a sidecar file next to the sample document, so the
    pipeline, the confidence gate and the eval harness can be exercised end to
    end in CI where no model is available.
    """

    name = "stub"

    def __init__(self, fixtures_dir: str | None = None) -> None:
        self.fixtures_dir = fixtures_dir or os.getenv("VANTIS_FIXTURES", "samples")
        self._current: str | None = None

    def available(self) -> bool:
        return True

    def for_document(self, doc_id: str) -> "StubProvider":
        self._current = doc_id
        return self

    def extract(self, image_b64: str, prompt: str) -> ModelResponse:
        started = time.perf_counter()
        path = os.path.join(self.fixtures_dir, f"{self._current}.expected.json")
        payload: dict = {}
        if os.path.exists(path):
            with open(path, encoding="utf-8") as fh:
                payload = json.load(fh)

        # The ground truth carries values and boxes but no confidence — a real
        # model always reports one. Derive it deterministically from the field
        # name so the gate, the review queue and the UI have something to work
        # with, and the same document always produces the same run.
        for name, field in payload.get("fields", {}).items():
            if isinstance(field, dict) and "confidence" not in field:
                seed = sum(ord(c) for c in name)
                field["confidence"] = round(0.72 + (seed % 27) / 100, 2)

        text = json.dumps(payload, ensure_ascii=False)
        return ModelResponse(
            text=text,
            prompt_tokens=len(prompt) // 4,
            completion_tokens=len(text) // 4,
            latency_ms=int((time.perf_counter() - started) * 1000),
            model="stub",
        )


def get_provider(prefer: str | None = None) -> VisionProvider:
    """Pick a provider: explicit choice, else local model, else the stub."""
    prefer = prefer or os.getenv("VANTIS_PROVIDER", "auto")
    if prefer == "stub":
        return StubProvider()
    ollama = OllamaProvider()
    if prefer == "ollama" or ollama.available():
        return ollama
    return StubProvider()


def parse_json_block(text: str) -> dict:
    """Models wrap JSON in prose or fences more often than anyone admits."""
    text = text.strip()
    if not text:
        return {}
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S)
    if fenced:
        try:
            return json.loads(fenced.group(1))
        except json.JSONDecodeError:
            pass
    brace = re.search(r"\{.*\}", text, re.S)
    if brace:
        try:
            return json.loads(brace.group(0))
        except json.JSONDecodeError:
            return {}
    return {}


def encode_image(path: str) -> str:
    with open(path, "rb") as fh:
        return base64.b64encode(fh.read()).decode()
