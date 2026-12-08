"""
Repeat, variant-ending, and part-order playback over resolved measures.

Unfolds a sequence of :class:`~pyabc2.parse.measures.Measure` objects into
played order and extracts monophonic :class:`~pyabc2.note.Note` melody streams.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from typing import Literal, assert_never

from ..note import Note
from .ast import TuneDocument
from .measures import (
    Measure,
    ResolvedChord,
    ResolvedNote,
    ResolvedRest,
    _pick_chord_item,
    extract_measures_from_tune,
)

__all__ = (
    "iter_notes",
    "parse_part_order",
    "play_measures",
    "play_tune",
)

_LEFT_REPEAT_BARS = frozenset({"|:", "||:", "[|:", "|::", "::", ":|:", ":||:"})
_RIGHT_REPEAT_BARS = frozenset({":|", ":||", ":|]", "::|", "::", ":|:", ":||:"})
_SECTION_END_BARS = frozenset({"||", "|]", "[|", ":|", ":||", ":|]", "::|", "::", ":|:", ":||:"})


def parse_part_order(spec: str) -> list[str]:
    """Expand an ABC v2.1 header ``P:`` part sequence (e.g. ``'ABABCDCD'``, ``'(AB)2C'``, ``'A2B2'``)."""
    tokens = [ch for ch in spec if ch not in " \t."]
    idx = 0

    def _parse_group() -> list[str]:
        nonlocal idx
        out: list[str] = []
        while idx < len(tokens):
            ch = tokens[idx]
            if ch == ")":
                idx += 1
                break
            if ch == "(":
                idx += 1
                sub = _parse_group()
            elif ch.isalpha():
                idx += 1
                sub = [ch]
            else:
                idx += 1
                continue

            # Optional repeat count following a part letter or parenthesized group.
            num_start = idx
            while idx < len(tokens) and tokens[idx].isdigit():
                idx += 1
            count = int("".join(tokens[num_start:idx])) if idx > num_start else 1
            # Guard against absurd counts from malformed headers.
            out.extend(sub * min(count, 64))
        return out

    return _parse_group()


def _is_ending_start(m: Measure) -> bool:
    return bool(m.endings) or m.ending_label is not None


def _bar_symbol(m: Measure, *, side: Literal["leading", "trailing"]) -> str:
    bar = m.leading_bar if side == "leading" else m.trailing_bar
    return bar.symbol if bar is not None else ""


def _section_end_index(measures: Sequence[Measure], start: int) -> int:
    """Find exclusive upper bound of the repeat section starting at ``start``."""
    n = len(measures)
    start_part = measures[start].part
    i = start
    while i < n:
        m = measures[i]
        if i > start:
            if m.part != start_part:
                return i
            if _bar_symbol(m, side="leading") in _LEFT_REPEAT_BARS:
                return i
        trail = _bar_symbol(m, side="trailing")
        if trail in ("|:", "||:", "[|:", "|::", "::", ":|:", ":||:"):
            # Pure left-repeat or double-repeat bar closes this section right after `i`.
            return i + 1
        next_is_ending = i + 1 < n and _is_ending_start(measures[i + 1])
        if not next_is_ending and (trail in ("||", "|]", "[|") or trail in _RIGHT_REPEAT_BARS):
            return i + 1
        i += 1
    return n


def _section_max_numeric_ending(measures: Sequence[Measure], start: int, end: int) -> int:
    highest = 0
    for j in range(start, end):
        if measures[j].endings:
            highest = max(highest, max(measures[j].endings))
    return highest


def _ending_matches_pass(m: Measure, pass_num: int, max_numeric: int) -> bool:
    if m.endings:
        return pass_num in m.endings
    if m.ending_label is not None:
        # Quoted ending (e.g. `["Last time"`) plays on the final pass after numeric endings.
        return pass_num > max_numeric if max_numeric > 0 else pass_num >= 2
    return False


def _has_ending_for_pass(
    measures: Sequence[Measure], start: int, end: int, target_pass: int
) -> bool:
    max_num = _section_max_numeric_ending(measures, start, end)
    for j in range(start, end):
        if _is_ending_start(measures[j]) and _ending_matches_pass(
            measures[j], target_pass, max_num
        ):
            return True
    return False


def _skip_ending_block(measures: Sequence[Measure], idx: int, section_end: int) -> int:
    """Advance ``idx`` past an entire variant-ending block (which may span multiple bars)."""
    limit = max(section_end, idx + 1)
    j = idx + 1
    while j < limit:
        if _is_ending_start(measures[j]):
            return j
        prev_trail = _bar_symbol(measures[j - 1], side="trailing")
        if prev_trail in _SECTION_END_BARS:
            return j
        j += 1
    return limit


def _unfold_repeats(measures: Sequence[Measure], *, max_passes: int = 16) -> list[Measure]:
    """Unfold repeats and variant endings in a contiguous list of measures."""
    n = len(measures)
    if n == 0:
        return []

    played: list[Measure] = []
    i = 0
    section_start = 0
    pass_num = 1
    in_ending = False
    section_passes = 0
    steps = 0
    max_steps = max(n * max_passes * 4, 1000)

    while i < n and steps < max_steps:
        steps += 1
        m = measures[i]
        lead = _bar_symbol(m, side="leading")
        trail = _bar_symbol(m, side="trailing")

        # Any explicit left-repeat bar or part boundary starts a fresh section
        # (even if a prior ending closed with a single `|` instead of `||`).
        if i > section_start and (
            lead in _LEFT_REPEAT_BARS or m.part != measures[section_start].part
        ):
            section_start = i
            pass_num = 1
            in_ending = False
            section_passes = 0

        # Check variant ending entry.
        if _is_ending_start(m):
            sec_end = _section_end_index(measures, section_start)
            max_num = _section_max_numeric_ending(measures, section_start, sec_end)
            if _ending_matches_pass(m, pass_num, max_num):
                in_ending = True
            else:
                i = _skip_ending_block(measures, i, sec_end)
                if i >= sec_end:
                    section_start = i
                    pass_num = 1
                    in_ending = False
                    section_passes = 0
                continue

        played.append(m)

        # Handle right-repeat bar at end of current measure.
        if trail in _RIGHT_REPEAT_BARS:
            sec_end = _section_end_index(measures, section_start)
            if in_ending:
                has_next_ending = _has_ending_for_pass(
                    measures, section_start, sec_end, pass_num + 1
                )
                # A single ending block closed by `:|` (e.g. `|: A |1 B :| C ||` or
                # `|: A |1,2 B :| C ||`) still repeats once past its last pass so the
                # final pass skips the ending block and continues into the following bar.
                ending_count = sum(
                    1 for j in range(section_start, sec_end) if _is_ending_start(measures[j])
                )
                max_num = _section_max_numeric_ending(measures, section_start, sec_end)
                should_repeat = section_passes + 1 < max_passes and (
                    has_next_ending or (ending_count == 1 and pass_num <= max_num)
                )
            else:
                lead_start = _bar_symbol(measures[section_start], side="leading")
                prev_trail = (
                    _bar_symbol(measures[section_start - 1], side="trailing")
                    if section_start > 0
                    else ""
                )
                total_passes = (
                    3 if (trail == "::|" or lead_start == "|::" or prev_trail == "|::") else 2
                )
                should_repeat = pass_num < min(total_passes, max_passes)

            if should_repeat:
                pass_num += 1
                section_passes += 1
                in_ending = False
                i = section_start
                continue

            # Finished repeating this section: skip any leftover ending blocks if we were in an ending.
            next_i = i + 1
            if in_ending:
                while next_i < sec_end and _is_ending_start(measures[next_i]):
                    next_i = _skip_ending_block(measures, next_i, sec_end)
            i = next_i
            section_start = i
            pass_num = 1
            in_ending = False
            section_passes = 0
            continue

        # Handle pure left-repeat bar on trailing edge (e.g. pickup `d |: G2BG ... :|`).
        if trail in ("|:", "||:", "[|:", "|::"):
            i += 1
            section_start = i
            pass_num = 1
            in_ending = False
            section_passes = 0
            continue

        # Handle non-repeat section end (`||`, `|]`, `[|`) when not followed by a variant ending.
        if trail in ("||", "|]", "[|"):
            next_is_ending = i + 1 < n and _is_ending_start(measures[i + 1])
            if not next_is_ending:
                i += 1
                section_start = i
                pass_num = 1
                in_ending = False
                section_passes = 0
                continue

        i += 1

    return played


def play_measures(
    measures: Sequence[Measure],
    *,
    part_order: str | None = None,
    max_passes: int = 16,
) -> list[Measure]:
    """Unfold repeats, variant endings, and optional header ``P:`` ``part_order``."""
    if not part_order:
        return _unfold_repeats(measures, max_passes=max_passes)

    parts_map: dict[str, list[Measure]] = {}
    short_parts_map: dict[str, list[Measure]] = {}
    for m in measures:
        if m.part:
            parts_map.setdefault(m.part, []).append(m)
            # Also allow single-letter lookup for annotated labels like `P:A (verse)`.
            first_tok = m.part.split()[0]
            if len(first_tok) == 1 and first_tok.isalpha() and first_tok != m.part:
                short_parts_map.setdefault(first_tok, []).append(m)
    for key, part_ms in short_parts_map.items():
        parts_map.setdefault(key, part_ms)

    order = parse_part_order(part_order)
    if not order or not any(p in parts_map for p in order):
        return _unfold_repeats(measures, max_passes=max_passes)

    played: list[Measure] = []
    for part_name in order:
        part_measures = parts_map.get(part_name)
        if part_measures:
            played.extend(_unfold_repeats(part_measures, max_passes=max_passes))
    return played


def play_tune(
    doc: TuneDocument,
    *,
    octave_base: int = 4,
    max_passes: int = 16,
) -> list[Measure]:
    """Extract and play through all measures of a :class:`~pyabc2.parse.ast.TuneDocument`."""
    measures = extract_measures_from_tune(doc, octave_base=octave_base)
    part_order: str | None = None
    for field in doc.header.fields:
        if field.key == "P":
            part_order = field.value
    return play_measures(measures, part_order=part_order, max_passes=max_passes)


def _select_chord_note(
    chord: ResolvedChord,
    strategy: Literal["first", "top", "bottom", "error"],
) -> Note:
    if strategy == "error":
        raise ValueError("chords are not allowed when chord_strategy='error'")
    chosen = _pick_chord_item(chord.notes, strategy, lambda n: n.value)
    # ABC v2.1 §4.11: chord rhythmic duration comes from its first note (`chord.duration`),
    # so shorthand chords like `[D2d]` keep duration 2 even when picking the top note `d`.
    return chosen.with_duration(chord.duration)


def iter_notes(
    measures: Sequence[Measure],
    *,
    merge_ties: bool = True,
    chord_strategy: Literal["first", "top", "bottom", "error"] = "top",
    rest_strategy: Literal["skip", "extend", "error"] = "skip",
) -> Iterator[Note]:
    """Yield a monophonic :class:`~pyabc2.note.Note` melody stream from played measures.

    Parameters
    ----------
    measures
        Sequence of resolved :class:`~pyabc2.parse.measures.Measure` objects (typically from
        :func:`play_measures` or :func:`play_tune`).
    merge_ties
        If ``True`` (default), merge tied notes of the same pitch into a single sounding note.
    chord_strategy
        How to reduce simultaneous chords: ``'top'`` (default), ``'first'``, ``'bottom'``,
        or ``'error'``.
    rest_strategy
        How to handle rests: ``'skip'`` (default, drop rests), ``'extend'`` (absorb each rest's
        duration into the preceding note; leading rests with no preceding note are dropped),
        or ``'error'``.
    """
    if chord_strategy not in ("first", "top", "bottom", "error"):
        raise ValueError(f"invalid chord_strategy: {chord_strategy!r}")
    if rest_strategy not in ("skip", "extend", "error"):
        raise ValueError(f"invalid rest_strategy: {rest_strategy!r}")

    pending: Note | None = None
    pending_tied = False

    for m in measures:
        for ev in m.events:
            if isinstance(ev, ResolvedRest):
                match rest_strategy:
                    case "error":
                        raise ValueError("rests are not allowed when rest_strategy='error'")
                    case "skip":
                        if pending is not None:
                            yield pending
                            pending = None
                            pending_tied = False
                    case "extend":
                        if pending is not None:
                            pending = pending.with_duration(pending.duration + ev.duration)
                            pending_tied = False
                    case _:
                        assert_never(rest_strategy)
                continue

            if isinstance(ev, ResolvedNote):
                curr, is_tied = ev.note, ev.tied
            elif isinstance(ev, ResolvedChord):
                curr, is_tied = _select_chord_note(ev, chord_strategy), ev.tied
            else:
                assert_never(ev)

            if pending is not None and merge_ties and pending_tied and pending.value == curr.value:
                pending = pending.with_duration(pending.duration + curr.duration)
                pending_tied = is_tied
                if not is_tied and rest_strategy != "extend":
                    yield pending
                    pending = None
                continue

            if pending is not None:
                yield pending
                pending = None
                pending_tied = False

            if (merge_ties and is_tied) or rest_strategy == "extend":
                pending = curr
                pending_tied = is_tied
            else:
                yield curr

    if pending is not None:
        yield pending
