import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import server
from actions import cv_store, jobs_assistant

RESUME = (
    "Umer Example\nLahore, Pakistan\nPython Developer with 3 years of experience building "
    "FastAPI services, AI automation and voice agents. Skills: Python, FastAPI, React, LLMs.\n"
)
DETECTED = json.dumps({
    "name": "Umer Example", "title": "Python Developer",
    "roles": ["Python Developer", "AI Engineer", "Backend Engineer"], "experience": "associate",
    "years": 3, "skills": ["Python", "FastAPI", "React"], "location": "Lahore, Pakistan", "summary": "x",
})


class CvStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        for p in (patch.object(cv_store.settings, "DATA_DIR", Path(self._tmp.name)),
                  patch.object(cv_store, "complete", return_value=DETECTED)):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self._tmp.cleanup)
        self.client = TestClient(server.app)

    def test_upload_detects_profile_and_job_assistant_uses_it(self) -> None:
        res = self.client.post("/api/cv", content=RESUME.encode(), headers={"X-Filename": "My%20CV.txt", "Content-Type": "text/plain"})
        self.assertEqual(res.status_code, 200, res.text)
        profile = res.json()["profile"]
        self.assertEqual(profile["file"], "My CV.txt")
        self.assertEqual(profile["roles"][0], "Python Developer")
        self.assertEqual(profile["experience"], "associate")
        self.assertEqual(self.client.get("/api/cv").json()["profile"]["file"], "My CV.txt")
        with patch.object(jobs_assistant.settings, "CV_PATH", ""):
            self.assertIn("FastAPI services", jobs_assistant._cv_text())

    def test_remove_clears_resume(self) -> None:
        self.client.post("/api/cv", content=RESUME.encode(), headers={"X-Filename": "cv.txt"})
        self.assertTrue(self.client.delete("/api/cv").json()["removed"])
        self.assertIsNone(self.client.get("/api/cv").json()["profile"])
        self.assertEqual(cv_store.active_path(), "")

    def test_rejects_bad_files(self) -> None:
        self.assertEqual(self.client.post("/api/cv", content=b"x" * 100).status_code, 400)          # no filename
        self.assertEqual(self.client.post("/api/cv", content=b"MZ", headers={"X-Filename": "virus.exe"}).status_code, 422)
        self.assertEqual(self.client.post("/api/cv", content=b"tiny", headers={"X-Filename": "cv.txt"}).status_code, 422)

    def test_bad_llm_reply_still_keeps_resume(self) -> None:
        with patch.object(cv_store, "complete", return_value="sorry, no json"):
            profile = cv_store.save("cv.txt", RESUME.encode())
        self.assertEqual(profile["roles"], [])
        self.assertTrue(Path(profile["path"]).is_file())


if __name__ == "__main__":
    unittest.main()
