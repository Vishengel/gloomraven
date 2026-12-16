import json
import logging
import shlex
import subprocess
from pathlib import Path

logger = logging.getLogger(__name__)

CROSSFADE_SECONDS = 0.08  # Long enough to hide the jump back, short enough not to blur a beat


class LoopRenderError(Exception):
    pass


def render_loop(sound_file: Path, loop_from: float, loop_to: float | None, cache_path: Path) -> tuple[Path, Path]:
    """
    Cut the sound into an intro that plays once and a loop that repeats, as WAV files in cache_path.

    The end of the loop is blended into the audio just before loop_from, so the jump back is not heard as a hiccup,
    even when the music does not repeat exactly there. The intro ends with that same blend. The files are made
    again only when the sound or the loop changed.
    """
    stem = sound_file.stem
    intro_path, loop_path, key_path = (cache_path / f"{stem}.{part}" for part in ("intro.wav", "loop.wav", "json"))
    key = {"file": sound_file.name, "mtime_ns": sound_file.stat().st_mtime_ns, "from": loop_from, "to": loop_to}
    if intro_path.exists() and loop_path.exists() and key_path.exists() and json.loads(key_path.read_text()) == key:
        return intro_path, loop_path

    cache_path.mkdir(parents=True, exist_ok=True)
    full_path = cache_path / f"{stem}.full.wav"
    # Decoded once, so every cut below is exact to the sample, also for an mp3
    _sox(str(sound_file), "-b", "16", str(full_path))
    duration = float(_run(["soxi", "-D", str(full_path)]))
    end = duration if loop_to is None else min(loop_to, duration)
    if not 0 <= loop_from < end:
        raise LoopRenderError(f"The loop must start before it ends: from {loop_from} s to {end:.2f} s")
    fade = min(CROSSFADE_SECONDS, loop_from, (end - loop_from) / 2)
    blend_start = end - fade
    full = shlex.quote(str(full_path))
    blend_path = cache_path / f"{stem}.blend.wav"
    blend = []
    if fade > 0:
        # The fade-out of the loop's end and the fade-in of what comes just before loop_from, mixed
        _sox(
            "-m",
            f"|sox {full} -p trim {blend_start} ={end} fade h 0 {fade} {fade}",
            f"|sox {full} -p trim {loop_from - fade} ={loop_from} fade h {fade}",
            "-b",
            "16",
            str(blend_path),
        )
        blend = [str(blend_path)]
    _sox(f"|sox {full} -p trim 0 ={blend_start}", *blend, "-b", "16", str(intro_path))
    _sox(f"|sox {full} -p trim {loop_from} ={blend_start}", *blend, "-b", "16", str(loop_path))
    for scratch_path in (full_path, blend_path):
        scratch_path.unlink(missing_ok=True)
    key_path.write_text(json.dumps(key))
    logger.info("Cut %s into an intro and a loop from %s s to %.2f s", sound_file.name, loop_from, end)
    return intro_path, loop_path


def _sox(*args: str) -> None:
    _run(["sox", *args])


def _run(args: list[str]) -> str:
    try:
        result = subprocess.run(args, capture_output=True, check=True, text=True)
    except OSError as exc:
        raise LoopRenderError(f"Could not run {args[0]}: {exc}") from exc
    except subprocess.CalledProcessError as exc:
        raise LoopRenderError(f"{args[0]} failed: {exc.stderr.strip()}") from exc
    return result.stdout


def forget_loop(stem: str, cache_path: Path) -> None:
    """Delete the cut up sound, e.g. when the sound itself is deleted."""
    for part in ("intro.wav", "loop.wav", "json"):
        (cache_path / f"{stem}.{part}").unlink(missing_ok=True)
