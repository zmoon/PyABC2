"""
Tests for pyabc2.parse semantic passes: measures, playback, and validation.
"""

from fractions import Fraction

import pytest

from pyabc2 import Key, Note, Tune
from pyabc2.parse import (
    Meter,
    ResolvedChord,
    ResolvedNote,
    ResolvedRest,
    default_unit_duration,
    extract_measures,
    extract_measures_from_tune,
    iter_notes,
    parse_body,
    parse_key,
    parse_meter,
    parse_note,
    parse_part_order,
    parse_tune,
    parse_unit_duration,
    play_measures,
    play_tune,
    tokenize_lyric_line,
    validate_body,
    validate_lyrics,
    validate_measures,
    validate_tune,
)
from pyabc2.sources import load_example_abc

# === Meter, default L, and Key parsing ===


@pytest.mark.parametrize(
    ("raw", "expected", "expected_dur", "expected_str"),
    [
        ("4/4", Meter(4, 4), Fraction(4, 4), "4/4"),
        ("6/8", Meter(6, 8), Fraction(6, 8), "6/8"),
        ("9/8", Meter(9, 8), Fraction(9, 8), "9/8"),
        ("C", Meter(4, 4, symbol="C"), Fraction(4, 4), "C"),
        ("C|", Meter(2, 2, symbol="C|"), Fraction(2, 2), "C|"),
        ("(2+3)/8", Meter((2, 3), 8), Fraction(5, 8), "(2+3)/8"),
        ("2+3/8", Meter((2, 3), 8), Fraction(5, 8), "(2+3)/8"),
        ("none", None, None, None),
        ("", None, None, None),
    ],
)
def test_parse_meter(
    raw: str,
    expected: Meter | None,
    expected_dur: Fraction | None,
    expected_str: str | None,
) -> None:
    m = parse_meter(raw)
    assert m == expected
    assert Meter.from_abc(raw) == expected
    if m is not None:
        assert m.duration == expected_dur
        assert str(m) == expected_str


def test_meter_distinct_and_constructors() -> None:
    m68 = Meter(6, 8)
    m34 = Meter(3, 4)
    assert m68 != m34
    assert m68.duration == m34.duration == Fraction(3, 4)
    assert m68.is_compound is True
    assert m34.is_compound is False

    with pytest.raises(ValueError):
        Meter(0, 4)
    with pytest.raises(ValueError):
        Meter(4, 0)
    with pytest.raises(ValueError):
        extract_measures(parse_body("A |"), meter=Fraction(0))


def test_default_unit_duration() -> None:
    assert default_unit_duration(Meter(2, 4)) == Fraction(1, 16)
    assert default_unit_duration(Fraction(2, 4)) == Fraction(1, 16)
    assert default_unit_duration(Meter(6, 8)) == Fraction(1, 8)
    assert default_unit_duration(Meter(4, 4)) == Fraction(1, 8)
    assert default_unit_duration(None) == Fraction(1, 8)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1/8", Fraction(1, 8)),
        ("1/16", Fraction(1, 16)),
        (" 1 / 4 ", Fraction(1, 4)),
        ("1", Fraction(1)),
        ("2", Fraction(2)),
    ],
)
def test_parse_unit_duration(raw: str, expected: Fraction) -> None:
    assert parse_unit_duration(raw) == expected


@pytest.mark.parametrize("bad_raw", ["", "0", "0/4", "1/0", "-1/8", "1/8/2", "eighth"])
def test_parse_unit_duration_invalid(bad_raw: str) -> None:
    with pytest.raises(ValueError, match="invalid unit note length"):
        parse_unit_duration(bad_raw)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("G", Key("G")),
        ("Ador", Key("Ador")),
        ("G clef=treble", Key("G")),
        ("Dmaj clef=treble octave=-1", Key("D")),
        ("G treble", Key("G")),
        ("G treble-8", Key("G")),
        ("G bass+8", Key("G")),
        ("G treble2-8", Key("G")),
        ("D bass3", Key("D")),
        ("D ^g", Key("D")),
        ("D exp ^f ^c", Key("D")),
        ("HP", Key("D")),
        ("Hp", Key("D")),
        ("none", Key("C")),
        ("none clef=bass", Key("C")),
        ("", Key("C")),
    ],
)
def test_parse_key(raw: str, expected: Key) -> None:
    assert parse_key(raw) == expected


