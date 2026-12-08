"""
Tests for the PEG ABC parser in pyabc2.parse.
"""

import sys
from fractions import Fraction
from pathlib import Path

import pytest

from pyabc2.parse import (
    ABCParseError,
    BacktickNode,
    BarLineNode,
    BeamBreakNode,
    BlankLine,
    BrokenRhythmNode,
    ChordNode,
    ChordSymbolNode,
    CommentLine,
    DecorationNode,
    DurationSpec,
    GraceNotesNode,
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
    VariantEndingNode,
    VoiceOverlayNode,
    parse_basic_body,
    parse_body,
    parse_header,
    parse_tune,
    render_railroad_diagram,
)
from pyabc2.sources import load_example_abc

# === DurationSpec unit tests ===


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("2", Fraction(2)),
        ("3", Fraction(3)),
        ("3/2", Fraction(3, 2)),
        ("/2", Fraction(1, 2)),
        ("/4", Fraction(1, 4)),
        ("3/", Fraction(3, 2)),
        ("/", Fraction(1, 2)),
        ("//", Fraction(1, 4)),
        ("///", Fraction(1, 8)),
    ],
)
def test_duration_spec_to_fraction(raw: str, expected: Fraction) -> None:
    body = parse_basic_body(f"G{raw} |")
    line = body.lines[0]
    assert isinstance(line, MusicLine)
    note = line.items[0]
    assert isinstance(note, NoteNode)
    assert note.duration is not None
    assert note.duration.raw == raw
    assert note.duration.to_fraction() == expected


def test_duration_zero_denominator_raises() -> None:
    spec = DurationSpec(numerator=1, slashes=1, denominator=0, raw="1/0")
    with pytest.raises(ValueError, match="zero"):
        spec.to_fraction()


# === Basic grammar tests ===


@pytest.mark.parametrize(
    ("text", "acc", "letter", "oct_", "dur"),
    [
        ("G", None, "G", "", None),
        ("G2", None, "G", "", "2"),
        ("G3/2", None, "G", "", "3/2"),
        ("G/2", None, "G", "", "/2"),
        ("G3/", None, "G", "", "3/"),
        ("G/", None, "G", "", "/"),
        ("G//", None, "G", "", "//"),
        ("G///", None, "G", "", "///"),
        ("g'", None, "g", "'", None),
        ("g''", None, "g", "''", None),
        ("G,", None, "G", ",", None),
        ("G,,", None, "G", ",,", None),
        ("^G2", "^", "G", "", "2"),
        ("_G,2", "_", "G", ",", "2"),
        ("^^G", "^^", "G", "", None),
        ("__G", "__", "G", "", None),
        ("=G", "=", "G", "", None),
    ],
)
def test_basic_note_forms(
    text: str, acc: str | None, letter: str, oct_: str, dur: str | None
) -> None:
    body = parse_basic_body(text)
    assert len(body.lines) == 1
    line = body.lines[0]
    assert isinstance(line, MusicLine)
    assert len(line.items) == 1
    note = line.items[0]
    assert isinstance(note, NoteNode)
    assert note.accidental == acc
    assert note.letter == letter
    assert note.octave_marks == oct_
    assert (note.duration.raw if note.duration else None) == dur
    assert note.tied is False
    assert note.span == Span(0, len(text))
    assert note.span.extract(text) == text


@pytest.mark.parametrize(
    "bad",
    [
        "G 2 |",
        "^ G |",
        "g ' |",
        "ec 3ccc Aceg|",  # regression: The Session tune #166 typo for (3ccc
        "| 1 G |",  # space between | and unbracketed ending digit
        "|[ 1 G |",  # space between [ and ending digit
    ],
)
def test_strict_adjacency_rejections(bad: str) -> None:
    with pytest.raises(ABCParseError):
        parse_basic_body(bad)
    with pytest.raises(ABCParseError):
        parse_body(bad, strict=True)


@pytest.mark.parametrize("bar", ["|", "||", "|]", "[|", "|:", ":|", "::"])
def test_basic_bar_lines(bar: str) -> None:
    body = parse_basic_body(f"G {bar} A")
    items = list(body.iter_items())
    bars = [it for it in items if isinstance(it, BarLineNode)]
    assert [b.symbol for b in bars] == [bar]


