"""One player per community: the voice connection, the queue and what's playing."""

from __future__ import annotations

import asyncio
import logging
import time
from collections import OrderedDict
from typing import Any

from ..render.media import CardTrack, PlayerState, now_playing_card
from .queue import Queue, Track, clock
from .sources import FFmpegStream, fetch_bytes, ffmpeg_args, stream_url, thumbnail_url, video_url

# Reaction buttons under the "Now playing" card. Reacting (or un-reacting) presses the button.
CONTROLS = {"⏯": "pause", "⏭": "skip", "⏹": "stop", "🔁": "loop", "🔀": "shuffle", "📜": "queue",
            "🌈": "visualizer", "🎨": "preset"}
VISUALIZER_CONTROLS = ("🌈", "🎨")          # only shown when the SDK can draw a visualizer

log = logging.getLogger("vectiq.media")


def presets() -> list[str]:
    """The visualizer looks the SDK knows, in order (empty on an SDK without a visualizer)."""
    try:
        import vector

        return list(vector.visualizer_presets())
    except Exception:  # noqa: BLE001
        return []


def bar(position: float, duration: float, width: int = 18) -> str:
    if not duration:
        return "▬" * width
    done = min(width - 1, int(width * position / duration))
    return "▬" * done + "🔘" + "▬" * (width - done - 1)


