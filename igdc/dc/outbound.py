from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from igdc.dc.media import fetch_discord_attachment, outbound_kind

log = logging.getLogger(__name__)

Status = Literal["ignored", "sent", "refused", "failed"]


@dataclass(frozen=True)
class SendOutcome:
    """What happened to one Discord message. `ignored` is the silent case —
    everything else is reported back into the thread."""

    status: Status
    detail: str = ""


class OutboundHandler:
    """Turns a Discord message in a mirrored thread into an Instagram DM.

    The guard order below is load-bearing. Without the first three checks the
    bridge answers its own mirrored messages and feeds itself forever.
    """

    def __init__(self, store: Any, ig: Any, send_cap: Any, owner_user_id: int,
                 cache_dir: Path | str = "media_cache") -> None:
        self.store, self.ig, self.send_cap = store, ig, send_cap
        self.owner_user_id = owner_user_id
        self.cache_dir = Path(cache_dir)

    async def handle(self, message: Any) -> SendOutcome:
        if message.is_bot or message.webhook_id:
            # Every mirrored message arrives as a webhook message. This is the
            # check that stops the loop.
            return SendOutcome("ignored", "bot or webhook message")
        if message.author_id != self.owner_user_id:
            return SendOutcome("ignored", "not the owner")
        ig_thread_id = self.store.ig_thread_for(message.thread_id)
        if ig_thread_id is None:
            return SendOutcome("ignored", "not a mirrored thread")
        text = (message.content or "").strip()
        if not text and not message.attachments:
            return SendOutcome("ignored", "nothing to send")
        if not self.send_cap.allow_send():
            return await self._refuse(message, "hourly send cap reached — nothing was sent")
        if message.attachments:
            # Validate every attachment before sending anything, so a rejected
            # second file cannot leave the first one half-sent.
            for attachment in message.attachments:
                if outbound_kind(attachment.filename) is None:
                    suffix = Path(attachment.filename).suffix.lstrip(".") or attachment.filename
                    return await self._refuse(
                        message,
                        f"Instagram will not take a {suffix} as a DM attachment "
                        f"({attachment.filename})")
            outcome = await self._send_media(message, ig_thread_id)
            if outcome.status != "sent":
                return outcome
            if not text:
                return outcome
        return await self._send_text(message, ig_thread_id, text)

    async def _send_media(self, message: Any, ig_thread_id: str) -> SendOutcome:
        """Media first, caption second — the same order Instagram itself uses."""
        staged: list[Path] = []
        try:
            for attachment in message.attachments:
                kind = outbound_kind(attachment.filename)
                path = await fetch_discord_attachment(attachment, self.cache_dir)
                staged.append(path)
                send = self.ig.send_photo if kind == "photo" else self.ig.send_video
                try:
                    item_id = await asyncio.to_thread(send, ig_thread_id, path)
                except Exception as exc:
                    return await self._fail(message, str(exc))
                self.store.mark_outbound(item_id)
                self.send_cap.record_send()
        finally:
            # No local archive, ever — the cache is a staging area.
            for path in staged:
                try:
                    path.unlink(missing_ok=True)
                except OSError as exc:
                    log.warning("could not delete staged media %s: %s", path, exc)
        await self._react(message, "✅")
        return SendOutcome("sent", "media")

    async def _send_text(self, message: Any, ig_thread_id: str, text: str) -> SendOutcome:
        try:
            item_id = await asyncio.to_thread(self.ig.send_text, ig_thread_id, text)
        except Exception as exc:
            return await self._fail(message, str(exc))
        # Immediately, before any further await: the next poll will read this
        # message back out of Instagram, and without the outbound mark it would
        # be mirrored into the very thread it was typed in.
        self.store.mark_outbound(item_id)
        self.send_cap.record_send()
        await self._react(message, "✅")
        return SendOutcome("sent", item_id)

    async def _react(self, message: Any, emoji: str) -> None:
        try:
            await message.add_reaction(emoji)
        except Exception as exc:                       # a missing ✅ is not worth failing over
            log.warning("could not react %s: %s", emoji, exc)

    async def _say(self, message: Any, text: str) -> None:
        reply = getattr(message, "reply", None)
        if reply is None:
            return
        try:
            await reply(text)
        except Exception as exc:
            log.warning("could not reply in thread: %s", exc)

    async def _refuse(self, message: Any, detail: str) -> SendOutcome:
        await self._react(message, "❌")
        await self._say(message, f"**Not sent.** {detail}")
        return SendOutcome("refused", detail)

    async def _fail(self, message: Any, detail: str) -> SendOutcome:
        log.warning("outbound send failed: %s", detail)
        await self._react(message, "❌")
        await self._say(message, f"**Send failed.** {detail}")
        return SendOutcome("failed", detail)


__all__ = ["OutboundHandler", "SendOutcome"]
