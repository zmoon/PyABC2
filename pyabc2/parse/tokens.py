"""
Shared pyparsing tokens, leaf helpers, and error types for ABC v2.1 parsing.

Both :mod:`pyabc2.parse.basic` (pedagogical core parser) and
:mod:`pyabc2.parse.parser` (full traditional-music parser) compose their
grammars from the tokens defined here.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from functools import partial
from typing import Literal, TypeVar

import pyparsing as pp

from .ast import (
    BacktickNode,
    BarLineNode,
    BeamBreakNode,
    BlankLine,
    BodyLine,
    BrokenRhythmNode,
    ChordNode,
    ChordSymbolNode,
    CommentLine,
    CommentNode,
    DecorationNode,
    DurationSpec,
    GraceNotesNode,
    InfoFieldNode,
    InlineFieldNode,
    LineBreakNode,
    LyricLine,
    NoteNode,
    RestNode,
    SlurEndNode,
    SlurStartNode,
    SpacerNode,
    Span,
    TuneBody,
    TupletNode,
    UnparsedNode,
    VariantEndingNode,
    VoiceOverlayNode,
)

__all__ = (
    "ABCParseError",
    "BACKTICK",
    "BAR_AND_ENDING",
    "BAR_LINE",
    "BASIC_BAR_AND_ENDING",
    "BASIC_BAR_LINE",
    "BASIC_NOTE",
    "BASIC_REST",
    "BEAM_BREAK",
    "BLANK_LINE",
    "BROKEN_RHYTHM",
    "CHORD",
    "CHORD_SYMBOL",
    "COMMENT_LINE",
    "DECORATION",
    "EOL_COMMENT",
    "GRACE_NOTES",
    "INLINE_FIELD",
    "LINE_BREAK",
    "LINE_CONTINUATION",
    "LYRIC_LINE",
    "NOTE",
    "QUOTED_VARIANT_ENDING",
    "REST",
    "SLUR_END",
    "SLUR_START",
    "SPACER",
    "TUPLET",
    "VARIANT_ENDING",
    "VOICE_OVERLAY",
    "parse_duration_spec",
    "parse_ending_numbers",
)

# === Exceptions & parse helpers ===


class ABCParseError(ValueError):
    """Structured error raised when ABC input fails strict parsing."""

    def __init__(
        self,
        message: str,
        *,
        line: int,
        col: int,
        loc: int,
        explanation: str,
    ) -> None:
        super().__init__(f"{message} (line {line}, col {col})\n{explanation}")
        self.message = message
        self.line = line
        self.col = col
        self.loc = loc
        self.explanation = explanation

    @classmethod
    def from_pyparsing(cls, exc: pp.ParseBaseException) -> ABCParseError:
        """Create an :class:`ABCParseError` from a pyparsing exception."""
        return cls(
            exc.msg,
            line=exc.lineno,
            col=exc.col,
            loc=exc.loc,
            explanation=exc.explain(),
        )


class _EndingRangeLimitError(ValueError):
    """Raised when an ending range exceeds the allowed span limit."""


_T = TypeVar("_T")


def _parse_with(expr: pp.ParserElement, abc: str, expected: type[_T]) -> _T:
    """Run ``expr.parse_string(abc, parse_all=True)``, converting errors to :class:`ABCParseError`."""
    try:
        res = expr.parse_string(abc, parse_all=True)
    except pp.ParseBaseException as exc:
        raise ABCParseError.from_pyparsing(exc) from exc
    node = res[0]
    assert isinstance(node, expected)
    return node


def _regex_token(
    pattern: str,
    name: str,
    action: Callable[[str, int, pp.ParseResults], object],
) -> pp.Regex:
    """Create a strictly adjacency-aware ``pp.Regex`` token with a parse action."""
    tok = pp.Regex(pattern)
    tok.leave_whitespace().set_name(name).set_parse_action(action)
    return tok


def _span_token(
    pattern: str,
    name: str,
    builder: Callable[[str, Span], object],
) -> pp.ParserElement:
    """Create a strictly adjacency-aware ``pp.Regex`` token built from ``(raw, span)``."""

    def _action(instring: str, loc: int, toks: pp.ParseResults) -> object:
        raw = toks[0]
        return builder(raw, Span(loc, loc + len(raw)))

    return _regex_token(pattern, name, _action)


# === Shared regex fragments & value parsers ===

_POS_INT_PAT = r"[1-9]\d*"
_ACCIDENTAL_PAT = r"(?:\^\^|\^|__|_|=)"
_NOTE_LETTER_PAT = r"[a-gA-G]"
_OCTAVE_PAT = r"[,']+"
_DURATION_PAT = (
    rf"(?:{_POS_INT_PAT}/{_POS_INT_PAT}|/{_POS_INT_PAT}|{_POS_INT_PAT}/+|{_POS_INT_PAT}|/+)"
)
_ENDING_SPEC_PAT = rf"{_POS_INT_PAT}(?:-{_POS_INT_PAT})?(?:,{_POS_INT_PAT}(?:-{_POS_INT_PAT})?)*"
_MAX_ENDING_RANGE = 32

_BASIC_BAR_PAT = r"::|\|:|:\||\[\||\|\]|\|\||\|"
_BASIC_ENDING_BAR_PAT = r":\||\|\||\|"
# Full bars (multi-char before shorter prefixes). Short-form endings exclude pure left-repeat
# bars (`|:`, `||:`, `[|:`, `|::`, `::`) while allowing repeat-end and plain bars.
_FULL_BAR_PAT = r":\|\|:|:\|:|::\||\|::|\|\|:|:\|\||\[\|:|:\|\]|::|\|:|:\||\[\||\|\]|\.\||\|\||\|"
_FULL_ENDING_BAR_PAT = r":\|\|:|:\|:|::\||:\|\||:\|\]|:\||\[\||\|\]|\.\||\|\||\|"

_RE_DURATION_PARTS = re.compile(
    rf"^(?P<num>{_POS_INT_PAT})?(?P<slashes>/+)?(?P<den>{_POS_INT_PAT})?$"
)
_RE_ENDING_SPEC = re.compile(_ENDING_SPEC_PAT)
_RE_UNESCAPED_PERCENT = re.compile(r"(?<!\\)%")
# Core ABC v2.1 §4.14 shorthand decorations (~HLMOPSTuv.), plus `J` (slide up),
# an abcjs / Irish-trad shorthand extension not in the core v2.1 table.
_STANDARD_DECO_SHORTHAND = frozenset("~HJLMOPSTuv.")


def parse_duration_spec(raw: str | None) -> DurationSpec | None:
    """Parse a raw ABC duration string (e.g. ``'3/2'``, ``'/2'``, ``'//'``) into :class:`DurationSpec`."""
    if not raw:
        return None
    m = _RE_DURATION_PARTS.fullmatch(raw)
    if m is None:
        raise ValueError(f"invalid ABC duration modifier: {raw!r}")
    num_s = m.group("num")
    slashes_s = m.group("slashes") or ""
    den_s = m.group("den")
    if den_s is not None and slashes_s != "/":
        raise ValueError(f"invalid ABC duration modifier: {raw!r}")
    return DurationSpec(
        numerator=int(num_s) if num_s is not None else None,
        slashes=len(slashes_s),
        denominator=int(den_s) if den_s is not None else None,
        raw=raw,
    )


def parse_ending_numbers(
    spec: str,
    *,
    allow_reversed: bool = False,
    max_range: int = _MAX_ENDING_RANGE,
) -> tuple[int, ...]:
    """Expand an ABC variant ending spec like ``'1,3'`` or ``'1-3'`` into ending numbers.

    Raises :class:`ValueError` if ``spec`` is malformed, if any range exceeds ``max_range``
    (default 32), or if a range is reversed (e.g. ``'3-1'``) when ``allow_reversed`` is ``False``.
    """
    if _RE_ENDING_SPEC.fullmatch(spec) is None:
        raise ValueError(f"invalid ABC ending spec: {spec!r}")
    numbers: list[int] = []
    for part in spec.split(","):
        if "-" in part:
            lo_s, hi_s = part.split("-", 1)
            lo, hi = int(lo_s), int(hi_s)
            if abs(hi - lo) > max_range:
                raise _EndingRangeLimitError(
                    f"ending range {part!r} exceeds maximum span of {max_range}"
                )
            if hi < lo:
                if not allow_reversed:
                    raise ValueError(f"reversed ending range {part!r}")
                lo, hi = hi, lo
            numbers.extend(range(lo, hi + 1))
        else:
            numbers.append(int(part))
    return tuple(numbers)


def _expand_ending_in_action(
    instring: str, loc: int, spec: str, *, allow_reversed: bool
) -> tuple[int, ...]:
    try:
        return parse_ending_numbers(spec, allow_reversed=allow_reversed)
    except _EndingRangeLimitError as exc:
        raise pp.ParseFatalException(instring, loc, str(exc)) from exc
    except ValueError as exc:
        raise pp.ParseException(instring, loc, str(exc)) from exc


def _build_comment(raw: str, span: Span) -> CommentNode:
    is_pseudo = raw.startswith("%%")
    return CommentNode(text=raw[2 if is_pseudo else 1 :], is_pseudo=is_pseudo, span=span)


def _split_field_value_and_comment(
    raw_after_colon: str, after_colon_loc: int
) -> tuple[str, str, CommentNode | None]:
    m = _RE_UNESCAPED_PERCENT.search(raw_after_colon)
    if m is not None:
        before_comment = raw_after_colon[: m.start()]
        comment: CommentNode | None = _build_comment(
            raw_after_colon[m.start() :],
            Span(after_colon_loc + m.start(), after_colon_loc + len(raw_after_colon)),
        )
    else:
        before_comment = raw_after_colon
        comment = None

    stripped_left = before_comment.lstrip(" \t")
    spacing = before_comment[: len(before_comment) - len(stripped_left)]
    return spacing, stripped_left.rstrip(" \t"), comment


# === Parse action builders for multi-group tokens ===


def _make_note_action(instring: str, loc: int, toks: pp.ParseResults) -> NoteNode:
    raw = toks[0]
    return NoteNode(
        letter=toks["letter"],
        accidental=toks.get("acc") or None,
        octave_marks=toks.get("oct") or "",
        duration=parse_duration_spec(toks.get("dur")),
        tied=bool(toks.get("tie")),
        span=Span(loc, loc + len(raw)),
    )


def _make_rest_action(instring: str, loc: int, toks: pp.ParseResults) -> RestNode:
    raw = toks[0]
    kind = toks["kind"]
    assert kind in ("z", "x", "Z", "X")
    return RestNode(
        kind=kind,
        duration=parse_duration_spec(toks.get("dur")),
        span=Span(loc, loc + len(raw)),
    )


def _make_bar_and_ending_action(
    instring: str, loc: int, toks: pp.ParseResults, *, allow_reversed: bool = False
) -> list[BarLineNode | VariantEndingNode]:
    bar, ending_raw = toks["bar"], toks["ending"]
    bar_end = loc + len(bar)
    return [
        BarLineNode(symbol=bar, span=Span(loc, bar_end)),
        VariantEndingNode(
            raw=ending_raw,
            numbers=_expand_ending_in_action(
                instring, bar_end, ending_raw, allow_reversed=allow_reversed
            ),
            bracketed=False,
            span=Span(bar_end, bar_end + len(ending_raw)),
        ),
    ]


def _make_variant_ending_action(
    instring: str, loc: int, toks: pp.ParseResults, *, allow_reversed: bool = False
) -> VariantEndingNode:
    raw, spec = toks[0], toks["ending"]
    return VariantEndingNode(
        raw=spec,
        numbers=_expand_ending_in_action(instring, loc, spec, allow_reversed=allow_reversed),
        bracketed=True,
        span=Span(loc, loc + len(raw)),
    )


def _make_inline_field_action(instring: str, loc: int, toks: pp.ParseResults) -> InlineFieldNode:
    raw, body = toks[0], toks["val"]
    stripped_left = body.lstrip(" \t")
    spacing = body[: len(body) - len(stripped_left)]
    return InlineFieldNode(
        key=toks["key"],
        value=stripped_left.rstrip(" \t"),
        spacing=spacing,
        span=Span(loc, loc + len(raw)),
    )


def _make_tuplet_action(instring: str, loc: int, toks: pp.ParseResults) -> TupletNode:
    raw = toks[0]
    q_s = toks.get("q")
    r_s = toks.get("r") or toks.get("r2")
    return TupletNode(
        p=int(toks["p"]),
        q=int(q_s) if q_s else None,
        r=int(r_s) if r_s else None,
        raw=raw,
        span=Span(loc, loc + len(raw)),
    )


def _make_info_field_action(instring: str, loc: int, toks: pp.ParseResults) -> InfoFieldNode:
    raw = toks[0]
    spacing, value, comment = _split_field_value_and_comment(toks["rest"], loc + raw.index(":") + 1)
    return InfoFieldNode(
        key=toks["key"],
        value=value,
        spacing=spacing,
        comment=comment,
        span=Span(loc, loc + len(raw)),
    )


def _make_lyric_line_action(instring: str, loc: int, toks: pp.ParseResults) -> LyricLine:
    raw = toks[0]
    kind = toks["kind"]
    assert kind in ("w", "W")
    spacing, value, comment = _split_field_value_and_comment(toks["rest"], loc + raw.index(":") + 1)
    return LyricLine(
        kind=kind, text=value, spacing=spacing, comment=comment, span=Span(loc, loc + len(raw))
    )


def _make_tune_body(instring: str, loc: int, toks: pp.ParseResults) -> TuneBody:
    lines: tuple[BodyLine, ...] = tuple(toks)
    end = lines[-1].span.end if lines else loc
    return TuneBody(lines=lines, span=Span(loc, end))


# === Line delimiters & structural tokens ===

NEWLINE = pp.Suppress(pp.Regex(r"\r?\n")).leave_whitespace().set_name("newline")
EOL_CHECK = pp.Suppress(pp.Regex(r"(?=\r?\n|\Z)")).leave_whitespace().set_name("end_of_line")
NOT_EOF = pp.NotAny(pp.StringEnd()).leave_whitespace().set_name(None)

BEAM_BREAK = _span_token(r"[ \t]+", "beam_break", BeamBreakNode)
BLANK_LINE = _span_token(r"[ \t]*(?=\r?\n|\Z)", "blank_line", lambda _raw, span: BlankLine(span))
EOL_COMMENT = _span_token(r"%[^\r\n]*", "eol_comment", _build_comment)
COMMENT_LINE = _span_token(
    r"[ \t]*%[^\r\n]*",
    "comment_line",
    lambda raw, span: CommentLine(
        comment=_build_comment(raw[raw.index("%") :], Span(span.start + raw.index("%"), span.end)),
        span=span,
    ),
)
LINE_CONTINUATION = (
    pp.Regex(r"\\[ \t]*(?=%|\r?\n|\Z)")("continuation")
    .leave_whitespace()
    .set_name("line_continuation")
)
LYRIC_LINE = _regex_token(
    r"[ \t]*(?P<kind>[wW]):(?P<rest>[^\r\n]*)", "lyric_line", _make_lyric_line_action
)


# === Core & full musical tokens ===

_BASE_NOTE_PAT = (
    rf"(?P<acc>{_ACCIDENTAL_PAT})?"
    rf"(?P<letter>{_NOTE_LETTER_PAT})"
    rf"(?P<oct>{_OCTAVE_PAT})?"
    rf"(?P<dur>{_DURATION_PAT})?"
)

BASIC_NOTE = _regex_token(_BASE_NOTE_PAT, "note", _make_note_action)
NOTE = _regex_token(rf"{_BASE_NOTE_PAT}(?P<tie>-)?", "note", _make_note_action)

BASIC_REST = _regex_token(rf"(?P<kind>z)(?P<dur>{_DURATION_PAT})?", "rest", _make_rest_action)
REST = _regex_token(rf"(?P<kind>[zxZX])(?P<dur>{_DURATION_PAT})?", "rest", _make_rest_action)

BASIC_BAR_LINE = _span_token(_BASIC_BAR_PAT, "bar_line", BarLineNode)
BAR_LINE = _span_token(_FULL_BAR_PAT, "bar_line", BarLineNode)


def _make_bar_and_ending(bar_pat: str, *, allow_reversed: bool = False) -> pp.ParserElement:
    return _regex_token(
        rf"(?P<bar>{bar_pat})(?P<ending>{_ENDING_SPEC_PAT})",
        "bar_and_ending",
        partial(_make_bar_and_ending_action, allow_reversed=allow_reversed),
    )


def _make_numeric_ending(*, allow_reversed: bool = False) -> pp.ParserElement:
    return _regex_token(
        rf"\[(?P<ending>{_ENDING_SPEC_PAT})",
        "variant_ending",
        partial(_make_variant_ending_action, allow_reversed=allow_reversed),
    )


BASIC_BAR_AND_ENDING = _make_bar_and_ending(_BASIC_ENDING_BAR_PAT)
BAR_AND_ENDING = _make_bar_and_ending(_FULL_ENDING_BAR_PAT)
VARIANT_ENDING = _make_numeric_ending()

QUOTED_VARIANT_ENDING = _span_token(
    r'\["(?:\\"|[^"\r\n])*"',
    "quoted_variant_ending",
    lambda raw, span: VariantEndingNode(
        raw=raw[1:],
        numbers=(),
        bracketed=True,
        span=span,
        label=raw[2:-1].replace('\\"', '"'),
    ),
)

INLINE_FIELD = _regex_token(
    r"\[(?P<key>[A-Za-z]):(?P<val>[^\r\n\]]*)\]", "inline_field", _make_inline_field_action
)

DECORATION_DELIMITED = _span_token(
    r"![^!\s\r\n]+!|\+[^+\s\r\n]+\+",
    "delimited_decoration",
    lambda raw, span: DecorationNode(raw[1:-1], "delimited", raw[0], span),
)


def _build_shorthand_deco(raw: str, span: Span) -> DecorationNode:
    kind: Literal["shorthand", "user_defined"] = (
        "shorthand" if raw in _STANDARD_DECO_SHORTHAND else "user_defined"
    )
    return DecorationNode(raw, kind, "", span)


# `.|` (BAR_LINE) and `.(` (SLUR_START) match before this rule; `[~H-Wh-w]` covers standard
# shorthand (`~HLMOPSTuv`) and ABC v2.1 §4.16 user-defined symbols (`H`-`W`, `h`-`w`).
DECORATION_SHORTHAND = _span_token(
    r"[~H-Wh-w]|\.(?![|(])", "shorthand_decoration", _build_shorthand_deco
)
DECORATION = (DECORATION_DELIMITED | DECORATION_SHORTHAND).leave_whitespace().set_name("decoration")

CHORD_SYMBOL = _span_token(
    r'"(?:\\"|[^"\r\n])*"',
    "chord_symbol",
    lambda raw, span: ChordSymbolNode(raw[1:-1].replace('\\"', '"'), span),
)

TUPLET = _regex_token(
    rf"\((?P<p>[2-9])"
    rf"(?::(?:(?P<q>{_POS_INT_PAT})(?::(?P<r>{_POS_INT_PAT})?)?|:(?P<r2>{_POS_INT_PAT})))?(?!:)",
    "tuplet",
    _make_tuplet_action,
)

SLUR_START = _span_token(
    r"\.\(|\(", "slur_start", lambda raw, span: SlurStartNode(raw.startswith("."), span)
)
SLUR_END = _span_token(r"\)", "slur_end", lambda _raw, span: SlurEndNode(span))
BROKEN_RHYTHM = _span_token(r">>>|<<<|>>|<<|>|<", "broken_rhythm", BrokenRhythmNode)
LINE_BREAK = _span_token(
    r"!(?=[ \t\r\n]|\Z)|\$",
    "line_break",
    lambda raw, span: LineBreakNode("!" if raw == "!" else "$", span),
)
BACKTICK = _span_token(r"`", "backtick", lambda _raw, span: BacktickNode(span))
SPACER = _regex_token(
    r"y(?P<width>\d+)?",
    "spacer",
    lambda _s, loc, toks: SpacerNode(
        int(toks["width"]) if toks.get("width") else None, Span(loc, loc + len(toks[0]))
    ),
)
VOICE_OVERLAY = _span_token(r"&", "voice_overlay", lambda _raw, span: VoiceOverlayNode(span))
_UNPARSED_CHAR = _span_token(r"(?!\\[ \t]*(?:%|\r?\n|\Z))[^ \t\r\n%]", "unparsed", UnparsedNode)


# === Compound tokens: Chords [...] and Grace notes {...} ===

_OPT_HSPACE = pp.Suppress(pp.Regex(r"[ \t]*")).leave_whitespace().set_name(None)
_CHORD_NOTE = (
    (pp.ZeroOrMore(DECORATION).leave_whitespace() + NOTE).leave_whitespace().set_name("chord_note")
)
_CHORD_SUFFIX = pp.Regex(rf"(?P<dur>{_DURATION_PAT})?(?P<tie>-)?").leave_whitespace().set_name(None)


def _make_chord_action(instring: str, loc: int, toks: pp.ParseResults) -> ChordNode:
    items = tuple(tok for tok in toks if isinstance(tok, (NoteNode, DecorationNode)))
    dur_raw = toks.get("dur") or None
    tied = bool(toks.get("tie"))
    close_idx = instring.find("]", items[-1].span.end)
    end = close_idx + 1 + len(dur_raw or "") + (1 if tied else 0)
    return ChordNode(
        items=items,
        duration=parse_duration_spec(dur_raw),
        tied=tied,
        span=Span(loc, end),
    )


CHORD = (
    (
        pp.Suppress(pp.Literal("[").leave_whitespace())
        + _OPT_HSPACE
        + pp.OneOrMore(_CHORD_NOTE + _OPT_HSPACE).leave_whitespace()
        + pp.Suppress(pp.Literal("]").leave_whitespace())
        + _CHORD_SUFFIX
    )
    .leave_whitespace()
    .set_name("chord")
    .set_parse_action(_make_chord_action)
)


def _make_grace_notes_action(instring: str, loc: int, toks: pp.ParseResults) -> GraceNotesNode:
    notes = tuple(tok for tok in toks if isinstance(tok, NoteNode))
    close_idx = instring.find("}", notes[-1].span.end)
    return GraceNotesNode(
        acciaccatura=bool(toks.get("slash")),
        notes=notes,
        span=Span(loc, close_idx + 1),
    )


GRACE_NOTES = (
    (
        pp.Suppress(pp.Literal("{").leave_whitespace())
        + _OPT_HSPACE
        + pp.Optional(pp.Literal("/")("slash").leave_whitespace())
        + _OPT_HSPACE
        + pp.OneOrMore(BASIC_NOTE + _OPT_HSPACE).leave_whitespace()
        + pp.Suppress(pp.Literal("}").leave_whitespace())
    )
    .leave_whitespace()
    .set_name("grace_notes")
    .set_parse_action(_make_grace_notes_action)
)
