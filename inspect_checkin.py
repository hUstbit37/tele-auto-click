"""Read recent bot button metadata without sending messages or printing auth URLs."""
import asyncio
import json
from urllib.parse import urlsplit, parse_qs

from checkin.client import create_client


async def main():
    client = create_client()
    await client.connect()
    try:
        if not await client.is_user_authorized():
            raise RuntimeError("Telegram session is not authorized")
        async for message in client.iter_messages("@sabubu_lex_bot", limit=8):
            if message.out:
                continue
            buttons = []
            for row in message.buttons or []:
                for button in row:
                    raw = button.button
                    item = {"text": button.text, "type": type(raw).__name__}
                    url = getattr(raw, "url", None)
                    if url:
                        parsed = urlsplit(url)
                        item.update(host=parsed.hostname, query_keys=list(parse_qs(parsed.query)))
                        if parsed.hostname in ("t.me", "telegram.me"):
                            item["path"] = parsed.path
                    buttons.append(item)
            print(json.dumps({"id": message.id, "buttons": buttons}, ensure_ascii=True))
    finally:
        await client.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
