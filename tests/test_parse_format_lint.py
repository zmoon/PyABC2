"""
Tests for pyabc2.parse formatting, reflow, linting, and span-based autofixes.
"""

import pytest

from pyabc2.parse import (
    FormatConfig,
    Span,
    TextEdit,
    apply_fixes,
    fix_abc,
    format_body,
    format_header,
    format_tune,
    iter_notes,
    lint_body,
    lint_tune,
    parse_body,
    parse_header,
    parse_tune,
    play_tune,
)
from pyabc2.sources import load_example_abc

# === Formatter & reflow ===


def test_format_preserve_lossless_roundtrip() -> None:
    for name in ("tell her i am", "for the love of music"):
        abc = load_example_abc(name).strip("\r\n")
        doc = parse_tune(abc)
        out = format_tune(doc, FormatConfig.preserve())
        assert out == abc
        # Semantic melody equivalence after re-parsing
        assert list(iter_notes(play_tune(parse_tune(out)))) == list(iter_notes(play_tune(doc)))

    # Comments, lyrics, chords, grace notes, inline fields, overlays, and quoted endings
    tricky = (
        "% header comment\n"
        "X:1\n"
        "T:Tricky % eol\n"
        "K:G\n"
        '|: "G"~G2 {g}A>B | [M:3/4] [!f!D2d2] & C2 |1 A2 :|["Last" B2 |]\n'
        "w: one two three\n"
        "W: Verse two\n"
    ).rstrip("\n")
    assert format_tune(parse_tune(tricky), FormatConfig.preserve()) == tricky
    # Tight `\` continuation (no space before `\`) round-trips without adding a space
    assert (
        format_body(parse_body("G2 A2\\\nB2 c2 |"), FormatConfig.preserve()) == "G2 A2\\\nB2 c2 |"
    )


def test_format_opinionated_defaults_and_idempotence() -> None:
    abc = "X:1\nT:Test Reel\nK:G\nG2BG|A2cA|1 B2dB:|2 c2ec ! |:\nd2fd   e2ge:|\n\n"
    doc = parse_tune(abc)
    formatted = format_tune(doc)
    assert formatted == (
        "X: 1\n" "T: Test Reel\n" "K: G\n" "G2BG | A2cA |1 B2dB :|2 c2ec\n" "|:\n" "d2fd e2ge :|"
    )
    # Idempotent on second pass (including inputs with trailing blank lines)
    assert format_tune(parse_tune(formatted)) == formatted

    # Line-ending `!` does not produce a spurious blank line, and explicit `"dollar"` works
    assert format_body(parse_body("G2 A2 !\nB2 c2 |")) == "G2 A2\nB2 c2 |"
    assert (
        format_body(parse_body("G2 A2 ! B2 c2 |"), FormatConfig(inline_line_break="dollar"))
        == "G2 A2 $ B2 c2 |"
    )


def test_format_header_and_bar_spacing_options() -> None:
    hdr = parse_header("X:  1\nT: Reel\nK:\n")
    assert format_header(hdr, FormatConfig(header_spacing="single")) == "X: 1\nT: Reel\nK:"
    assert format_header(hdr, FormatConfig(header_spacing="none")) == "X:1\nT:Reel\nK:"

    body = parse_body("|: G2BG | A2cA |1 B2dB :|2 c2ec ||")
    assert format_body(body, FormatConfig(bar_spacing="none")) == "|:G2BG|A2cA|1B2dB:|2c2ec||"
    assert (
        format_body(body, FormatConfig(bar_spacing="around"))
        == "|: G2BG | A2cA |1 B2dB :|2 c2ec ||"
    )


