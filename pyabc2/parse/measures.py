"""
Measure grouping and musical resolution over the ABC AST.

Converts a :class:`~pyabc2.parse.ast.TuneBody` or
:class:`~pyabc2.parse.ast.TuneDocument` into resolved :class:`Measure` objects:

- Active ``K:`` / ``M:`` / ``L:`` / ``P:`` context tracking (line and inline)
- Bar-scoped accidentals (explicit ``^``, ``_``, ``=`` persist per pitch+octave until the next bar)
- Broken rhythms (``>``, ``<``, ``>>``, ``<<``, ``>>>``, ``<<<``)
- General tuplets (``(p``, ``(p:q``, ``(p:q:r`` per ABC v2.1 §4.13)
- Chords and multi-measure rests (``Z``, ``X``)
"""

from __future__ import annotations

import re
import warnings
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from fractions import Fraction
from typing import Any, Literal, TypeAlias, TypeVar, assert_never

from ..key import Key
from ..note import Note
from ..pitch import ACCIDENTAL_DVALUES, pitch_class_value
from .ast import (
    BarLineNode,
    BrokenRhythmNode,
    ChordNode,
    DurationSpec,
    InfoFieldNode,
    InlineFieldNode,
    MusicLine,
    NoteNode,
    RestNode,
    Span,
    TuneBody,
    TuneDocument,
    TupletNode,
    VariantEndingNode,
    VoiceOverlayNode,
)

__all__ = (
    "Measure",
    "Meter",
    "ResolvedChord",
    "ResolvedEvent",
    "ResolvedNote",
    "ResolvedRest",
    "default_unit_duration",
    "extract_measures",
    "extract_measures_from_tune",
    "parse_key",
    "parse_meter",
    "parse_note",
    "parse_unit_duration",
)

_RE_SIMPLE_METER = re.compile(r"^\s*(\d+)\s*/\s*(\d+)\s*$")
_RE_COMPOUND_METER = re.compile(r"^\s*\(?\s*(\d+(?:\s*\+\s*\d+)+)\s*\)?\s*/\s*(\d+)\s*$")


@dataclass(frozen=True, slots=True)
class Meter:
    """Musical time signature / ABC ``M:`` meter preserving written numerator and denominator."""

    numerator: int | tuple[int, ...]
    denominator: int
    symbol: str | None = None

    def __post_init__(self) -> None:
        if self.denominator <= 0:
            raise ValueError(f"meter denominator must be positive, got {self.denominator}")
        if isinstance(self.numerator, tuple):
            if not self.numerator or any(n <= 0 for n in self.numerator):
                raise ValueError(f"meter numerator parts must be positive, got {self.numerator!r}")
        elif self.numerator <= 0:
            raise ValueError(f"meter numerator must be positive, got {self.numerator}")

    @property
    def duration(self) -> Fraction:
        """Total rhythmic duration of one full measure as a :class:`~fractions.Fraction`."""
        num = sum(self.numerator) if isinstance(self.numerator, tuple) else self.numerator
        return Fraction(num, self.denominator)

    @property
    def is_compound(self) -> bool:
        """Whether this is a compound meter (6/8, 9/8, or 12/8) for ABC v2.1 tuplet defaults."""
        return (
            isinstance(self.numerator, int)
            and self.denominator == 8
            and self.numerator in (6, 9, 12)
        )

    @classmethod
    def from_abc(cls, raw: str) -> Meter | None:
        """Parse an ABC ``M:`` field value (returns ``None`` for ``''`` or ``'none'``)."""
        return parse_meter(raw)

    def __str__(self) -> str:
        if self.symbol is not None:
            return self.symbol
        if isinstance(self.numerator, tuple):
            return f"({'+'.join(str(n) for n in self.numerator)})/{self.denominator}"
        return f"{self.numerator}/{self.denominator}"


@dataclass(frozen=True, slots=True)
class ResolvedNote:
    """A resolved single pitched note with bar-scoped accidentals and rhythm applied."""

    note: Note
    tied: bool
    span: Span