def test_basic_rests() -> None:
    body = parse_basic_body("z z2 z3/2 z/")
    rests = [it for it in body.iter_items() if isinstance(it, RestNode)]
    assert [r.kind for r in rests] == ["z", "z", "z", "z"]
    assert [r.duration.to_fraction() if r.duration else Fraction(1) for r in rests] == [
        Fraction(1),
        Fraction(2),
        Fraction(3, 2),
        Fraction(1, 2),
    ]


@pytest.mark.parametrize(
    ("abc", "expected_bar", "expected_nums", "expected_bracketed"),
    [
        ("G |1 A :|", "|", (1,), False),
        ("G |1A :|", "|", (1,), False),  # no trailing space (valid ABC 2.1)
        ("G :|2 A ||", ":|", (2,), False),
        ("G :|2A ||", ":|", (2,), False),
        ("G ||1 A :|", "||", (1,), False),
        ("G | [1 A :|", "|", (1,), True),
        ("G |[1 A :|", "|", (1,), True),
        ("G |[1A :|", "|", (1,), True),
        ("G :| [2 A ||", ":|", (2,), True),
        ("G | [1,3 A :|", "|", (1, 3), True),
        ("G | [1-3 A :|", "|", (1, 2, 3), True),
        ("G |1,3 A :|", "|", (1, 3), False),
    ],
)
def test_variant_endings_unified_ast_position(
    abc: str,
    expected_bar: str,
    expected_nums: tuple[int, ...],
    expected_bracketed: bool,
) -> None:
    """Variant endings always appear *after* the preceding bar line, before the ending notes."""
    for parser in (parse_basic_body, parse_body):
        body = parser(abc)
        non_space = [it for it in body.iter_items() if not isinstance(it, BeamBreakNode)]
        assert isinstance(non_space[0], NoteNode) and non_space[0].letter == "G"
        assert isinstance(non_space[1], BarLineNode) and non_space[1].symbol == expected_bar
        assert isinstance(non_space[2], VariantEndingNode)
        assert non_space[2].numbers == expected_nums
        assert non_space[2].bracketed is expected_bracketed
        assert isinstance(non_space[3], NoteNode) and non_space[3].letter == "A"


def test_basic_multiline_and_blank_lines() -> None:
    abc = "|: G2BG DGBG | A2cA eAcA |\n\nG2BG DGBG |1 ABcd e2ed :|2 ABcd e2ef ||\n"
    body = parse_basic_body(abc)
    assert len(body.lines) == 3
    assert isinstance(body.lines[0], MusicLine)
    assert isinstance(body.lines[1], BlankLine)
    assert isinstance(body.lines[2], MusicLine)


def test_basic_rejects_extended_features() -> None:
    with pytest.raises(ABCParseError):
        parse_basic_body("~G3 |")
    with pytest.raises(ABCParseError):
        parse_basic_body("(3BAG |")


# === Full grammar: musical items & disambiguation ===


def test_ties_slurs_tuplets_broken_rhythms() -> None:
    abc = "(3BAG (A>B) G2- | G2 .(c<d) (3:2:3e>>f<<g |"
    body = parse_body(abc)
    items = [it for it in body.iter_items() if not isinstance(it, BeamBreakNode)]

    tuplets = [it for it in items if isinstance(it, TupletNode)]
    assert [(t.p, t.q, t.r) for t in tuplets] == [(3, None, None), (3, 2, 3)]

    slur_starts = [it for it in items if isinstance(it, SlurStartNode)]
    assert [s.dotted for s in slur_starts] == [False, True]
    assert sum(1 for it in items if isinstance(it, SlurEndNode)) == 2

    broken = [it for it in items if isinstance(it, BrokenRhythmNode)]
    assert [b.symbol for b in broken] == [">", "<", ">>", "<<"]

    tied_notes = [it for it in items if isinstance(it, NoteNode) and it.tied]
    assert len(tied_notes) == 1 and tied_notes[0].letter == "G"


