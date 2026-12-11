import unittest
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from fastapi.testclient import TestClient

import server
from actions import cv_store, job_sites, jobs_assistant, linkedin_actions

SCORED = (
    "Jobs ranked by fit with your CV:\n\n"
    "1. 88% — MERN Stack Developer — Acme · Lahore\n   ✔ React\n   ✘ AWS\n"
    "2. 70% — Full Stack Engineer — Beta · Remote\n   ✔ Node\n   ✘ Go\n"
)


class LinkedInFilterTests(unittest.TestCase):
    def test_several_levels_and_work_types(self) -> None:
        q = parse_qs(urlparse(linkedin_actions.jobs_url(
            {"keywords": "MERN", "location": "Lahore", "experience": ["entry", "associate"], "work_type": ["remote", "onsite"]}
        )).query)
        self.assertEqual(q["f_E"], ["2,3"])
        self.assertEqual(q["f_WT"], ["2,1"])
        self.assertEqual(q["location"], ["Lahore"])

    def test_remote_location_means_remote_work_type(self) -> None:
        q = parse_qs(urlparse(linkedin_actions.jobs_url({"keywords": "x", "location": "Remote"})).query)
        self.assertNotIn("location", q)
        self.assertEqual(q["f_WT"], ["2"])

    def test_multiple_locations_search_each_and_merge(self) -> None:
        def fake(args, limit):
            return [{"id": "1", "href": "h1", "title": "A"}, {"id": args["location"], "href": "h" + args["location"], "title": "B"}]
        with patch.object(linkedin_actions, "fetch_jobs", side_effect=fake) as fetch:
            jobs = jobs_assistant._jobs_for({"keywords": "MERN", "locations": ["Lahore", "Remote"]}, 6)
        self.assertEqual(fetch.call_count, 2)
        self.assertEqual([j["id"] for j in jobs], ["1", "Lahore", "Remote"])   # duplicate "1" merged


class JobsEndpointTests(unittest.TestCase):
    def test_direct_search_scores_and_records_in_memory(self) -> None:
        recorded = {}
        brain = SimpleNamespace(record=lambda *a: recorded.setdefault("args", a))
        with patch.object(server, "_get_brain", return_value=brain), \
             patch("actions.registry.execute_tool", return_value=SCORED) as run:
            res = TestClient(server.app).post("/api/jobs/search", json={
                "keywords": "MERN Stack", "locations": ["Lahore", "Remote"], "experience": ["entry"],
                "work_type": ["onsite"], "posted_within": "week", "platforms": ["linkedin", "Rozee.pk"]})
        self.assertEqual(res.status_code, 200, res.text)
        body = res.json()
        self.assertIn("best match is MERN Stack Developer at 88 percent", body["answer"])
        args = run.call_args.args[1]
        self.assertEqual(args["action"], "score")
        self.assertEqual(args["locations"], ["Lahore", "Remote"])
        self.assertEqual(args["platforms"], ["linkedin", "rozee"])
        self.assertIn("on LinkedIn and Rozee.pk", recorded["args"][0])
        self.assertIn("Lahore, Remote", recorded["args"][0])


class JobPlatformTests(unittest.TestCase):
    def test_normalize_platforms(self) -> None:
        self.assertEqual(job_sites.normalize_platforms(["LinkedIn", "Rozee.pk", "indeed", "monster", "rozee"]),
                         ["linkedin", "rozee", "indeed"])
        self.assertEqual(job_sites.normalize_platforms("indeed, rozee"), ["indeed", "rozee"])

    def test_indeed_url_uses_country_site_and_date(self) -> None:
        q = parse_qs(urlparse(job_sites.indeed_url({"keywords": "Python", "location": "Lahore", "posted_within": "week"})).query)
        self.assertEqual((q["q"], q["l"], q["fromage"]), (["Python"], ["Lahore"], ["7"]))
        self.assertTrue(job_sites.indeed_url({"keywords": "x", "location": "Dubai"}).startswith("https://ae.indeed.com/"))
        self.assertIn("l=Remote", job_sites.indeed_url({"keywords": "x", "location": "Remote"}))

    def test_rozee_url_city_filter_and_foreign_skip(self) -> None:
        self.assertEqual(job_sites.rozee_url({"keywords": "python developer", "location": "Lahore"}),
                         "https://www.rozee.pk/job/jsearch/q/python%20developer/fc/1185")
        self.assertIn("python%20remote", job_sites.rozee_url({"keywords": "python", "location": "Remote"}))
        self.assertIn("only lists jobs in Pakistan", job_sites.fetch_rozee({"keywords": "x", "location": "Dubai"}))

    def test_platforms_are_mixed_round_robin(self) -> None:
        def fake(platform, args, limit):
            if platform == "rozee":
                return "Rozee.pk didn't show any job results."
            return [{"id": f"{platform}{i}", "href": f"{platform}{i}", "title": "T", "details": ""} for i in range(limit)]
        with patch.object(job_sites, "fetch_jobs", side_effect=fake) as fetch:
            jobs = jobs_assistant._jobs_for({"keywords": "Python", "platforms": ["linkedin", "indeed", "rozee"]}, 6)
        self.assertEqual(fetch.call_count, 3)
        self.assertEqual([j["id"] for j in jobs[:4]], ["linkedin0", "indeed0", "linkedin1", "indeed1"])
        self.assertEqual(jobs_assistant._search_notes, ["Rozee.pk didn't show any job results."])


class ResumeDetectionTests(unittest.TestCase):
    def test_cut_off_json_is_repaired(self) -> None:
        raw = '{"name":"Umer","title":"Junior Software Engineer","roles":["Full-Stack Developer","React Developer"],"experience":"entry","years":1,"skills":["React"],"location":"Lahore'
        profile = cv_store._parse(raw)
        self.assertEqual(profile["roles"][0], "Full-Stack Developer")
        self.assertEqual(profile["experience"], "entry")


if __name__ == "__main__":
    unittest.main()