@dataclass(frozen=True, slots=True)
class ResolvedRest:
    """A resolved rest (visible ``z``, invisible ``x``, or multi-measure ``Z`` / ``X``)."""

    kind: Literal["z", "x", "Z", "X"]
    duration: Fraction
    multi_measure_count: int | None
    span: Span


@dataclass(frozen=True, slots=True)
class ResolvedChord:
    """A resolved simultaneous chord with its effective rhythmic duration."""

    notes: tuple[Note, ...]
    duration: Fraction
    tied: bool
    span: Span


ResolvedEvent: TypeAlias = ResolvedNote | ResolvedRest | ResolvedChord


@dataclass(frozen=True, slots=True)
class Measure:
    """A single resolved measure in source order (before repeat unfolding)."""

    index: int
    line_index: int
    leading_bar: BarLineNode | None
    trailing_bar: BarLineNode | None
    endings: tuple[int, ...]
    ending_label: str | None
    part: str | None
    key: Key
    meter: Meter | None
    unit_duration: Fraction
    events: tuple[ResolvedEvent, ...]
    span: Span

    @property
    def duration(self) -> Fraction:
        """Total rhythmic duration of all events in this measure."""
        total = Fraction(0)
        for ev in self.events:
            if isinstance(ev, ResolvedNote):
                total += ev.note.duration
            else:
                total += ev.duration
        return total

    @property
    def notes(self) -> list[Note]:
        """Resolved :class:`~pyabc2.note.Note` instances in this measure (chords reduced to top note, rests skipped)."""
        out: list[Note] = []
        for ev in self.events:
            if isinstance(ev, ResolvedNote):
                out.append(ev.note)
            elif isinstance(ev, ResolvedChord):
                top = _pick_chord_item(ev.notes, "top", lambda n: n.value)
                out.append(top.with_duration(ev.duration))
            elif isinstance(ev, ResolvedRest):
                continue
            else:
                assert_never(ev)
        return out

    def __str__(self) -> str:
        """Compact single-line ABC summary of this measure's bars, endings, and resolved events."""
        parts: list[str] = []
        if self.leading_bar is not None:
            parts.append(self.leading_bar.symbol)
        if self.ending_label is not None:
            parts.append(f'["{self.ending_label}"')
        elif self.endings:
            parts.append("[" + ",".join(str(n) for n in self.endings))
        bar_accidentals: dict[tuple[str, int], Note] = {}
        for ev in self.events:
            if isinstance(ev, ResolvedNote):
                tie = "-" if ev.tied else ""
                parts.append(
                    f"{ev.note.to_abc(key=self.key, unit_duration=self.unit_duration, bar_accidentals=bar_accidentals.values())}{tie}"
                )
                bar_accidentals[(ev.note.class_name[0], ev.note.octave)] = ev.note
            elif isinstance(ev, ResolvedChord):
                inner_parts: list[str] = []
                for note in ev.notes:
                    inner_parts.append(
                        note.to_abc(
                            key=self.key,
                            unit_duration=self.unit_duration,
                            bar_accidentals=bar_accidentals.values(),
                        )
                    )
                    bar_accidentals[(note.class_name[0], note.octave)] = note
                tie = "-" if ev.tied else ""
                parts.append(f"[{''.join(inner_parts)}]{tie}")
            elif isinstance(ev, ResolvedRest):
                if ev.multi_measure_count is not None:
                    dur_s = str(ev.multi_measure_count) if ev.multi_measure_count != 1 else ""
                else:
                    dur_s = _format_duration_fraction(ev.duration / self.unit_duration)
                parts.append(f"{ev.kind}{dur_s}")
            else:
                assert_never(ev)
        if self.trailing_bar is not None:
            parts.append(self.trailing_bar.symbol)
        return " ".join(parts)

    def _repr_html_(self) -> None:  # pragma: no cover
        try:
            from IPython.display import display

            from ..abcjs.widget import ABCJSWidget
        except ImportError:
            warnings.warn(
                "The 'abcjs-widget' extra is required for HTML representation of measures via abcjs."
            )
        else:
            abc = (
                f"M:{self.meter if self.meter is not None else 'none'}\n"
                f"L:{self.unit_duration.numerator}/{self.unit_duration.denominator}\n"
                f"K:{self.key}\n"
                f"{self}\n"
            )
            display(ABCJSWidget(abc=abc))

    def _repr_pretty_(self, p: Any, cycle: bool) -> None:  # pragma: no cover
        if cycle:
            p.text(f"{type(self).__name__}(...)")
            return
        part_s = f", part={self.part!r}" if self.part is not None else ""
        p.text(
            f"{type(self).__name__}("
            f"index={self.index}{part_s}, key={self.key}, meter={self.meter}, abc={str(self)!r}"
            ")"
        )


