import shlex
import subprocess
from pathlib import Path
from threading import Event
from typing import ClassVar

import pytest

from gloomraven.data_model.element_state import Element, ElementLevel
from gloomraven.data_model.game_state import GameState
from gloomraven.game_phase import GamePhase
from gloomraven.gloomhaven_app_clients.x_haven_client.x_haven_client import XHavenClient
from gloomraven.sounds import sound_player as sound_player_module
from gloomraven.sounds.sound_player import (
    Sound,
    SoundError,
    SoundOptions,
    SoundPlayer,
    SoundTrigger,
    UnknownSoundError,
)


class FakePopen:
    """Stands in for SoX, which isn't installed where the tests run."""

    started: ClassVar[list[list[str]]] = []
    envs: ClassVar[list[dict[str, str]]] = []

    def __init__(self, args: list[str], env: dict[str, str] | None = None, **_):
        FakePopen.started.append(args)
        FakePopen.envs.append(env or {})
        self.returncode: int | None = None
        self._terminated = Event()

    def poll(self) -> int | None:
        return self.returncode

    def terminate(self) -> None:
        self.returncode = -15
        self._terminated.set()

    def communicate(self) -> tuple[bytes, bytes]:
        """Play until terminated, like a looping sound."""
        self._terminated.wait()
        return b"", b""