@pytest.mark.parametrize("raw", ["clef=bass", "octave=-1", "treble", "bass-8"])
def test_parse_key_modifier_only_raises(raw: str) -> None:
    with pytest.raises(ValueError, match="no key tonic"):
        parse_key(raw)


def test_inline_clef_only_preserves_active_key() -> None:
    body = parse_body("F | [K:clef=bass] F | [K:treble-8] F |")
    measures = extract_measures(body, key="D", meter="4/4", unit_duration="1/8")
    assert [m.key for m in measures] == [Key("D"), Key("D"), Key("D")]
    names = [ev.note.name for m in measures for ev in m.events if isinstance(ev, ResolvedNote)]
    assert names == ["F#4", "F#4", "F#4"]


def test_parse_note() -> None:
    assert parse_note("^f2") == Note.from_abc("^f2")
    assert parse_note("F", key=Key("D"), unit_duration=Fraction(1, 16)) == Note(54, Fraction(1, 16))
    assert parse_note("F", key="D") == Note.from_abc("^F")
    with pytest.raises(ValueError, match="invalid ABC note specification"):
        parse_note("C0")


def test_measure_str() -> None:
    body = parse_body("|1 F2- [DF]- z/ :| Z2 |")
    measures = extract_measures(body, key="D", meter="4/4", unit_duration="1/8")
    assert str(measures[0]) == "| [1 F2- [DF]- z/ :|"
    assert str(measures[1]) == "Z2 |"

    # Bar-scoped accidentals round-trip cleanly (including cancellations and chords)
    for k, src, expected in (
        ("G", "=F ^F |", "=F ^F |"),
        ("G", "=F F f |", "=F F f |"),
        ("D", "G ^G =G |", "G ^G =G |"),
        ("D", "[^GB] =G |", "[^GB] =G |"),
        ("C", "^^F F =F __B B |", "^^F F =F __B B |"),
    ):
        m = extract_measures(parse_body(src), key=k, meter="4/4", unit_duration="1/8")[0]
        assert str(m) == expected
        m_rt = extract_measures(parse_body(str(m)), key=k, meter="4/4", unit_duration="1/8")[0]
        assert [n.value for n in m_rt.notes] == [n.value for n in m.notes]


def test_measure_notes() -> None:
    body = parse_body("F2 [D2d] z2 | Z2 |")
    measures = extract_measures(body, key="D", meter="4/4", unit_duration="1/8")
    assert [(n.name, n.duration) for n in measures[0].notes] == [
        ("F#4", Fraction(2, 8)),
        ("D5", Fraction(2, 8)),
    ]
    assert measures[1].notes == []


# === Measures, bar-scoped accidentals, rhythm resolution ===


def test_bar_scoped_accidentals_and_octave_isolation() -> None:
    # In C major: ^c affects subsequent c in same octave/bar, NOT C (lower octave),
    # and resets at bar line; explicit =c cancels it within the bar.
    body = parse_body("^c c C =c c | c ^F F |")
    measures = extract_measures(body, key="C", meter="4/4", unit_duration="1/8")
    assert len(measures) == 2

    m0_notes = [ev.note for ev in measures[0].events if isinstance(ev, ResolvedNote)]
    assert [n.name for n in m0_notes] == ["C#5", "C#5", "C4", "C=5", "C=5"]
    assert [n.value for n in m0_notes] == [61, 61, 48, 60, 60]

    m1_notes = [ev.note for ev in measures[1].events if isinstance(ev, ResolvedNote)]
    assert [n.value for n in m1_notes] == [60, 54, 54]