# === Meter, unit-duration, and key field parsers ===


def parse_meter(raw: str) -> Meter | None:
    """Parse an ABC ``M:`` value (e.g. ``'6/8'``, ``'C|'``, ``'none'``) to a :class:`Meter`."""
    s = raw.strip()
    if not s or s.lower() == "none":
        return None
    if s == "C":
        return Meter(4, 4, symbol="C")
    if s == "C|":
        return Meter(2, 2, symbol="C|")

    m = _RE_SIMPLE_METER.match(s)
    if m is not None:
        num, den = int(m.group(1)), int(m.group(2))
        if num <= 0 or den <= 0:
            raise ValueError(f"invalid meter specification: {raw!r}")
        return Meter(num, den)

    mc = _RE_COMPOUND_METER.match(s)
    if mc is not None:
        parts = tuple(int(part) for part in mc.group(1).split("+"))
        den = int(mc.group(2))
        if den <= 0 or any(p <= 0 for p in parts):
            raise ValueError(f"invalid meter specification: {raw!r}")
        return Meter(parts, den)

    raise ValueError(f"invalid ABC meter specification: {raw!r}")


def default_unit_duration(meter: Meter | Fraction | None) -> Fraction:
    """Compute ABC v2.1 §4.3 default ``L:`` unit note length from the active meter."""
    dur = meter.duration if isinstance(meter, Meter) else meter
    if dur is not None and dur < Fraction(3, 4):
        return Fraction(1, 16)
    return Fraction(1, 8)


def parse_unit_duration(raw: str) -> Fraction:
    """Parse an ABC ``L:`` unit note length (e.g. ``'1/8'``, ``'1/16'``, ``'1'``) to a :class:`~fractions.Fraction`."""
    s = raw.strip()
    m = _RE_SIMPLE_METER.match(s)
    if m is not None:
        num, den = int(m.group(1)), int(m.group(2))
        if num <= 0 or den <= 0:
            raise ValueError(f"invalid unit note length: {raw!r}")
        return Fraction(num, den)
    if s.isdigit() and int(s) > 0:
        return Fraction(int(s))
    raise ValueError(f"invalid unit note length: {raw!r}")


# ABC v2.1 §4.6 key-field modifier keywords (e.g. `K:G clef=treble-8 octave=-1`, `K:G treble2-8`).
_KEY_KV_MODIFIERS = frozenset({"clef", "middle", "m", "transpose", "t", "octave", "stafflines"})
_RE_BARE_CLEF = re.compile(
    r"^(?:treble|alto|tenor|bass|perc|none)[1-5]?(?:[+-](?:8|15))?$",
    re.IGNORECASE,
)


