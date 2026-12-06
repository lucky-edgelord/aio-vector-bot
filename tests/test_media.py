"""Media: the queue rules, time parsing, the ffmpeg command and the streaming source."""

import asyncio
import random
import shutil
import subprocess

import pytest

from vectiq.media.queue import Queue, Track, clock, parse_time
from vectiq.media.sources import FILTERS, FFmpegStream, ffmpeg_args, scale


def tracks(n):
    return [Track(f"t{i}", f"https://x.test/{i}", duration=60, requester=f"u{i % 2}") for i in range(1, n + 1)]


def test_queue_order_loops_and_history():
    q = Queue()
    q.add(tracks(3))
    assert q.advance().title == "t1" and len(q) == 2
    q.loop = "track"
    assert q.advance().title == "t1"                      # track loop repeats...
    assert q.advance(skipped=True).title == "t2"          # ...unless skipped
    q.loop = "queue"
    assert q.advance().title == "t3" and [t.title for t in q.tracks] == ["t2"]
    q.loop = "off"
    assert q.back().title == "t2" and q.advance().title == "t2"


def test_queue_editing():
    q = Queue(max_size=5)
    assert q.add(tracks(7)) == 5
    q.move(5, 1)
    assert [t.title for t in q.tracks][:2] == ["t5", "t1"]
    assert q.remove(1).title == "t5"
    q.skip_to(3)
    assert q.tracks[0].title == "t3"
    q.add([Track("dup", "https://x.test/3")], front=True)
    assert q.dedupe() == 1 and [t.title for t in q.tracks] == ["dup", "t4"]
    assert q.remove_by("u0") == 1 and [t.title for t in q.tracks] == ["dup"]
    q.add(tracks(3))
    q.shuffle(random.Random(1))
    assert sorted(t.title for t in q.tracks) == ["dup", "t1", "t2", "t3"]
    assert q.clear() == 4 and len(q) == 0
    with pytest.raises(IndexError):
        q.remove(1)


def test_pages_and_totals():
    q = Queue()
    q.add(tracks(23))
    assert len(q.page(3)) == 3 and q.page(3)[0][0] == 21
    assert q.total_seconds() == 23 * 60 and clock(3725) == "1:02:05" and clock(65) == "1:05"


def test_parse_time():
    assert parse_time("90") == 90 and parse_time("1:30") == 90 and parse_time("1:02:03") == 3723
    assert parse_time("1m30s") == 90 and parse_time("2h") == 7200
    for bad in ("abc", "5x", "1m30"):
        with pytest.raises(ValueError):
            parse_time(bad)


def test_ffmpeg_command():
    args = ffmpeg_args("https://cdn.test/a", headers={"User-Agent": "x"}, start=12.5, filter_name="nightcore")
    assert "-reconnect" in args and args[args.index("-ss") + 1] == "12.50"
    assert args[args.index("-af") + 1] == FILTERS["nightcore"]
    assert args[-7:] == ["-f", "s16le", "-ar", "48000", "-ac", "2", "pipe:1"]
    assert "-af" not in ffmpeg_args("/tmp/a.mp3")


def test_volume_scaling_clips():
    import array

    pcm = array.array("h", [100, -20000, 30000]).tobytes()
    assert array.array("h", scale(pcm, 2.0)).tolist() == [200, -32768, 32767]
    assert scale(pcm, 1.0) is pcm


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")
async def test_stream_reads_frames_and_tracks_position(tmp_path):
    src = tmp_path / "tone.wav"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=2", str(src)],
                   check=True)
    s = FFmpegStream(ffmpeg_args(str(src), start=0.5), start=0.5)
    await s.load()
    n = 0
    while s.read():
        n += 1
    s.cleanup()
    assert 70 <= n <= 80 and abs(s.position - 2.0) < 0.1


def test_music_is_stereo_unless_asked():
    assert ffmpeg_args("x.mp3")[-3:-1] == ["-ac", "2"]
    assert ffmpeg_args("x.mp3", stereo=False)[-3:-1] == ["-ac", "1"]
    assert FFmpegStream([], stereo=True).FRAME_BYTES == 3840 and FFmpegStream([]).is_stereo()
    assert FFmpegStream([], stereo=False).FRAME_BYTES == 1920


# -- cards and buttons ---------------------------------------------------------------------------------

import io  # noqa: E402
from types import SimpleNamespace  # noqa: E402

from PIL import Image  # noqa: E402

from vectiq.render.media import CardTrack, PlayerState, now_playing_card, queue_card  # noqa: E402


def cover_bytes():
    out = io.BytesIO()
    Image.new("RGB", (480, 360), (200, 40, 90)).save(out, "JPEG")
    return out.getvalue()


