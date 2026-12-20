"""Mini App execution. Never log URLs: they contain Telegram auth data."""

import asyncio
import logging
import re
from urllib.parse import urlsplit

from telethon.tl.functions.messages import (
    ProlongWebViewRequest,
    RequestSimpleWebViewRequest,
    RequestWebViewRequest,
)
from telethon.tl.types import KeyboardButtonCallback, KeyboardButtonSimpleWebView, KeyboardButtonWebView

from .actions import Result, _normalize

log = logging.getLogger("checkin")


def cooldown_notice(message):
    """Recognize the bot's disabled check-in button, not unrelated reply text."""
    for row in message.buttons or []:
        for button in row:
            text = _normalize(button.text)
            if isinstance(button.button, KeyboardButtonCallback) and re.search(
                r"điểm danh sau\s+\d", text, re.IGNORECASE
            ):
                return " ".join(text.split())
    return None


def find_webapp_button(message, keywords):
    for row in message.buttons or []:
        for button in row:
            if any(k in _normalize(button.text).casefold() for k in keywords):
                raw = button.button
                if isinstance(raw, (KeyboardButtonWebView, KeyboardButtonSimpleWebView)):
                    return raw
    return None


async def run_webapp(action, client, entity):
    try:
        from playwright.async_api import async_playwright
    except ImportError:
        return Result(False, "Install requirements.txt, then run: python -m playwright install chromium")

    # Browser availability is checked before sending the command.
    stage = "launch browser (run: python -m playwright install chromium)"
    try:
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(headless=action.headless)
            try:
                stage = "request check-in"
                async with client.conversation(entity, timeout=action.reply_timeout) as conv:
                    sent = await conv.send_message(action.command)
                    response = await conv.get_response()
                if action.success.search(_normalize(response.raw_text)):
                    return action.judge("check-in confirmed", response.raw_text)
                cooldown = cooldown_notice(response)
                if cooldown:
                    return Result(False, f"Bot cooldown: {cooldown}; local success timestamp unchanged", skipped=True)
                button = find_webapp_button(response, action.keywords)
                if button is None:
                    types = sorted({type(b.button).__name__ for row in response.buttons or [] for b in row})
                    return Result(False, f"No matching Mini App button in bot reply; button types: {', '.join(types) or '<none>'}")

                stage = "request Telegram Mini App URL"
                if isinstance(button, KeyboardButtonSimpleWebView):
                    view = await client(RequestSimpleWebViewRequest(
                        bot=entity, platform="web", url=button.url,
                    ))
                else:
                    view = await client(RequestWebViewRequest(
                        peer=entity, bot=entity, platform="web", url=button.url,
                    ))
                if urlsplit(view.url).scheme != "https":
                    return Result(False, "Mini App did not return an HTTPS URL")

                stage = "load Mini App"
                page = await browser.new_page()
                page.set_default_navigation_timeout(30000)
                await page.goto(view.url, wait_until="domcontentloaded")
                log.info("Mini App opened (headless=%s); waiting for bot confirmation", action.headless)
                stage = "wait for check-in confirmation"
                loop = asyncio.get_running_loop()
                deadline = loop.time() + action.browser_timeout
                renew_at = loop.time() + 45
                while loop.time() < deadline:
                    # Includes edits to the initial bot reply; excludes old successes.
                    async for message in client.iter_messages(entity, min_id=sent.id, limit=30):
                        if not message.out and action.success.search(_normalize(message.raw_text)):
                            return action.judge("Mini App check-in confirmed", message.raw_text)
                    query_id = getattr(view, "query_id", None)
                    if query_id is not None and loop.time() >= renew_at:
                        await client(ProlongWebViewRequest(peer=entity, bot=entity, query_id=query_id))
                        renew_at = loop.time() + 45
                    await asyncio.sleep(2)
                return Result(False, "Verification not confirmed by bot before timeout; manual verification may be needed, or Mini App may only report success in its UI. Cooldown unchanged.")
            finally:
                await browser.close()
    except Exception as exc:
        # Playwright exception text may include the signed URL or page content.
        return Result(False, f"Mini App failed during {stage}: {type(exc).__name__}; cooldown unchanged")
