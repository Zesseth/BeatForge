"""Audio-aligned drum generation (M2.3).

Bridges ``analysis.json`` / ``groove.json`` (from :mod:`beatforge.audio`)
to MIDI events: tempo follows the analysed audio, and every event is
quantised onto the analysed beat grid. Deterministic for the same
inputs + same seed (M2 sits in the byte-identical M0–M3 tier).

No audio buffers are touched here — the input is the symbolic JSON
produced by local analysis. No network.
"""

from __future__ import annotations

import random
from pathlib import Path

from ..audio.analyze import Analysis
from ..audio.groove import Groove
from ..midi import (
    GM_CLOSED_HAT,
    GM_CRASH,
    GM_KICK,
    GM_RIDE,
    GM_SNARE,
    GM_TOM_HI,
    GM_TOM_LO,
    GM_TOM_MID,
)
from ..midi.writer import DrumEvent
from ..prompt.stylespec import StyleSpec


def load_analysis(path: Path | str) -> Analysis:
    """Load and validate an ``analysis.json`` file."""
    import json

    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    return Analysis.model_validate(payload)


def load_groove(path: Path | str) -> Groove:
    """Load and validate a ``groove.json`` file."""
    import json

    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    return Groove.model_validate(payload)


def _parse_time_signature(time_signature: str) -> tuple[int, int]:
    num_str, den_str = time_signature.split("/", 1)
    num, den = int(num_str), int(den_str)
    if num <= 0 or den <= 0:
        raise ValueError(f"invalid time signature: {time_signature!r}")
    return num, den


def _hats_subdivision(spec: StyleSpec) -> int:
    """Subdivision slots per beat based on StyleSpec.hats."""
    if spec.hats == "16th":
        return 4
    if spec.hats in ("shuffle", "swing"):
        return 3
    return 2


def _kick_slots(spec: StyleSpec, beats_per_bar: int, subdivisions: int) -> set[int]:
    """Kick slots honouring genre and kick_density, scaled to the grid.

    Genre mapping mirrors the styled generator (review, PR #50): punk/metal
    play all beats, funk plays 1 & 3 & 4, everything else plays 1 & 3.
    """
    if spec.genre in ("punk", "metal"):
        beats = set(range(beats_per_bar))
    elif spec.genre == "funk":
        beats = {b for b in (0, 2, 3) if b < beats_per_bar}
    else:
        beats = {0, 2} if beats_per_bar >= 4 else {0}
    if spec.kick_density == "more":
        beats = set(range(beats_per_bar))
    elif spec.kick_density == "less":
        beats = {0}
    return {b * subdivisions for b in beats}


def _snare_slots(spec: StyleSpec, beats_per_bar: int, subdivisions: int) -> set[int]:
    """Backbeat snares, scaled to the grid.

    Honors ``spec.backbeat`` for any meter (review, PR #50): previously
    meters with fewer than 4 beats ignored the backbeat spec entirely and
    always placed the snare on the last beat, so ``backbeat="2"`` in 3/4
    incorrectly landed on beat 3.
    """
    if spec.backbeat == "2":
        beats = {1} if beats_per_bar >= 2 else {0}
    elif spec.backbeat == "4":
        beats = {3} if beats_per_bar >= 4 else {beats_per_bar - 1}
    elif beats_per_bar >= 4:
        beats = {1, 3}
    else:
        beats = {beats_per_bar - 1}
    return {b * subdivisions for b in beats}


def _chorus_bars(analysis: Analysis) -> set[int]:
    """Bar indices the analysis marks as ``chorus`` (empty without hints)."""
    hints = getattr(analysis, "section_hints", None) or []
    return {bar for h in hints if h.label == "chorus" for bar in range(h.bar_start, h.bar_end + 1)}


def _fill_bar_indices(spec: StyleSpec, total_bars: int, chorus_bars: set[int]) -> set[int]:
    """Fill-bar selection honouring every StyleSpec.fills intent.

    ``before_chorus``: last bar of each verse immediately preceding a
    chorus section hint (mirrors the styled generator's section logic).
    ``more``/``default``: every other bar. ``fewer``: the final bar only.
    "none``: never.
    """
    if spec.fills == "none":
        return set()
    if spec.fills == "fewer":
        return {total_bars - 1}
    if spec.fills == "before_chorus":
        fill_bars: set[int] = set()
        if not chorus_bars:
            return {total_bars - 1}
        for bar in range(total_bars - 1):
            if bar not in chorus_bars and (bar + 1) in chorus_bars:
                fill_bars.add(bar)
        return fill_bars or {total_bars - 1}
    return {bar for bar in range(0, total_bars, 2)}


