"""
Parser-independent Abstract Syntax Tree (AST) node definitions for ABC notation.

This module uses only the Python standard library so that downstream passes
(measure grouping, melody playback, validation, linting, formatting) are
decoupled from any specific parsing backend (pyparsing, Rust/PyO3, etc.).
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from fractions import Fraction
from typing import Literal, TypeAlias


@dataclass(frozen=True, slots=True)
class Span:
    """Half-open character offset range ``[start, end)`` in the source string."""

    start: int
    end: int

    def extract(self, source: str) -> str:
        """Return the substring of ``source`` covered by this span."""
        return source[self.start : self.end]


@dataclass(frozen=True, slots=True)
class DurationSpec:
    """Raw and parsed note/rest relative duration modifier (ABC v2.1 §4.3).

    Examples: ``"2"``, ``"3/2"``, ``"/2"``, ``"3/"``, ``"/"``, ``"//"``, ``"///"``.
    """

    numerator: int | None
    slashes: int
    denominator: int | None
    raw: str

    def to_fraction(self) -> Fraction:
        """Convert to a relative duration multiplier as a :class:`fractions.Fraction`."""
        if self.slashes == 0:
            if self.numerator is None:
                return Fraction(1)
            return Fraction(self.numerator)

        if self.denominator is not None:
            if self.denominator == 0:
                raise ValueError(f"duration denominator cannot be zero in {self.raw!r}")
            num = 1 if self.numerator is None else self.numerator
            return Fraction(num, self.denominator)

        # Shorthand slashes: "/" -> 1/2, "//" -> 1/4, "3/" -> 3/2, etc.
        num = 1 if self.numerator is None else self.numerator
        return Fraction(num, 2**self.slashes)


@dataclass(frozen=True, slots=True)
class CommentNode:
    """An ABC comment (``%...``) or stylesheet pseudo-comment (``%%...``)."""

    text: str
    is_pseudo: bool
    span: Span


@dataclass(frozen=True, slots=True)
class BlankLine:
    """An empty or whitespace-only line."""

    span: Span


@dataclass(frozen=True, slots=True)
class CommentLine:
    """A full-line comment (``%...`` or ``%%...``)."""

    comment: CommentNode
    span: Span


@dataclass(frozen=True, slots=True)
class InfoFieldNode:
    """An information field line in a tune header or body (e.g., ``K: G``, ``T:Reel``, ``P:A``, ``+:cont``)."""

    key: str
    value: str
    spacing: str
    comment: CommentNode | None
    span: Span


# === Core body items (shared between basic.py and grammar.py) ===


@dataclass(frozen=True, slots=True)
class NoteNode:
    """A single pitched note (e.g., ``^G,2``, ``a'3/2``, ``B-``)."""

    letter: str
    accidental: str | None
    octave_marks: str
    duration: DurationSpec | None
    tied: bool
    span: Span


@dataclass(frozen=True, slots=True)
class RestNode:
    """A rest (visible ``z``, invisible ``x``, visible multi-measure ``Z``, or invisible multi-measure ``X``)."""

    kind: Literal["z", "x", "Z", "X"]
    duration: DurationSpec | None
    span: Span


@dataclass(frozen=True, slots=True)
class BarLineNode:
    """A bar line or repeat sign (e.g., ``|``, ``||``, ``|]``, ``[|``, ``|:``, ``:|``, ``::``)."""

    symbol: str
    span: Span


@dataclass(frozen=True, slots=True)
class VariantEndingNode:
    """A variant ending marker (numeric like ``1``, ``1,3``, ``1-3`` or quoted like ``["Last time"``).

    In the AST stream, a ``VariantEndingNode`` always appears *after* any
    preceding ``BarLineNode`` — i.e., at the start of the measure it labels —
    whether written in short form (``|1``, ``:|2``) or long form (``|[1``, ``[1``).
    """

    raw: str
    numbers: tuple[int, ...]
    bracketed: bool
    span: Span
    label: str | None = None


@dataclass(frozen=True, slots=True)
class BeamBreakNode:
    """Horizontal whitespace (spaces/tabs) separating beam groups on a music line."""

    raw: str
    span: Span


# === Extended body items (grammar.py) ===


@dataclass(frozen=True, slots=True)
class ChordNode:
    """A chord / unison of simultaneous notes (e.g., ``[Dd]``, ``[CEG]2-``, ``[!f!E2A2]``)."""

    items: tuple[NoteNode | DecorationNode, ...]
    duration: DurationSpec | None
    tied: bool
    span: Span

    @property
    def notes(self) -> tuple[NoteNode, ...]:
        """All notes in the chord, in source order."""
        return tuple(item for item in self.items if isinstance(item, NoteNode))

    @property
    def decorations(self) -> tuple[DecorationNode, ...]:
        """All decorations inside the chord, in source order."""
        return tuple(item for item in self.items if isinstance(item, DecorationNode))


@dataclass(frozen=True, slots=True)
class GraceNotesNode:
    """A grace note group (e.g., ``{g}``, ``{/g}`` acciaccatura, ``{ged}``)."""

    acciaccatura: bool
    notes: tuple[NoteNode, ...]
    span: Span


@dataclass(frozen=True, slots=True)
class DecorationNode:
    """A decoration/articulation (standard shorthand ``~``/``.``, user-defined ``H``-``W``/``h``-``w``,
    or delimited ``!trill!``/``+fermata+``).
    """

    symbol: str
    kind: Literal["shorthand", "user_defined", "delimited"]
    delimiter: str
    span: Span


@dataclass(frozen=True, slots=True)
class ChordSymbolNode:
    """A guitar chord symbol or quoted annotation (e.g., ``"G"``, ``"Em7"``, ``"^Fine"``)."""

    text: str
    span: Span


@dataclass(frozen=True, slots=True)
class SlurStartNode:
    """An opening slur ``(`` or dotted slur ``.(``."""

    dotted: bool
    span: Span


@dataclass(frozen=True, slots=True)
class SlurEndNode:
    """A closing slur ``)``."""

    span: Span


@dataclass(frozen=True, slots=True)
class TupletNode:
    """A tuplet marker ``(p``, ``(p:q``, or ``(p:q:r`` (e.g., ``(3``, ``(3:2:3``)."""

    p: int
    q: int | None
    r: int | None
    raw: str
    span: Span


@dataclass(frozen=True, slots=True)
class BrokenRhythmNode:
    """A broken rhythm operator between adjacent notes/chords/rests (``>``, ``<``, ``>>``, etc.)."""

    symbol: str
    span: Span


@dataclass(frozen=True, slots=True)
class InlineFieldNode:
    """An inline information field inside a music line (e.g., ``[K:D]``, ``[M:3/4]``)."""

    key: str
    value: str
    spacing: str
    span: Span


@dataclass(frozen=True, slots=True)
class BacktickNode:
    """A backtick `` ` `` visual spacer inside a beam group."""

    span: Span


@dataclass(frozen=True, slots=True)
class SpacerNode:
    """An ABC v2.1 §4.15 invisible spacing element (``y`` or ``y20``; zero musical duration)."""

    width: int | None
    span: Span


@dataclass(frozen=True, slots=True)
class LineBreakNode:
    """An inline line break marker (deprecated ``!`` or ABC v2.1 ``$``)."""

    symbol: Literal["!", "$"]
    span: Span


@dataclass(frozen=True, slots=True)
class VoiceOverlayNode:
    """An ABC v2.1 §7.4 voice overlay operator ``&`` (resets time to start of current bar)."""

    span: Span


@dataclass(frozen=True, slots=True)
class UnparsedNode:
    """Unrecognized text captured in tolerant (``strict=False``) parsing mode."""

    raw: str
    span: Span


BodyItem: TypeAlias = (
    NoteNode
    | RestNode
    | BarLineNode
    | VariantEndingNode
    | BeamBreakNode
    | ChordNode
    | GraceNotesNode
    | DecorationNode
    | ChordSymbolNode
    | SlurStartNode
    | SlurEndNode
    | TupletNode
    | BrokenRhythmNode
    | InlineFieldNode
    | BacktickNode
    | SpacerNode
    | LineBreakNode
    | VoiceOverlayNode
    | UnparsedNode
)


# === Body lines & top-level document containers ===


@dataclass(frozen=True, slots=True)
class MusicLine:
    """A single line of ABC music notation in a tune body."""

    items: tuple[BodyItem, ...]
    continuation: bool
    comment: CommentNode | None
    span: Span


@dataclass(frozen=True, slots=True)
class LyricLine:
    """A lyric line in the tune body: ``w:`` (aligned under staff) or ``W:`` (unaligned)."""

    kind: Literal["w", "W"]
    text: str
    spacing: str
    comment: CommentNode | None
    span: Span


HeaderLine: TypeAlias = InfoFieldNode | CommentLine | BlankLine
BodyLine: TypeAlias = MusicLine | InfoFieldNode | LyricLine | CommentLine | BlankLine


@dataclass(frozen=True, slots=True)
class TuneHeader:
    """Parsed ABC tune header."""

    lines: tuple[HeaderLine, ...]
    span: Span

    @property
    def fields(self) -> tuple[InfoFieldNode, ...]:
        """All info fields in the header, in source order."""
        return tuple(line for line in self.lines if isinstance(line, InfoFieldNode))

    @property
    def comments(self) -> tuple[CommentNode, ...]:
        """All full-line and end-of-line comments in the header, in source order."""
        result: list[CommentNode] = []
        for line in self.lines:
            if isinstance(line, CommentLine):
                result.append(line.comment)
            elif isinstance(line, InfoFieldNode) and line.comment is not None:
                result.append(line.comment)
        return tuple(result)


@dataclass(frozen=True, slots=True)
class TuneBody:
    """Parsed ABC tune body (ordered sequence of lines)."""

    lines: tuple[BodyLine, ...]
    span: Span

    @property
    def unparsed(self) -> tuple[UnparsedNode, ...]:
        """All ``UnparsedNode`` items captured in ``strict=False`` mode."""
        return tuple(
            item
            for line in self.lines
            if isinstance(line, MusicLine)
            for item in line.items
            if isinstance(item, UnparsedNode)
        )

    def iter_items(self) -> Iterator[BodyItem]:
        """Yield all :data:`BodyItem` nodes across all :class:`MusicLine` entries."""
        for line in self.lines:
            if isinstance(line, MusicLine):
                yield from line.items


@dataclass(frozen=True, slots=True)
class TuneDocument:
    """A complete parsed ABC tune (header + body)."""

    header: TuneHeader
    body: TuneBody
    span: Span