def test_format_reflow_continuations_and_lyric_safety() -> None:
    # Reflow 8 bars across 1 line into 4 bars/line, breaking cleanly after `:|`
    abc = "G2 | A2 | B2 | c2 | d2 | e2 | f2 | g2 :|\n|: a2 | b2 | c'2 | d'2 :|\n"
    cfg = FormatConfig(bars_per_line=4)
    out = format_body(parse_body(abc), cfg)
    assert out == ("G2 | A2 | B2 | c2 |\n" "d2 | e2 | f2 | g2 :|\n" "|: a2 | b2 | c'2 | d'2 :|")
    # Idempotent
    assert format_body(parse_body(out), cfg) == out

    # Reflowing right between `:|` and short-form `2` brackets `[2` at line start so ABC stays valid
    wrap_end = "G2 | A2 | B2 |1 c2 :|2 d2 | e2 ||\n"
    wrapped = format_body(parse_body(wrap_end), FormatConfig(bars_per_line=4))
    assert wrapped == "G2 | A2 | B2 |1 c2 :|\n[2 d2 | e2 ||"
    assert parse_body(wrapped, strict=True)

    # Reflowing across a line without a trailing bar preserves a beam break between lines
    no_trail = "G2BG | A2cA\nB2dB | c2ec |\n"
    assert format_body(parse_body(no_trail), FormatConfig(bars_per_line=4)) == (
        "G2BG | A2cA B2dB | c2ec |"
    )

    # Lines with aligned `w:` lyrics must NOT be reflowed
    song = "G2 | A2 | B2 | c2 | d2 | e2 |\nw: one two three four five six\n"
    assert format_body(parse_body(song), FormatConfig(bars_per_line=2)) == (
        "G2 | A2 | B2 | c2 | d2 | e2 |\n" "w: one two three four five six"
    )

    # Strip `\` line continuations and modernize `!` to real newline or strip
    cont = "G2 A2 \\\nB2 c2 !\nd2 e2 |\n"
    assert (
        format_body(
            parse_body(cont), FormatConfig(strip_continuations=True, inline_line_break="strip")
        )
        == "G2 A2 B2 c2\nd2 e2 |"
    )
    assert (
        format_body(parse_body("G2 A2 ! B2 c2 |"), FormatConfig(inline_line_break="newline"))
        == "G2 A2\nB2 c2 |"
    )

    with pytest.raises(ValueError, match="bars_per_line must be positive"):
        format_body(parse_body("G2 |"), FormatConfig(bars_per_line=0))


def test_format_melody_simplification_and_exclude_parts() -> None:
    abc = "P:A\n" '"G"{g}~G2 [Dd]2 [C2e2]- |\n' "P:variations\n" "g2 a2 |\n"
    cfg = FormatConfig(
        strip_grace_notes=True,
        strip_decorations=True,
        strip_chord_symbols=True,
        flatten_chords="top",
        exclude_parts=frozenset({"variations"}),
    )
    assert format_body(parse_body(abc), cfg) == "P: A\nG2 d2 e2- |"

    # Test bottom and first chord flattening with combined durations, plus first-note duration
    # inheritance (ABC v2.1 §4.11: `[D2d]` has duration 2 even when keeping top note `d`).
    chords = parse_body("[CEg]2 [c2E2]2 [D2d] [C4e] |")
    assert format_body(chords, FormatConfig(flatten_chords="top")) == "g2 c4 d2 e4 |"
    assert format_body(chords, FormatConfig(flatten_chords="bottom")) == "C2 E4 D2 C4 |"
    assert format_body(chords, FormatConfig(flatten_chords="first")) == "C2 c4 D2 C4 |"


# === Linter & span-based autofixer ===


def test_lint_and_safe_autofixes_session_patterns() -> None:
    # 1. Space before tie (`Adef -|`)
    fixed, findings = fix_abc("A2 AF Adef -|fAfe dBBd|", is_body_only=True)
    assert [f.code for f in findings] == ["space-before-tie"]
    assert fixed == "A2 AF Adef-|fAfe dBBd|"
    assert parse_body(fixed, strict=True)  # Now parses cleanly in strict mode!

    # 2. Space in variant ending list (`|1 ,3`)
    fixed_e, f_e = fix_abc("G2 |1 ,3 A2 :|2 ,4 B2 ||", is_body_only=True)
    assert [f.code for f in f_e] == ["space-in-ending-list", "space-in-ending-list"]
    assert fixed_e == "G2 |1,3 A2 :|2,4 B2 ||"
    assert parse_body(fixed_e, strict=True)

    # 3. Non-ASCII whitespace (`\xa0`), control char (`\x14`), fullwidth tilde (`〜`)
    fixed_u, f_u = fix_abc("\x14\u301cB3 dBd|\xa0e3 e2d|", is_body_only=True)
    assert [f.code for f in f_u] == [
        "non-ascii-whitespace",
        "fullwidth-tilde",
        "non-ascii-whitespace",
    ]
    assert fixed_u == "~B3 dBd| e3 e2d|"
    assert parse_body(fixed_u, strict=True)

    # 4. Mid-line unbracketed meter/unit field (`|M:4/4`, `|L:1/8`)
    fixed_m, f_m = fix_abc("G2 A2|M:4/4\nB2 c2|L:1/16\nd4|", is_body_only=True)
    assert [f.code for f in f_m] == ["midline-unbracketed-field", "midline-unbracketed-field"]
    assert fixed_m == "G2 A2|[M:4/4]\nB2 c2|[L:1/16]\nd4|"
    assert parse_body(fixed_m, strict=True)

    # 5. Deprecated `!` line break: stripped at EOL, newline mid-line, `$` when `w:` attached
    fixed_lb_eol, f_lb = fix_abc("G2 A2 !\nB2 c2 |", is_body_only=True)
    assert [f.code for f in f_lb] == ["deprecated-line-break"]
    assert fixed_lb_eol == "G2 A2\nB2 c2 |"

    fixed_lb_mid, _ = fix_abc("G2 A2 ! B2 c2 |", is_body_only=True)
    assert fixed_lb_mid == "G2 A2\nB2 c2 |"

    fixed_lb_lyr, _ = fix_abc("G2 A2 ! B2 c2 |\nw: one two three four\n", is_body_only=True)
    assert fixed_lb_lyr == "G2 A2 $ B2 c2 |\nw: one two three four\n"