def test_decorations_grace_notes_chords_and_chord_symbols() -> None:
    abc = '"Gm7"(v.=G,2~^c\'2) {g}A {/g}B {ged}c !trill!d +fermata+e [Dd] [CEG]2- |'
    body = parse_body(abc)
    items = [it for it in body.iter_items() if not isinstance(it, BeamBreakNode)]

    chord_syms = [it for it in items if isinstance(it, ChordSymbolNode)]
    assert [cs.text for cs in chord_syms] == ["Gm7"]

    decos = [it for it in items if isinstance(it, DecorationNode)]
    assert [(d.symbol, d.kind, d.delimiter) for d in decos] == [
        ("v", "shorthand", ""),
        (".", "shorthand", ""),
        ("~", "shorthand", ""),
        ("trill", "delimited", "!"),
        ("fermata", "delimited", "+"),
    ]

    graces = [it for it in items if isinstance(it, GraceNotesNode)]
    assert [(g.acciaccatura, [n.letter for n in g.notes]) for g in graces] == [
        (False, ["g"]),
        (True, ["g"]),
        (False, ["g", "e", "d"]),
    ]

    chords = [it for it in items if isinstance(it, ChordNode)]
    assert len(chords) == 2
    assert [n.letter for n in chords[0].notes] == ["D", "d"]
    assert chords[0].duration is None and chords[0].tied is False
    assert [n.letter for n in chords[1].notes] == ["C", "E", "G"]
    assert chords[1].duration is not None and chords[1].duration.to_fraction() == Fraction(2)
    assert chords[1].tied is True


def test_bracket_disambiguation() -> None:
    abc = "[| [K:D] [M: 3/4] [1 [CEG]2 .| [Dd] |]"
    body = parse_body(abc)
    items = [it for it in body.iter_items() if not isinstance(it, BeamBreakNode)]
    assert isinstance(items[0], BarLineNode) and items[0].symbol == "[|"
    assert isinstance(items[1], InlineFieldNode) and (
        items[1].key,
        items[1].value,
        items[1].spacing,
    ) == ("K", "D", "")
    assert isinstance(items[2], InlineFieldNode) and (
        items[2].key,
        items[2].value,
        items[2].spacing,
    ) == ("M", "3/4", " ")
    assert (
        isinstance(items[3], VariantEndingNode) and items[3].numbers == (1,) and items[3].bracketed
    )
    assert isinstance(items[4], ChordNode)
    assert isinstance(items[5], BarLineNode) and items[5].symbol == ".|"
    assert isinstance(items[6], ChordNode)
    assert isinstance(items[7], BarLineNode) and items[7].symbol == "|]"


def test_extended_bars_rests_linebreaks_and_backticks() -> None:
    abc = "G`A x2 Z4 X X4 y y20 & C2 :||: A :|: B::| C|:: D ||: E :|| F [|: G :|] ! A $ B |"
    body = parse_body(abc)
    items = [it for it in body.iter_items() if not isinstance(it, BeamBreakNode)]

    assert any(isinstance(it, BacktickNode) for it in items)
    assert any(isinstance(it, VoiceOverlayNode) for it in items)
    rests = [it for it in items if isinstance(it, RestNode)]
    assert [(r.kind, r.duration.raw if r.duration else None) for r in rests] == [
        ("x", "2"),
        ("Z", "4"),
        ("X", None),
        ("X", "4"),
    ]
    spacers = [it for it in items if isinstance(it, SpacerNode)]
    assert [s.width for s in spacers] == [None, 20]
    bars = [it.symbol for it in items if isinstance(it, BarLineNode)]
    assert bars == [":||:", ":|:", "::|", "|::", "||:", ":||", "[|:", ":|]", "|"]
    breaks = [it.symbol for it in items if isinstance(it, LineBreakNode)]
    assert breaks == ["!", "$"]


def test_quoted_variant_endings_and_chord_decorations() -> None:
    abc = '|"G"BAG ||["Last time" [!f!E2A2] [.=G,^c\'] |]'
    body = parse_body(abc)
    items = [it for it in body.iter_items() if not isinstance(it, BeamBreakNode)]

    # |"G" is bar + chord symbol (NOT a quoted ending)
    assert isinstance(items[0], BarLineNode) and items[0].symbol == "|"
    assert isinstance(items[1], ChordSymbolNode) and items[1].text == "G"

    # ||["Last time" is double bar + quoted VariantEndingNode
    endings = [it for it in items if isinstance(it, VariantEndingNode)]
    assert len(endings) == 1
    assert endings[0].label == "Last time"
    assert endings[0].numbers == ()
    assert endings[0].bracketed is True
    assert endings[0].span.extract(abc) == '["Last time"'

    # Decorations inside chords preserve exact intra-chord item order
    chords = [it for it in items if isinstance(it, ChordNode)]
    assert len(chords) == 2
    assert [n.letter for n in chords[0].notes] == ["E", "A"]
    assert [(d.symbol, d.kind, d.delimiter) for d in chords[0].decorations] == [
        ("f", "delimited", "!")
    ]
    assert [n.letter for n in chords[1].notes] == ["G", "c"]
    assert [(d.symbol, d.kind) for d in chords[1].decorations] == [(".", "shorthand")]


