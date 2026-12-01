"""
Basic ABC notation PEG parser using pyparsing (pedagogical core layer).

Supports the core subset of ABC v2.1 needed for many traditional melodies:

- Notes (accidentals, pitch letter, octaves, relative durations)
- Rests (``z``)
- Bar lines and repeat signs (``|``, ``||``, ``|]``, ``[|``, ``|:``, ``:|``, ``::``)
- Variant endings (short ``|1`` / ``:|2`` and bracketed ``[1`` / ``[1,3`` / ``[1-3``)
- Beam breaks (horizontal whitespace) and multi-line bodies

Composes core tokens from :mod:`pyabc2.new_parse.tokens` and emits the exact same
:mod:`pyabc2.new_parse.ast` types as the full parser in :mod:`pyabc2.new_parse.parser`.
"""

from __future__ import annotations

import pyparsing as pp

from .ast import BodyItem, MusicLine, Span, TuneBody
from .tokens import (
    BASIC_BAR_AND_ENDING,
    BASIC_BAR_LINE,
    BASIC_NOTE,
    BASIC_REST,
    BEAM_BREAK,
    BLANK_LINE,
    EOL_CHECK,
    NEWLINE,
    NOT_EOF,
    VARIANT_ENDING,
    ABCParseError,
    _make_tune_body,
    _parse_with,
)

__all__ = (
    "ABCParseError",
    "BASIC_BODY",
    "BASIC_ITEM",
    "BASIC_LINE",
    "BASIC_MUSIC_LINE",
    "parse_basic_body",
)

# Ordered by token frequency for fast PEG dispatch (NOTE leads with [a-gA-G^_=],
# which never collides with whitespace, bars, endings, or rests).
BASIC_ITEM = (
    (BASIC_NOTE | BEAM_BREAK | BASIC_BAR_AND_ENDING | BASIC_BAR_LINE | BASIC_REST | VARIANT_ENDING)
    .leave_whitespace()
    .set_name("basic_item")
)


def _make_basic_music_line(instring: str, loc: int, toks: pp.ParseResults) -> MusicLine:
    items: tuple[BodyItem, ...] = tuple(toks)
    end = items[-1].span.end if items else loc
    return MusicLine(items=items, continuation=False, comment=None, span=Span(loc, end))


BASIC_MUSIC_LINE = (
    (pp.OneOrMore(BASIC_ITEM).leave_whitespace() - EOL_CHECK)
    .leave_whitespace()
    .set_name("basic_music_line")
    .set_parse_action(_make_basic_music_line)
)

BASIC_LINE = (BLANK_LINE | BASIC_MUSIC_LINE).leave_whitespace().set_name("basic_line")

BASIC_BODY = (
    (
        pp.ZeroOrMore(BASIC_LINE + NEWLINE).leave_whitespace()
        + pp.Optional(NOT_EOF + BASIC_LINE).leave_whitespace()
    )
    .leave_whitespace()
    .set_name("basic_body")
    .set_parse_action(_make_tune_body)
)


def parse_basic_body(abc: str) -> TuneBody:
    """Parse an ABC tune body using the pedagogical basic grammar."""
    return _parse_with(BASIC_BODY, abc, TuneBody)


if __name__ == "__main__":  # pragma: no cover
    from pprint import pprint

    examples = [
        "G2BG DGBG | A2cA eAcA |]",
        "|: G2BG DGBG | A2cA eAcA :: DGBG G2BG | eAcA A2cA |]",
        "|: G2BG DGBG | A2cA eAcA |\nG2BG DGBG |1 ABcd e2ed :|2 ABcd e2ef ||",
    ]
    for sample in examples:
        print(f"=== {sample!r} ===")
        pprint(parse_basic_body(sample))
        print()