def test_inline_and_line_context_changes() -> None:
    abc = "F2 G2 |\nK: D\n[M: 3/4] [L: 1/4] F C A |\nP: B\n[K: G] C2 B |\n"
    body = parse_body(abc)
    measures = extract_measures(body, key="C", meter="4/4", unit_duration="1/8")
    assert len(measures) == 3

    assert measures[0].key == Key("C")
    assert measures[0].duration == Fraction(4, 8)

    # In D major: F -> F#, C -> C#; L:1/4 so 3 notes = 3/4.
    assert measures[1].key == Key("D")
    assert measures[1].meter == Meter(3, 4)
    assert measures[1].duration == Fraction(3, 4)
    m1_notes = [ev.note for ev in measures[1].events if isinstance(ev, ResolvedNote)]
    assert [n.class_name for n in m1_notes] == ["F#", "C#", "A"]

    assert measures[2].part == "B"
    assert measures[2].key == Key("G")


def test_broken_rhythms_and_tuplets() -> None:
    # 4/4 with L:1/8: A>B (3/16 + 1/16 = 2/8), C<D (1/16 + 3/16 = 2/8),
    # (3EFG (3 * 1/12 = 2/8), A>>{g}B (7/32 + 1/32 = 2/8) -> total 8/8 = 1.
    body = parse_body("A>B C<D (3EFG A>>{g}B |")
    (m,) = extract_measures(body, key="C", meter="4/4", unit_duration="1/8")
    durs = [ev.note.duration for ev in m.events if isinstance(ev, ResolvedNote)]
    assert durs == [
        Fraction(3, 16),
        Fraction(1, 16),
        Fraction(1, 16),
        Fraction(3, 16),
        Fraction(1, 12),
        Fraction(1, 12),
        Fraction(1, 12),
        Fraction(7, 32),
        Fraction(1, 32),
    ]
    assert m.duration == Fraction(1)


def test_tuplet_compound_vs_simple_meter_and_explicit_pqr() -> None:
    # (2AB in 6/8: 2 in the time of 3 -> 3/16 each, total 3/8.
    (m_68,) = extract_measures(parse_body("(2AB c3 |"), meter="6/8", unit_duration="1/8")
    assert m_68.duration == Fraction(6, 8)

    # (5ABCDE in 6/8 (compound -> q=3, total 3/8) vs 4/4 (simple -> q=2, total 2/8).
    (m_comp,) = extract_measures(parse_body("(5ABCDE c3 |"), meter="6/8", unit_duration="1/8")
    (m_simp,) = extract_measures(parse_body("(5ABCDE c6 |"), meter="4/4", unit_duration="1/8")
    assert m_comp.duration == Fraction(6, 8)
    assert m_simp.duration == Fraction(4, 4)

    # Explicit (3:2:2AB affects only 2 notes.
    (m_exp,) = extract_measures(parse_body("(3:2:2AB C |"), meter="4/4", unit_duration="1/8")
    durs = [ev.note.duration for ev in m_exp.events if isinstance(ev, ResolvedNote)]
    assert durs == [Fraction(1, 12), Fraction(1, 12), Fraction(1, 8)]

    # Tuplet resets across P: part boundary (cannot span parts).
    m_parts = extract_measures(
        parse_body("P:A\n(3AB |\nP:B\nC D |\n"), meter="4/4", unit_duration="1/8"
    )
    b_durs = [ev.note.duration for ev in m_parts[1].events if isinstance(ev, ResolvedNote)]
    assert b_durs == [Fraction(1, 8), Fraction(1, 8)]


def test_chords_and_multi_measure_rests() -> None:
    body = parse_body("[Dd] [CEG]2 z2 | Z4 | X2 |")
    measures = extract_measures(body, key="C", meter="4/4", unit_duration="1/8")
    assert len(measures) == 3

    ev0 = measures[0].events
    assert isinstance(ev0[0], ResolvedChord) and ev0[0].duration == Fraction(1, 8)
    assert isinstance(ev0[1], ResolvedChord) and ev0[1].duration == Fraction(2, 8)
    assert isinstance(ev0[2], ResolvedRest) and ev0[2].duration == Fraction(2, 8)

    z4 = measures[1].events[0]
    assert (
        isinstance(z4, ResolvedRest) and z4.multi_measure_count == 4 and z4.duration == Fraction(4)
    )
    x2 = measures[2].events[0]
    assert (
        isinstance(x2, ResolvedRest) and x2.multi_measure_count == 2 and x2.duration == Fraction(2)
    )


# === Playback: repeats, endings, part order, iter_notes ===