class Player:
    def __init__(self, cog: Any, guild: Any, vc: Any, text_channel: Any):
        self.cog = cog
        self.guild = guild
        self.vc = vc
        self.text_channel = text_channel
        cfg = cog.cfg
        self.queue = Queue(max_size=int(cfg.get("max_queue", 500)))
        self.volume = int(cfg.get("default_volume", 80))
        self.filter = ""
        self.stay = bool(cfg.get("stay_247", False))
        self.stream: FFmpegStream | None = None
        self.votes: set[str] = set()
        self.idle_since = time.monotonic()
        self.alone_since: float | None = None
        self._gen = 0
        self._lock = asyncio.Lock()
        self.np_message: Any = None
        self._covers: OrderedDict[str, bytes | None] = OrderedDict()
        # The visualizer: off unless media.visualizer or `visualizer on`. It runs as the bot's camera while in the call.
        self.visual = bool(cfg.get("visualizer", False))
        self.preset = str(cfg.get("visualizer_preset", "") or "")
        # Bot TV: a video track plays as the bot's camera, picture and sound together.
        self.video: Any = None
        self.video_started = 0.0

    # -- state -------------------------------------------------------------------------------

    @property
    def current(self) -> Track | None:
        return self.queue.current

    @property
    def position(self) -> float:
        if self.video is not None:
            return time.monotonic() - self.video_started
        return self.stream.position if self.stream else 0.0

    def playing(self) -> bool:
        if self.current is None or self.vc is None:
            return False
        return self.showing_video() or self.vc.is_playing() or self.vc.is_paused()

    def can_video(self) -> bool:
        return self.vc is not None and hasattr(self.vc, "play_video") and bool(self.cog.cfg.get("video", True))

    def showing_video(self) -> bool:
        return self.video is not None and not getattr(self.video, "ended", True)

    def stop_video(self) -> None:
        v, self.video = self.video, None
        if v is not None:
            try:
                v.stop()
            except Exception:  # noqa: BLE001
                pass

    def now_text(self) -> str:
        t = self.current
        if t is None:
            return "Nothing is playing."
        state = "📺" if self.showing_video() else "⏸️" if self.vc.is_paused() else "▶️"
        pos = f"{clock(self.position)} / {t.length()}"
        extras = [f"🔊 {self.volume}%"]
        if self.queue.loop != "off":
            extras.append(f"🔁 {self.queue.loop}")
        if self.filter:
            extras.append(f"🎛️ {self.filter}")
        if self.visualizer is not None:
            extras.append(f"🌈 {self.preset}")
        if self.showing_video():
            extras.append("📺 video")
        who = f" · added by {t.requester_name}" if t.requester_name else ""
        return (f"{state} **{t.title}**\n{t.url}\n{bar(self.position, t.duration)} `{pos}`\n"
                f"{' · '.join(extras)}{who}")

    # -- playback ----------------------------------------------------------------------------

    async def play_next(self, *, skipped: bool = False) -> Track | None:
        async with self._lock:
            self.votes.clear()
            track = self.queue.advance(skipped=skipped)
            while track is not None:
                try:
                    await self._start(track)
                    return track
                except Exception as exc:  # noqa: BLE001 - skip tracks that won't play
                    log.warning("media: couldn't play %s: %s", track.url, exc)
                    await self._say(f"⚠️ Couldn't play **{track.title}**, skipping it.")
                    track = self.queue.advance(skipped=True)
            self.idle_since = time.monotonic()
            if self.cog.cfg.get("announce", True) and self.queue.history:
                await self._say("✅ The queue is finished. Add more with `play`.")
            return None

    async def _start(self, track: Track, at: float = 0.0) -> None:
        if track.video and self.can_video():
            return await self._start_video(track)
        url, headers = await asyncio.to_thread(stream_url, track, str(self.cog.cfg.get("cookies_file", "") or ""))
        cfg = self.cog.cfg
        self.stop_video()
        stereo = hasattr(self.vc, "say_stereo")      # an SDK from before stereo sends mono only
        stream = FFmpegStream(ffmpeg_args(url, headers=headers, start=at, filter_name=self.filter,
                                          ffmpeg=str(cfg.get("ffmpeg", "ffmpeg")), stereo=stereo),
                              start=at, stereo=stereo)
        stream.volume = self.volume / 100
        self._gen += 1
        gen = self._gen
        if self.vc.is_playing() or self.vc.is_paused():
            self.vc.stop()
            await asyncio.sleep(0.05)
        self.stream = stream

        async def after(error):
            if error:
                log.warning("media: playback error: %s", error)
            if gen == self._gen:             # not replaced by a seek, a filter change or a skip
                await self.play_next()

        if self.visual and self.visualizer is None:
            await self.show_visualizer()
        self.vc.play(stream, after=after, bitrate=max(8, min(320, int(cfg.get("bitrate", 128) or 128))))
        if at == 0 and cfg.get("announce", True):
            asyncio.get_running_loop().create_task(self.announce())

    async def _start_video(self, track: Track) -> None:
        """Bot TV: the picture and its sound as the bot's camera. Videos play from the start, at their own volume."""
        cfg = self.cog.cfg
        url = await asyncio.to_thread(video_url, track, str(cfg.get("cookies_file", "") or ""),
                                      int(cfg.get("max_video_height", 720) or 720))
        self._gen += 1
        gen = self._gen
        if self.vc.is_playing() or self.vc.is_paused():
            self.vc.stop()
        self.stream = None
        self.stop_video()
        if self.visualizer is not None:          # one camera: the video takes it, the visualizer comes back after
            v = self.visualizer
            try:
                v.stop()
            except Exception:  # noqa: BLE001
                pass
            self.vc.visualizer = None
        video = await self.vc.play_video(url)
        self.video, self.video_started = video, time.monotonic()

        async def ended():
            try:
                await video.wait()
            except Exception as exc:  # noqa: BLE001
                log.warning("media: video error: %s", exc)
            if gen == self._gen:
                self.video = None
                await self.play_next()

        asyncio.get_running_loop().create_task(ended())
        if cfg.get("announce", True):
            asyncio.get_running_loop().create_task(self.announce())

    async def skip(self) -> Track | None:
        self._gen += 1                       # the old track's after-callback must not advance again
        return await self.play_next(skipped=True)

    async def restart_at(self, seconds: float) -> None:
        """Play the current track again from ``seconds`` (seek, replay, filters)."""
        if self.current is None:
            return
        async with self._lock:
            await self._start(self.current, at=max(0.0, seconds))

    def set_volume(self, percent: int) -> None:
        self.volume = percent
        if self.stream is not None:
            self.stream.volume = percent / 100

    async def stop(self) -> None:
        self._gen += 1
        self.queue.clear()
        self.queue.current = None
        self.stop_video()
        if self.vc is not None:
            self.vc.stop()
        self.idle_since = time.monotonic()

    # -- visualizer --------------------------------------------------------------------------

    def can_visualize(self) -> bool:
        return self.vc is not None and hasattr(self.vc, "start_visualizer")

    @property
    def visualizer(self) -> Any:
        return getattr(self.vc, "visualizer", None) if self.vc is not None else None

    async def show_visualizer(self) -> str | None:
        """Turn the visualizer on. Returns why it can't, or None."""
        self.visual = True
        if not self.can_visualize():
            return "this Vector SDK has no visualizer; update vector-sdk-py"
        if self.visualizer is not None or self.showing_video():
            return None                          # a video has the camera; the visualizer follows it
        try:
            v = await self.vc.start_visualizer(preset=self.preset or None)
        except Exception as exc:  # noqa: BLE001 - a bad preset name: start with the first one
            if not self.preset:
                log.warning("media: couldn't start the visualizer: %s", exc)
                return str(exc)
            self.preset = ""
            try:
                v = await self.vc.start_visualizer()
            except Exception as exc2:  # noqa: BLE001
                log.warning("media: couldn't start the visualizer: %s", exc2)
                return str(exc2)
        self.preset = v.preset
        return None

    def hide_visualizer(self) -> None:
        self.visual = False
        v = self.visualizer
        if v is not None:
            try:
                v.stop()
            except Exception:  # noqa: BLE001
                pass
            self.vc.visualizer = None

    def change_preset(self, how: str) -> str:
        """``next``, ``previous`` or a preset name or number. Remembers it even while the visualizer is off."""
        names = presets()
        if how in ("next", "previous", "prev"):
            v = self.visualizer
            if v is not None:
                self.preset = v.next_preset() if how == "next" else v.previous_preset()
                return self.preset
            i = names.index(self.preset) if self.preset in names else -1
            self.preset = names[(i + (1 if how == "next" else -1)) % len(names)] if names else self.preset
            return self.preset
        if how.isdigit() and names and 1 <= int(how) <= len(names):
            how = names[int(how) - 1]
        match = next((n for n in names if n.lower() == how.lower()), None) or \
            next((n for n in names if how.lower() in n.lower()), None)
        if match is None:
            raise KeyError(how)
        self.preset = match
        if self.visualizer is not None:
            self.preset = self.visualizer.set_preset(match)
        return self.preset

    async def leave(self) -> None:
        self.hide_visualizer()
        self.visual = bool(self.cog.cfg.get("visualizer", False))
        await self.stop()
        if self.vc is not None:
            try:
                await self.vc.disconnect()
            except Exception:  # noqa: BLE001
                pass
        self.vc = None

    # -- cards -------------------------------------------------------------------------------

    async def cover(self, track: Track) -> bytes | None:
        url = thumbnail_url(track)
        if not url:
            return None
        if url not in self._covers:
            self._covers[url] = await asyncio.to_thread(fetch_bytes, url)
            while len(self._covers) > 64:
                self._covers.popitem(last=False)
        return self._covers[url]

    async def card_track(self, t: Track, *, art: bool = True) -> CardTrack:
        return CardTrack(t.title, t.uploader, t.duration, t.live, t.requester_name,
                         await self.cover(t) if art else None, ident=t.url)

    def state(self) -> PlayerState:
        nxt = self.queue.tracks[0].title if self.queue.tracks else ""
        return PlayerState(position=self.position, paused=bool(self.vc and self.vc.is_paused()), volume=self.volume,
                           loop=self.queue.loop, filter=self.filter, up_next=len(self.queue),
                           queue_seconds=self.queue.total_seconds(), next_title=nxt,
                           visualizer=self.preset if self.visualizer is not None else "")

    def caption(self) -> str:
        t = self.current
        if t is None:
            return "Nothing is playing."
        who = f" · added by {t.requester_name}" if t.requester_name else ""
        icon = "📺" if t.video and self.can_video() else "🎶"
        return f"{icon} **{t.title}** `{t.length()}`{who}\n{t.url}"

    async def now_playing_png(self) -> bytes | None:
        if self.current is None or not self.cog.cfg.get("cards", True):
            return None
        try:
            ct = await self.card_track(self.current)
            return await asyncio.to_thread(now_playing_card, ct, self.state(), community=getattr(self.guild, "name", ""))
        except Exception:  # noqa: BLE001 - fall back to text
            log.exception("media: couldn't draw the now-playing card")
            return None

    async def announce(self, channel: Any = None) -> Any:
        """Post the "Now playing" card (or text) with control buttons; remembers it so the buttons work."""
        import io

        import vector

        if self.current is None:
            return None
        channel = channel or self.text_channel
        png = await self.now_playing_png()
        try:
            if png:
                msg = await channel.send(self.caption(), file=vector.File(io.BytesIO(png), filename="now-playing.png"))
            else:
                msg = await channel.send(self.caption() + "\n" + self.now_text().split("\n", 2)[-1])
        except Exception:  # noqa: BLE001
            log.exception("media: couldn't post now playing")
            return None
        self.np_message = msg
        if self.cog.cfg.get("controls", True):
            for emoji in CONTROLS:
                if emoji in VISUALIZER_CONTROLS and not self.can_visualize():
                    continue
                try:
                    await msg.add_reaction(emoji)
                except Exception:  # noqa: BLE001
                    break
        return msg

    async def _say(self, text: str) -> None:
        try:
            await self.text_channel.send(text)
        except Exception:  # noqa: BLE001
            pass
