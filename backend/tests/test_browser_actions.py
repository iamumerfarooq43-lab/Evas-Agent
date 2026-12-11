import unittest
from unittest.mock import Mock, patch

from actions import browser_actions, confirmation
from actions.browser_actions import BrowserRequest, _parse_task, browser_task


class ParseBrowserTaskTests(unittest.TestCase):
    def test_extracts_amazon_search_from_chrome_request(self) -> None:
        request = _parse_task(
            "please open google chrome and search best shoes on amazon"
        )

        self.assertEqual(
            request,
            BrowserRequest(action="search", site="amazon", query="best shoes"),
        )

    def test_defaults_browser_search_to_google(self) -> None:
        request = _parse_task("search for python tutorials on Google")

        self.assertEqual(
            request,
            BrowserRequest(action="search", site="google", query="python tutorials"),
        )

    def test_extracts_query_when_site_precedes_it(self) -> None:
        request = _parse_task("search on Amazon for hiking shoes")

        self.assertEqual(
            request,
            BrowserRequest(action="search", site="amazon", query="hiking shoes"),
        )

    def test_parses_open_result_number(self) -> None:
        request = _parse_task("open the 2nd search result")

        self.assertEqual(
            request,
            BrowserRequest(action="open_result", result_number=2),
        )

    def test_opens_youtube_by_name(self) -> None:
        request = _parse_task("open the youtube")

        self.assertEqual(
            request,
            BrowserRequest(action="open_homepage", site="youtube"),
        )

    def test_opens_youtube_url_from_llm_parameter(self) -> None:
        request = _parse_task("https://www.youtube.com")

        self.assertEqual(
            request,
            BrowserRequest(action="open_homepage", site="youtube"),
        )

    def test_searches_google_for_bata_website_results(self) -> None:
        request = _parse_task(
            "open google and search for shoes on bata website"
        )

        self.assertEqual(
            request,
            BrowserRequest(
                action="search",
                site="google",
                query="site:bata.com shoes",
            ),
        )

    def test_parses_fill_and_submit_requests(self) -> None:
        self.assertEqual(
            _parse_task("fill the search field with shoes"),
            BrowserRequest(
                action="fill_field",
                field_name="search",
                field_value="shoes",
            ),
        )
        self.assertEqual(
            _parse_task("submit the form"),
            BrowserRequest(action="submit_form"),
        )

    def test_fill_field_refuses_sensitive_fields(self) -> None:
        message = browser_actions._fill_field(
            Mock(),
            "password",
            "should-not-be-entered",
        )

        self.assertIn("won't enter passwords", message)

    def test_fill_field_enters_text_without_submitting(self) -> None:
        page = Mock()
        field = Mock()
        field.count.return_value = 1
        field.is_visible.return_value = True
        field.is_editable.return_value = True
        field.get_attribute.side_effect = lambda name: (
            "text" if name == "type" else None
        )
        page.get_by_label.return_value = field
        browser_actions._pending_form_fields.clear()

        message = browser_actions._fill_field(page, "Search", "running shoes")

        field.fill.assert_called_once_with("running shoes")
        self.assertIn("not submitted", message)
        self.assertEqual(browser_actions._pending_form_fields, ["Search"])

    def _submit_page(self):
        page = Mock()
        body = Mock()
        body.inner_text.return_value = "Contact form"
        buttons = Mock()
        page.locator.side_effect = [body, buttons]
        buttons.count.return_value = 1
        button = Mock()
        button.is_visible.return_value = True
        button.inner_text.return_value = "Submit"
        button.get_attribute.return_value = None
        buttons.nth.return_value = button
        browser_actions._pending_form_fields[:] = ["Message"]
        return page, button

    def tearDown(self) -> None:
        confirmation.clear()

    def test_submit_waits_for_confirmation_and_can_be_cancelled(self) -> None:
        page, button = self._submit_page()

        message = browser_actions._submit_form(page)

        button.click.assert_not_called()
        self.assertIn("confirm", message)
        self.assertTrue(confirmation.has_pending())

        result = confirmation.handle_reply("No, cancel that.")

        button.click.assert_not_called()
        self.assertIn("cancelled", result)
        self.assertEqual(browser_actions._pending_form_fields, [])

    def test_submit_clicks_only_after_user_confirms(self) -> None:
        page, button = self._submit_page()

        browser_actions._submit_form(page)
        button.click.assert_not_called()
        result = confirmation.handle_reply("Yes, submit it.")

        button.click.assert_called_once_with()
        self.assertIn("Submitted", result)
        self.assertEqual(browser_actions._pending_form_fields, [])

    def test_parses_ebay_and_alibaba_searches(self) -> None:
        self.assertEqual(
            _parse_task("search for running shoes on ebay"),
            BrowserRequest(action="search", site="ebay", query="running shoes"),
        )
        self.assertEqual(
            _parse_task("find leather bags on alibaba"),
            BrowserRequest(action="search", site="alibaba", query="leather bags"),
        )

    def test_parses_play_video_number(self) -> None:
        self.assertEqual(
            _parse_task("play video 3"),
            BrowserRequest(action="open_result", result_number=3),
        )

    def test_browser_task_navigates_to_youtube(self) -> None:
        page = Mock()
        with patch("actions.browser_actions._get_page", return_value=page):
            message = browser_task("https://www.youtube.com")

        page.goto.assert_called_once_with(
            "https://www.youtube.com",
            wait_until="domcontentloaded",
            timeout=20000,
        )
        self.assertIn("Opened Youtube", message)

    def test_rejects_purchase_actions(self) -> None:
        with self.assertRaisesRegex(ValueError, "purchases"):
            _parse_task("buy shoes on Amazon")


if __name__ == "__main__":
    unittest.main()
