import logging
import os
import re
import signal
import subprocess
from pathlib import Path
from threading import Lock, Thread

from gloomraven.sounds.config import CONFIG

logger = logging.getLogger(__name__)

# Only plain names, so a name from the web UI can't point outside the sounds folder
SOUND_FILE_NAME_PATTERN = re.compile(r"^[\w-]+\.(mp3|wav|ogg|flac)$")
VICTORY_SOUND_NAME = "victory"  # victory.mp3, victory.wav, ... plays when the scenario is won


class SoundError(Exception):
    pass


class UnknownSoundError(SoundError):
    pass


class SoundPlayer:
    """
    Play your own sound files on the Pi's audio output, e.g. a fanfare when the scenario is won. A ScenarioWonListener.

    SoX's play command does the playing, in a process of its own, so playing returns at once. A new sound cuts off
    the one still playing.
    """

    def __init__(self, sounds_path: Path = CONFIG.sounds_path, sound_device: str = CONFIG.sound_device):
        self.sounds_path = sounds_path
        self.sound_device = sound_device
        self._process: subprocess.Popen | None = None
        self._lock = Lock()  # The web UI can play two sounds at the same moment

    def list_sounds(self) -> list[str]:
        """List the names of the sounds that can be played, without their extension."""
        if not self.sounds_path.is_dir():
            return []
        return sorted({path.stem for path in self.sounds_path.iterdir() if SOUND_FILE_NAME_PATTERN.match(path.name)})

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

    def play(self, name: str) -> None:
        sound_files = self._find_sound_files(name)
        if not sound_files:
            raise UnknownSoundError(f"There is no sound called {name!r} in {self.sounds_path}")
        with self._lock:
            self._stop()
            try:
                # AUDIODEV picks the ALSA device for SoX
                self._process = subprocess.Popen(
                    ["play", "--no-show-progress", str(sound_files[0])],
                    env={**os.environ, "AUDIODRIVER": "alsa", "AUDIODEV": self.sound_device},
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.PIPE,
                )
            except OSError as exc:
                raise SoundError(f"Could not start SoX's play command: {exc}") from exc
            Thread(target=self._log_failure, args=(self._process, name), daemon=True, name="sound").start()
        logger.info("Playing the sound %s", sound_files[0].name)

    def on_scenario_won(self) -> None:
        if VICTORY_SOUND_NAME not in self.list_sounds():
            return
        try:
            self.play(VICTORY_SOUND_NAME)
        except SoundError as exc:
            logger.warning("Could not play the victory sound: %s", exc)

    def _find_sound_files(self, name: str) -> list[Path]:
        if not self.sounds_path.is_dir():
            return []
        paths = self.sounds_path.iterdir()
        return sorted(path for path in paths if path.stem == name and SOUND_FILE_NAME_PATTERN.match(path.name))

    def _stop(self) -> None:
        """Cut off the sound that's still playing."""
        if self._process is not None and self._process.poll() is None:
            self._process.terminate()

    @staticmethod
    def _log_failure(process: subprocess.Popen, name: str) -> None:
        """Wait for the sound to end, and log SoX's error if it failed, e.g. on a wrong SOUND_DEVICE."""
        _, stderr = process.communicate()
        if process.returncode not in (0, -signal.SIGTERM):  # SIGTERM: cut off by the next sound
            logger.warning("Could not play the sound %s: %s", name, stderr.decode(errors="replace").strip())
