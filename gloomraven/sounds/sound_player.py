import logging
import os
import re
import shlex
import signal
import subprocess
from pathlib import Path
from threading import Lock, Thread

from pydantic import BaseModel, Field, TypeAdapter, ValidationError

from gloomraven.game_phase import GamePhase
from gloomraven.sounds.config import CONFIG
from gloomraven.util import write_text_atomically

logger = logging.getLogger(__name__)

# Only plain names, so a name from the web UI can't point outside the sounds folder
SOUND_FILE_NAME_PATTERN = re.compile(r"^[\w-]+\.(mp3|wav|ogg|flac)$")
VICTORY_SOUND_NAME = "victory"  # victory.mp3, victory.wav, ... plays when the scenario is won
LOOP_STARTS_FILE_NAME = "loops.json"  # Next to the sounds, so they move together
LOOP_REPEATS = 999  # SoX's repeat needs a number: about an hour for a loop of a few seconds

_LOOP_STARTS_ADAPTER = TypeAdapter(dict[str, float])


class SoundError(Exception):
    pass


class UnknownSoundError(SoundError):
    pass


class Sound(BaseModel):
    name: str
    # Seconds into the sound where the part that repeats starts, until another sound, Stop or the next phase
    loop_from: float | None = Field(default=None, ge=0)


class SoundPlayer:
    """
    Play your own sound files on the Pi's audio output, e.g. a fanfare when the scenario is won.

    A ScenarioWonListener, and a GamePhaseListener that stops a looping sound. SoX's play command does the playing,
    in a process of its own, so playing returns at once. A new sound cuts off the one still playing.
    """

    def __init__(self, sounds_path: Path = CONFIG.sounds_path, sound_device: str = CONFIG.sound_device):
        self.sounds_path = sounds_path
        self.sound_device = sound_device
        self._process: subprocess.Popen | None = None
        self._is_looping = False
        self._lock = Lock()  # The web UI can play two sounds at the same moment

    def list_sounds(self) -> list[Sound]:
        """List the sounds that can be played, by their name without extension."""
        if not self.sounds_path.is_dir():
            return []
        loop_starts = self._load_loop_starts()
        names = {path.stem for path in self.sounds_path.iterdir() if SOUND_FILE_NAME_PATTERN.match(path.name)}
        return [Sound(name=name, loop_from=loop_starts.get(name)) for name in sorted(names)]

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

    def set_loop_start(self, name: str, loop_from: float | None) -> None:
        """Let the sound repeat from this many seconds in after playing once, or play it once with None."""
        if not self._find_sound_files(name):
            raise UnknownSoundError(f"There is no sound called {name!r} in {self.sounds_path}")
        with self._lock:
            loop_starts = self._load_loop_starts()
            if loop_from is None:
                loop_starts.pop(name, None)
            else:
                loop_starts[name] = loop_from
            write_text_atomically(
                self.sounds_path / LOOP_STARTS_FILE_NAME, _LOOP_STARTS_ADAPTER.dump_json(loop_starts).decode()
            )

    def play(self, name: str) -> None:
        sound_files = self._find_sound_files(name)
        if not sound_files:
            raise UnknownSoundError(f"There is no sound called {name!r} in {self.sounds_path}")
        sound_file = sound_files[0]
        loop_from = self._load_loop_starts().get(name)
        args = ["play", "--no-show-progress", str(sound_file)]
        if loop_from is not None:
            # The whole sound once, then from loop_from on over and over, from a second SoX that the first one reads
            # as its next input. Without a gap, unlike starting a new process for each round
            args.append(f"|sox {shlex.quote(str(sound_file))} -p trim {loop_from} repeat {LOOP_REPEATS}")
        with self._lock:
            self._stop()
            try:
                # AUDIODEV picks the ALSA device for SoX
                self._process = subprocess.Popen(
                    args,
                    env={**os.environ, "AUDIODRIVER": "alsa", "AUDIODEV": self.sound_device},
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.PIPE,
                )
            except OSError as exc:
                raise SoundError(f"Could not start SoX's play command: {exc}") from exc
            self._is_looping = loop_from is not None
            Thread(target=self._log_failure, args=(self._process, name), daemon=True, name="sound").start()
        logger.info("Playing the sound %s%s", sound_file.name, f", looping from {loop_from} s" if loop_from else "")

    def stop(self) -> None:
        with self._lock:
            self._stop()

    def on_scenario_won(self) -> None:
        if not self._find_sound_files(VICTORY_SOUND_NAME):
            return
        try:
            self.play(VICTORY_SOUND_NAME)
        except SoundError as exc:
            logger.warning("Could not play the victory sound: %s", exc)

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

    def _load_loop_starts(self) -> dict[str, float]:
        path = self.sounds_path / LOOP_STARTS_FILE_NAME
        if not path.exists():
            return {}
        try:
            return _LOOP_STARTS_ADAPTER.validate_json(path.read_bytes())
        except ValidationError as exc:
            logger.error("Every sound plays once, the loops in %s are invalid: %s", path, exc)
            return {}

    def _stop(self) -> None:
        """Cut off the sound that's still playing. Call with the lock held."""
        if self._process is not None and self._process.poll() is None:
            self._process.terminate()
        self._is_looping = False

    @staticmethod
    def _log_failure(process: subprocess.Popen, name: str) -> None:
        """Wait for the sound to end, and log SoX's error if it failed, e.g. on a wrong SOUND_DEVICE."""
        _, stderr = process.communicate()
        if process.returncode not in (0, -signal.SIGTERM):  # SIGTERM: cut off by the next sound
            logger.warning("Could not play the sound %s: %s", name, stderr.decode(errors="replace").strip())
