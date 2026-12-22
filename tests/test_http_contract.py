"""Exercise the actual FastAPI application without model weights, a GPU or a microphone."""
from __future__ import annotations

import io
import os
import sys
import tempfile
import types
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient


class NoWeightLoader:
    def __init__(self, *args, **kwargs):
        raise AssertionError("HTTP contract tests must not load a model")


class FakeModel:
    def __init__(self):
        self.calls = []

    def transcribe(self, audio_path, **kwargs):
        self.calls.append((Path(audio_path), kwargs))
        assert Path(audio_path).is_file()
        return [types.SimpleNamespace(text="Hello, world.")], types.SimpleNamespace(
            language="en", language_probability=0.99
        )


def wav_bytes():
    result = io.BytesIO()
    with wave.open(result, "wb") as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(16000)
        stream.writeframes(b"\x00\x00" * 1600)
    return result.getvalue()


class HTTPContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.tempdir_patch = patch.object(tempfile, "tempdir", cls.temp.name)
        cls.env_patch = patch.dict(os.environ, {
            "WHISPER_LOG_DIR": cls.temp.name, "WHISPER_DEVICE": "cpu",
            "WHISPER_COMPUTE_TYPE": "int8", "WHISPER_SPEAKER_VERIFY": "0",
        })
        cls.model_module = patch.dict(sys.modules, {
            "faster_whisper": types.SimpleNamespace(WhisperModel=NoWeightLoader)
        })
        for context in (cls.tempdir_patch, cls.env_patch, cls.model_module):
            context.start()
            cls.addClassCleanup(context.stop)
        import whisper_server
        cls.server = whisper_server

    @classmethod
    def tearDownClass(cls):
        # The server logger may still own Windows file handles; release only its test handlers.
        for handler in list(cls.server.log.handlers):
            cls.server.log.removeHandler(handler)
            handler.close()
        cls.temp.cleanup()

    def setUp(self):
        self.model = FakeModel()
        self.model_patch = patch.object(self.server, "get_model", return_value=self.model)
        self.model_patch.start()
        self.addCleanup(self.model_patch.stop)
        self.client = TestClient(self.server.app)
        self.addCleanup(self.client.close)

    def test_health_exposes_actual_inference_backend_and_lazy_readiness(self):
        result = self.client.get("/", headers={"X-Whisper-Client": "contract-fixture"})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()["device"], "cpu")
        self.assertIn("ready", result.json())
        self.assertEqual(self.model.calls, [])

    def test_multipart_wav_response_and_temp_cleanup(self):
        result = self.client.post("/transcribe?language=en&spoken_punctuation=false",
            files={"audio": ("fixture.wav", wav_bytes(), "audio/wav")},
            data={"initial_prompt": "technical example"})
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json(), {"text": "Hello, world.", "language": "en", "language_probability": 0.99})
        self.assertEqual(len(self.model.calls), 1)
        audio, decoding = self.model.calls[0]
        self.assertFalse(audio.exists())
        self.assertEqual(decoding["language"], "en")
        self.assertIn("technical example", decoding["initial_prompt"])

    def test_non_audio_is_rejected_before_decode(self):
        result = self.client.post("/transcribe", files={"audio": ("input.txt", b"test", "text/plain")})
        self.assertEqual(result.status_code, 400)
        self.assertFalse(self.model.calls)


if __name__ == "__main__":
    unittest.main()