def test_lint_triplets_safe_vs_unsafe() -> None:
    # Safe: `3(e/f/g)` -> `(3e/f/g`
    fixed1, f1 = fix_abc("A2 3(e/f/g)|", is_body_only=True)
    assert [f.code for f in f1] == ["triplet-syntax"]
    assert fixed1 == "A2 (3e/f/g|"
    assert parse_body(fixed1, strict=True)

    # Safe: `(3BAG)` (spurious closing paren with slur_depth == 0) -> `(3BAG`
    fixed2, f2 = fix_abc("G2 (3BAG) A2 |", is_body_only=True)
    assert [f.code for f in f2] == ["triplet-syntax"]
    assert fixed2 == "G2 (3BAG A2 |"

    # Defensive: `3(ABC)` must NOT poison `slur_depth` and hide a later `(3DEF)`
    fixed_both, f_both = fix_abc("G2 3(ABC) (3DEF) |", is_body_only=True)
    assert [f.code for f in f_both] == ["triplet-syntax", "triplet-syntax"]
    assert fixed_both == "G2 (3ABC (3DEF |"
    assert parse_body(fixed_both, strict=True)

    # Defensive: real slur enclosing a triplet `((3BAG)` must NOT strip the legitimate closing `)`
    real_slur, f_slur = fix_abc("((3BAG) A2 |", is_body_only=True)
    assert f_slur == []
    assert real_slur == "((3BAG) A2 |"

    # Unsafe: `3BAG` -> only fixed when `unsafe=True`
    safe_out, f3 = fix_abc("G2 3BAG |", is_body_only=True, unsafe=False)
    assert [f.code for f in f3] == ["triplet-syntax"]
    assert safe_out == "G2 3BAG |"
    unsafe_out, _ = fix_abc("G2 3BAG |", is_body_only=True, unsafe=True)
    assert unsafe_out == "G2 (3BAG |"


def test_lint_incomplete_deco_informal_deco_prose_cross_bar_and_headers() -> None:
    # Incomplete decoration (`turn!e3`): report-only by default, `!turn!e3` with unsafe=True
    safe_d, fd = fix_abc("G2 turn!e3 |", is_body_only=True, unsafe=False)
    assert any(f.code == "incomplete-decoration" for f in fd)
    assert safe_d == "G2 turn!e3 |"
    unsafe_d, _ = fix_abc("G2 turn!e3 |", is_body_only=True, unsafe=True)
    assert unsafe_d == "G2 !turn!e3 |"

    # Informal decoration (`R` without `U:`, silenced when `U:R=!roll!` declared)
    doc_r = parse_tune("X:1\nT:Roll\nK:G\nRE/E/E G2 |\n")
    assert [f.code for f in lint_tune(doc_r)] == ["informal-decoration"]
    doc_u = parse_tune("X:1\nT:Roll\nU:R=!roll!\nK:G\nRE/E/E G2 |\n")
    assert lint_tune(doc_u) == []

    # Stray prose line (and defensive checks against false positives on `*` ornaments, `U`/`V`
    # bowings, and `turn!` incomplete decorations)
    prose = parse_body("The second time play ending |\n", strict=False)
    assert any(f.code == "stray-prose" for f in lint_body(prose))
    for non_prose in (
        "|:A2 A*G A2 B*d|e>dB*d e2 d>B|G2 B*A B2 G>B|d>ed*B e2 d>B|",
        "[2 U(3aa(A a)(g fe)dV(c|d) fBA GBe(d cA)ED CEAc|dfBg VaUAVA2||",
        "G2 turn!e3 |",
    ):
        assert not any(
            f.code == "stray-prose" for f in lint_body(parse_body(non_prose, strict=False))
        )

    # Cross-bar tuplet (default on, suppressible via `ignore`)
    xbar = parse_body("(3AB | C D |")
    assert [f.code for f in lint_body(xbar)] == ["cross-bar-tuplet"]
    assert lint_body(xbar, ignore={"cross-bar-tuplet"}) == []

    # Header missing required & duplicate single-value fields, plus disallowed header/inline fields
    bad_hdr = parse_tune("M:4/4\nM:6/8\nw: not allowed in header\nK:G\nG2 [T:Nope] |\n")
    hdr_codes = [f.code for f in lint_tune(bad_hdr)]
    assert "header-duplicate-field" in hdr_codes
    assert "invalid-header-field" in hdr_codes
    assert "invalid-inline-field" in hdr_codes
    assert hdr_codes.count("header-missing-required") == 2  # X: and T:


