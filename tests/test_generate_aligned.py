"""Tests for drumgen generate --audio (M2.3, audio-aligned generation)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import mido
import pytest

from beatforge.audio.analyze import analyze_audio
from beatforge.gen.aligned import generate_aligned_events
from beatforge.midi.validator import validate_midi_file
from beatforge.prompt.stylespec import StyleSpec

sys.path.insert(0, str(Path(__file__).resolve().parent / "audio"))
from make_fixture import synth_click_track  # noqa: E402

pytestmark = pytest.mark.no_network


@pytest.fixture(scope="module")
def click_wav(tmp_path_factory: pytest.TempPathFactory) -> Path:
    import soundfile as sf

    path = tmp_path_factory.mktemp("m23") / "click_120bpm.wav"
    sf.write(str(path), synth_click_track(120.0, duration_s=8.0), 22050, subtype="PCM_16")
    return path


def _write_midi(events, out: Path, bpm: float, ppq: int = 480, end_tick: int | None = None) -> Path:
    from beatforge.midi.writer import write_drum_midi

    return write_drum_midi(events, out, bpm=bpm, ppq=ppq, end_tick=end_tick)


def test_output_tempo_matches_audio(click_wav: Path, tmp_path: Path) -> None:
    analysis = analyze_audio(click_wav)
    spec = StyleSpec(genre="rock")
    events = generate_aligned_events(analysis, spec, seed=42)
    out = _write_midi(events, tmp_path / "drums.mid", bpm=round(analysis.tempo_bpm))

    mid = mido.MidiFile(str(out))
    tempos = [m.tempo for m in mid.tracks[0] if m.type == "set_tempo"]
    assert tempos, "no tempo meta event"
    file_bpm = mido.tempo2bpm(tempos[0])
    assert abs(file_bpm - analysis.tempo_bpm) / analysis.tempo_bpm <= 0.02


def test_midi_length_within_one_bar(click_wav: Path, tmp_path: Path) -> None:
    analysis = analyze_audio(click_wav)
    spec = StyleSpec(genre="rock")
    events = generate_aligned_events(analysis, spec, seed=42)
    out = _write_midi(events, tmp_path / "drums.mid", bpm=round(analysis.tempo_bpm))

    mid = mido.MidiFile(str(out))
    total_ticks = sum(m.time for m in mid.tracks[0])
    ppq = mid.ticks_per_beat
    bar_ticks = 4 * ppq
    midi_bars = total_ticks / bar_ticks
    audio_bars = len(analysis.bars)
    assert abs(midi_bars - audio_bars) <= 1.0, f"midi bars {midi_bars} vs audio bars {audio_bars}"


def test_notes_on_grid_positions(click_wav: Path) -> None:
    analysis = analyze_audio(click_wav)
    spec = StyleSpec(genre="rock", hats="8th", fills="none")
    events = generate_aligned_events(analysis, spec, seed=42, ppq=480)

    subdivisions = 2
    slot_ticks = 480 // subdivisions
    first_downbeat = min(ev.start_tick for ev in events)
    for ev in events:
        assert (ev.start_tick - first_downbeat) % slot_ticks == 0, (
            f"tick {ev.start_tick} off 8th grid"
        )


def test_output_passes_validator(click_wav: Path, tmp_path: Path) -> None:
    analysis = analyze_audio(click_wav)
    spec = StyleSpec(genre="rock", fills="default")
    events = generate_aligned_events(analysis, spec, seed=42)
    out = _write_midi(events, tmp_path / "drums.mid", bpm=round(analysis.tempo_bpm))
    report = validate_midi_file(out, strict=False)
    assert report.ok, f"validator failed: {report.errors}"


def test_byte_stable_same_seed_same_audio(click_wav: Path, tmp_path: Path) -> None:
    analysis = analyze_audio(click_wav)
    spec = StyleSpec(genre="rock")
    e1 = generate_aligned_events(analysis, spec, seed=1)
    e2 = generate_aligned_events(analysis, spec, seed=1)
    p1 = _write_midi(e1, tmp_path / "a.mid", bpm=120)
    p2 = _write_midi(e2, tmp_path / "b.mid", bpm=120)
    assert p1.read_bytes() == p2.read_bytes()


def test_different_seed_different_velocities(click_wav: Path) -> None:
    analysis = analyze_audio(click_wav)
    spec = StyleSpec(genre="rock")
    e1 = generate_aligned_events(analysis, spec, seed=1)
    e2 = generate_aligned_events(analysis, spec, seed=2)
    v1 = [ev.velocity for ev in e1]
    v2 = [ev.velocity for ev in e2]
    assert v1 != v2


def test_sixteenth_hats_doubles_grid(click_wav: Path) -> None:
    analysis = analyze_audio(click_wav)
    eighth = generate_aligned_events(analysis, StyleSpec(genre="rock", hats="8th"), seed=3)
    sixteenth = generate_aligned_events(analysis, StyleSpec(genre="rock", hats="16th"), seed=3)
    hat = 42
    assert sum(1 for ev in sixteenth if ev.note == hat) == 2 * sum(
        1 for ev in eighth if ev.note == hat
    )


def test_cli_generate_audio(click_wav: Path, tmp_path: Path) -> None:
    from typer.testing import CliRunner

    from beatforge.cli.main import app

    runner = CliRunner()
    result = runner.invoke(
        app,
        [
            "generate",
            "--audio",
            str(click_wav),
            "--prompt",
            "rock",
            "--seed",
            "42",
            "--out",
            str(tmp_path / "drums.mid"),
        ],
    )
    assert result.exit_code == 0, result.output
    out = tmp_path / "drums.mid"
    assert out.exists()
    report = validate_midi_file(out, strict=False)
    assert report.ok, report.errors


def test_cli_generate_conflicting_sources_rejected(click_wav: Path, tmp_path: Path) -> None:
    from typer.testing import CliRunner

    from beatforge.cli.main import app

    analysis_path = tmp_path / "analysis.json"
    analysis_path.write_text(json.dumps({}), encoding="utf-8")
    runner = CliRunner()
    result = runner.invoke(
        app,
        [
            "generate",
            "--audio",
            str(click_wav),
            "--analysis",
            str(analysis_path),
            "--prompt",
            "rock",
            "--out",
            str(tmp_path / "drums.mid"),
        ],
    )
    assert result.exit_code != 0


def test_cli_generate_from_analysis_file(click_wav: Path, tmp_path: Path) -> None:
    from typer.testing import CliRunner

    from beatforge.cli.main import app

    analysis_path = tmp_path / "analysis.json"
    result = runner_invoke_analyze(click_wav, analysis_path)
    assert result.exit_code == 0, result.output

    runner = CliRunner()
    result = runner.invoke(
        app,
        [
            "generate",
            "--analysis",
            str(analysis_path),
            "--prompt",
            "rock",
            "--seed",
            "42",
            "--out",
            str(tmp_path / "drums.mid"),
        ],
    )
    assert result.exit_code == 0, result.output
    assert validate_midi_file(tmp_path / "drums.mid", strict=False).ok


def runner_invoke_analyze(click_wav: Path, out: Path):
    from typer.testing import CliRunner

    from beatforge.cli.main import app

    return CliRunner().invoke(app, ["analyze", "--audio", str(click_wav), "--out", str(out)])


def _synthetic_analysis(
    bars: int = 2, bpm: float = 120.0, first_beat_s: float = 0.0, time_signature: str = "4/4"
):
    from beatforge.audio.analyze import Analysis, Bar, SourceInfo

    beat_period = 60.0 / bpm
    ts_num = int(time_signature.split("/")[0])
    beats_per_bar = ts_num
    beats = [round(first_beat_s + i * beat_period, 6) for i in range(bars * beats_per_bar + 1)]
    bar_objs = [
        Bar(index=i, start_s=beats[i * beats_per_bar], end_s=beats[(i + 1) * beats_per_bar])
        for i in range(bars)
    ]
    # Duration consistent with the bar grid so tempo-budget logic has real input
    duration_s = round(first_beat_s + bars * beats_per_bar * beat_period, 6)
    return Analysis(
        schema_version="1.0",
        source=SourceInfo(sha256="0" * 64, duration_s=duration_s, sr=22050),
        tempo_bpm=bpm,
        tempo_confidence=1.0,
        time_signature=time_signature,
        beats_s=beats,
        downbeats_s=beats[::beats_per_bar],
        bars=bar_objs,
    )


def test_no_complete_bars_rejected() -> None:
    analysis = _synthetic_analysis(bars=0)
    with pytest.raises(ValueError, match="no complete bar"):
        generate_aligned_events(analysis, StyleSpec(genre="rock"))


def test_non_quarter_denominator_rejected() -> None:
    analysis = _synthetic_analysis(bars=2, time_signature="6/8")
    with pytest.raises(ValueError, match="/4 denominators only"):
        generate_aligned_events(analysis, StyleSpec(genre="rock"))


def test_events_follow_analysed_downbeat_offset() -> None:
    offset_s = 0.512
    analysis = _synthetic_analysis(bars=2, first_beat_s=offset_s)
    events = generate_aligned_events(analysis, StyleSpec(genre="rock"), seed=1, ppq=480)
    ticks_per_second = 120.0 / 60.0 * 480
    expected_first = round(offset_s * ticks_per_second)
    assert min(ev.start_tick for ev in events) == expected_first


def test_fills_policies_differ() -> None:
    from beatforge.midi import GM_CRASH

    analysis = _synthetic_analysis(bars=4)
    specs = {
        mode: StyleSpec(genre="rock", fills=mode)  # type: ignore[arg-type]
        for mode in ("none", "fewer", "default", "before_chorus")
    }
    # Compare crash-note ticks: fills stack on existing grid slots since the
    # PR #50 grid fix, so comparing all event ticks no longer distinguishes
    # policies.
    crash_sets = {
        mode: {
            ev.start_tick
            for ev in generate_aligned_events(analysis, s, seed=1)
            if ev.note == GM_CRASH
        }
        for mode, s in specs.items()
    }
    assert crash_sets["none"] == set(), "fills=none must not emit crash hits"
    assert crash_sets["none"] != crash_sets["fewer"]
    assert crash_sets["fewer"] != crash_sets["default"]


def test_fill_stays_within_final_bar() -> None:
    analysis = _synthetic_analysis(bars=2)
    for hats in ("8th", "shuffle", "16th"):
        spec = StyleSpec(genre="rock", hats=hats, fills="fewer")
        events = generate_aligned_events(analysis, spec, seed=1, ppq=480)
        bar_ticks = 4 * 480
        assert max(ev.start_tick for ev in events) < bar_ticks * 2


def test_cli_rejects_unknown_tempo_mode(click_wav: Path, tmp_path: Path) -> None:
    from typer.testing import CliRunner

    from beatforge.cli.main import app

    runner = CliRunner()
    result = runner.invoke(
        app,
        [
            "generate",
            "--audio",
            str(click_wav),
            "--prompt",
            "rock",
            "--tempo-mode",
            "fiexed",
            "--seed",
            "42",
            "--out",
            str(tmp_path / "drums.mid"),
        ],
    )
    assert result.exit_code != 0
    assert not (tmp_path / "drums.mid").exists()


def test_cli_cache_analysis_is_valid_analysis(click_wav: Path, tmp_path: Path) -> None:
    from typer.testing import CliRunner

    from beatforge.cli.main import app
    from beatforge.gen.aligned import load_analysis

    cache_dir = tmp_path / "cache"
    runner = CliRunner()
    result = runner.invoke(
        app,
        [
            "generate",
            "--audio",
            str(click_wav),
            "--prompt",
            "rock",
            "--cache-dir",
            str(cache_dir),
            "--seed",
            "42",
            "--out",
            str(tmp_path / "drums.mid"),
        ],
    )
    assert result.exit_code == 0, result.output
    cached = cache_dir / f"{click_wav.stem}.analysis.json"
    assert cached.exists()
    payload = json.loads(cached.read_text(encoding="utf-8"))
    assert "onsets_s" not in payload
    loaded = load_analysis(cached)
    assert loaded.tempo_bpm > 0


# ---------------------------------------------------------------
# PR #50 review regressions
# ---------------------------------------------------------------


def test_fractional_bpm_preserved_through_writer(tmp_path: Path) -> None:
    analysis = _synthetic_analysis(bars=2, bpm=120.5)
    events = generate_aligned_events(analysis, StyleSpec(genre="rock"), seed=1, tempo_bpm=120.5)
    out = _write_midi(events, tmp_path / "frac.mid", bpm=120.5)
    mid = mido.MidiFile(str(out))
    tempos = [m.tempo for m in mid.tracks[0] if m.type == "set_tempo"]
    file_bpm = mido.tempo2bpm(tempos[0])
    assert abs(file_bpm - 120.5) < 0.01, f"fractional bpm lost: file bpm {file_bpm}"


def test_explicit_tempo_recomputes_bar_budget() -> None:
    # 4 bars at 120 BPM = 8 s; at a fixed 60 BPM only 2 bars fit the duration
    analysis = _synthetic_analysis(bars=4, bpm=120.0)
    events = generate_aligned_events(
        analysis, StyleSpec(genre="rock", fills="none"), seed=1, tempo_bpm=60.0
    )
    bar_ticks = 4 * 480
    assert events, "expected events"
    assert max(ev.start_tick for ev in events) < 2 * bar_ticks, (
        "fixed 60 BPM must fit only 2 bars into the 8 s source"
    )
    assert any(ev.start_tick >= bar_ticks for ev in events), "second bar should still be generated"


def test_end_tick_pads_track_to_bar_boundary(tmp_path: Path) -> None:
    from beatforge.gen.aligned import aligned_end_tick

    analysis = _synthetic_analysis(bars=2, bpm=120.0)
    spec = StyleSpec(genre="rock", fills="none")
    events = generate_aligned_events(analysis, spec, seed=1)
    end_tick = aligned_end_tick(analysis, spec)
    assert end_tick == 2 * 4 * 480
    out = _write_midi(events, tmp_path / "padded.mid", bpm=120.0, end_tick=end_tick)
    mid = mido.MidiFile(str(out))
    total = sum(m.time for m in mid.tracks[0])
    assert total == end_tick, f"track length {total} != end_tick {end_tick}"


def test_low_ppq_preserves_bar_length() -> None:
    analysis = _synthetic_analysis(bars=2, bpm=120.0)
    events = generate_aligned_events(
        analysis, StyleSpec(genre="rock", hats="16th", fills="none"), seed=1, ppq=25
    )
    ticks = {ev.start_tick for ev in events}
    assert 100 in ticks, f"bar 2 downbeat should land on tick 100 (4*25), got {sorted(ticks)[:8]}"
    assert max(ticks) < 200, "two bars at ppq=25 must span exactly 200 ticks"


def test_fills_land_on_selected_grid() -> None:
    analysis = _synthetic_analysis(bars=2, bpm=120.0)
    events = generate_aligned_events(
        analysis, StyleSpec(genre="rock", hats="8th", fills="fewer"), seed=1, ppq=480
    )
    off_grid = [ev.start_tick for ev in events if ev.start_tick % 240 != 0]
    assert not off_grid, f"events off the 8th grid: {off_grid}"


def test_cli_bpm_override_applies_to_analysis_file(click_wav: Path, tmp_path: Path) -> None:
    from typer.testing import CliRunner

    from beatforge.cli.main import app

    analysis_path = tmp_path / "analysis.json"
    result = runner_invoke_analyze(click_wav, analysis_path)
    assert result.exit_code == 0, result.output

    out = tmp_path / "override.mid"
    runner = CliRunner()
    result = runner.invoke(
        app,
        [
            "generate",
            "--analysis",
            str(analysis_path),
            "--prompt",
            "rock",
            "--bpm-override",
            "90",
            "--seed",
            "42",
            "--out",
            str(out),
        ],
    )
    assert result.exit_code == 0, result.output
    mid = mido.MidiFile(str(out))
    tempos = [m.tempo for m in mid.tracks[0] if m.type == "set_tempo"]
    file_bpm = mido.tempo2bpm(tempos[0])
    assert abs(file_bpm - 90.0) / 90.0 <= 0.02, (
        f"--bpm-override ignored for --analysis: bpm {file_bpm}"
    )


def test_fixed_budget_excludes_pre_first_beat_offset() -> None:
    # Review PR #50: an 8.5 s source whose first beat starts at 1.0 s has only
    # 7.5 s of grid span, so fixed 60 BPM fits ONE 4-second bar, ending at
    # 5.0 s — the aligned end must not exceed the source duration.
    from beatforge.gen.aligned import aligned_end_tick

    analysis = _synthetic_analysis(bars=4, bpm=120.0, first_beat_s=1.0)
    analysis.source.duration_s = 8.5
    spec = StyleSpec(genre="rock", fills="none")
    events = generate_aligned_events(analysis, spec, seed=1, tempo_bpm=60.0)
    assert events, "expected events"
    end = aligned_end_tick(analysis, spec, tempo_bpm=60.0)
    ticks_per_second = 60.0 / 60.0 * 480
    end_s = end / ticks_per_second
    assert end_s <= 8.5, f"aligned end {end_s}s exceeds the 8.5 s source"
    assert abs(end_s - 5.0) < 1e-6, f"expected end at 5.0 s (1 s offset + one 4 s bar), got {end_s}"


def test_note_offs_capped_at_bar_boundary(tmp_path: Path) -> None:
    # Review PR #50: with ppq=25 the last 16th hit starts at tick 194 and the
    # default 30-tick duration would ring past the 200-tick bar end.
    from beatforge.gen.aligned import aligned_end_tick

    analysis = _synthetic_analysis(bars=2, bpm=120.0)
    spec = StyleSpec(genre="rock", hats="16th", fills="none")
    events = generate_aligned_events(analysis, spec, seed=1, ppq=25)
    end_tick = aligned_end_tick(analysis, spec, ppq=25)
    assert end_tick == 200
    out = _write_midi(events, tmp_path / "capped.mid", bpm=120.0, ppq=25, end_tick=end_tick)
    mid = mido.MidiFile(str(out))
    total = sum(m.time for m in mid.tracks[0])
    assert total == end_tick, f"track length {total} exceeds end_tick {end_tick}"


def test_out_of_range_tempo_clamped_consistently(click_wav: Path, tmp_path: Path) -> None:
    # Review PR #50: an analysed tempo outside 20..400 must be clamped before
    # generation so the tick mapping and the written tempo agree.
    import json as _json

    from typer.testing import CliRunner

    from beatforge.cli.main import app

    analysis = _synthetic_analysis(bars=2, bpm=10.0, first_beat_s=0.5)
    analysis_path = tmp_path / "slow.json"
    analysis_path.write_text(_json.dumps(analysis.model_dump()), encoding="utf-8")
    out = tmp_path / "clamped.mid"
    result = CliRunner().invoke(
        app,
        ["generate", "--analysis", str(analysis_path), "--prompt", "rock", "--out", str(out)],
    )
    assert result.exit_code == 0, result.output
    mid = mido.MidiFile(str(out))
    tempos = [m.tempo for m in mid.tracks[0] if m.type == "set_tempo"]
    assert abs(mido.tempo2bpm(tempos[0]) - 20.0) < 0.01, "writer must use the clamped tempo"
    # Events must be mapped at the same clamped tempo: first beat at 0.5 s
    # -> round(0.5 * 20/60 * 480) = 80 ticks (not 40 at the unclamped 10 BPM).
    from beatforge.gen.aligned import generate_aligned_events as gen

    events = gen(analysis, StyleSpec(genre="rock"), seed=7, tempo_bpm=20.0)
    assert min(ev.start_tick for ev in events) == 80


# ---------------------------------------------------------------
# PR #50 review round 4 — genre/ghost_notes, bar cap, backbeat,
# same-pitch overlap
# ---------------------------------------------------------------


def test_genre_changes_kick_pattern() -> None:
    # Review PR #50: aligned generator must honour spec.genre for kick
    # placement, mirroring the styled generator.
    from beatforge.midi import GM_KICK

    analysis = _synthetic_analysis(bars=2, bpm=120.0)
    rock = generate_aligned_events(analysis, StyleSpec(genre="rock", fills="none"), seed=1, ppq=480)
    punk = generate_aligned_events(analysis, StyleSpec(genre="punk", fills="none"), seed=1, ppq=480)
    rock_kicks = {ev.start_tick for ev in rock if ev.note == GM_KICK}
    punk_kicks = {ev.start_tick for ev in punk if ev.note == GM_KICK}
    # Rock: kicks on beats 1 & 3 only. Punk: kicks on all 4 beats.
    assert len(punk_kicks) > len(rock_kicks), (
        f"punk should have more kicks than rock: {len(punk_kicks)} vs {len(rock_kicks)}"
    )


def test_ghost_notes_add_snare_ghosts() -> None:
    # Review PR #50: spec.ghost_notes must produce low-velocity snare
    # ghosts halfway between backbeat hits.
    from beatforge.midi import GM_SNARE

    analysis = _synthetic_analysis(bars=2, bpm=120.0)
    no_ghost = generate_aligned_events(
        analysis, StyleSpec(genre="rock", fills="none", ghost_notes=False), seed=1, ppq=480
    )
    with_ghost = generate_aligned_events(
        analysis, StyleSpec(genre="rock", fills="none", ghost_notes=True), seed=1, ppq=480
    )
    snares_no = [ev for ev in no_ghost if ev.note == GM_SNARE]
    snares_yes = [ev for ev in with_ghost if ev.note == GM_SNARE]
    assert len(snares_yes) > len(snares_no), "ghost_notes must add extra snare hits"
    ghost_velocities = [ev.velocity for ev in snares_yes if ev.velocity < 60]
    assert ghost_velocities, "ghost notes must be low-velocity (< 60)"


def test_backbeat_2_in_3_4_lands_on_beat_2() -> None:
    # Review PR #50: backbeat="2" in 3/4 must place the snare on beat 2
    # (index 1), not on the last beat (index 2).
    from beatforge.midi import GM_SNARE

    analysis = _synthetic_analysis(bars=2, bpm=120.0, time_signature="3/4")
    events = generate_aligned_events(
        analysis,
        StyleSpec(genre="rock", backbeat="2", fills="none", hats="8th"),
        seed=1,
        ppq=480,
    )
    snare_ticks = sorted({ev.start_tick for ev in events if ev.note == GM_SNARE})
    # 3/4 bar = 3 * 480 = 1440 ticks. Beat 2 (index 1) = tick 480 within bar.
    # Bar 0 snare at 480, bar 1 snare at 1440 + 480 = 1920.
    assert 480 in snare_ticks, f"snare should be on beat 2 (tick 480), got {snare_ticks}"
    assert 1920 in snare_ticks, f"bar 2 snare should be at 1920, got {snare_ticks}"
    assert 960 not in snare_ticks, "snare must NOT be on beat 3 (tick 960) for backbeat=2"


def test_cli_bars_caps_audio_aligned_output(click_wav: Path, tmp_path: Path) -> None:
    # Review PR #50: --bars was silently ignored on the audio path.
    from typer.testing import CliRunner

    from beatforge.cli.main import app

    # 8-second click at 120 BPM = 4 bars of 4/4
    analysis_path = tmp_path / "analysis.json"
    result = runner_invoke_analyze(click_wav, analysis_path)
    assert result.exit_code == 0, result.output

    def _generate(extra_args: list[str], out_name: str) -> float:
        out = tmp_path / out_name
        result = CliRunner().invoke(
            app,
            [
                "generate",
                "--analysis",
                str(analysis_path),
                "--prompt",
                "rock",
                "--seed",
                "42",
                "--out",
                str(out),
                *extra_args,
            ],
        )
        assert result.exit_code == 0, result.output
        mid = mido.MidiFile(str(out))
        return sum(m.time for m in mid.tracks[0])

    full_ticks = _generate([], "full.mid")
    capped_ticks = _generate(["--bars", "2"], "capped.mid")
    assert capped_ticks < full_ticks, (
        f"--bars 2 must produce shorter output than uncapped: {capped_ticks} vs {full_ticks}"
    )
    # The cap must be roughly half (2 of 4 bars), allowing for grid origin offset
    ppq = mido.MidiFile(str(tmp_path / "capped.mid")).ticks_per_beat
    bar_ticks = 4 * ppq
    capped_bars = capped_ticks / bar_ticks
    assert capped_bars < 3.0, f"--bars 2 should cap near 2 bars, got {capped_bars}"


def test_no_same_pitch_overlap_at_low_ppq() -> None:
    # Review PR #50: at ppq=24 with 16th hats (~6 ticks/slot), the default
    # 30-tick duration must be capped so no note rings into the next
    # same-pitch onset.
    analysis = _synthetic_analysis(bars=2, bpm=120.0)
    events = generate_aligned_events(
        analysis,
        StyleSpec(genre="rock", hats="16th", fills="none"),
        seed=1,
        ppq=24,
    )
    sorted_events = sorted(events, key=lambda e: (e.note, e.start_tick))
    for i, ev in enumerate(sorted_events):
        off_tick = ev.start_tick + ev.duration_ticks
        for j in range(i + 1, len(sorted_events)):
            nxt = sorted_events[j]
            if nxt.note != ev.note:
                break
            assert off_tick <= nxt.start_tick, (
                f"note {ev.note} at tick {ev.start_tick} rings to {off_tick}, "
                f"overlapping next onset at {nxt.start_tick}"
            )
            break
