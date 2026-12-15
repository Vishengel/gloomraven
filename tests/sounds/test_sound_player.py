import shlex
import subprocess
from pathlib import Path
from threading import Event
from typing import ClassVar

import pytest

from gloomraven.game_phase import GamePhase
from gloomraven.sounds.sound_player import Sound, SoundError, SoundPlayer, UnknownSoundError


class FakePopen:
    """Stands in for SoX, which isn't installed where the tests run."""

    started: ClassVar[list[list[str]]] = []

    def __init__(self, args: list[str], **_):
        FakePopen.started.append(args)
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
    monkeypatch.setattr(subprocess, "Popen", FakePopen)
    return SoundPlayer(tmp_path / "sounds", sound_device="default")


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

    sound_file = sound_player.sounds_path / "victory.mp3"
    assert sound_player.list_sounds() == [Sound(name="victory", loop_from=6.25)]
    assert FakePopen.started == [
        ["play", "--no-show-progress", str(sound_file), f"|sox {shlex.quote(str(sound_file))} -p trim 6.25 repeat 999"]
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
    sound_player.save_sound("victory.mp3", b"")
    sound_player.set_loop_start("victory", 6.25)

    sound_player.set_loop_start("victory", None)

    assert sound_player.list_sounds() == [Sound(name="victory")]