def parse_key(raw: str) -> Key:
    """Parse an ABC ``K:`` field value into a :class:`~pyabc2.key.Key`.

    Handles empty ``K:`` / ``K:none`` (no key signature -> C major), ``K:HP``/``K:Hp``
    (Highland bagpipe, 2 sharps), and strips ABC v2.1 §4.6 key modifiers
    (``clef=...``, bare clefs like ``treble-8`` or ``bass3``, ``exp``, and trailing
    accidental overrides like ``^g``) before delegating to :class:`~pyabc2.key.Key`.
    Raises :class:`ValueError` for modifier-only specs like ``clef=bass`` that do not
    specify a key tonic (preserving the active key on inline ``[K:clef=bass]``).
    """
    s = raw.strip()
    if not s:
        return Key("C")

    tokens = s.split()
    if tokens[0].lower() == "none":
        return Key("C")
    if tokens[0] in ("HP", "Hp"):
        # Highland bagpipe signature has F# and C# (same key signature as D major).
        return Key("D")

    kept: list[str] = []
    for idx, tok in enumerate(tokens):
        if "=" in tok and tok.split("=", 1)[0].lower() in _KEY_KV_MODIFIERS:
            continue
        if tok.lower() == "exp" or _RE_BARE_CLEF.match(tok) is not None:
            break
        if idx > 0 and tok[0] in "^_=":
            break
        kept.append(tok)
    if not kept:
        raise ValueError(f"no key tonic in ABC key specification: {raw!r}")
    return Key(" ".join(kept))


def parse_note(
    abc: str,
    *,
    key: Key | str = "C",
    octave_base: int = 4,
    unit_duration: Fraction = Fraction(1, 8),
) -> Note:
    """Parse a single ABC note string (e.g. ``'^f2'``, ``'_B,3/2'``) into a :class:`~pyabc2.note.Note`."""
    from .tokens import BASIC_NOTE, ABCParseError, _parse_with

    active_key = key if isinstance(key, Key) else parse_key(key)
    try:
        node = _parse_with(BASIC_NOTE, abc, NoteNode)
    except ABCParseError as exc:
        raise ValueError(f"invalid ABC note specification: {abc!r}") from exc
    return _resolve_note(
        node,
        key=active_key,
        bar_accidentals={},
        octave_base=octave_base,
        duration=unit_duration * _duration_multiplier(node.duration),
    )


# === Pitch & rhythm helpers ===

_ACCIDENTAL_ABC_TO_ASCII: dict[str, str] = {"^": "#", "_": "b", "=": "="}
_T = TypeVar("_T")


def _pick_chord_item(
    items: Sequence[_T],
    strategy: Literal["first", "top", "bottom"],
    pitch_key: Callable[[_T], int],
) -> _T:
    # TODO: consider a "closest" chord strategy using neighboring non-chord pitches
    if strategy == "first":
        return items[0]
    if strategy == "top":
        return max(items, key=pitch_key)
    if strategy == "bottom":
        return min(items, key=pitch_key)
    assert_never(strategy)


def _octave_from_abc_parts(note: str, oct: str | None = None, *, base: int = 4) -> int:
    """Return absolute octave from ABC note letter case and ``,``/``'`` marks."""
    doctave_from_case = 0 if note.isupper() else 1
    if oct is not None:
        doctave_plus = oct.count("'")
        doctave_minus = oct.count(",")
    else:
        doctave_plus = doctave_minus = 0
    return base + doctave_from_case + doctave_plus - doctave_minus


def _resolve_note(
    node: NoteNode,
    *,
    key: Key,
    bar_accidentals: dict[tuple[str, int], str],
    octave_base: int,
    duration: Fraction,
) -> Note:
    octave = _octave_from_abc_parts(node.letter, node.octave_marks, base=octave_base)
    nat = node.letter.upper()
    pitch_key = (nat, octave)

    if node.accidental is not None:
        acc_ascii = "".join(_ACCIDENTAL_ABC_TO_ASCII[c] for c in node.accidental)
        bar_accidentals[pitch_key] = acc_ascii
        dvalue = acc_ascii.count("#") - acc_ascii.count("b")
        class_name: str | None = nat + acc_ascii
    elif pitch_key in bar_accidentals:
        acc_ascii = bar_accidentals[pitch_key]
        dvalue = acc_ascii.count("#") - acc_ascii.count("b")
        class_name = nat + acc_ascii
    else:
        key_acc = key.accidentals.get(nat, "")
        dvalue = ACCIDENTAL_DVALUES[key_acc] if key_acc else 0
        class_name = (nat + key_acc) if key_acc else None

    value = pitch_class_value(nat) + 12 * octave + dvalue
    note = Note(value, duration)
    if class_name is not None:
        note._class_name = class_name
    note._octave = octave
    return note