@pytest.fixture
def sound_player(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SoundPlayer:
    FakePopen.started = []
    FakePopen.envs = []
    monkeypatch.setattr(subprocess, "Popen", FakePopen)
    monkeypatch.setattr(sound_player_module, "render_loop", _fake_render_loop)
    return SoundPlayer(tmp_path / "sounds", sound_device="default")


def _fake_render_loop(sound_file: Path, loop_from: float, loop_to: float | None, cache_path: Path) -> tuple[Path, Path]:
    """Name the files the real one would make with SoX, which isn't faked by FakePopen."""
    return cache_path / f"{sound_file.stem}.intro.wav", cache_path / f"{sound_file.stem}.loop.wav"


def test_saved_sounds_are_listed_without_extension(sound_player: SoundPlayer):
    sound_player.save_sound("victory.mp3", b"fanfare")
    sound_player.save_sound("chest.wav", b"da-da-da-daa")

    assert [sound.name for sound in sound_player.list_sounds()] == ["chest", "victory"]


def test_saving_a_sound_replaces_the_one_with_the_same_name(sound_player: SoundPlayer):
    sound_player.save_sound("victory.mp3", b"fanfare")
    sound_player.save_sound("victory.wav", b"better fanfare")

    assert [path.name for path in sound_player.sounds_path.iterdir()] == ["victory.wav"]


@pytest.mark.parametrize("file_name", ["../settings.json", "victory", "victory.exe", "a b.mp3"])
def test_a_file_name_that_is_no_sound_is_refused(sound_player: SoundPlayer, file_name: str):
    with pytest.raises(SoundError):
        sound_player.save_sound(file_name, b"")


def test_play_starts_sox_on_the_sound_file(sound_player: SoundPlayer):
    sound_player.save_sound("chest.ogg", b"")

    sound_player.play("chest")

    assert FakePopen.started == [["play", "--no-show-progress", str(sound_player.sounds_path / "chest.ogg")]]


def test_playing_an_unknown_sound_fails(sound_player: SoundPlayer):
    with pytest.raises(UnknownSoundError):
        sound_player.play("fart")


def test_victory_plays_the_victory_sound(sound_player: SoundPlayer):
    sound_player.save_sound("victory.mp3", b"")

    sound_player.on_scenario_won()

    assert len(FakePopen.started) == 1


def test_victory_without_a_victory_sound_stays_quiet(sound_player: SoundPlayer):
    sound_player.on_scenario_won()

    assert FakePopen.started == []


def test_a_sound_with_a_loop_start_repeats_from_there(sound_player: SoundPlayer):
    sound_player.save_sound("victory.mp3", b"")
    sound_player.set_loop_start("victory", 6.25)

    sound_player.play("victory")

    cache_path = sound_player.sounds_path / ".loops"
    loop_path = shlex.quote(str(cache_path / "victory.loop.wav"))
    assert sound_player.list_sounds() == [Sound(name="victory", loop_from=6.25, play_on=[SoundTrigger.VICTORY])]
    assert FakePopen.started == [
        ["play", "--no-show-progress", str(cache_path / "victory.intro.wav"), f"|sox {loop_path} -p repeat 999"]
    ]


def test_the_next_phase_stops_a_looping_sound(sound_player: SoundPlayer):
    sound_player.save_sound("victory.mp3", b"")
    sound_player.set_loop_start("victory", 6.25)
    sound_player.play("victory")
    process = sound_player._process

    sound_player.on_game_phase_set(GamePhase.WRAP_UP)

    assert process is not None and process.poll() == -15


def test_the_next_phase_lets_a_short_sound_play_out(sound_player: SoundPlayer):
    sound_player.save_sound("chest.mp3", b"")
    sound_player.play("chest")
    process = sound_player._process

    sound_player.on_game_phase_set(GamePhase.WRAP_UP)

    assert process is not None and process.poll() is None


def test_a_loop_start_of_none_plays_the_sound_once(sound_player: SoundPlayer):
    sound_player.save_sound("chest.mp3", b"")
    sound_player.set_loop_start("chest", 1.5)

    sound_player.set_loop_start("chest", None)

    assert sound_player.list_sounds() == [Sound(name="chest")]


FIXTURE_PATH = Path(__file__).parents[1] / "fixtures" / "x_haven" / "combat_server.txt"


def _game_state(air: ElementLevel) -> GameState:
    game_state = XHavenClient("127.0.0.1", 4567).process_server_message(FIXTURE_PATH.read_text(encoding="utf-8"))
    assert game_state is not None
    return game_state.model_copy(update={"element_state": {Element.AIR: air}})


def test_infusing_air_plays_its_sound(sound_player: SoundPlayer):
    sound_player.save_sound("fart.mp3", b"")
    sound_player.set_options("fart", SoundOptions(play_on=[SoundTrigger.AIR_INFUSED]))
    sound_player.on_game_state(_game_state(ElementLevel.INERT))

    sound_player.on_game_state(_game_state(ElementLevel.FULL))
    sound_player.on_game_state(_game_state(ElementLevel.FULL))

    assert FakePopen.started == [["play", "--no-show-progress", str(sound_player.sounds_path / "fart.mp3")]]


def test_air_that_was_strong_at_the_start_plays_no_sound(sound_player: SoundPlayer):
    sound_player.save_sound("fart.mp3", b"")
    sound_player.set_options("fart", SoundOptions(play_on=[SoundTrigger.AIR_INFUSED]))

    sound_player.on_game_state(_game_state(ElementLevel.FULL))

    assert FakePopen.started == []


def test_sox_plays_on_the_set_driver_and_device(tmp_path: Path, sound_player: SoundPlayer):
    pulse_player = SoundPlayer(tmp_path / "sounds", sound_driver="pulseaudio", sound_device="default")
    hdmi_player = SoundPlayer(tmp_path / "sounds", sound_driver="alsa", sound_device="default:CARD=vc4hdmi1")
    pulse_player.save_sound("chest.mp3", b"")

    pulse_player.play("chest")
    hdmi_player.play("chest")

    assert (FakePopen.envs[0]["AUDIODRIVER"], FakePopen.envs[0].get("AUDIODEV")) == ("pulseaudio", None)
    assert (FakePopen.envs[1]["AUDIODRIVER"], FakePopen.envs[1]["AUDIODEV"]) == ("alsa", "default:CARD=vc4hdmi1")


def test_air_infused_after_another_sound_still_plays_its_sound(sound_player: SoundPlayer):
    sound_player.save_sound("fart.mp3", b"")
    sound_player.save_sound("chest.mp3", b"")
    sound_player.set_options("fart", SoundOptions(play_on=[SoundTrigger.AIR_INFUSED]))
    sound_player.on_game_state(_game_state(ElementLevel.HALF))

    sound_player.play("chest")
    sound_player.on_game_state(_game_state(ElementLevel.FULL))

    assert FakePopen.started[-1] == ["play", "--no-show-progress", str(sound_player.sounds_path / "fart.mp3")]


def test_the_victory_sound_loops_its_fanfare_music_by_default(sound_player: SoundPlayer):
    sound_player.save_sound("victory.mp3", b"")

    assert sound_player.list_sounds() == [
        Sound(name="victory", loop_from=6.02, loop_to=9.70, play_on=[SoundTrigger.VICTORY])
    ]


def test_victory_plays_the_sound_set_to_play_on_it(sound_player: SoundPlayer):
    sound_player.save_sound("victory.mp3", b"")
    sound_player.save_sound("fanfare.mp3", b"")
    sound_player.set_options("victory", SoundOptions())
    sound_player.set_options("fanfare", SoundOptions(play_on=[SoundTrigger.VICTORY]))

    sound_player.on_scenario_won()

    assert FakePopen.started == [["play", "--no-show-progress", str(sound_player.sounds_path / "fanfare.mp3")]]


def test_a_deleted_sound_is_gone_with_its_options(sound_player: SoundPlayer):
    sound_player.save_sound("chest.mp3", b"")
    sound_player.set_loop_start("chest", 1.0)

    sound_player.delete_sound("chest")

    assert sound_player.list_sounds() == []
    assert "chest" not in (sound_player.sounds_path / "sounds.json").read_text()


class FakeDucker:
    def __init__(self):
        self.calls: list[str] = []
        self.restored = Event()

    def duck(self) -> None:
        self.calls.append("duck")

    def restore(self) -> None:
        self.calls.append("restore")
        self.restored.set()


def test_the_music_is_turned_down_while_a_sound_plays(tmp_path: Path, sound_player: SoundPlayer):
    ducker = FakeDucker()
    ducking_player = SoundPlayer(tmp_path / "sounds", sound_device="default", ducker=ducker)
    ducking_player.save_sound("chest.mp3", b"")

    ducking_player.play("chest")
    assert ducker.calls == ["duck"]
    ducking_player.stop()

    assert ducker.restored.wait(timeout=2)
    assert ducker.calls == ["duck", "restore"]


def test_a_sound_cut_off_by_the_next_one_leaves_the_music_down(tmp_path: Path, sound_player: SoundPlayer):
    ducker = FakeDucker()
    ducking_player = SoundPlayer(tmp_path / "sounds", sound_device="default", ducker=ducker)
    ducking_player.save_sound("chest.mp3", b"")
    ducking_player.save_sound("fart.mp3", b"")

    ducking_player.play("chest")
    ducking_player.play("fart")

    assert not ducker.restored.wait(timeout=0.2)
    assert ducker.calls == ["duck", "duck"]
