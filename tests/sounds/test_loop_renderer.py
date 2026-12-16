import subprocess
from pathlib import Path

import pytest

from gloomraven.sounds.loop_renderer import LoopRenderError, render_loop


def _duration(path: Path) -> float:
    return float(subprocess.run(["soxi", "-D", str(path)], capture_output=True, check=True, text=True).stdout)


@pytest.fixture
def tone(tmp_path: Path) -> Path:
    """Ten seconds of a tone, made by SoX, which the Docker image and CI install."""
    path = tmp_path / "victory.wav"
    subprocess.run(["sox", "-n", "-r", "44100", "-c", "2", str(path), "synth", "10", "sine", "440"], check=True)
    return path


def test_the_intro_runs_to_the_loop_end_and_the_loop_from_its_start(tone: Path, tmp_path: Path):
    intro_path, loop_path = render_loop(tone, 6.0, 9.5, tmp_path / ".loops")

    assert _duration(intro_path) == pytest.approx(9.5, abs=0.001)
    assert _duration(loop_path) == pytest.approx(3.5, abs=0.001)


def test_without_a_loop_end_the_loop_runs_to_the_end_of_the_sound(tone: Path, tmp_path: Path):
    _, loop_path = render_loop(tone, 6.0, None, tmp_path / ".loops")

    assert _duration(loop_path) == pytest.approx(4.0, abs=0.001)


def test_the_loop_is_made_again_only_when_it_changed(tone: Path, tmp_path: Path):
    _, loop_path = render_loop(tone, 6.0, None, tmp_path / ".loops")
    made_at = loop_path.stat().st_mtime_ns

    render_loop(tone, 6.0, None, tmp_path / ".loops")
    unchanged_at = loop_path.stat().st_mtime_ns
    render_loop(tone, 7.0, None, tmp_path / ".loops")

    assert unchanged_at == made_at
    assert _duration(loop_path) == pytest.approx(3.0, abs=0.001)


def test_a_loop_that_ends_before_it_starts_is_refused(tone: Path, tmp_path: Path):
    with pytest.raises(LoopRenderError):
        render_loop(tone, 9.0, 8.0, tmp_path / ".loops")