def test_playback_repeats_no_endings() -> None:
    abc = "T:?\nL:1\nM:4/4\nK:G\nG | A :|\n|: B | C :|\n"
    doc = parse_tune(abc)
    played = play_tune(doc)
    assert " ".join(n.class_name for n in iter_notes(played)) == "G A G A B C B C"


def test_playback_two_endings_matches_existing_tune() -> None:
    abc = "T:?\nL:1\nM:4/4\nK:G\nG |1 A | A :|2 a | a ||\n|: B |1 C :|2 c ||\n"
    doc = parse_tune(abc)
    played = play_tune(doc)
    # Note: our new parser honors `L:1`, so pass unit_duration=Fraction(1) to `to_abc()`.
    assert (
        " ".join(n.to_abc(unit_duration=Fraction(1)) for n in iter_notes(played))
        == "G A A G a a B C B c"
    )


def test_playback_three_endings_lists_double_repeats_and_quoted() -> None:
    # 3 endings
    m3 = extract_measures(parse_body("|: G |1 A :|2 B :|3 C ||"), unit_duration="1")
    assert [n.class_name for n in iter_notes(play_measures(m3))] == ["G", "A", "G", "B", "G", "C"]

    # Ending list [1,3 and [2 and [4
    mlist = extract_measures(parse_body("|: G |1,3 A :|2 B :|4 C ||"), unit_duration="1")
    assert [n.class_name for n in iter_notes(play_measures(mlist))] == [
        "G",
        "A",
        "G",
        "B",
        "G",
        "A",
        "G",
        "C",
    ]

    # Double repeat ::
    mdbl = extract_measures(parse_body("|: G :: A :|"), unit_duration="1")
    assert [n.class_name for n in iter_notes(play_measures(mdbl))] == ["G", "G", "A", "A"]

    # Triple repeat ::|
    mtri = extract_measures(parse_body("|: G ::|"), unit_duration="1")
    assert [n.class_name for n in iter_notes(play_measures(mtri))] == ["G", "G", "G"]

    # Quoted "Last time" ending
    mq = extract_measures(parse_body('|: G |1 A :|["Last time" B ||'), unit_duration="1")
    assert [n.class_name for n in iter_notes(play_measures(mq))] == ["G", "A", "G", "B"]

    # Regression (Norbeck `hnbarn0.abc` / `hnj5.abc`): ending 2 closes with single `|` before `|:`
    msingle = extract_measures(parse_body("G |1 A :|2 B |\n|: C |1 D :|2 E ||"), unit_duration="1")
    assert [n.class_name for n in iter_notes(play_measures(msingle))] == [
        "G",
        "A",
        "G",
        "B",
        "C",
        "D",
        "C",
        "E",
    ]

    # Section boundary isolation across `::` and `||` when B-part has more endings than A-part
    m_dbl_end = extract_measures(
        parse_body("G |1 A :|2 B :: C |1 D :|2 E :|3 F ||"), unit_duration="1"
    )
    assert [n.class_name for n in iter_notes(play_measures(m_dbl_end))] == list("GAGBCDCECF")

    m_q_end = extract_measures(
        parse_body('G |1 A :|["Last" B || C |1 D :|2 E :|3 F ||'), unit_duration="1"
    )
    assert [n.class_name for n in iter_notes(play_measures(m_q_end))] == list("GAGBCDCECF")

    # Triple repeat `|::` attached to preceding pickup's trailing bar plays 3 passes
    m_pickup_tri = extract_measures(parse_body("d |:: G | A :|"), unit_duration="1")
    assert [n.class_name for n in iter_notes(play_measures(m_pickup_tri))] == list("DGAGAGA")


def test_playback_part_order() -> None:
    assert parse_part_order("ABABCDCD") == list("ABABCDCD")
    assert parse_part_order("(AB)2C") == list("ABABC")
    assert parse_part_order("A2.B2") == list("AABB")

    abc = "T:Parted\nP:(AB)2\nL:1\nK:C\nP:A\nC | D |\nP:B\nE | F |\n"
    played = play_tune(parse_tune(abc))
    assert [n.class_name for n in iter_notes(played)] == list("CDEFCD" + "EF")

    # Annotated body `P:` labels (e.g. `P:A (verse)`) still resolve under single-letter header `P:AB`.
    abc_ann = "T:Annotated\nP:AB\nL:1\nK:C\nP:A (verse)\nC |\nP:B\nD |\n"
    assert [n.class_name for n in iter_notes(play_tune(parse_tune(abc_ann)))] == ["C", "D"]