def _round_half_up(x: float) -> int:
    """Round a non-negative value half up (Python's round() is banker's)."""
    return int(x + 0.5)


def _grid_params(
    analysis: Analysis,
    spec: StyleSpec,
    tempo_bpm: float | None,
    ppq: int,
    max_bars: int | None,
) -> tuple[float, int, int, int, int, int, int]:
    """Shared grid math for generation and end-tick computation.

    Returns ``(playback_bpm, beats_per_bar, subdivisions, total_bars,
    grid_origin, bar_ticks, beat_ticks)``.

    ``tempo_bpm`` is the playback tempo used for seconds-to-ticks conversion.
    When it differs from the analysed tempo (fixed mode / override), the
    whole-bar budget is recomputed from the source duration at the playback
    tempo so the output length matches the audio instead of stretching with
    the tempo ratio (review, PR #50).
    """
    beats_per_bar, denominator = _parse_time_signature(analysis.time_signature)

    playback_bpm = tempo_bpm if tempo_bpm is not None else analysis.tempo_bpm
    if playback_bpm <= 0:
        raise ValueError(f"tempo_bpm must be positive: {playback_bpm}")

    follows_analysis = tempo_bpm is None or abs(tempo_bpm - analysis.tempo_bpm) < 1e-9
    first_beat_s = (
        analysis.beats_s[0]
        if analysis.beats_s
        else (analysis.bars[0].start_s if analysis.bars else 0.0)
    )
    if follows_analysis:
        total_bars = len(analysis.bars) if max_bars is None else min(max_bars, len(analysis.bars))
    else:
        # The grid starts at the first analysed beat, so only the span from
        # that beat to the source end can hold complete bars — counting the
        # pre-first-beat offset here would let the aligned end exceed the
        # audio duration (review, PR #50).
        grid_span_s = max(0.0, analysis.source.duration_s - first_beat_s)
        bars_at_tempo = int(grid_span_s * playback_bpm / 60.0 / beats_per_bar)
        total_bars = bars_at_tempo if max_bars is None else min(max_bars, bars_at_tempo)
    if total_bars <= 0:
        raise ValueError("analysis contains no complete bar; nothing to align against")

    if denominator != 4:
        raise ValueError(
            f"unsupported time signature {analysis.time_signature!r}: "
            "audio-aligned generation currently supports /4 denominators only"
        )

    subdivisions = _hats_subdivision(spec)
    beat_ticks = ppq
    if beat_ticks < subdivisions:
        raise ValueError(f"subdivision does not fit ppq={ppq}")
    # Bar length is exact; individual slot positions are rounded (below) so a
    # ppq not divisible by the subdivision count no longer shortens bars
    # (review, PR #50).
    bar_ticks = beats_per_bar * beat_ticks

    ticks_per_second = playback_bpm / 60.0 * ppq
    grid_origin = _round_half_up(first_beat_s * ticks_per_second)

    return playback_bpm, beats_per_bar, subdivisions, total_bars, grid_origin, bar_ticks, beat_ticks


def aligned_end_tick(
    analysis: Analysis,
    spec: StyleSpec,
    *,
    tempo_bpm: float | None = None,
    ppq: int = 480,
    max_bars: int | None = None,
) -> int:
    """Absolute tick of the end of the last generated bar (a bar boundary).

    Pass this to :func:`beatforge.midi.writer.write_drum_midi` as ``end_tick``
    so the file length matches the generated bars instead of ending at the
    last note-off (review, PR #50).
    """
    _, _, _, total_bars, grid_origin, bar_ticks, _ = _grid_params(
        analysis, spec, tempo_bpm, ppq, max_bars
    )
    return grid_origin + total_bars * bar_ticks


def _cap_same_pitch_overlaps(events: list[DrumEvent]) -> list[DrumEvent]:
    """Cap each note's duration at the next same-pitch onset.

    At low PPQ (e.g. ppq=24 with 16th hats, ~6 ticks per slot) the default
    30-tick duration lets a note ring into the next same-pitch onset,
    producing overlapping same-pitch notes that some samplers retrigger
    poorly (review, PR #50). Event order is preserved for determinism.
    """
    result = list(events)
    next_onset: dict[int, int] = {}
    for i in range(len(events) - 1, -1, -1):
        ev = events[i]
        if ev.note in next_onset:
            gap = next_onset[ev.note] - ev.start_tick
            if 0 < gap < ev.duration_ticks:
                result[i] = DrumEvent(ev.start_tick, ev.note, ev.velocity, gap)
        if ev.note not in next_onset or ev.start_tick < next_onset[ev.note]:
            next_onset[ev.note] = ev.start_tick
    return result


