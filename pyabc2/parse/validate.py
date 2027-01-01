"""
Validation and diagnostics over the ABC AST and resolved measures.

Provides:

- :func:`validate_measures` — measure duration checks (with pickup and complementary-bar handling)
- :func:`validate_lyrics` — ``w:`` aligned lyric syllable-to-note count validation (including ``|`` bars)
- :func:`validate_ast` — unclosed slurs, undeclared ``U:`` user-defined decorations, ``V:`` notices,
  and ``strict=False`` unparsed tokens
- :func:`validate_body` / :func:`validate_tune` — combined entry points
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction
from typing import Literal

from ..key import Key
from .ast import (
    BarLineNode,
    BodyLine,
    ChordNode,
    DecorationNode,
    InfoFieldNode,
    InlineFieldNode,
    LyricLine,
    MusicLine,
    NoteNode,
    SlurEndNode,
    SlurStartNode,
    Span,
    TuneBody,
    TuneDocument,
    UnparsedNode,
    VoiceOverlayNode,
)
from .measures import Measure, Meter, ResolvedRest, extract_measures, extract_measures_from_tune

__all__ = (
    "Diagnostic",
    "tokenize_lyric_line",
    "validate_ast",
    "validate_body",
    "validate_lyrics",
    "validate_measures",
    "validate_tune",
)

_SECTION_BREAK_BARS = frozenset(
    {"||", "|]", "[|", ":|", ":||", ":|]", "::|", "::", ":|:", ":||:", "|:", "||:", "[|:", "|::"}
)
_RE_USER_DEF = re.compile(r"^\s*([H-Wh-w~])\s*=")


@dataclass(frozen=True, slots=True)
class Diagnostic:
    """A single validation finding with severity, stable code, message, and optional source span."""

    severity: Literal["error", "warning", "info"]
    code: str
    message: str
    span: Span | None = None


# === 1. Measure duration validation ===


def _is_multi_measure_rest_only(m: Measure) -> bool:
    return (
        len(m.events) == 1
        and isinstance(m.events[0], ResolvedRest)
        and m.events[0].multi_measure_count is not None
    )


def validate_measures(measures: Sequence[Measure]) -> list[Diagnostic]:
    """Validate that resolved measures match their active meter.

    Allows short pickup (anacrusis) measures at the start of a tune or section, and
    allows short closing bars at section/part/tune boundaries when they complement the
    current section's pickup, the next section's pickup, or (at tune/part end) the
    tune's opening pickup.
    """
    diagnostics: list[Diagnostic] = []
    n = len(measures)

    starts: list[bool] = []
    for i, m in enumerate(measures):
        prev = measures[i - 1] if i > 0 else None
        prev_trail = prev.trailing_bar.symbol if prev and prev.trailing_bar else ""
        curr_lead = m.leading_bar.symbol if m.leading_bar else ""
        is_ending = bool(m.endings) or m.ending_label is not None
        starts.append(
            i == 0
            or (prev is not None and m.part != prev.part)
            or (
                not is_ending
                and (prev_trail in _SECTION_BREAK_BARS or curr_lead in _SECTION_BREAK_BARS)
            )
        )

    tune_pickup: tuple[Fraction, Fraction] | None = None
    if (
        n > 0
        and measures[0].meter is not None
        and not _is_multi_measure_rest_only(measures[0])
        and Fraction(0) < measures[0].duration < measures[0].meter.duration
    ):
        tune_pickup = (measures[0].duration, measures[0].meter.duration)

    section_pickup: Fraction | None = None

    for i, m in enumerate(measures):
        if m.meter is None or _is_multi_measure_rest_only(m):
            continue

        if starts[i]:
            section_pickup = None

        dur = m.duration
        expected = m.meter.duration

        if dur == expected:
            continue

        # Pickup (anacrusis) at start of tune or section.
        if starts[i] and Fraction(0) < dur < expected:
            section_pickup = dur
            continue

        curr_trail = m.trailing_bar.symbol if m.trailing_bar else ""
        ends_tune_or_part = i == n - 1 or measures[i + 1].part != m.part
        closes_section = ends_tune_or_part or curr_trail in _SECTION_BREAK_BARS

        if closes_section:
            # 1. Complements current section's own pickup.
            if section_pickup is not None and dur + section_pickup == expected:
                continue
            # 2. Complements the immediately following section's pickup (e.g. `|2 ... || B_pickup |`).
            if (
                i + 1 < n
                and starts[i + 1]
                and (next_meter := measures[i + 1].meter) is not None
                and next_meter.duration == expected
                and not _is_multi_measure_rest_only(measures[i + 1])
                and Fraction(0) < measures[i + 1].duration < expected
                and dur + measures[i + 1].duration == expected
            ):
                continue
            # 3. At tune/part end, complements the tune's opening pickup on loop-back.
            if (
                ends_tune_or_part
                and tune_pickup is not None
                and tune_pickup[1] == expected
                and dur + tune_pickup[0] == expected
            ):
                continue

        code = "measure-short" if dur < expected else "measure-long"
        diagnostics.append(
            Diagnostic(
                severity="warning",
                code=code,
                message=f"measure {m.index + 1} has duration {dur} (expected {expected})",
                span=m.span,
            )
        )

    return diagnostics


# === 2. Aligned w: lyric validation (ABC v2.1 §5) ===


def _tokenize_lyric_segment(segment: str) -> list[str]:
    """Tokenize one bar (or full line) of a ``w:`` lyric string into note-aligned slots."""
    slots: list[str] = []
    cur: list[str] = []
    i = 0
    n = len(segment)

    def _flush_cur() -> None:
        if cur:
            slots.append("".join(cur))
            cur.clear()

    while i < n:
        ch = segment[i]
        if ch == "\\" and i + 1 < n and segment[i + 1] in ("-", "_", "*", "|", "~", "\\"):
            cur.append(segment[i : i + 2])
            i += 2
            continue
        if ch in " \t":
            _flush_cur()
            i += 1
            continue
        if ch == "_":
            _flush_cur()
            slots.append("_")
            i += 1
            continue
        if ch == "*":
            _flush_cur()
            slots.append("*")
            i += 1
            continue
        if ch == "-":
            had_text = bool(cur)
            _flush_cur()
            # Count consecutive hyphens: a single hyphen splits/joins a syllable (including
            # leading `-mor` or trailing `a-`); standalone `-` or extra hyphens add note slots.
            j = i
            while j < n and segment[j] == "-":
                j += 1
            run = j - i
            has_following_text = j < n and segment[j] not in " \t_*"
            extra_slots = run - 1 if (had_text or has_following_text) else run
            for _ in range(extra_slots):
                slots.append("-")
            i = j
            continue
        cur.append(ch)
        i += 1

    _flush_cur()
    return slots


def tokenize_lyric_line(text: str) -> list[list[str]]:
    """Split an ABC ``w:`` lyric string into bar groups of note-aligned syllable slots.

    Returns a single-element list ``[slots]`` when ``text`` contains no unescaped ``|``,
    or one slot list per bar segment when ``|`` bar alignment is used.
    """
    # Split on unescaped `|`.
    segments: list[str] = []
    start = 0
    i = 0
    n = len(text)
    while i < n:
        if text[i] == "\\" and i + 1 < n:
            i += 2
            continue
        if text[i] == "|":
            segments.append(text[start:i])
            start = i + 1
        i += 1
    segments.append(text[start:])
    return [_tokenize_lyric_segment(seg) for seg in segments]


def _line_has_aligned_lyrics(lines: Sequence[BodyLine], idx: int) -> bool:
    """Return True if music line at ``idx`` (or its ``\\``-continuation run) is followed by ``w:``."""
    j = idx
    while j < len(lines):
        cur = lines[j]
        if not isinstance(cur, MusicLine):
            break
        j += 1
        if not cur.continuation:
            break
    return j < len(lines) and isinstance(lines[j], LyricLine) and lines[j].kind == "w"  # type: ignore[union-attr]


def _music_run_bar_note_counts(lines: Sequence[MusicLine]) -> list[int]:
    """Count lyric-bearing items (notes & chords, excluding rests/grace/overlay) per bar."""
    bar_counts: list[int] = []
    cur = 0
    for line in lines:
        in_overlay = False
        for item in line.items:
            if isinstance(item, BarLineNode):
                in_overlay = False
                if cur > 0 or bar_counts:
                    bar_counts.append(cur)
                    cur = 0
            elif isinstance(item, VoiceOverlayNode):
                in_overlay = True
            elif not in_overlay and isinstance(item, (NoteNode, ChordNode)):
                cur += 1
    if cur > 0 or not bar_counts:
        bar_counts.append(cur)
    return bar_counts


def validate_lyrics(body: TuneBody) -> list[Diagnostic]:
    """Validate aligned ``w:`` lyric lines against note counts on the preceding music line(s)."""
    diagnostics: list[Diagnostic] = []
    cur_music_run: list[MusicLine] = []
    run_open = False

    lines = body.lines
    idx = 0
    while idx < len(lines):
        line = lines[idx]
        if isinstance(line, MusicLine):
            if run_open:
                cur_music_run.append(line)
            else:
                cur_music_run = [line]
            run_open = line.continuation
            idx += 1
            continue

        if isinstance(line, LyricLine) and line.kind == "w":
            # Collect any immediately following `+:` continuation lines for this `w:` line.
            text_parts = [line.text]
            span_end = line.span.end
            j = idx + 1
            while j < len(lines) and isinstance(lines[j], InfoFieldNode) and lines[j].key == "+":  # type: ignore[union-attr]
                cont = lines[j]
                assert isinstance(cont, InfoFieldNode)
                text_parts.append(cont.value)
                span_end = cont.span.end
                j += 1
            lyric_span = Span(line.span.start, span_end)
            full_text = " ".join(p for p in text_parts if p)

            if not cur_music_run:
                diagnostics.append(
                    Diagnostic(
                        severity="warning",
                        code="orphan-lyric",
                        message="aligned 'w:' lyric line has no preceding music line",
                        span=lyric_span,
                    )
                )
                idx = j
                continue

            bar_note_counts = _music_run_bar_note_counts(cur_music_run)
            lyric_bars = tokenize_lyric_line(full_text)
            # Drop trailing empty segment after a line-ending `|` (so `w: foo bar |` is not
            # misclassified as bar-aligned, while `w: a | b |` stays bar-aligned).
            if len(lyric_bars) > 1 and not lyric_bars[-1]:
                lyric_bars = lyric_bars[:-1]

            if len(lyric_bars) == 1:
                # No internal `|` in w: line -> compare total syllable slots against total notes.
                n_slots = len(lyric_bars[0])
                n_notes = sum(bar_note_counts)
                if n_slots != n_notes:
                    diagnostics.append(
                        Diagnostic(
                            severity="warning",
                            code="lyric-count-mismatch",
                            message=(
                                f"aligned 'w:' line has {n_slots} syllable slot(s) "
                                f"for {n_notes} note(s)"
                            ),
                            span=lyric_span,
                        )
                    )
            else:
                if len(lyric_bars) > len(bar_note_counts):
                    diagnostics.append(
                        Diagnostic(
                            severity="warning",
                            code="lyric-bar-mismatch",
                            message=(
                                f"aligned 'w:' line has {len(lyric_bars)} bar segment(s) "
                                f"for {len(bar_note_counts)} music bar(s)"
                            ),
                            span=lyric_span,
                        )
                    )
                for b_idx, (l_slots, n_notes) in enumerate(zip(lyric_bars, bar_note_counts), 1):
                    # Per ABC v2.1 §5, `|` advances to the next bar so fewer slots is valid;
                    # more slots than notes overflows the bar.
                    if len(l_slots) > n_notes:
                        diagnostics.append(
                            Diagnostic(
                                severity="warning",
                                code="lyric-bar-overflow",
                                message=(
                                    f"aligned 'w:' bar {b_idx} has {len(l_slots)} syllable slot(s) "
                                    f"for {n_notes} note(s)"
                                ),
                                span=lyric_span,
                            )
                        )

            idx = j
            continue

        # Any other non-continuation line closes an open continuation run.
        run_open = False
        idx += 1

    return diagnostics


# === 3. Structural / AST checks ===


def _collect_declared_decorations(fields: Sequence[InfoFieldNode]) -> set[str]:
    declared: set[str] = set()
    for field in fields:
        if field.key == "U":
            m = _RE_USER_DEF.match(field.value)
            if m is not None:
                declared.add(m.group(1))
    return declared


def validate_ast(
    body: TuneBody,
    *,
    declared_decorations: set[str] | None = None,
) -> list[Diagnostic]:
    """Run structural checks on a :class:`~pyabc2.parse.ast.TuneBody` AST."""
    diagnostics: list[Diagnostic] = []
    declared = set(declared_decorations or ())
    slur_stack: list[Span] = []
    saw_multivoice = False
    saw_voice_overlay = False
    warned_decos: set[str] = set()

    for line in body.lines:
        if isinstance(line, InfoFieldNode):
            if line.key == "U":
                m = _RE_USER_DEF.match(line.value)
                if m is not None:
                    declared.add(m.group(1))
            elif line.key == "V" and not saw_multivoice:
                saw_multivoice = True
                diagnostics.append(
                    Diagnostic(
                        severity="info",
                        code="multivoice-unsupported",
                        message="multi-voice field 'V:' detected (single-voice semantics only)",
                        span=line.span,
                    )
                )
            continue

        if not isinstance(line, MusicLine):
            continue

        for item in line.items:
            if isinstance(item, UnparsedNode):
                diagnostics.append(
                    Diagnostic(
                        severity="warning",
                        code="unparsed-syntax",
                        message=f"unparsed syntax {item.raw!r}",
                        span=item.span,
                    )
                )
            elif isinstance(item, SlurStartNode):
                slur_stack.append(item.span)
            elif isinstance(item, SlurEndNode):
                if slur_stack:
                    slur_stack.pop()
                else:
                    diagnostics.append(
                        Diagnostic(
                            severity="warning",
                            code="unmatched-slur-end",
                            message="closing slur ')' without matching '('",
                            span=item.span,
                        )
                    )
            elif isinstance(item, InlineFieldNode):
                if item.key == "V" and not saw_multivoice:
                    saw_multivoice = True
                    diagnostics.append(
                        Diagnostic(
                            severity="info",
                            code="multivoice-unsupported",
                            message="inline multi-voice field '[V:...]' detected (single-voice semantics only)",
                            span=item.span,
                        )
                    )
            elif isinstance(item, VoiceOverlayNode):
                if not saw_voice_overlay:
                    saw_voice_overlay = True
                    diagnostics.append(
                        Diagnostic(
                            severity="info",
                            code="voice-overlay-unsupported",
                            message="voice overlay '&' detected; overlay voice ignored (single-voice semantics only)",
                            span=item.span,
                        )
                    )
            elif isinstance(item, DecorationNode):
                if (
                    item.kind == "user_defined"
                    and item.symbol not in declared
                    and item.symbol not in warned_decos
                ):
                    warned_decos.add(item.symbol)
                    diagnostics.append(
                        Diagnostic(
                            severity="info",
                            code="undeclared-decoration",
                            message=f"user-defined decoration symbol {item.symbol!r} used without 'U:' declaration",
                            span=item.span,
                        )
                    )

    for open_span in slur_stack:
        diagnostics.append(
            Diagnostic(
                severity="warning",
                code="unclosed-slur",
                message="opening slur '(' without matching ')'",
                span=open_span,
            )
        )

    return diagnostics


# === Combined entry points ===


def validate_body(
    body: TuneBody,
    *,
    key: Key | str = "C",
    meter: Meter | Fraction | str | None = None,
    unit_duration: Fraction | str | None = None,
    declared_decorations: set[str] | None = None,
) -> list[Diagnostic]:
    """Run AST, lyric, and measure-duration validations on a :class:`TuneBody`."""
    measures = extract_measures(body, key=key, meter=meter, unit_duration=unit_duration)
    return [
        *validate_ast(body, declared_decorations=declared_decorations),
        *validate_lyrics(body),
        *validate_measures(measures),
    ]


def validate_tune(
    doc: TuneDocument,
    *,
    measures: Sequence[Measure] | None = None,
) -> list[Diagnostic]:
    """Run AST, lyric, and measure-duration validations on a complete :class:`TuneDocument`."""
    declared = _collect_declared_decorations(doc.header.fields)
    ms = extract_measures_from_tune(doc) if measures is None else measures
    return [
        *validate_ast(doc.body, declared_decorations=declared),
        *validate_lyrics(doc.body),
        *validate_measures(ms),
    ]
