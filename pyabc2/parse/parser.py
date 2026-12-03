"""
Full traditional-music ABC v2.1 PEG parser using pyparsing.

Composes tokens from :mod:`pyabc2.parse.tokens` into full header, body, and
document grammars, and exposes :func:`parse_header`, :func:`parse_body`,
:func:`parse_tune`, and :func:`render_railroad_diagram`.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import pyparsing as pp

from .ast import (
    BodyItem,
    CommentNode,
    HeaderLine,
    MusicLine,
    Span,
    TuneBody,
    TuneDocument,
    TuneHeader,
    UnparsedNode,
)
from .basic import BASIC_BODY, BASIC_MUSIC_LINE
from .fields import TUNE_BODY_FIELD_KEYS
from .tokens import (
    _FULL_ENDING_BAR_PAT,
    _UNPARSED_CHAR,
    BACKTICK,
    BAR_AND_ENDING,
    BAR_LINE,
    BEAM_BREAK,
    BLANK_LINE,
    BROKEN_RHYTHM,
    CHORD,
    CHORD_SYMBOL,
    COMMENT_LINE,
    DECORATION,
    EOL_CHECK,
    EOL_COMMENT,
    GRACE_NOTES,
    INLINE_FIELD,
    LINE_BREAK,
    LINE_CONTINUATION,
    LYRIC_LINE,
    NEWLINE,
    NOT_EOF,
    NOTE,
    QUOTED_VARIANT_ENDING,
    REST,
    SLUR_END,
    SLUR_START,
    SPACER,
    TUPLET,
    VARIANT_ENDING,
    VOICE_OVERLAY,
    _make_bar_and_ending,
    _make_info_field_action,
    _make_numeric_ending,
    _make_tune_body,
    _parse_with,
    _regex_token,
)

__all__ = (
    "BODY_ITEM",
    "MUSIC_LINE",
    "TUNE_BODY",
    "TUNE_DOCUMENT",
    "TUNE_HEADER",
    "parse_body",
    "parse_header",
    "parse_tune",
    "render_railroad_diagram",
)

# === Body item & line rules ===

# Body info-field keys from ABC v2.1 table (excluding `w`/`W`, parsed as LyricLine) plus `T:`/`+:`.
_BODY_INFO_KEYS = "".join(sorted((TUNE_BODY_FIELD_KEYS - {"w", "W"}) | {"T"})) + "+"

# Guard `:(?![|:])` prevents misclassifying a music line starting with `A:|` or `A::` as an info field.
BODY_INFO_FIELD_LINE = _regex_token(
    rf"[ \t]*(?P<key>[{_BODY_INFO_KEYS}]):(?![|:])(?P<rest>[^\r\n]*)",
    "body_info_field",
    _make_info_field_action,
)


def _build_body_item(*, allow_reversed: bool, tolerant: bool) -> pp.ParserElement:
    """Build ordered PEG choice for body items.

    Order balances token frequency (`NOTE` ~75%, `BEAM_BREAK` ~15%) with PEG disambiguation:
    - `bar_and_ending` before `BAR_LINE` (`|1` before `|`; `.|` before staccato `.`)
    - `TUPLET` before `SLUR_START` (`(3` before `(`; `.(` before staccato `.`)
    - `DECORATION` (`!trill!`) before `LINE_BREAK` (`!`)
    - `INLINE_FIELD` (`[X:...`) before `variant_ending` (`[1`, `["..."`) before `CHORD` (`[CEG]`)
    """
    bar_and_ending = (
        _make_bar_and_ending(_FULL_ENDING_BAR_PAT, allow_reversed=True)
        if allow_reversed
        else BAR_AND_ENDING
    )
    numeric_ending = _make_numeric_ending(allow_reversed=True) if allow_reversed else VARIANT_ENDING
    variant_ending = (
        (numeric_ending | QUOTED_VARIANT_ENDING).leave_whitespace().set_name("variant_ending")
    )

    valid_item = (
        NOTE
        | BEAM_BREAK
        | bar_and_ending
        | BAR_LINE
        | TUPLET
        | SLUR_START
        | SLUR_END
        | DECORATION
        | BROKEN_RHYTHM
        | REST
        | CHORD_SYMBOL
        | GRACE_NOTES
        | INLINE_FIELD
        | variant_ending
        | CHORD
        | LINE_BREAK
        | SPACER
        | BACKTICK
        | VOICE_OVERLAY
    ).leave_whitespace()

    if tolerant:
        return (valid_item | _UNPARSED_CHAR).leave_whitespace().set_name("tolerant_body_item")
    return valid_item.set_name("body_item")


BODY_ITEM = _build_body_item(allow_reversed=False, tolerant=False)
_TOLERANT_BODY_ITEM = _build_body_item(allow_reversed=True, tolerant=True)


def _merge_unparsed_items(items: list[BodyItem]) -> tuple[BodyItem, ...]:
    """Merge adjacent ``UnparsedNode`` items into a single contiguous span."""
    merged: list[BodyItem] = []
    for item in items:
        if (
            isinstance(item, UnparsedNode)
            and merged
            and isinstance(merged[-1], UnparsedNode)
            and merged[-1].span.end == item.span.start
        ):
            prev = merged[-1]
            merged[-1] = UnparsedNode(
                raw=prev.raw + item.raw, span=Span(prev.span.start, item.span.end)
            )
        else:
            merged.append(item)
    return tuple(merged)


def _make_music_line_action(instring: str, loc: int, toks: pp.ParseResults) -> MusicLine:
    raw_items: list[BodyItem] = []
    continuation = False
    comment: CommentNode | None = None
    end = loc

    for tok in toks:
        if isinstance(tok, CommentNode):
            comment = tok
            end = tok.span.end
        elif isinstance(tok, str):
            continuation = True
            end = loc + len(tok) if not raw_items else raw_items[-1].span.end + len(tok)
        else:
            raw_items.append(tok)
            end = tok.span.end

    return MusicLine(
        items=_merge_unparsed_items(raw_items),
        continuation=continuation,
        comment=comment,
        span=Span(loc, end),
    )


def _build_body_grammar(
    item_expr: pp.ParserElement, name_prefix: str
) -> tuple[pp.ParserElement, pp.ParserElement]:
    music_line = (
        (
            pp.ZeroOrMore(item_expr).leave_whitespace()
            + pp.Optional(LINE_CONTINUATION).leave_whitespace()
            + pp.Optional(EOL_COMMENT).leave_whitespace()
            - EOL_CHECK
        )
        .leave_whitespace()
        .set_name(f"{name_prefix}music_line")
        .set_parse_action(_make_music_line_action)
    )
    body_line = (
        (BLANK_LINE | COMMENT_LINE | LYRIC_LINE | BODY_INFO_FIELD_LINE | music_line)
        .leave_whitespace()
        .set_name(f"{name_prefix}body_line")
    )
    tune_body = (
        (
            pp.ZeroOrMore(body_line + NEWLINE).leave_whitespace()
            + pp.Optional(NOT_EOF + body_line).leave_whitespace()
        )
        .leave_whitespace()
        .set_name(f"{name_prefix}tune_body")
        .set_parse_action(_make_tune_body)
    )
    return music_line, tune_body


MUSIC_LINE, TUNE_BODY = _build_body_grammar(BODY_ITEM, "")
_, _TOLERANT_TUNE_BODY = _build_body_grammar(_TOLERANT_BODY_ITEM, "tolerant_")


# === Header & document rules ===

_HEADER_FIELD = _regex_token(
    r"[ \t]*(?P<key>[A-Za-z+]):(?P<rest>[^\r\n]*)", "header_field", _make_info_field_action
)
_NON_K_HEADER_FIELD = _regex_token(
    r"[ \t]*(?P<key>[A-JL-Za-z+]):(?P<rest>[^\r\n]*)", "header_field", _make_info_field_action
)
_K_HEADER_FIELD = _regex_token(
    r"[ \t]*(?P<key>K):(?P<rest>[^\r\n]*)", "key_header_field", _make_info_field_action
)

_HEADER_LINE = (
    (BLANK_LINE | COMMENT_LINE | _HEADER_FIELD).leave_whitespace().set_name("header_line")
)
_NON_K_HEADER_LINE = (
    (BLANK_LINE | COMMENT_LINE | _NON_K_HEADER_FIELD)
    .leave_whitespace()
    .set_name("non_k_header_line")
)


def _make_tune_header(instring: str, loc: int, toks: pp.ParseResults) -> TuneHeader:
    lines: tuple[HeaderLine, ...] = tuple(toks)
    end = lines[-1].span.end if lines else loc
    return TuneHeader(lines=lines, span=Span(loc, end))


TUNE_HEADER = (
    (
        pp.ZeroOrMore(_HEADER_LINE + NEWLINE).leave_whitespace()
        + pp.Optional(NOT_EOF + _HEADER_LINE).leave_whitespace()
    )
    .leave_whitespace()
    .set_name("tune_header")
    .set_parse_action(_make_tune_header)
)

_TUNE_HEADER_UNTIL_K = (
    (pp.ZeroOrMore(_NON_K_HEADER_LINE + NEWLINE).leave_whitespace() + _K_HEADER_FIELD)
    .leave_whitespace()
    .set_name("tune_header_until_k")
    .set_parse_action(_make_tune_header)
)


def _make_tune_document(instring: str, loc: int, toks: pp.ParseResults) -> TuneDocument:
    header = toks[0]
    assert isinstance(header, TuneHeader)
    body = toks[1] if len(toks) > 1 else TuneBody(lines=(), span=Span(len(instring), len(instring)))
    assert isinstance(body, TuneBody)
    return TuneDocument(header=header, body=body, span=Span(loc, len(instring)))


def _build_document_grammar(body_expr: pp.ParserElement, name: str) -> pp.ParserElement:
    # Commit with `-` once `K:` is seen so body parse errors report at the exact failing token.
    with_body = (
        _TUNE_HEADER_UNTIL_K - pp.Optional(NEWLINE + body_expr).leave_whitespace()
    ).leave_whitespace()
    return (
        (with_body | TUNE_HEADER)
        .leave_whitespace()
        .set_name(name)
        .set_parse_action(_make_tune_document)
    )


TUNE_DOCUMENT = _build_document_grammar(TUNE_BODY, "tune_document")
_TOLERANT_TUNE_DOCUMENT = _build_document_grammar(_TOLERANT_TUNE_BODY, "tolerant_tune_document")


# === Public parsing & diagram API ===


def parse_header(abc: str) -> TuneHeader:
    """Parse an ABC tune header independently of a tune body."""
    return _parse_with(TUNE_HEADER, abc, TuneHeader)


def parse_body(abc: str, *, strict: bool = True) -> TuneBody:
    """Parse an ABC tune body into a :class:`~pyabc2.parse.ast.TuneBody` AST.

    Parameters
    ----------
    abc
        ABC tune body string (without tune header).
    strict
        If ``True`` (default), raise :class:`~pyabc2.parse.tokens.ABCParseError` on
        unrecognized syntax. If ``False``, capture unrecognized text as
        :class:`~pyabc2.parse.ast.UnparsedNode` items (``body.unparsed``) and coerce
        reversed ending ranges; ending ranges wider than 32 are still rejected.
    """
    return _parse_with(TUNE_BODY if strict else _TOLERANT_TUNE_BODY, abc, TuneBody)


def parse_tune(abc: str, *, strict: bool = True) -> TuneDocument:
    """Parse a complete ABC tune (header ending at ``K:`` + body) into a :class:`TuneDocument`.

    If no ``K:`` field is present, parses as a header-only document with an empty body.
    ``strict=False`` applies tolerant parsing to the tune body.
    """
    return _parse_with(TUNE_DOCUMENT if strict else _TOLERANT_TUNE_DOCUMENT, abc, TuneDocument)


_DIAGRAM_RULES: dict[tuple[str, str], pp.ParserElement] = {
    ("basic", "body"): BASIC_BODY,
    ("basic", "music_line"): BASIC_MUSIC_LINE,
    ("full", "document"): TUNE_DOCUMENT,
    ("full", "header"): TUNE_HEADER,
    ("full", "body"): TUNE_BODY,
    ("full", "music_line"): MUSIC_LINE,
}


def render_railroad_diagram(
    output_path: str | Path,
    *,
    grammar: Literal["basic", "full"] = "full",
    rule: str | None = None,
) -> Path:
    """Render a pyparsing railroad diagram HTML file for the chosen grammar rule.

    Requires the optional ``pyparsing[diagrams]`` extras (``railroad-diagrams`` and ``jinja2``).
    """
    try:
        import railroad  # noqa: F401
    except ImportError as exc:
        raise ImportError(
            "Generating railroad diagrams requires 'railroad-diagrams' "
            "(install with: pip install 'pyparsing[diagrams]')."
        ) from exc

    selected_rule = rule if rule is not None else "music_line"
    key = (grammar, selected_rule)
    if key not in _DIAGRAM_RULES:
        valid = sorted(r for g, r in _DIAGRAM_RULES if g == grammar)
        raise ValueError(
            f"unknown rule {selected_rule!r} for grammar {grammar!r}; valid rules: {valid}"
        )

    out = Path(output_path)
    _DIAGRAM_RULES[key].create_diagram(str(out))
    return out