def test_chord_item_order_preserved() -> None:
    c1 = parse_body("[.E2A2]").lines[0].items[0]  # type: ignore[union-attr]
    c2 = parse_body("[E2.A2]").lines[0].items[0]  # type: ignore[union-attr]
    assert isinstance(c1, ChordNode) and isinstance(c2, ChordNode)
    assert [type(it) for it in c1.items] == [DecorationNode, NoteNode, NoteNode]
    assert [type(it) for it in c2.items] == [NoteNode, DecorationNode, NoteNode]
    assert c1.items != c2.items


def test_public_tokens_module() -> None:
    from pyabc2.parse import tokens

    note = tokens.NOTE.parse_string("^G,2-", parse_all=True)[0]
    assert isinstance(note, NoteNode)
    assert (note.accidental, note.letter, note.octave_marks, note.tied) == ("^", "G", ",", True)
    assert tokens.parse_ending_numbers("1,3-5") == (1, 3, 4, 5)

    for bad_dur in ("0", "1/0", "/0", "0/2", "1//2", "//2", "abc"):
        with pytest.raises(ValueError, match="invalid ABC duration"):
            tokens.parse_duration_spec(bad_dur)

    for bad_end in ("", "0", "0-2", "-1", "1-2-3", "1,", "abc"):
        with pytest.raises(ValueError, match="invalid ABC ending spec"):
            tokens.parse_ending_numbers(bad_end)


def test_user_defined_decorations() -> None:
    abc = "Jg2 RE/E/E Qc2 ~G3 |"
    body = parse_body(abc)
    decos = [it for it in body.iter_items() if isinstance(it, DecorationNode)]
    assert [(d.symbol, d.kind) for d in decos] == [
        ("J", "shorthand"),  # abcjs / Irish-trad slide-up shorthand
        ("R", "user_defined"),
        ("Q", "user_defined"),
        ("~", "shorthand"),
    ]


def test_line_start_note_before_repeat_not_info_field() -> None:
    """`A:|` or `G::` at the start of a line must parse as music, not an info field."""
    abc = "A:| G2 |\nG:: A2 |"
    body = parse_body(abc)
    assert len(body.lines) == 2
    assert all(isinstance(ln, MusicLine) for ln in body.lines)
    first_items = [it for it in body.lines[0].items if not isinstance(it, BeamBreakNode)]  # type: ignore[union-attr]
    assert isinstance(first_items[0], NoteNode) and first_items[0].letter == "A"
    assert isinstance(first_items[1], BarLineNode) and first_items[1].symbol == ":|"


def test_comments_continuations_and_quoted_percent() -> None:
    abc = (
        "% full-line comment\n"
        "%%MIDI program 40\n"
        '"100%" G2BG | \\ % trailing comment after continuation\n'
        "A2cA | % plain eol comment\n"
    )
    body = parse_body(abc)
    assert len(body.lines) == 4

    c0 = body.lines[0]
    assert isinstance(c0, CommentLine)
    assert c0.comment.is_pseudo is False and c0.comment.text == " full-line comment"

    c1 = body.lines[1]
    assert isinstance(c1, CommentLine)
    assert c1.comment.is_pseudo is True and c1.comment.text == "MIDI program 40"

    m2 = body.lines[2]
    assert isinstance(m2, MusicLine)
    assert m2.continuation is True
    assert m2.comment is not None and m2.comment.text == " trailing comment after continuation"
    syms = [it for it in m2.items if isinstance(it, ChordSymbolNode)]
    assert [s.text for s in syms] == ["100%"]

    m3 = body.lines[3]
    assert isinstance(m3, MusicLine)
    assert m3.continuation is False
    assert m3.comment is not None and m3.comment.text == " plain eol comment"


def test_body_info_fields_and_lyrics() -> None:
    abc = (
        "G2BG DGBG |\n"
        "w: La la la la\n"
        "P:variations\n"
        "K: D % key change\n"
        "V:1\n"
        "A2FA DAFA |\n"
        "W: Extra verse text\n"
    )
    body = parse_body(abc)
    assert isinstance(body.lines[0], MusicLine)

    w_line = body.lines[1]
    assert isinstance(w_line, LyricLine)
    assert (w_line.kind, w_line.text, w_line.spacing) == ("w", "La la la la", " ")

    p_line = body.lines[2]
    assert isinstance(p_line, InfoFieldNode)
    assert (p_line.key, p_line.value, p_line.spacing) == ("P", "variations", "")

    k_line = body.lines[3]
    assert isinstance(k_line, InfoFieldNode)
    assert (k_line.key, k_line.value, k_line.spacing) == ("K", "D", " ")
    assert k_line.comment is not None and k_line.comment.text == " key change"

    v_line = body.lines[4]
    assert isinstance(v_line, InfoFieldNode)
    assert (v_line.key, v_line.value) == ("V", "1")

    W_line = body.lines[6]
    assert isinstance(W_line, LyricLine)
    assert (W_line.kind, W_line.text, W_line.spacing) == ("W", "Extra verse text", " ")