def test_playback_builtin_real_tunes() -> None:
    # "Tell Her I Am" has pickup `d|` + complementary `AGF G2:|` and B-part `|:c|...|1 ... :|2 ...||`
    abc = load_example_abc("tell her i am")
    doc = parse_tune(abc)
    played = play_tune(doc)
    # A-part: 9 bars (pickup + 8) * 2 = 18; B-part: (pickup + 4 shared + 4 ending1) + (pickup + 4 shared + 4 ending2) = 18
    assert len(played) == 36
    assert validate_tune(doc) == []

    # Compare "For The Love Of Music" note count with legacy Tune
    abc_flm = load_example_abc("for the love of music")
    doc_flm = parse_tune(abc_flm)
    legacy = Tune(abc_flm)
    assert len(list(iter_notes(play_tune(doc_flm)))) == len(list(legacy.iter_notes()))
    assert validate_tune(doc_flm) == []


def test_iter_notes_merge_ties_and_chord_strategies() -> None:
    body = parse_body("G2- | G2- G [CEg]2 |")
    measures = extract_measures(body, key="C", meter="4/4", unit_duration="1/8")

    unmerged = list(iter_notes(measures, merge_ties=False))
    assert [n.duration for n in unmerged] == [
        Fraction(2, 8),
        Fraction(2, 8),
        Fraction(1, 8),
        Fraction(2, 8),
    ]

    # Default merge_ties=True merges tied notes into a single sounding note
    merged = list(iter_notes(measures))
    assert len(merged) == 2
    assert merged[0].class_name == "G" and merged[0].duration == Fraction(5, 8)
    assert merged[1].name == "G5"  # chord_strategy="top" default

    first_notes = list(iter_notes(measures, chord_strategy="first"))
    assert first_notes[1].name == "C4"

    bot_notes = list(iter_notes(measures, chord_strategy="bottom"))
    assert bot_notes[1].name == "C4"

    with pytest.raises(ValueError, match="chords are not allowed"):
        list(iter_notes(measures, chord_strategy="error"))

    with pytest.raises(ValueError, match="invalid chord_strategy"):
        list(iter_notes([], chord_strategy="bogus"))  # type: ignore[arg-type]

    # Shorthand chord `[D2d]` keeps the chord's duration (2/8) even when picking top note `d`
    shorthand_measures = extract_measures(
        parse_body("[D2d] | [D2d]2 |"), key="D", meter="4/4", unit_duration="1/8"
    )
    assert [(n.name, n.duration) for n in iter_notes(shorthand_measures, chord_strategy="top")] == [
        ("D5", Fraction(2, 8)),
        ("D5", Fraction(4, 8)),
    ]