def _duration_multiplier(spec: DurationSpec | None) -> Fraction:
    return spec.to_fraction() if spec is not None else Fraction(1)


def _format_duration_fraction(frac: Fraction) -> str:
    if frac == 1:
        return ""
    num, den = frac.numerator, frac.denominator
    if den == 1:
        return str(num)
    if num == 1 and den == 2:
        return "/"
    if num == 1:
        return f"/{den}"
    return f"{num}/{den}"


def _broken_rhythm_factors(symbol: str) -> tuple[Fraction, Fraction]:
    """Return ``(left_factor, right_factor)`` for ``>``, ``<``, ``>>``, etc."""
    n = len(symbol)
    short_f = Fraction(1, 2**n)
    long_f = Fraction(2) - short_f
    if symbol[0] == ">":
        return long_f, short_f
    return short_f, long_f


def _tuplet_ratio_and_count(node: TupletNode, *, is_compound: bool) -> tuple[Fraction, int]:
    """Return ``(duration_scale, affected_count)`` per ABC v2.1 §4.13."""
    p = node.p
    if node.q is not None:
        q = node.q
    elif p in (2, 4, 8):
        q = 3
    elif p in (3, 6):
        q = 2
    else:
        # p in (5, 7, 9): 3 in compound time (6/8, 9/8, 12/8), 2 in simple time.
        q = 3 if is_compound else 2
    r = node.r if node.r is not None else p
    return Fraction(q, p), r


def _scale_event(ev: ResolvedEvent, factor: Fraction) -> ResolvedEvent:
    if isinstance(ev, ResolvedNote):
        return replace(ev, note=ev.note.with_duration(ev.note.duration * factor))
    if isinstance(ev, ResolvedRest):
        return replace(ev, duration=ev.duration * factor)
    if isinstance(ev, ResolvedChord):
        return replace(
            ev,
            notes=tuple(n.with_duration(n.duration * factor) for n in ev.notes),
            duration=ev.duration * factor,
        )
    assert_never(ev)


# === Main measure extraction pass ===


