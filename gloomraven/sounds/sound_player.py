import logging
import os
import re
import shlex
import signal
import subprocess
from enum import StrEnum
from pathlib import Path
from threading import Lock, Thread
from typing import Protocol

from pydantic import BaseModel, Field, TypeAdapter, ValidationError

from gloomraven.data_model.element_state import Element, ElementLevel
from gloomraven.data_model.game_state import GameState
from gloomraven.game_phase import GamePhase
from gloomraven.sounds.config import CONFIG
from gloomraven.sounds.loop_renderer import LoopRenderError, forget_loop, render_loop
from gloomraven.util import write_text_atomically

logger = logging.getLogger(__name__)

# Only plain names, so a name from the web UI can't point outside the sounds folder
SOUND_FILE_NAME_PATTERN = re.compile(r"^[\w-]+\.(mp3|wav|ogg|flac)$")
VICTORY_SOUND_NAME = "victory"  # Plays when the scenario is won, until another sound is set to
# Where the menu music after Final Fantasy's victory fanfare repeats, in Jelle's victory.mp3: two bars, with the jump
# back on a beat. A sound called victory loops there unless its options say otherwise
VICTORY_LOOP_FROM, VICTORY_LOOP_TO = 6.02, 9.70
OPTIONS_FILE_NAME = "sounds.json"  # Next to the sounds, so they move together
LOOP_REPEATS = 999  # SoX's repeat needs a number: about an hour for a loop of a few seconds
LOOP_CACHE_DIR_NAME = ".loops"  # The cut up looping sounds, made again when needed


class SoundError(Exception):
    pass


class UnknownSoundError(SoundError):
    pass


class SoundTrigger(StrEnum):
    """What in the game plays a sound by itself, besides its button."""

    VICTORY = "victory"  # Victory is pressed
    AIR_INFUSED = "air_infused"  # Air becomes strong, e.g. for a fart


class SoundOptions(BaseModel):
    # Seconds into the sound where the part that repeats starts, until another sound, Stop or the next phase
    loop_from: float | None = Field(default=None, ge=0)
    loop_to: float | None = Field(default=None, gt=0)  # Where the loop jumps back; None for the end of the sound
    play_on: list[SoundTrigger] = Field(default_factory=list)


class Sound(SoundOptions):
    name: str


_OPTIONS_ADAPTER = TypeAdapter(dict[str, SoundOptions])


class Ducker(Protocol):
    """Something that turns other audio down while a sound plays, like the Spotify music."""

    def duck(self) -> None:
        """Turn down: a sound starts. Must return at once."""

    def restore(self) -> None:
        """Turn back up: the last sound ended or was stopped. Must return at once."""