def test_iter_notes_rest_strategies() -> None:
    # Leading rest, consecutive rests, tied-note + rest, rest breaking a tie, and multi-measure rest
    body = parse_body("z2 C2- | C2 z2 | z2 D2- | z2 D2 | E2 Z2 | F2 |")
    measures = extract_measures(body, key="C", meter="4/4", unit_duration="1/8")

    # Default rest_strategy="skip" drops rests (and breaks ties across rests)
    skipped = list(iter_notes(measures))
    assert [(n.class_name, n.duration) for n in skipped] == [
        ("C", Fraction(4, 8)),
        ("D", Fraction(2, 8)),
        ("D", Fraction(2, 8)),
        ("E", Fraction(2, 8)),
        ("F", Fraction(2, 8)),
    ]

    # rest_strategy="extend" drops leading rests, absorbs subsequent/multi-measure rests,
    # and still breaks an open tie across a rest
    extended = list(iter_notes(measures, rest_strategy="extend"))
    assert [(n.class_name, n.duration) for n in extended] == [
        ("C", Fraction(8, 8)),  # C2- C2 (4/8) + z2 + z2 (4/8)
        ("D", Fraction(4, 8)),  # D2- (2/8) + z2 (2/8); tie broken by rest
        ("D", Fraction(2, 8)),
        ("E", Fraction(18, 8)),  # E2 (2/8) + Z2 (2 * 4/4 = 16/8)
        ("F", Fraction(2, 8)),
    ]

    # rest_strategy="extend" composed with merge_ties=False
    ext_unmerged = list(iter_notes(measures, merge_ties=False, rest_strategy="extend"))
    assert [(n.class_name, n.duration) for n in ext_unmerged] == [
        ("C", Fraction(2, 8)),
        ("C", Fraction(6, 8)),  # second C2 absorbs z2 + z2
        ("D", Fraction(4, 8)),
        ("D", Fraction(2, 8)),
        ("E", Fraction(18, 8)),
        ("F", Fraction(2, 8)),
    ]

    with pytest.raises(ValueError, match="rests are not allowed"):
        list(iter_notes(measures, rest_strategy="error"))

    with pytest.raises(ValueError, match="invalid rest_strategy"):
        list(iter_notes([], rest_strategy="bogus"))  # type: ignore[arg-type]

    # Tune.__init__ default rest_strategy and per-call override
    t = Tune("T:R\nM:4/4\nL:1/8\nK:C\nC2 z2 | D2 |\n", rest_strategy="extend")
    assert [(n.class_name, n.duration) for n in t.iter_notes()] == [
        ("C", Fraction(4, 8)),
        ("D", Fraction(2, 8)),
    ]
    assert [(n.class_name, n.duration) for n in t.iter_notes(rest_strategy="skip")] == [
        ("C", Fraction(2, 8)),
        ("D", Fraction(2, 8)),
    ]


# === Validation: measures, w: lyrics, AST ===


def test_validate_measures_detects_short_and_long() -> None:
    body = parse_body("G2BG DGBG | A2cA | G2BG DGBG G2 |")
    measures = extract_measures(body, key="G", meter="4/4", unit_duration="1/8")
    diags = validate_measures(measures)
    assert [(d.code, d.severity) for d in diags] == [
        ("measure-short", "warning"),
        ("measure-long", "warning"),
    ]


def test_validate_measures_cross_section_and_tune_loop_pickups() -> None:
    # 1. Cross-section pickup: A-part closing bar complements B-part pickup (`||` and `|:`)
    clean_cross = parse_body("G2BG DGBG |1 A2cA BGFE :|2 A2cA G2 || (3ABc | d2ef g2fe | d2ef g2 :|")
    assert (
        validate_measures(extract_measures(clean_cross, key="G", meter="4/4", unit_duration="1/8"))
        == []
    )
    # Left-repeat `|:` closing bar complementing next pickup (e.g. Norbeck waltz `d4|:FA|`)
    waltz_cross = parse_body("de | f2 fe dc | d4 |: FA | d4 ed | D4 :|")
    assert (
        validate_measures(extract_measures(waltz_cross, key="D", meter="3/4", unit_duration="1/8"))
        == []
    )

    # 2. Tune-loop pickup: opening pickup `D2 |` complemented by final bar `G4 ||` of beat-aligned B-part
    tune_loop = parse_body("D2 | G4 A2 | B4 :| c2 B2 A2 | G4 ||")
    assert (
        validate_measures(extract_measures(tune_loop, key="G", meter="3/4", unit_duration="1/8"))
        == []
    )

    # 3. Short final bar with NO matching pickup still warns
    no_pickup = parse_body("G2BG DGBG | A2cA G2 ||")
    diags = validate_measures(
        extract_measures(no_pickup, key="G", meter="4/4", unit_duration="1/8")
    )
    assert [d.code for d in diags] == ["measure-short"]


