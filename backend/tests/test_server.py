import io
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import soundfile as sf
from fastapi.testclient import TestClient

import server


def _fake_brain():
    brain = SimpleNamespace(
        last_speech="Hi!", last_speech_extra=[], last_tool_calls=[{"name": "maps", "args": {"destination": "B"}, "output": "ok"}],
        on_event=None,
    )
    brain.process = lambda text: f"echo: {text}"
    brain.reset = lambda: None
    return brain


class ServerTests(unittest.TestCase):
    def setUp(self) -> None:
        p = patch.object(server, "_get_brain", side_effect=_fake_brain)
        p.start()
        self.addCleanup(p.stop)
        self.client = TestClient(server.app)   # no `with`: skips startup (proactive, speech model)

    def test_chat_returns_answer_tools_and_pending(self) -> None:
        res = self.client.post("/api/chat", json={"text": "hello"})
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["answer"], "echo: hello")
        self.assertEqual(body["tools"][0]["name"], "maps")
        self.assertIn("pending", body)

    def test_chat_rejects_non_json_and_empty(self) -> None:
        self.assertEqual(self.client.post("/api/chat", content="text=hi", headers={"Content-Type": "text/plain"}).status_code, 422)
        self.assertEqual(self.client.post("/api/chat", json={"text": ""}).status_code, 422)

    def test_cors_blocks_other_websites(self) -> None:
        res = self.client.options("/api/chat", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})
        self.assertNotIn("access-control-allow-origin", res.headers)
        ok = self.client.options("/api/chat", headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST"})
        self.assertEqual(ok.headers.get("access-control-allow-origin"), "http://localhost:5173")

    def test_transcribe_needs_wav_and_returns_text(self) -> None:
        self.assertEqual(self.client.post("/api/transcribe", content=b"x", headers={"Content-Type": "text/plain"}).status_code, 415)
        buf = io.BytesIO()
        sf.write(buf, np.zeros(1600, dtype=np.float32), 16000, format="WAV")
        with patch("speech.listener.transcribe", return_value="hello there") as tr:
            res = self.client.post("/api/transcribe", content=buf.getvalue(), headers={"Content-Type": "audio/wav"})
        self.assertEqual(res.json(), {"text": "hello there"})
        self.assertEqual(tr.call_args.args[1], 16000)

    def test_code_file_outside_roots_is_refused(self) -> None:
        res = self.client.get("/api/code/file", params={"path": "C:\\Windows\\win.ini"})
        self.assertEqual(res.status_code, 404)

    def test_websocket_rejects_foreign_origin(self) -> None:
        from starlette.websockets import WebSocketDisconnect

        with self.assertRaises(WebSocketDisconnect):
            with self.client.websocket_connect("/ws", headers={"Origin": "https://evil.example"}) as ws:
                ws.receive_text()


if __name__ == "__main__":
    unittest.main()