# === Header & full tune tests ===


def test_parse_header_standalone() -> None:
    hdr_text = (
        "X:12\n"
        "T: Have a Drink with Me\n"
        "T:Alt Title % comment\n"
        "+:continued\n"
        "M:6/8\n"
        "K:G\n"
    )
    header = parse_header(hdr_text)
    assert isinstance(header, TuneHeader)
    assert [(f.key, f.value, f.spacing) for f in header.fields] == [
        ("X", "12", ""),
        ("T", "Have a Drink with Me", " "),
        ("T", "Alt Title", ""),
        ("+", "continued", ""),
        ("M", "6/8", ""),
        ("K", "G", ""),
    ]
    assert len(header.comments) == 1
    assert header.comments[0].text == " comment"


def test_parse_tune_header_only() -> None:
    abc = "T: hi\nT: hii\nN: note1\n"
    doc = parse_tune(abc)
    assert isinstance(doc, TuneDocument)
    assert len(doc.header.fields) == 3
    assert doc.body.lines == ()


@pytest.mark.parametrize("title", ["for the love of music", "tell her i am"])
def test_parse_tune_builtin_examples(title: str) -> None:
    abc = load_example_abc(title)
    doc = parse_tune(abc)
    assert doc.header.fields[-1].key == "K"
    music_lines = [ln for ln in doc.body.lines if isinstance(ln, MusicLine)]
    assert len(music_lines) >= 3
    assert doc.body.unparsed == ()
    # Verify spans align with original full-tune string
    for ln in music_lines:
        assert ln.span.extract(abc)
        for item in ln.items:
            if isinstance(item, NoteNode):
                assert item.letter in item.span.extract(abc)


def test_parse_tune_error_reports_full_tune_line_number() -> None:
    abc = "T:Bad Tune\nK:G\nG2BG |\nA2 @ cA |\n"
    with pytest.raises(ABCParseError) as exc_info:
        parse_tune(abc, strict=True)
    assert exc_info.value.line == 4
    assert exc_info.value.col == 4
    assert "^" in exc_info.value.explanation


# === Tolerant mode (strict=False) ===


def test_tolerant_mode_captures_unparsed_and_merges_adjacent() -> None:
    abc = "G2BG @@@ A2cA | \\ G2 |\nB2dB ? C2 |"
    body = parse_body(abc, strict=False)
    assert len(body.lines) == 2
    unparsed = body.unparsed
    assert [u.raw for u in unparsed] == ["@@@", "\\", "?"]
    # Every unparsed span matches its raw text in the original source
    for u in unparsed:
        assert u.span.extract(abc) == u.raw


# === Review-hardening edge cases ===


@pytest.mark.parametrize("bad_range", ["G |1-1000000000 A |", "G [1-34 A |", "G |34-1 A |"])
def test_ending_range_over_limit_rejected_even_in_tolerant_mode(bad_range: str) -> None:
    with pytest.raises(ABCParseError, match="maximum span"):
        parse_body(bad_range, strict=True)
    with pytest.raises(ABCParseError, match="maximum span"):
        parse_body(bad_range, strict=False)


def test_ending_range_at_limit_allowed() -> None:
    body = parse_body("G |1-33 A |")
    endings = [it for it in body.iter_items() if isinstance(it, VariantEndingNode)]
    assert len(endings) == 1
    assert endings[0].numbers == tuple(range(1, 34))


@pytest.mark.parametrize("abc", ["G |3-1 A |", "G [3-1 A |"])
def test_reversed_ending_range_rejected_strict_coerced_tolerant(abc: str) -> None:
    with pytest.raises(ABCParseError):
        parse_body(abc, strict=True)
    body = parse_body(abc, strict=False)
    assert body.unparsed == ()
    endings = [it for it in body.iter_items() if isinstance(it, VariantEndingNode)]
    assert len(endings) == 1
    assert endings[0].numbers == (1, 2, 3)