def test_apply_fixes_skips_overlapping_edits() -> None:
    from pyabc2.parse import LintFinding

    f1 = LintFinding("warning", "a", "first", edits=(TextEdit(Span(1, 4), "XXX"),))
    f2 = LintFinding("warning", "b", "overlap", edits=(TextEdit(Span(2, 5), "YYY"),))
    f3 = LintFinding("warning", "c", "oob", edits=(TextEdit(Span(0, 99), "Z"),))
    assert apply_fixes("abcdef", [f2, f1, f3]) == "aXXXef"


def test_format_all_node_types_comments_and_reflow_edges() -> None:
    # Header with blank line & comment; body with rests, slurs, dotted slur, tuplets, backtick,
    # spacers, inline line break preserve, EOL comment, lyric comment, body comment & info field
    abc = (
        "X:1\n\n% header comment\nT:All\nK:G\n"
        "% body comment\n"
        "L:1/8\n"
        "(AB) .(cd) (3efg z2 y y2 A`B ! | % eol\n"
        "w: la la % lyric comment\n"
    )
    doc = parse_tune(abc)
    formatted = format_tune(doc, FormatConfig(inline_line_break="preserve"))
    assert "% header comment" in formatted
    assert "% body comment" in formatted
    assert "(AB) .(cd) (3efg z2 y y2 A`B ! | % eol" in formatted
    assert "w: la la % lyric comment" in formatted

    # Tolerant unparsed node preserved by formatter, and header-only / body-only format_tune
    assert format_body(parse_body("G2 @@@ A2 |", strict=False)) == "G2 @@@ A2 |"
    assert format_tune(parse_tune("X:1\nT:Hdr Only\nK:G\n")) == "X: 1\nT: Hdr Only\nK: G"

    # Continuation + bars_per_line reflow, plus trailing unbarred notes & variant-ending chunk split
    reflowed = format_body(
        parse_body("A2 | B2 \\\nC2 | D2 [1 E2 | F2"),
        FormatConfig(strip_continuations=True, bars_per_line=2),
    )
    assert "A2 | B2 C2 |" in reflowed
    assert reflowed.endswith("F2")

    # Bar-spacing normalization around variant endings (`| [1` -> `|[1`, `|[1A` -> `|[1 A`)
    # and continuation before a comment line
    assert format_body(parse_body("| [1A2 |")) == "|[1 A2 |"
    assert format_body(parse_body("A2 \\\n% c\nB2 |\n")) == "A2 \\\n% c\nB2 |"


def test_fix_abc_full_tune_and_lint_body_edges() -> None:
    # Default full-tune mode (`is_body_only=False`)
    fixed, findings = fix_abc("X:1\nT:Test\nK:G\nG2|M:4/4 A2|L:1/8 B2 |\n")
    assert any(f.code == "midline-unbracketed-field" for f in findings)
    assert fixed == "X:1\nT:Test\nK:G\nG2|[M:4/4] A2|[L:1/8] B2 |\n"

    # In-body `U:` declaration silences informal decoration; in-body `P:` resets open tuplet;
    # invalid mid-line `M:`/`L:` and non-M/L `:...` are not flagged as unbracketed inline fields
    body = parse_body(
        "U:R=!roll!\n(3AB\nP:B\nR G2|M:0/4 A2|L:0/8 B2|L: C2|T:4/4 D2 |\n", strict=False
    )
    codes = [f.code for f in lint_body(body)]
    assert "informal-decoration" not in codes
    assert "cross-bar-tuplet" not in codes
    assert "midline-unbracketed-field" not in codes

    # Stray multi-letter UnparsedNode, consecutive NBSP / fullwidth tildes, and mixed unparsed chars
    assert any(f.code == "stray-prose" for f in lint_body(parse_body("G2 éé |", strict=False)))
    mixed_fixed, mixed_findings = fix_abc("G2\xa0\xa0A2〜〜B2\xa0@C2 |", is_body_only=True)
    mixed_codes = [f.code for f in mixed_findings]
    assert "non-ascii-whitespace" in mixed_codes
    assert "fullwidth-tilde" in mixed_codes
    assert mixed_fixed == "G2  A2~~B2 @C2 |"