def test_tokenize_lyric_line_and_validate_lyrics() -> None:
    assert tokenize_lyric_line("1.~O_ Ais-ling Gheal_ do néal__") == [
        ["1.~O", "_", "Ais", "ling", "Gheal", "_", "do", "néal", "_", "_"]
    ]
    assert tokenize_lyric_line("well\\-known * a--b | do re") == [
        ["well\\-known", "*", "a", "-", "b"],
        ["do", "re"],
    ]
    # Leading hyphen attached to a syllable (line-wrap continuation) does not add an extra slot;
    # standalone `-` surrounded by whitespace still adds a slot.
    assert tokenize_lyric_line("-mor a- - b") == [["mor", "a", "-", "b"]]

    # Exact match (grace notes & rests excluded from lyric count; chords count as 1)
    good = parse_body("{g}G A z [CEG] B |\nw: one two three four\n")
    assert validate_lyrics(good) == []

    # Line-ending `|` with no internal `|` stays whole-line (not misclassified as bar 1 overflow)
    trailing_bar = parse_body("G A | B c |\nw: one two three four|\n")
    assert validate_lyrics(trailing_bar) == []

    # Mismatch without `|`
    bad_line = parse_body("G A B c |\nw: one two three\n")
    assert [d.code for d in validate_lyrics(bad_line)] == ["lyric-count-mismatch"]

    # Bar-aligned `w:` using `|` (fewer slots in bar 1 is valid per ABC v2.1 §5; overflow fails)
    good_bars = parse_body("G A B c | d e f g |\nw: one two | three four five six |\n")
    assert validate_lyrics(good_bars) == []

    overflow_bars = parse_body("G A | B c |\nw: one two three | four |\n")
    assert [d.code for d in validate_lyrics(overflow_bars)] == ["lyric-bar-overflow"]

    # `+:` continuation line joins onto the preceding `w:` line
    cont_lyrics = parse_body("G A B c |\nw: one two\n+: three four\n")
    assert validate_lyrics(cont_lyrics) == []

    # Orphan `w:` before any music line
    orphan = parse_body("w: lone lyric\nG A |\n")
    assert [d.code for d in validate_lyrics(orphan)] == ["orphan-lyric"]

    # Too many `|` bar segments in `w:`
    extra_bars = parse_body("G A | B c |\nw: one | two | three |\n")
    assert [d.code for d in validate_lyrics(extra_bars)] == ["lyric-bar-mismatch"]


def test_voice_overlay_ignored_with_info_diagnostic() -> None:
    abc = "T:Overlay\nM:3/4\nL:1/8\nK:G\nG4 B2 & [D6 G,6] | A4 G2 & [A,6 D6] |\nw: one two three four\n"
    doc = parse_tune(abc)
    measures = extract_measures_from_tune(doc)
    assert [m.duration for m in measures] == [Fraction(3, 4), Fraction(3, 4)]
    assert [n.class_name for n in iter_notes(measures)] == ["G", "B", "A", "G"]
    diags = validate_tune(doc)
    assert [(d.code, d.severity) for d in diags] == [("voice-overlay-unsupported", "info")]


def test_validate_ast_slurs_decorations_multivoice_and_unparsed() -> None:
    abc = "T:Diag Test\nU:K=!accent!\nK:G\nV:1\n(G2 Jc2 Kd2 Ra2 |\n"
    doc = parse_tune(abc)
    diags = validate_tune(doc)
    codes = [d.code for d in diags]
    assert "multivoice-unsupported" in codes
    assert "unclosed-slur" in codes
    # `J` is built-in slide-up shorthand and `K` is declared via `U:`, so only `R` warns.
    undec = [d for d in diags if d.code == "undeclared-decoration"]
    assert len(undec) == 1 and "'R'" in undec[0].message

    # Tolerant mode unparsed syntax surfaces in validate_body
    tol_body = parse_body("G2BG @@@ A2cA |", strict=False)
    diags_tol = validate_body(tol_body, key="G", meter="4/4", unit_duration="1/8")
    assert any(d.code == "unparsed-syntax" for d in diags_tol)

    # In-body `U:` declaration, valid closed slur, unmatched closing slur `)`, and inline `[V:2]`
    extra = parse_body("U:R=!roll!\n[V:2] (RG2) A2) |\n")
    extra_codes = [d.code for d in validate_body(extra, key="G", meter="4/8", unit_duration="1/8")]
    assert "undeclared-decoration" not in extra_codes
    assert "unclosed-slur" not in extra_codes
    assert "unmatched-slur-end" in extra_codes
    assert "multivoice-unsupported" in extra_codes

    # Lyrics across `\`-continued music line ending without a trailing bar
    cont_body = parse_body("G A \\\nB c\nw: one two three four\n")
    assert validate_lyrics(cont_body) == []