@pytest.mark.parametrize(
    "bad",
    [
        "G0 |",
        "G1/0 |",
        "G/0 |",
        "G0/2 |",
        "z0 |",
        "z/0 |",
        "(3:0:3ABC |",
        "(3::0ABC |",
        "(3:ABC |",
        "(3::ABC |",
    ],
)
def test_zero_durations_and_invalid_tuplets_rejected_strict(bad: str) -> None:
    with pytest.raises(ABCParseError):
        parse_body(bad, strict=True)


def test_valid_tuplet_omitted_fields() -> None:
    body = parse_body("(3:2AB (3::2AB (3:2:AB |")
    tuplets = [it for it in body.iter_items() if isinstance(it, TupletNode)]
    assert [(t.p, t.q, t.r) for t in tuplets] == [
        (3, 2, None),
        (3, None, 2),
        (3, 2, None),
    ]


@pytest.mark.parametrize("bad", ["G ||:1 A |", "G [|:1 A |", "G |::1 A |"])
def test_pure_left_repeat_bars_rejected_before_short_ending(bad: str) -> None:
    with pytest.raises(ABCParseError):
        parse_body(bad, strict=True)


@pytest.mark.parametrize(("abc", "bar"), [("G :|:2 A |", ":|:"), ("G :||:2 A |", ":||:")])
def test_double_repeat_bars_allowed_before_short_ending(abc: str, bar: str) -> None:
    body = parse_body(abc, strict=True)
    non_space = [it for it in body.iter_items() if not isinstance(it, BeamBreakNode)]
    assert isinstance(non_space[1], BarLineNode) and non_space[1].symbol == bar
    assert isinstance(non_space[2], VariantEndingNode) and non_space[2].numbers == (2,)


@pytest.mark.parametrize("abc", ["G2 \\", "G2 \\   ", "\\   ", "G2 \\   % comment"])
def test_line_continuation_spans_exact(abc: str) -> None:
    body = parse_body(abc)
    ln = body.lines[0]
    assert isinstance(ln, MusicLine)
    assert ln.continuation is True
    assert ln.span == Span(0, len(abc))
    assert ln.span.extract(abc) == abc


def test_empty_inputs_and_consistent_trailing_newline_spans() -> None:
    assert parse_basic_body("") == TuneBody(lines=(), span=Span(0, 0))
    assert parse_body("") == TuneBody(lines=(), span=Span(0, 0))
    assert parse_header("") == TuneHeader(lines=(), span=Span(0, 0))
    doc = parse_tune("")
    assert doc.header.lines == () and doc.body.lines == ()

    hdr = parse_header("T:Hi\nK:G\n")
    body = parse_body("G2 |\n")
    assert hdr.span == Span(0, 8)
    assert body.span == Span(0, 4)


def test_escaped_percent_in_fields_and_lyrics() -> None:
    abc = "T: 100\\% Irish % real comment\nK:G\nG2 |\nw: 100\\% fun % lyric comment\n"
    doc = parse_tune(abc)
    t_field = doc.header.fields[0]
    assert t_field.value == r"100\% Irish"
    assert t_field.comment is not None and t_field.comment.text == " real comment"

    w_line = doc.body.lines[1]
    assert isinstance(w_line, LyricLine)
    assert w_line.text == r"100\% fun"
    assert w_line.comment is not None and w_line.comment.text == " lyric comment"


def test_render_railroad_diagram(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("railroad")

    basic_out = render_railroad_diagram(tmp_path / "basic.html", grammar="basic")
    full_out = render_railroad_diagram(tmp_path / "full.html", grammar="full", rule="music_line")
    assert basic_out.is_file() and "<svg" in basic_out.read_text(encoding="utf-8")
    assert full_out.is_file() and "<svg" in full_out.read_text(encoding="utf-8")

    with pytest.raises(ValueError, match="unknown rule"):
        render_railroad_diagram(tmp_path / "bad.html", grammar="basic", rule="bogus")

    monkeypatch.setitem(sys.modules, "railroad", None)
    with pytest.raises(ImportError, match="railroad-diagrams"):
        render_railroad_diagram(tmp_path / "missing.html")


def test_duration_spec_empty_and_header_comments() -> None:
    assert DurationSpec(None, 0, None, "").to_fraction() == Fraction(1)
    hdr = parse_header("% lead\nX:1 % eol\nK:C\n")
    assert [c.text for c in hdr.comments] == [" lead", " eol"]
