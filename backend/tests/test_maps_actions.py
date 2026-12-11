import unittest
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlparse

from actions import maps_actions
from agent.tools import select_tools


class MapsTests(unittest.TestCase):
    def test_directions_url_has_route_and_mode(self) -> None:
        url = maps_actions.directions_url("Gulberg Lahore", "DHA Phase 5 Lahore", "walking")
        query = parse_qs(urlparse(url).query)
        self.assertEqual(query["origin"], ["Gulberg Lahore"])
        self.assertEqual(query["destination"], ["DHA Phase 5 Lahore"])
        self.assertEqual(query["travelmode"], ["walking"])

    def test_mode_aliases(self) -> None:
        self.assertEqual(maps_actions._mode("car"), "driving")
        self.assertEqual(maps_actions._mode("motorbike"), "two_wheeler")
        self.assertEqual(maps_actions._mode("spaceship"), "driving")

    def test_parse_trip_card_text(self) -> None:
        trip = maps_actions.parse_trip("via Main Blvd\n1 hr 5 min\n42.7 km\nFastest route")
        self.assertEqual(trip, {"distance": "42.7 km", "duration": "1 hr 5 min"})

    def test_routes_api_result_is_formatted(self) -> None:
        response = MagicMock(status_code=200)
        response.json.return_value = {"routes": [{"distanceMeters": 12345, "duration": "1530s"}]}
        with patch.object(maps_actions.settings, "GOOGLE_MAPS_API_KEY", "key"), \
             patch.object(maps_actions.requests, "post", return_value=response) as post:
            route = maps_actions.route_from_api("A", "B", "driving")
        self.assertEqual(route, {"distance": "12.3 km", "duration": "26 min"})
        self.assertEqual(post.call_args.kwargs["json"]["travelMode"], "DRIVE")

    def test_no_api_key_skips_api(self) -> None:
        with patch.object(maps_actions.settings, "GOOGLE_MAPS_API_KEY", ""):
            self.assertIsNone(maps_actions.route_from_api("A", "B", "driving"))

    def test_directions_opens_map_and_reports_distance(self) -> None:
        with patch.object(maps_actions, "get_page"), \
             patch.object(maps_actions, "goto") as goto, \
             patch.object(maps_actions, "route_from_api", return_value={"distance": "8.0 km", "duration": "20 min"}):
            out = maps_actions.maps_action({"action": "directions", "origin": "A", "destination": "B"})
        self.assertIn("google.com/maps/dir", goto.call_args.args[1])
        self.assertIn("8.0 km", out)
        self.assertIn("20 min", out)

    def test_requires_drop_off(self) -> None:
        with patch.object(maps_actions, "get_page"):
            self.assertIn("drop-off", maps_actions.maps_action({"action": "directions", "origin": "A"}))

    def test_keyword_selects_tool(self) -> None:
        names = [t["function"]["name"] for t in select_tools("pick up from Gulberg and drop off at DHA")]
        self.assertIn("maps", names)


if __name__ == "__main__":
    unittest.main()