def extract_measures(
    body: TuneBody,
    *,
    key: Key | str = "C",
    meter: Meter | Fraction | str | None = None,
    unit_duration: Fraction | str | None = None,
    octave_base: int = 4,
) -> list[Measure]:
    r"""Group a parsed :class:`~pyabc2.parse.ast.TuneBody` into resolved :class:`Measure`\ s.

    Pass ``meter`` as a :class:`Meter` or ABC string (e.g. ``'6/8'``) to preserve the written
    denominator; passing a :class:`~fractions.Fraction` uses its reduced numerator/denominator.
    """
    active_key = key if isinstance(key, Key) else parse_key(key)

    if isinstance(meter, str):
        active_meter = parse_meter(meter)
    elif isinstance(meter, Fraction):
        active_meter = Meter(meter.numerator, meter.denominator)
    else:
        active_meter = meter
    is_compound = active_meter.is_compound if active_meter is not None else False

    if unit_duration is None:
        active_unit = default_unit_duration(active_meter)
        unit_explicit = False
    elif isinstance(unit_duration, str):
        active_unit = parse_unit_duration(unit_duration)
        unit_explicit = True
    else:
        active_unit = unit_duration
        unit_explicit = True

    active_part: str | None = None
    bar_accidentals: dict[tuple[str, int], str] = {}

    measures: list[Measure] = []
    cur_events: list[ResolvedEvent] = []
    cur_leading_bar: BarLineNode | None = None
    cur_endings: tuple[int, ...] = ()
    cur_ending_label: str | None = None
    cur_line_idx = 0
    cur_key = active_key
    cur_meter = active_meter
    cur_unit = active_unit
    cur_part = active_part

    pending_broken: Fraction | None = None
    tuplet_scale = Fraction(1)
    tuplet_remaining = 0

    def _begin_measure_if_needed(line_idx: int) -> None:
        nonlocal cur_line_idx, cur_key, cur_meter, cur_unit, cur_part
        if not cur_events:
            cur_line_idx = line_idx
            cur_key = active_key
            cur_meter = active_meter
            cur_unit = active_unit
            cur_part = active_part

    def _flush(trailing_bar: BarLineNode | None) -> None:
        nonlocal cur_events, cur_leading_bar, cur_endings, cur_ending_label
        if not cur_events:
            return
        start = (
            cur_leading_bar.span.start if cur_leading_bar is not None else cur_events[0].span.start
        )
        end = trailing_bar.span.end if trailing_bar is not None else cur_events[-1].span.end
        measures.append(
            Measure(
                index=len(measures),
                line_index=cur_line_idx,
                leading_bar=cur_leading_bar,
                trailing_bar=trailing_bar,
                endings=cur_endings,
                ending_label=cur_ending_label,
                part=cur_part,
                key=cur_key,
                meter=cur_meter,
                unit_duration=cur_unit,
                events=tuple(cur_events),
                span=Span(start, end),
            )
        )
        cur_events = []
        cur_leading_bar = None
        cur_endings = ()
        cur_ending_label = None

    def _apply_info_field(field_key: str, field_value: str) -> None:
        nonlocal active_key, active_meter, is_compound, active_unit, unit_explicit, active_part
        nonlocal pending_broken, tuplet_remaining, tuplet_scale
        if field_key == "K":
            try:
                active_key = parse_key(field_value)
            except ValueError:
                pass  # shortcut: malformed in-body K: ignored here; validate.py can report it
        elif field_key == "M":
            try:
                active_meter = parse_meter(field_value)
                is_compound = active_meter.is_compound if active_meter is not None else False
                if not unit_explicit:
                    active_unit = default_unit_duration(active_meter)
            except ValueError:
                pass
        elif field_key == "L":
            try:
                active_unit = parse_unit_duration(field_value)
                unit_explicit = True
            except ValueError:
                pass
        elif field_key == "P":
            if cur_events:
                _flush(None)
                bar_accidentals.clear()
            pending_broken = None
            tuplet_remaining = 0
            tuplet_scale = Fraction(1)
            active_part = field_value

    def _consume_rhythm_factor() -> Fraction:
        nonlocal pending_broken, tuplet_remaining, tuplet_scale
        factor = Fraction(1)
        if pending_broken is not None:
            factor *= pending_broken
            pending_broken = None
        if tuplet_remaining > 0:
            factor *= tuplet_scale
            tuplet_remaining -= 1
            if tuplet_remaining == 0:
                tuplet_scale = Fraction(1)
        return factor

    for line_idx, line in enumerate(body.lines):
        if isinstance(line, InfoFieldNode):
            _apply_info_field(line.key, line.value)
            continue
        if not isinstance(line, MusicLine):
            continue

        in_overlay = False
        for item in line.items:
            if isinstance(item, BarLineNode):
                in_overlay = False
                bar_accidentals.clear()
                pending_broken = None
                # Note: tuplets may technically span bar lines per ABC v2.1 §4.13, so
                # `tuplet_remaining` is preserved here (flagging cross-bar tuplets in trad
                # tunes is left to a future configurable lint/validation check).
                if cur_events:
                    _flush(item)
                else:
                    cur_leading_bar = item

            elif isinstance(item, VariantEndingNode):
                in_overlay = False
                if cur_events:
                    _flush(None)
                    bar_accidentals.clear()
                cur_endings = item.numbers
                cur_ending_label = item.label

            elif isinstance(item, VoiceOverlayNode):
                # shortcut: ignore overlay voice events until next bar (single-voice semantics;
                # validate_ast emits `voice-overlay-unsupported`)
                in_overlay = True
                pending_broken = None
                tuplet_remaining = 0
                tuplet_scale = Fraction(1)

            elif in_overlay:
                continue

            elif isinstance(item, InlineFieldNode):
                _apply_info_field(item.key, item.value)

            elif isinstance(item, TupletNode):
                tuplet_scale, tuplet_remaining = _tuplet_ratio_and_count(
                    item, is_compound=is_compound
                )

            elif isinstance(item, BrokenRhythmNode):
                if cur_events:
                    left_f, right_f = _broken_rhythm_factors(item.symbol)
                    cur_events[-1] = _scale_event(cur_events[-1], left_f)
                    pending_broken = right_f

            elif isinstance(item, NoteNode):
                _begin_measure_if_needed(line_idx)
                dur = active_unit * _duration_multiplier(item.duration) * _consume_rhythm_factor()
                note = _resolve_note(
                    item,
                    key=active_key,
                    bar_accidentals=bar_accidentals,
                    octave_base=octave_base,
                    duration=dur,
                )
                cur_events.append(ResolvedNote(note=note, tied=item.tied, span=item.span))

            elif isinstance(item, RestNode):
                _begin_measure_if_needed(line_idx)
                if item.kind in ("Z", "X"):
                    count = (
                        item.duration.numerator
                        if item.duration is not None and item.duration.numerator is not None
                        else 1
                    )
                    dur = (
                        active_meter.duration * count
                        if active_meter is not None
                        else active_unit * count
                    )
                    cur_events.append(
                        ResolvedRest(
                            kind=item.kind,
                            duration=dur,
                            multi_measure_count=count,
                            span=item.span,
                        )
                    )
                else:
                    dur = (
                        active_unit * _duration_multiplier(item.duration) * _consume_rhythm_factor()
                    )
                    cur_events.append(
                        ResolvedRest(
                            kind=item.kind,
                            duration=dur,
                            multi_measure_count=None,
                            span=item.span,
                        )
                    )

            elif isinstance(item, ChordNode):
                _begin_measure_if_needed(line_idx)
                rhythm_f = _consume_rhythm_factor()
                chord_suffix_f = _duration_multiplier(item.duration)
                inner_notes: list[Note] = []
                for nnode in item.notes:
                    ndur = (
                        active_unit
                        * _duration_multiplier(nnode.duration)
                        * chord_suffix_f
                        * rhythm_f
                    )
                    inner_notes.append(
                        _resolve_note(
                            nnode,
                            key=active_key,
                            bar_accidentals=bar_accidentals,
                            octave_base=octave_base,
                            duration=ndur,
                        )
                    )
                # ABC v2.1 §4.11: chord rhythmic duration is that of its first note.
                chord_dur = inner_notes[0].duration
                chord_tied = item.tied or any(nnode.tied for nnode in item.notes)
                cur_events.append(
                    ResolvedChord(
                        notes=tuple(inner_notes),
                        duration=chord_dur,
                        tied=chord_tied,
                        span=item.span,
                    )
                )

    _flush(None)
    return measures


def extract_measures_from_tune(
    doc: TuneDocument,
    *,
    octave_base: int = 4,
) -> list[Measure]:
    r"""Extract resolved :class:`Measure`\ s from a full :class:`TuneDocument`, reading header ``K:``/``M:``/``L:``."""
    key_raw = "C"
    meter_raw: str | None = None
    unit_raw: str | None = None

    for field in doc.header.fields:
        if field.key == "K":
            key_raw = field.value
        elif field.key == "M":
            meter_raw = field.value
        elif field.key == "L":
            unit_raw = field.value

    return extract_measures(
        doc.body,
        key=key_raw,
        meter=meter_raw,
        unit_duration=unit_raw,
        octave_base=octave_base,
    )
