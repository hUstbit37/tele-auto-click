import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from telethon.tl.types import KeyboardButtonCallback, KeyboardButtonWebView

from checkin.actions import build_action
from checkin.webapp import find_webapp_button, run_webapp


def action(**extra):
    return build_action("webapp", dict(command="/checkin", keywords=["điểm danh"],
                                      success_pattern="điểm danh thành công", **extra))


def message(text, buttons=None, out=False):
    return SimpleNamespace(raw_text=text, buttons=buttons, out=out)


class WebAppTests(unittest.IsolatedAsyncioTestCase):
    def test_requires_success_pattern(self):
        with self.assertRaises(ValueError):
            build_action("webapp", {"command": "/checkin", "keywords": ["checkin"]})

    def test_button_selection(self):
        button = KeyboardButtonWebView(text="Điểm danh xác thực", url="https://example.com")
        response = message("verify", [[SimpleNamespace(text=button.text, button=button)]])
        self.assertIs(find_webapp_button(response, ["điểm danh"]), button)
        self.assertIsNone(find_webapp_button(response, ["other"]))

    async def run_case(self, replies, navigation_error=None, button=None):
        button = button or KeyboardButtonWebView(text="Điểm danh", url="https://example.com")
        response = message("verify", [[SimpleNamespace(text=button.text, button=button)]])
        conv = AsyncMock()
        conv.__aenter__.return_value = conv
        conv.send_message.return_value = SimpleNamespace(id=100)
        conv.get_response.return_value = response
        seen = []

        async def messages(entity, **kwargs):
            seen.append(kwargs)
            for reply in replies:
                yield reply

        client = AsyncMock()
        client.conversation = lambda *args, **kwargs: conv
        client.iter_messages = messages
        client.return_value = SimpleNamespace(url="https://example.com/#secret", query_id=None)
        browser = AsyncMock()
        page = AsyncMock()
        page.set_default_navigation_timeout = lambda value: None
        if navigation_error:
            page.goto.side_effect = navigation_error
        browser.new_page.return_value = page
        manager = AsyncMock()
        manager.__aenter__.return_value.chromium.launch.return_value = browser
        with patch("playwright.async_api.async_playwright", return_value=manager):
            result = await run_webapp(action(browser_timeout=0.01), client, "bot")
        browser.close.assert_awaited_once()
        if not navigation_error and not result.skipped:
            self.assertEqual(seen[0]["min_id"], 100)
        if result.skipped:
            client.assert_not_awaited()
            browser.new_page.assert_not_awaited()
        return result

    async def test_bot_cooldown_skips_without_opening_app(self):
        result = await self.run_case([], button=KeyboardButtonCallback(
            text="⏳ Điểm danh sau 9g 16p", data=b"cooldown"
        ))
        self.assertTrue(result.skipped)
        self.assertFalse(result.ok)
        self.assertIn("9g 16p", result.detail)

    async def test_runner_does_not_record_skip_as_success_or_failure(self):
        from checkin.actions import Result
        from checkin.runner import run
        from datetime import datetime, timezone
        target = SimpleNamespace(name="test", chat="bot", action=SimpleNamespace(
            run=AsyncMock(return_value=Result(False, "cooldown", skipped=True))
        ))
        with patch("checkin.runner.State") as state, \
             patch("checkin.runner._due_targets", return_value=[(datetime.now(timezone.utc), target)]), \
             patch("checkin.runner.create_client", return_value=AsyncMock()), \
             patch("checkin.runner.start_client", new_callable=AsyncMock), \
             patch("checkin.runner.EntityResolver") as resolver:
            resolver.return_value.resolve = AsyncMock(return_value="bot")
            self.assertEqual(await run([target]), 0)
            state.return_value.mark_success.assert_not_called()

    async def test_fresh_bot_success(self):
        result = await self.run_case([message("Điểm danh thành công")])
        self.assertTrue(result.ok)

    async def test_cloudflare_success_is_not_checkin(self):
        result = await self.run_case([message("Success! Đang xác nhận với máy chủ")])
        self.assertFalse(result.ok)

    async def test_outgoing_text_cannot_confirm(self):
        result = await self.run_case([message("Điểm danh thành công", out=True)])
        self.assertFalse(result.ok)

    async def test_navigation_failure_closes_browser_and_hides_auth_url(self):
        result = await self.run_case([], RuntimeError("https://example.com/#secret"))
        self.assertFalse(result.ok)
        self.assertNotIn("secret", result.detail)
        self.assertIn("load Mini App", result.detail)


if __name__ == "__main__":
    unittest.main()