def test_cards_render():
    t = CardTrack("A very long song title " * 4, "Artist", 213, requester="lucky", cover=cover_bytes())
    png = now_playing_card(t, PlayerState(position=81, volume=80, loop="queue", filter="nightcore", up_next=3))
    assert Image.open(io.BytesIO(png)).size == (900, 300)
    live = now_playing_card(CardTrack("Radio", live=True), PlayerState(paused=True))
    assert Image.open(io.BytesIO(live)).size == (900, 300)
    rows = [(i, CardTrack(f"Song {i}", "x", 100)) for i in range(1, 11)]
    q = Image.open(io.BytesIO(queue_card(t, PlayerState(up_next=10), rows, page=1, pages=2)))
    assert q.size[0] == 900 and q.size[1] > 600
    assert Image.open(io.BytesIO(queue_card(None, PlayerState(), []))).size[0] == 900


class FakeVC:
    def __init__(self, channel):
        self.channel, self.paused, self.playing = channel, False, True

    def is_paused(self):
        return self.paused

    def is_playing(self):
        return self.playing and not self.paused

    def pause(self):
        self.paused = True

    def resume(self):
        self.paused = False


async def test_reaction_buttons(monkeypatch):
    from vectiq.cogs import media as M

    said = []
    voice = SimpleNamespace(id="vc", name="Music", voice_states={"bot": 1, "dj": 1, "fan": 1, "fan2": 1})
    guild = SimpleNamespace(id="g", name="G", voice_channels=[voice])
    cog = M.Media.__new__(M.Media)
    cog.bot = SimpleNamespace(user=SimpleNamespace(id="bot"),
                              config=SimpleNamespace(get=lambda k, d=None: {"dj_role": "DJ", "vote_skip_ratio": 0.5}
                                                     if k == "media" else d))
    p = SimpleNamespace(vc=FakeVC(voice), np_message=SimpleNamespace(id="m1"), guild=guild, votes=set(),
                        current=SimpleNamespace(requester="someone", title="Song"), queue=M.Player.__new__(M.Player))
    from vectiq.media.queue import Queue

    p.queue = Queue()

    async def say(text):
        said.append(text)

    async def skip():
        said.append("SKIPPED")

    p._say, p.skip = say, skip
    cog.players = {"g": p}
    dj = SimpleNamespace(id="dj", name="Dj", roles=[SimpleNamespace(name="DJ", id="r")], guild_permissions=None)
    fan = SimpleNamespace(id="fan", name="Fan", roles=[], guild_permissions=None)

    def press(member, emoji, msg="m1"):
        return cog.press(SimpleNamespace(guild_id="g", user_id=member.id, message_id=msg, emoji=emoji, member=member))

    await press(fan, "⏯️")
    assert p.vc.paused is False                      # only DJs pause
    await press(dj, "⏯️")
    assert p.vc.paused is True
    await press(dj, "⏯")
    assert p.vc.paused is False
    await press(dj, "🔁")
    assert p.queue.loop == "track"
    await press(fan, "⏭️")                           # 3 listeners, half needed: 2 votes
    assert "SKIPPED" not in said and any("1/2" in x for x in said)
    await press(SimpleNamespace(id="fan2", name="F2", roles=[], guild_permissions=None), "⏭️")
    assert "SKIPPED" in said
    said.clear()
    await press(dj, "⏯️", msg="other")              # buttons on an old card do nothing
    assert said == []


async def test_play_is_media_and_game_is_games(make_bot, tmp_path):
    """`play` belongs to media, `game` to mini games, and both can be on together."""
    from vectiq import modules
    from vectiq.config import Config

    cfg = Config.load("config.yaml", env={"VECTIQ_DATA_DIR": str(tmp_path)})
    for m in modules.BUILTIN:
        cfg.data["modules"][m.name] = m.name != "sentire"
    bot = make_bot(cfg)
    await bot.sync_modules()
    assert bot.get_command("play").cog.qualified_name == "Media" and bot.get_command("p").cog.qualified_name == "Media"
    assert bot.get_command("game").cog.qualified_name == "Games"
    assert bot.get_command("watch").cog.qualified_name == "Media" and bot.get_command("tv") is not None
    assert hasattr(bot.get_cog("Media").watch, "start"), "Bot TV's command mustn't shadow the leave-when-idle loop"


class FakeVisualizer:
    NAMES = ["Neon Bloom", "Ember", "Sunrise"]

    def __init__(self, vc, preset):
        self.vc = vc
        self.preset = preset if preset in self.NAMES else self.NAMES[0]
        self.stopped = False

    def set_preset(self, name):
        self.preset = name
        return name

    def next_preset(self):
        self.preset = self.NAMES[(self.NAMES.index(self.preset) + 1) % len(self.NAMES)]
        return self.preset

    def previous_preset(self):
        self.preset = self.NAMES[(self.NAMES.index(self.preset) - 1) % len(self.NAMES)]
        return self.preset

    def stop(self):
        self.stopped = True


class VisualVC:
    def __init__(self):
        self.visualizer = None
        self.started = 0

    def is_paused(self):
        return False

    async def start_visualizer(self, *, preset=None, **_):
        if preset is not None and preset not in FakeVisualizer.NAMES:
            raise ValueError("no such preset")
        self.started += 1
        self.visualizer = FakeVisualizer(self, preset)
        return self.visualizer