def generate_aligned_events(
    analysis: Analysis,
    spec: StyleSpec,
    *,
    seed: int = 0,
    ppq: int = 480,
    max_bars: int | None = None,
    tempo_bpm: float | None = None,
) -> list[DrumEvent]:
    """Generate drum events aligned to the analysed beat grid.

    Events are laid on the analysed beat timestamps (mapped to MIDI ticks
    via the playback tempo) so the MIDI lines up with the audio, including
    the audio's initial downbeat offset; the analysed bar count bounds the
    output length (rounded down to whole bars). ``tempo_bpm`` overrides the
    playback tempo used for the seconds-to-ticks conversion and, when it
    differs from the analysed tempo, recomputes the bar budget from the
    source duration (fixed tempo mode).

    StyleSpec fields honoured: ``hats``, ``kick_density``, ``backbeat``,
    ``fills``, ``genre`` (kick pattern), ``ghost_notes`` (snare ghosts).
    Note durations are capped at the next same-pitch onset so low-PPQ
    exports never produce overlapping same-pitch notes.

    Raises ``ValueError`` when the analysis contains no complete bar.
    """
    rng = random.Random(seed)
    (
        _playback_bpm,
        beats_per_bar,
        subdivisions,
        total_bars,
        grid_origin,
        bar_ticks,
        beat_ticks,
    ) = _grid_params(analysis, spec, tempo_bpm, ppq, max_bars)

    kick_slots = _kick_slots(spec, beats_per_bar, subdivisions)
    snare_slots = _snare_slots(spec, beats_per_bar, subdivisions)
    slots_per_bar = beats_per_bar * subdivisions
    chorus_bars = _chorus_bars(analysis)
    fill_bars = _fill_bar_indices(spec, total_bars, chorus_bars)

    events: list[DrumEvent] = []

    def _hit(tick: int, note: int, velocity: int, bar_end: int) -> DrumEvent:
        # Cap note-offs at the bar boundary so low-PPQ exports keep the
        # promised whole-bar length instead of ringing past end_tick
        # (review, PR #50).
        return DrumEvent(
            tick, note, velocity=velocity, duration_ticks=max(1, min(30, bar_end - tick))
        )

    for bar in range(total_bars):
        bar_origin = grid_origin + bar * bar_ticks
        bar_end = bar_origin + bar_ticks
        is_chorus = bar in chorus_bars
        is_fill = bar in fill_bars

        for slot in range(slots_per_bar):
            # Round absolute slot positions half up so bars keep their exact
            # length even when ppq is not divisible by the subdivision count.
            tick = bar_origin + _round_half_up(slot * beat_ticks / subdivisions)
            if slot in kick_slots:
                vel = max(1, min(127, 108 + rng.randint(-5, 5)))
                events.append(_hit(tick, GM_KICK, vel, bar_end))
            if slot in snare_slots:
                base_v = 115 if is_chorus else 105
                vel = max(1, min(127, base_v + rng.randint(-5, 5)))
                events.append(_hit(tick, GM_SNARE, vel, bar_end))
                if spec.ghost_notes:
                    # Ghost note halfway to the next beat, mirroring the
                    # styled generator (review, PR #50).
                    ghost_tick = tick + beat_ticks // 2
                    if ghost_tick < bar_end:
                        ghost_vel = max(1, min(127, 45 + rng.randint(-2, 2)))
                        events.append(_hit(ghost_tick, GM_SNARE, ghost_vel, bar_end))
            hat_vel = max(1, min(127, 80 + rng.randint(-3, 3)))
            events.append(_hit(tick, GM_CLOSED_HAT, hat_vel, bar_end))

        if is_chorus and bar % 2 == 0:
            events.append(_hit(bar_origin, GM_RIDE, 90, bar_end))

        if is_fill:
            # Fill hits land on the selected subdivision grid and stay inside
            # the final beat (review, PR #50); extra toms cycle across the
            # available slots when the grid is coarser than the fill.
            fill_origin = bar_origin + (beats_per_bar - 1) * beat_ticks
            events.append(_hit(fill_origin, GM_CRASH, 110, bar_end))
            for i, drum in enumerate((GM_TOM_HI, GM_TOM_MID, GM_TOM_LO, GM_TOM_LO)):
                slot = i % subdivisions
                tick = fill_origin + _round_half_up(slot * beat_ticks / subdivisions)
                events.append(_hit(tick, drum, 100, bar_end))

    return _cap_same_pitch_overlaps(events)


def bars_from_duration(analysis: Analysis) -> int:
    """Whole bars covered by the analysed bars list."""
    return len(analysis.bars)
