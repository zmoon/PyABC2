"""
PEG parser for ABC v2.1 notation (built on pyparsing, emitting a parser-independent AST).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from .ast import (
    BacktickNode,
    BarLineNode,
    BeamBreakNode,
    BlankLine,
    BodyItem,
    BodyLine,
    BrokenRhythmNode,
    ChordNode,
    ChordSymbolNode,
    CommentLine,
    CommentNode,
    DecorationNode,
    DurationSpec,
    GraceNotesNode,
    HeaderLine,
    InfoFieldNode,
    InlineFieldNode,
    LineBreakNode,
    LyricLine,
    MusicLine,
    NoteNode,
    RestNode,
    SlurEndNode,
    SlurStartNode,
    SpacerNode,
    Span,
    TuneBody,
    TuneDocument,
    TuneHeader,
    TupletNode,
    UnparsedNode,
    VariantEndingNode,
    VoiceOverlayNode,
)
from .basic import parse_basic_body
from .fields import (
    FIELD_NAME_TO_KEY,
    FILE_HEADER_FIELD_KEYS,
    INFO_FIELDS,
    TUNE_BODY_FIELD_KEYS,
    TUNE_HEADER_FIELD_KEYS,
    TUNE_INLINE_FIELD_KEYS,
    InfoField,
)
from .format import FormatConfig, format_body, format_header, format_tune
from .lint import LintFinding, TextEdit, apply_fixes, fix_abc, lint_body, lint_tune
from .measures import (
    Measure,
    ResolvedChord,
    ResolvedEvent,
    ResolvedNote,
    ResolvedRest,
    default_unit_duration,
    extract_measures,
    extract_measures_from_tune,
    parse_key_field,
    parse_meter,
)
from .parser import parse_body, parse_header, parse_tune, render_railroad_diagram
from .playback import iter_notes, parse_part_order, play_measures, play_tune
from .tokens import ABCParseError
from .validate import (
    Diagnostic,
    tokenize_lyric_line,
    validate_ast,
    validate_body,
    validate_lyrics,
    validate_measures,
    validate_tune,
)

if TYPE_CHECKING:
    from ..tune import HeaderInfo, Tune


def __getattr__(name: str) -> object:
    if name in ("Tune", "HeaderInfo"):
        from .. import tune

        return getattr(tune, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = (
    "ABCParseError",
    "BacktickNode",
    "BarLineNode",
    "BeamBreakNode",
    "BlankLine",
    "BodyItem",
    "BodyLine",
    "BrokenRhythmNode",
    "ChordNode",
    "ChordSymbolNode",
    "CommentLine",
    "CommentNode",
    "DecorationNode",
    "Diagnostic",
    "DurationSpec",
    "FIELD_NAME_TO_KEY",
    "FILE_HEADER_FIELD_KEYS",
    "FormatConfig",
    "GraceNotesNode",
    "HeaderInfo",
    "HeaderLine",
    "INFO_FIELDS",
    "InfoField",
    "InfoFieldNode",
    "InlineFieldNode",
    "LineBreakNode",
    "LintFinding",
    "LyricLine",
    "Measure",
    "MusicLine",
    "NoteNode",
    "ResolvedChord",
    "ResolvedEvent",
    "ResolvedNote",
    "ResolvedRest",
    "RestNode",
    "SlurEndNode",
    "SlurStartNode",
    "SpacerNode",
    "Span",
    "TUNE_BODY_FIELD_KEYS",
    "TUNE_HEADER_FIELD_KEYS",
    "TUNE_INLINE_FIELD_KEYS",
    "TextEdit",
    "Tune",
    "TuneBody",
    "TuneDocument",
    "TuneHeader",
    "TupletNode",
    "UnparsedNode",
    "VariantEndingNode",
    "VoiceOverlayNode",
    "apply_fixes",
    "default_unit_duration",
    "extract_measures",
    "extract_measures_from_tune",
    "fix_abc",
    "format_body",
    "format_header",
    "format_tune",
    "iter_notes",
    "lint_body",
    "lint_tune",
    "parse_basic_body",
    "parse_body",
    "parse_header",
    "parse_key_field",
    "parse_meter",
    "parse_part_order",
    "parse_tune",
    "play_measures",
    "play_tune",
    "render_railroad_diagram",
    "tokenize_lyric_line",
    "validate_ast",
    "validate_body",
    "validate_lyrics",
    "validate_measures",
    "validate_tune",
)