async def test_visualizer_is_optional_and_controllable(monkeypatch):
    import vector

    from vectiq.media import player as P

    monkeypatch.setattr(vector, "visualizer_presets", lambda: list(FakeVisualizer.NAMES), raising=False)
    cfg = {"visualizer_preset": "Nope"}
    p = P.Player(SimpleNamespace(cfg=cfg), SimpleNamespace(name="G"), VisualVC(), None)
    assert p.visual is False and p.visualizer is None and p.state().visualizer == ""   # off by default
    assert await p.show_visualizer() is None                       # a bad preset falls back to the first look
    assert p.visualizer is not None and p.preset == "Neon Bloom" and p.state().visualizer == "Neon Bloom"
    assert p.change_preset("next") == "Ember" and p.change_preset("previous") == "Neon Bloom"
    assert p.change_preset("3") == "Sunrise" and p.change_preset("ember") == "Ember"
    with pytest.raises(KeyError):
        p.change_preset("disco")
    v = p.visualizer
    p.hide_visualizer()
    assert v.stopped and p.visualizer is None and p.visual is False
    assert p.change_preset("next") == "Sunrise"                    # remembered while off
    await p.show_visualizer()
    assert p.visualizer.preset == "Sunrise" and p.vc.started == 2

    old = P.Player(SimpleNamespace(cfg={"visualizer": True}), SimpleNamespace(name="G"), SimpleNamespace(), None)
    assert old.visual and not old.can_visualize() and "SDK" in await old.show_visualizer()


def test_visualizer_settings_and_buttons():
    from vectiq.config import DEFAULTS
    from vectiq.media.player import CONTROLS, VISUALIZER_CONTROLS

    assert DEFAULTS["media"]["visualizer"] is False
    assert {CONTROLS[e] for e in VISUALIZER_CONTROLS} == {"visualizer", "preset"}


def test_which_links_have_a_picture():
    from vectiq.media.sources import _track, has_video, video_format

    assert has_video({"vcodec": "avc1", "acodec": "mp4a"})
    assert has_video({"formats": [{"vcodec": "none"}, {"vcodec": "vp9"}]})
    assert not has_video({"formats": [{"vcodec": "none", "acodec": "opus"}]})   # SoundCloud, audio files
    assert not has_video({"_type": "url", "ie_key": "Youtube", "id": "x"})      # a flat search hit: unknown
    assert _track({"title": "Clip", "webpage_url": "https://x/clip", "vcodec": "h264"}).video
    assert "height<=480" in video_format(480) and "acodec!=none" in video_format(480)


class FakeVideo:
    def __init__(self):
        self.ended = False
        self.done = asyncio.Event()

    async def wait(self):
        await self.done.wait()
        self.ended = True

    def stop(self):
        self.ended = True
        self.done.set()


class TVCall(VisualVC):
    def __init__(self):
        super().__init__()
        self.videos: list[tuple[str, FakeVideo]] = []
        self.played = []

    async def play_video(self, url):
        v = FakeVideo()
        self.videos.append((url, v))
        return v

    def is_playing(self):
        return False

    def stop(self):
        pass

    def play(self, stream, after=None, bitrate=128):
        self.played.append(stream)


async def test_bot_tv_plays_video_tracks_and_gives_the_camera_back(monkeypatch):
    from vectiq.media import player as P
    from vectiq.media.queue import Track

    monkeypatch.setattr(P, "video_url", lambda t, c="", h=720: f"https://cdn/{t.title}.mp4")
    monkeypatch.setattr(P, "stream_url", lambda t, c="": (f"https://cdn/{t.title}.opus", {}))

    class Stream:
        def __init__(self, *a, **k):
            self.volume, self.position = 1.0, 0.0

    monkeypatch.setattr(P, "FFmpegStream", Stream)
    said = []
    cfg = {"announce": False, "visualizer": True}
    p = P.Player(SimpleNamespace(cfg=cfg), SimpleNamespace(name="G"), TVCall(), None)

    async def say(t):
        said.append(t)

    p._say = say
    p.queue.add([Track("Clip", "https://x/clip", video=True), Track("Song", "https://x/song")])
    await p.play_next()
    assert p.vc.videos and p.vc.videos[0][0] == "https://cdn/Clip.mp4" and p.showing_video()
    assert p.visualizer is None, "the video has the camera"
    assert p.playing() and "📺" in p.now_text() and p.caption().startswith("📺")
    p.vc.videos[0][1].stop()                       # the video ends: the song plays, with the visualizer back
    for _ in range(100):
        if p.vc.played:
            break
        await asyncio.sleep(0.01)
    assert p.current.title == "Song" and len(p.vc.played) == 1 and not p.showing_video()
    assert p.visualizer is not None

    cfg["video"] = False                           # owners can keep it to sound only
    assert not p.can_video()