def test_meter_measure_and_playback_edge_cases() -> None:
    # Invalid tuple/zero meters
    for bad in ("0/4", "(2+0)/8"):
        with pytest.raises(ValueError):
            parse_meter(bad)
    with pytest.raises(ValueError):
        Meter((2, 0), 8)
    with pytest.raises(ValueError):
        Meter((), 8)

    # Measure.__str__ with quoted ending label, rest duration formats, broken rhythm on rest/chord,
    # unbarred `[1` flushing, and in-body M:/L:/P: context transitions
    body = parse_body('["1st" G2 |\nM:2/4\nG2 |\nM:bad\nL:bad\nA2\nP:B\nB2 |\n')
    ms = extract_measures(body, key="C", meter="4/4")
    assert str(ms[0]) == '["1st" G2 |'
    assert ms[1].unit_duration == Fraction(1, 16)  # auto-updated from M:2/4 when L: not explicit
    assert ms[2].part is None and ms[3].part == "B"

    m_rests = extract_measures(
        parse_body("z z/4 z3/2 | z>A [CEG]<A | A2 [1 B2 |"),
        key="C",
        meter="4/4",
        unit_duration="1/8",
    )
    assert str(m_rests[0]) == "z z/4 z3/2 |"
    assert m_rests[0].duration == Fraction(11, 32)
    assert m_rests[1].duration == Fraction(4, 8)
    assert len(m_rests) == 4 and m_rests[3].endings == (1,)

    # Empty playback, part order separators/fallback, part boundary without bar, max_passes cap,
    # quoted ending playback, and ending skips
    assert play_measures([]) == []
    assert parse_part_order("A.B-C") == ["A", "B", "C"]
    unmatched_parts = extract_measures(parse_body("P:A\nA2 |\nP:B\nB2"), key="C", meter="2/8")
    assert [n.class_name for n in iter_notes(play_measures(unmatched_parts, part_order="Z"))] == [
        "A",
        "B",
    ]
    capped = extract_measures(parse_body("|: A2 |1 B2 :|2 C2 ||"), key="C", meter="2/8")
    assert [n.class_name for n in iter_notes(play_measures(capped, max_passes=1))] == ["A", "B"]
    eof_bar = extract_measures(parse_body("|: A2 |1 B2 :|2 C2 |"), key="C", meter="2/8")
    assert [n.class_name for n in iter_notes(play_measures(eof_bar))] == list("ABAC")
    part_after_end = extract_measures(
        parse_body("P:A\nA2 |1 B2 |\nP:B\nC2 |\n"), key="C", meter="2/8"
    )
    assert [n.class_name for n in iter_notes(play_measures(part_after_end))] == list("ABC")
    quoted = extract_measures(parse_body('|: A2 |1 B2 :|["Last" C2 ||'), key="C", meter="2/8")
    assert [n.class_name for n in iter_notes(play_measures(quoted))] == ["A", "B", "A", "C"]
    single_end = extract_measures(parse_body("|: A2 |1 B2 :| C2 ||"), key="C", meter="2/8")
    assert [n.class_name for n in iter_notes(play_measures(single_end))] == ["A", "B", "A", "C"]
    single_multi = extract_measures(parse_body("|: A2 |1,2 B2 :| C2 ||"), key="C", meter="2/8")
    assert [n.class_name for n in iter_notes(play_measures(single_multi))] == list("ABABAC")
    both_repeat = extract_measures(parse_body("|: A2 |1 B2 :|2 C2 :|"), key="C", meter="2/8")
    assert [n.class_name for n in iter_notes(play_measures(both_repeat))] == list("ABAC")
    multi_end = extract_measures(parse_body("|: A2 |1 B2 | C2 :|2 D2 ||"), key="C", meter="2/8")
    assert [n.class_name for n in iter_notes(play_measures(multi_end))] == [
        "A",
        "B",
        "C",
        "A",
        "D",
    ]