class SoundPlayer:
    """
    Play your own sound files on the Pi's audio output, e.g. a fanfare when the scenario is won.

    A ScenarioWonListener, a GameStateListener for the air sound, and a GamePhaseListener that stops a looping sound.
    SoX's play command does the playing, in a process of its own, so playing returns at once. A new sound cuts off
    the one still playing. A ducker, if given, turns the music down while a sound plays.
    """

    def __init__(
        self,
        sounds_path: Path = CONFIG.sounds_path,
        sound_driver: str = CONFIG.sound_driver,
        sound_device: str = CONFIG.sound_device,
        ducker: Ducker | None = None,
    ):
        self.sounds_path = sounds_path
        self.ducker = ducker
        self.sound_driver = sound_driver
        self.sound_device = sound_device
        self._process: subprocess.Popen | None = None
        self._is_looping = False
        self._air_level: ElementLevel | None = None  # In the previous game state, to see air being infused
        self._lock = Lock()  # The web UI can play two sounds at the same moment

    def list_sounds(self) -> list[Sound]:
        """List the sounds that can be played, by their name without extension."""
        if not self.sounds_path.is_dir():
            return []
        options = self._load_options()
        names = {path.stem for path in self.sounds_path.iterdir() if SOUND_FILE_NAME_PATTERN.match(path.name)}
        return [Sound(name=name, **self._options_for(name, options).model_dump()) for name in sorted(names)]

    def save_sound(self, file_name: str, content: bytes) -> None:
        """Add a sound, or replace the one with the same name, whatever its extension."""
        if not SOUND_FILE_NAME_PATTERN.match(file_name):
            raise SoundError(
                f"{file_name!r} is not a sound file name: use letters, digits, - and _, ending in .mp3, .wav, .ogg or "
                ".flac"
            )
        self.sounds_path.mkdir(parents=True, exist_ok=True)
        new_path = self.sounds_path / file_name
        for old_path in self._find_sound_files(new_path.stem):
            old_path.unlink()
        new_path.write_bytes(content)
        logger.info("Saved the sound %s (%d bytes)", file_name, len(content))

    def delete_sound(self, name: str) -> None:
        sound_files = self._find_sound_files(name)
        if not sound_files:
            raise UnknownSoundError(f"There is no sound called {name!r} in {self.sounds_path}")
        with self._lock:
            for path in sound_files:
                path.unlink()
            forget_loop(name, self.sounds_path / LOOP_CACHE_DIR_NAME)
            options = self._load_options()
            if options.pop(name, None) is not None:
                self._save_options(options)
        logger.info("Deleted the sound %s", name)

    def set_options(self, name: str, sound_options: SoundOptions) -> None:
        """Set where the sound loops from and what plays it."""
        if not self._find_sound_files(name):
            raise UnknownSoundError(f"There is no sound called {name!r} in {self.sounds_path}")
        with self._lock:
            options = self._load_options()
            options[name] = sound_options
            self._save_options(options)

    def set_loop_start(self, name: str, loop_from: float | None) -> None:
        """Let the sound repeat from this many seconds in after playing once, or play it once with None."""
        sound_options = self._load_options().get(name, SoundOptions())
        self.set_options(name, sound_options.model_copy(update={"loop_from": loop_from}))

    def play(self, name: str) -> None:
        sound_files = self._find_sound_files(name)
        if not sound_files:
            raise UnknownSoundError(f"There is no sound called {name!r} in {self.sounds_path}")
        sound_file = sound_files[0]
        options = self._options_for(name, self._load_options())
        loop_from = options.loop_from
        args = ["play", "--no-show-progress", str(sound_file)]
        if loop_from is not None:
            try:
                intro_path, loop_path = render_loop(
                    sound_file, loop_from, options.loop_to, self.sounds_path / LOOP_CACHE_DIR_NAME
                )
            except LoopRenderError as exc:
                raise SoundError(f"Could not make the loop of {name}: {exc}") from exc
            # The intro once, then the loop over and over from a second SoX that the first one reads as its next
            # input, without a gap
            args = [
                "play",
                "--no-show-progress",
                str(intro_path),
                f"|sox {shlex.quote(str(loop_path))} -p repeat {LOOP_REPEATS}",
            ]
        # AUDIODRIVER and AUDIODEV pick SoX's output. Without AUDIODEV it plays on the driver's default
        env = {**os.environ, "AUDIODRIVER": self.sound_driver}
        if self.sound_device != "default":
            env["AUDIODEV"] = self.sound_device
        with self._lock:
            self._stop()
            try:
                self._process = subprocess.Popen(
                    args,
                    env=env,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.PIPE,
                )
            except OSError as exc:
                raise SoundError(f"Could not start SoX's play command: {exc}") from exc
            self._is_looping = loop_from is not None
            Thread(target=self._wait_for_end, args=(self._process, name), daemon=True, name="sound").start()
        if self.ducker:
            self.ducker.duck()
        logger.info("Playing the sound %s%s", sound_file.name, f", looping from {loop_from} s" if loop_from else "")

    def stop(self) -> None:
        with self._lock:
            self._stop()

    def on_scenario_won(self) -> None:
        self._play_on(SoundTrigger.VICTORY)

    def on_game_state(self, game_state: GameState) -> None:
        """Play the air sound when air becomes strong, but not for air that was strong when Gloomraven started."""
        air_level = game_state.element_state.get(Element.AIR, ElementLevel.INERT)
        was_infused = self._air_level is not None and self._air_level != ElementLevel.FULL
        self._air_level = air_level
        if was_infused and air_level == ElementLevel.FULL:
            self._play_on(SoundTrigger.AIR_INFUSED)

    def on_game_phase_set(self, game_phase: GamePhase) -> None:
        """Stop a looping sound, e.g. the victory music, when the game moves on. A short sound plays out."""
        with self._lock:
            if self._is_looping:
                self._stop()

    def _find_sound_files(self, name: str) -> list[Path]:
        if not self.sounds_path.is_dir():
            return []
        paths = self.sounds_path.iterdir()
        return sorted(path for path in paths if path.stem == name and SOUND_FILE_NAME_PATTERN.match(path.name))

    def _play_on(self, trigger: SoundTrigger) -> None:
        """Play the sound set to play on the trigger, if there is one. The first by name if there are several."""
        names = [sound.name for sound in self.list_sounds() if trigger in sound.play_on]
        if not names:
            return
        try:
            self.play(names[0])
        except SoundError as exc:
            logger.warning("Could not play the sound %s on %s: %s", names[0], trigger, exc)

    def _load_options(self) -> dict[str, SoundOptions]:
        path = self.sounds_path / OPTIONS_FILE_NAME
        try:
            if path.exists():
                return _OPTIONS_ADAPTER.validate_json(path.read_bytes())
            return self._load_old_options()
        except ValidationError as exc:
            logger.error("Every sound plays once and only on its button, %s is invalid: %s", path, exc)
            return {}

    def _load_old_options(self) -> dict[str, SoundOptions]:
        """Before sounds.json, a sound called victory played on Victory."""
        if self._find_sound_files(VICTORY_SOUND_NAME):
            return {VICTORY_SOUND_NAME: SoundOptions(play_on=[SoundTrigger.VICTORY])}
        return {}

    @staticmethod
    def _options_for(name: str, options: dict[str, SoundOptions]) -> SoundOptions:
        """Give the victory sound its loop, which has no field in the web UI."""
        sound_options = options.get(name, SoundOptions())
        if name == VICTORY_SOUND_NAME and sound_options.loop_from is None:
            return sound_options.model_copy(update={"loop_from": VICTORY_LOOP_FROM, "loop_to": VICTORY_LOOP_TO})
        return sound_options

    def _save_options(self, options: dict[str, SoundOptions]) -> None:
        """Call with the lock held."""
        write_text_atomically(self.sounds_path / OPTIONS_FILE_NAME, _OPTIONS_ADAPTER.dump_json(options).decode())

    def _stop(self) -> None:
        """Cut off the sound that's still playing. Call with the lock held."""
        if self._process is not None and self._process.poll() is None:
            self._process.terminate()
        self._is_looping = False

    def _wait_for_end(self, process: subprocess.Popen, name: str) -> None:
        """
        Wait for the sound to end, and log SoX's error if it failed, e.g. on a wrong SOUND_DEVICE.

        Turns the other audio back up, unless a next sound cut this one off.
        """
        _, stderr = process.communicate()
        if process.returncode not in (0, -signal.SIGTERM):  # SIGTERM: cut off by the next sound or Stop
            logger.warning("Could not play the sound %s: %s", name, stderr.decode(errors="replace").strip())
        with self._lock:
            is_last_sound = process is self._process
        if is_last_sound and self.ducker:
            self.ducker.restore()
