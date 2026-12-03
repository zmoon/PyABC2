"""
Data-driven ABC linter and surgical span-based autofixer for ``pyabc2.parse``.

Operates on parsed ASTs (typically parsed with ``strict=False``) and emits
:class:`LintFinding` items with optional :class:`TextEdit` patches targeting exact
source :class:`~pyabc2.parse.ast.Span` offsets (Ruff-like safe vs. unsafe fixes).
"""

from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from typing import Literal

from .ast import (
    BarLineNode,
    BeamBreakNode,
    BodyItem,
    ChordNode,
    DecorationNode,
    InfoFieldNode,
    InlineFieldNode,
    LineBreakNode,
    MusicLine,
    NoteNode,
    RestNode,
    SlurEndNode,
    SlurStartNode,
    Span,
    TuneBody,
    TuneDocument,
    TupletNode,
    UnparsedNode,
    VariantEndingNode,
)
from .fields import TUNE_HEADER_FIELD_KEYS, TUNE_INLINE_FIELD_KEYS
from .measures import parse_meter, parse_unit_duration
from .parser import parse_body, parse_tune
from .tokens import _RE_ENDING_SPEC
from .validate import _RE_USER_DEF, _collect_declared_decorations, _line_has_aligned_lyrics

__all__ = (
    "LintFinding",
    "TextEdit",
    "apply_fixes",
    "fix_abc",
    "lint_body",
    "lint_tune",
)

_SINGLE_VALUE_HEADER_KEYS = frozenset({"X", "M", "L", "K"})
_REQUIRED_HEADER_KEYS = ("X", "T", "K")

# Common informal trad shorthands seen without `U:` declarations on The Session.
_INFORMAL_TRAD_DECOS: dict[str, tuple[str, str | None]] = {
    "R": ("informal roll shorthand", "!roll!"),
    "h": ("informal harmonic / hammer-on shorthand", None),
    "s": ("informal slide shorthand", None),
}

# Standard ABC v2.1 delimited decoration names for recognizing missing opening `!` (e.g. `turn!`).
_KNOWN_DECO_NAMES = frozenset(
    {
        "accent",
        "arpeggio",
        "breath",
        "coda",
        "crescendo",
        "dacapo",
        "dalsegno",
        "diminuendo",
        "downbow",
        "emphasis",
        "f",
        "fermata",
        "ff",
        "fff",
        "fine",
        "invertedfermata",
        "invertedturn",
        "lowermordent",
        "mf",
        "mordent",
        "mp",
        "open",
        "p",
        "pp",
        "ppp",
        "pralltriller",
        "roll",
        "segno",
        "slide",
        "snap",
        "staccato",
        "tenuto",
        "trill",
        "turn",
        "upbow",
        "uppermordent",
    }
)


@dataclass(frozen=True, slots=True)
class TextEdit:
    """Replace ``source[span.start:span.end]`` with ``replacement``."""

    span: Span
    replacement: str


@dataclass(frozen=True, slots=True)
class LintFinding:
    """A lint diagnostic with zero or more surgical source :class:`TextEdit` patches."""

    severity: Literal["error", "warning", "info"]
    code: str
    message: str
    span: Span | None = None
    edits: tuple[TextEdit, ...] = ()
    safe_fix: bool = True


# === Helpers ===


def _is_bare_letter_token(item: BodyItem) -> str | None:
    """Return the single letter if ``item`` is a bare note or shorthand/user decoration letter."""
    if (
        isinstance(item, NoteNode)
        and item.accidental is None
        and not item.octave_marks
        and item.duration is None
        and not item.tied
    ):
        return item.letter
    if isinstance(item, DecorationNode) and item.kind != "delimited" and item.symbol.isalpha():
        return item.symbol
    return None


def _is_non_ascii_ws_or_ctrl_char(ch: str) -> bool:
    return (
        (ord(ch) < 32 and ch not in "\t\r\n")
        or (ch.isspace() and ord(ch) >= 128)
        or ch in "\u200b\ufeff"
    )


def _is_fullwidth_tilde_char(ch: str) -> bool:
    return ch in ("\u301c", "\uff5e")


def _find_n_rhythmic_notes(items: Sequence[BodyItem], start_idx: int, count: int) -> int | None:
    """Return index right after ``count`` notes/chords starting at ``start_idx``, or None."""
    found = 0
    j = start_idx
    n = len(items)
    while j < n and found < count:
        it = items[j]
        if isinstance(it, (NoteNode, ChordNode)):
            found += 1
            j += 1
        elif isinstance(it, (BeamBreakNode, DecorationNode)):
            j += 1
        else:
            return None
    return j if found == count else None


def _is_valid_inline_meter_or_unit(key: str, raw_after_colon: str) -> bool:
    val = raw_after_colon.strip()
    if not val:
        return False
    try:
        if key == "M":
            parse_meter(val)
            return True
        if key == "L":
            parse_unit_duration(val)
            return True
    except ValueError:
        return False
    return False


def _line_has_stray_prose(
    items: Sequence[BodyItem],
    declared: set[str],
    incomplete_deco_indices: set[int],
) -> bool:
    """Return True if a music line contains English-like prose words (not isolated typos)."""
    n = len(items)
    i = 0
    while i < n:
        it = items[i]
        if i in incomplete_deco_indices:
            i += 1
            continue
        if isinstance(it, UnparsedNode) and len(it.raw) >= 2 and it.raw.isalpha():
            return True

        # Check contiguous runs of bare letter tokens (`NoteNode` / shorthand/user `DecorationNode`).
        letter = _is_bare_letter_token(it)
        if letter is not None:
            j = i
            lower_undeclared = 0
            total_letters = 0
            expected_start = it.span.start
            while j < n and j not in incomplete_deco_indices:
                ch = _is_bare_letter_token(items[j])
                if ch is None or items[j].span.start != expected_start:
                    break
                cur_it = items[j]
                if (
                    isinstance(cur_it, DecorationNode)
                    and cur_it.kind == "user_defined"
                    and cur_it.symbol not in declared
                    and cur_it.symbol.islower()
                ):
                    lower_undeclared += 1
                total_letters += 1
                expected_start = cur_it.span.end
                j += 1
            if total_letters >= 3 and lower_undeclared >= 2:
                return True
            i = j
            continue

        i += 1
    return False


# === Body lint rules ===


def lint_body(
    body: TuneBody,
    *,
    ignore: Collection[str] = (),
    declared_decorations: set[str] | None = None,
) -> list[LintFinding]:
    """Run data-driven lint checks on a :class:`~pyabc2.parse.ast.TuneBody` AST."""
    ignored = set(ignore)
    findings: list[LintFinding] = []
    declared = set(declared_decorations or ())
    warned_informal: set[str] = set()

    def _emit(finding: LintFinding) -> None:
        if finding.code not in ignored:
            findings.append(finding)

    # Cross-line state for tuplet-across-bar and slur depth (for `(3ABC)` detection).
    tuplet_remaining = 0
    tuplet_span: Span | None = None
    slur_depth = 0

    body_lines = body.lines
    for line_idx, line in enumerate(body_lines):
        if isinstance(line, InfoFieldNode):
            if line.key == "U":
                m = _RE_USER_DEF.match(line.value)
                if m is not None:
                    declared.add(m.group(1))
            elif line.key == "P":
                tuplet_remaining = 0
                tuplet_span = None
            continue

        if not isinstance(line, MusicLine):
            continue

        has_aligned_lyrics = _line_has_aligned_lyrics(body_lines, line_idx)

        items = line.items
        n = len(items)
        consumed_indices: set[int] = set()
        incomplete_deco_indices: set[int] = set()

        for i, item in enumerate(items):
            # Track cross-bar tuplets.
            if isinstance(item, TupletNode):
                tuplet_remaining = item.r if item.r is not None else item.p
                tuplet_span = item.span
                # Check `(3ABC)` — 3-note tuplet immediately followed by unmatched `)`.
                if slur_depth == 0 and item.p == 3 and item.r is None:
                    after = _find_n_rhythmic_notes(items, i + 1, 3)
                    if after is not None and after < n and isinstance(items[after], SlurEndNode):
                        end_paren = items[after]
                        consumed_indices.add(after)
                        _emit(
                            LintFinding(
                                severity="warning",
                                code="triplet-syntax",
                                message="spurious closing ')' after '(3' triplet (remove ')')",
                                span=Span(item.span.start, end_paren.span.end),
                                edits=(TextEdit(end_paren.span, ""),),
                                safe_fix=True,
                            )
                        )
            elif isinstance(item, (NoteNode, RestNode, ChordNode)):
                if tuplet_remaining > 0:
                    tuplet_remaining -= 1
                    if tuplet_remaining == 0:
                        tuplet_span = None
            elif isinstance(item, BarLineNode):
                if tuplet_remaining > 0 and tuplet_span is not None:
                    _emit(
                        LintFinding(
                            severity="warning",
                            code="cross-bar-tuplet",
                            message="tuplet crosses a bar line (likely missing a note in the tuplet)",
                            span=tuplet_span,
                        )
                    )
                    tuplet_remaining = 0
                    tuplet_span = None
            elif isinstance(item, SlurStartNode):
                if i not in consumed_indices:
                    slur_depth += 1
            elif isinstance(item, SlurEndNode):
                if i not in consumed_indices and slur_depth > 0:
                    slur_depth -= 1

            # 0. Disallowed inline info field (e.g. `[T:Title]`, `[X:1]`, `[C:Composer]`).
            if isinstance(item, InlineFieldNode) and item.key not in TUNE_INLINE_FIELD_KEYS:
                _emit(
                    LintFinding(
                        severity="warning",
                        code="invalid-inline-field",
                        message=f"info field '[{item.key}:...]' is not allowed inline per ABC v2.1 §3.0",
                        span=item.span,
                    )
                )
                continue

            # 1. Deprecated `!` line break.
            if isinstance(item, LineBreakNode) and item.symbol == "!":
                prev_it = items[i - 1] if i > 0 else None
                next_it = items[i + 1] if i + 1 < n else None
                at_eol = all(isinstance(it, BeamBreakNode) for it in items[i + 1 :])
                if has_aligned_lyrics:
                    edit = TextEdit(item.span, "$")
                elif at_eol:
                    # Redundant `!` at end of line: remove `!` and any immediately preceding space.
                    del_start = (
                        prev_it.span.start
                        if isinstance(prev_it, BeamBreakNode)
                        else item.span.start
                    )
                    edit = TextEdit(Span(del_start, item.span.end), "")
                else:
                    # Mid-line `!`: replace with a real newline (trimming surrounding spaces).
                    del_start = (
                        prev_it.span.start
                        if isinstance(prev_it, BeamBreakNode)
                        else item.span.start
                    )
                    del_end = (
                        next_it.span.end if isinstance(next_it, BeamBreakNode) else item.span.end
                    )
                    edit = TextEdit(Span(del_start, del_end), "\n")
                _emit(
                    LintFinding(
                        severity="info",
                        code="deprecated-line-break",
                        message="deprecated '!' line break (prefer a newline or ABC v2.1 '$')",
                        span=item.span,
                        edits=(edit,),
                        safe_fix=True,
                    )
                )
                continue

            # 2. Informal trad decoration shorthands (`R`, `h`, `s`) without `U:`.
            if (
                isinstance(item, DecorationNode)
                and item.kind == "user_defined"
                and item.symbol not in declared
            ):
                if item.symbol in _INFORMAL_TRAD_DECOS and item.symbol not in warned_informal:
                    warned_informal.add(item.symbol)
                    desc, target = _INFORMAL_TRAD_DECOS[item.symbol]
                    hint = f" (declare 'U:{item.symbol}={target}' or use '~')" if target else ""
                    _emit(
                        LintFinding(
                            severity="info",
                            code="informal-decoration",
                            message=f"{desc} {item.symbol!r} used without 'U:' declaration{hint}",
                            span=item.span,
                        )
                    )
                continue

            if not isinstance(item, UnparsedNode):
                continue

            raw = item.raw
            prev_it = items[i - 1] if i > 0 else None
            prev2_it = items[i - 2] if i > 1 else None

            # 3. Space before tie: `Adef -|` -> `Adef-|`.
            if (
                raw == "-"
                and isinstance(prev_it, BeamBreakNode)
                and isinstance(prev2_it, (NoteNode, ChordNode))
            ):
                _emit(
                    LintFinding(
                        severity="warning",
                        code="space-before-tie",
                        message="whitespace before tie '-' is invalid in ABC v2.1 §4.11",
                        span=Span(prev_it.span.start, item.span.end),
                        edits=(TextEdit(prev_it.span, ""),),
                        safe_fix=True,
                    )
                )
                continue

            # 4. Space before comma in variant ending list: `|1 ,3` -> `|1,3`.
            if (
                raw.startswith(",")
                and _RE_ENDING_SPEC.fullmatch(raw[1:]) is not None
                and isinstance(prev_it, BeamBreakNode)
                and isinstance(prev2_it, VariantEndingNode)
                and prev2_it.label is None
            ):
                _emit(
                    LintFinding(
                        severity="warning",
                        code="space-in-ending-list",
                        message="whitespace inside variant ending list (remove space before ',')",
                        span=Span(prev2_it.span.start, item.span.end),
                        edits=(TextEdit(prev_it.span, ""),),
                        safe_fix=True,
                    )
                )
                continue

            # 5 & 6. Non-ASCII whitespace (NBSP `\xa0`), control chars (`\x14`), and fullwidth tilde
            # (`〜`/`～`) — scan char-by-char in case `_merge_unparsed_items` merged adjacent ones.
            if any(_is_non_ascii_ws_or_ctrl_char(ch) or _is_fullwidth_tilde_char(ch) for ch in raw):
                pos = 0
                all_handled = True
                while pos < len(raw):
                    ch = raw[pos]
                    if _is_non_ascii_ws_or_ctrl_char(ch):
                        end = pos + 1
                        while end < len(raw) and _is_non_ascii_ws_or_ctrl_char(raw[end]):
                            end += 1
                        sub = raw[pos:end]
                        sub_span = Span(item.span.start + pos, item.span.start + end)
                        replacement = "".join(
                            " " if (c.isspace() and ord(c) >= 128) else "" for c in sub
                        )
                        _emit(
                            LintFinding(
                                severity="warning",
                                code="non-ascii-whitespace",
                                message=f"non-ASCII whitespace or control character {sub!r}",
                                span=sub_span,
                                edits=(TextEdit(sub_span, replacement),),
                                safe_fix=True,
                            )
                        )
                        pos = end
                    elif _is_fullwidth_tilde_char(ch):
                        end = pos + 1
                        while end < len(raw) and _is_fullwidth_tilde_char(raw[end]):
                            end += 1
                        sub = raw[pos:end]
                        sub_span = Span(item.span.start + pos, item.span.start + end)
                        _emit(
                            LintFinding(
                                severity="warning",
                                code="fullwidth-tilde",
                                message=f"fullwidth tilde {sub!r} used instead of ASCII '~'",
                                span=sub_span,
                                edits=(TextEdit(sub_span, "~" * len(sub)),),
                                safe_fix=True,
                            )
                        )
                        pos = end
                    else:
                        all_handled = False
                        pos += 1
                if all_handled:
                    continue

            # 7. Mid-line unbracketed field: `|M:4/4` or `|L:1/8` -> `|[M:4/4]`.
            if (
                raw.startswith(":")
                and isinstance(prev_it, DecorationNode)
                and prev_it.span.end == item.span.start
                and _is_valid_inline_meter_or_unit(prev_it.symbol, raw[1:])
            ):
                full_span = Span(prev_it.span.start, item.span.end)
                fixed = f"[{prev_it.symbol}{raw}]"
                _emit(
                    LintFinding(
                        severity="warning",
                        code="midline-unbracketed-field",
                        message=f"inline field '{prev_it.symbol}{raw}' must be wrapped in brackets '{fixed}'",
                        span=full_span,
                        edits=(TextEdit(full_span, fixed),),
                        safe_fix=True,
                    )
                )
                continue

            # 8. Triplet mistakes: `3(ABC)` (safe fix) and `3ABC` (unsafe fix).
            if raw == "3":
                nxt = items[i + 1] if i + 1 < n else None
                if (
                    isinstance(nxt, SlurStartNode)
                    and not nxt.dotted
                    and item.span.end == nxt.span.start
                ):
                    after = _find_n_rhythmic_notes(items, i + 2, 3)
                    if after is not None and after < n and isinstance(items[after], SlurEndNode):
                        end_paren = items[after]
                        consumed_indices.add(i + 1)
                        consumed_indices.add(after)
                        _emit(
                            LintFinding(
                                severity="warning",
                                code="triplet-syntax",
                                message="malformed triplet '3(...)' (should be '(3...')",
                                span=Span(item.span.start, end_paren.span.end),
                                edits=(
                                    TextEdit(Span(item.span.start, nxt.span.end), "(3"),
                                    TextEdit(end_paren.span, ""),
                                ),
                                safe_fix=True,
                            )
                        )
                        continue
                if isinstance(nxt, NoteNode) and item.span.end == nxt.span.start:
                    after = _find_n_rhythmic_notes(items, i + 1, 3)
                    if after is not None:
                        _emit(
                            LintFinding(
                                severity="warning",
                                code="triplet-syntax",
                                message="possible triplet '3...' missing opening '(' (should be '(3...')",
                                span=Span(item.span.start, items[after - 1].span.end),
                                edits=(TextEdit(item.span, "(3"),),
                                safe_fix=False,
                            )
                        )
                        continue

            # 9. Incomplete delimited decoration: `turn!e3` -> missing opening `!`.
            if raw == "!":
                word_chars: list[str] = []
                k = i - 1
                expected_end = item.span.start
                while k >= 0:
                    letter = _is_bare_letter_token(items[k])
                    if letter is None or items[k].span.end != expected_end:
                        break
                    word_chars.append(letter)
                    expected_end = items[k].span.start
                    k -= 1
                if len(word_chars) >= 2:
                    word = "".join(reversed(word_chars))
                    word_span = Span(expected_end, item.span.end)
                    is_known = word.lower() in _KNOWN_DECO_NAMES
                    edits = (TextEdit(Span(expected_end, expected_end), "!"),) if is_known else ()
                    incomplete_deco_indices.update(range(k + 1, i + 1))
                    _emit(
                        LintFinding(
                            severity="warning",
                            code="incomplete-decoration",
                            message=f"possible unclosed decoration '{word}!' missing opening '!'",
                            span=word_span,
                            edits=edits,
                            safe_fix=False,
                        )
                    )
                    continue

        # 10. Stray prose typed into a music line (e.g. `The second time...`).
        if _line_has_stray_prose(items, declared, incomplete_deco_indices):
            _emit(
                LintFinding(
                    severity="warning",
                    code="stray-prose",
                    message="music line appears to contain stray prose text (prefix comments with '%')",
                    span=line.span,
                )
            )

    return findings


def lint_tune(
    doc: TuneDocument,
    *,
    ignore: Collection[str] = (),
) -> list[LintFinding]:
    """Run header and body lint checks on a complete :class:`~pyabc2.parse.ast.TuneDocument`."""
    ignored = set(ignore)
    findings: list[LintFinding] = []

    def _emit(finding: LintFinding) -> None:
        if finding.code not in ignored:
            findings.append(finding)

    seen_counts: dict[str, int] = {}
    for field in doc.header.fields:
        if field.key != "+" and field.key not in TUNE_HEADER_FIELD_KEYS:
            _emit(
                LintFinding(
                    severity="warning",
                    code="invalid-header-field",
                    message=f"info field '{field.key}:' is not allowed in the tune header per ABC v2.1 §3.0",
                    span=field.span,
                )
            )
        seen_counts[field.key] = seen_counts.get(field.key, 0) + 1
        if field.key in _SINGLE_VALUE_HEADER_KEYS and seen_counts[field.key] > 1:
            _emit(
                LintFinding(
                    severity="warning",
                    code="header-duplicate-field",
                    message=f"duplicate single-value header field '{field.key}:'",
                    span=field.span,
                )
            )

    for req_key in _REQUIRED_HEADER_KEYS:
        if req_key not in seen_counts:
            _emit(
                LintFinding(
                    severity="warning",
                    code="header-missing-required",
                    message=f"tune header is missing required '{req_key}:' field",
                    span=doc.header.span,
                )
            )

    declared = _collect_declared_decorations(doc.header.fields)
    findings.extend(lint_body(doc.body, ignore=ignored, declared_decorations=declared))
    return findings


# === Autofix engine ===


def apply_fixes(
    source: str,
    findings: Sequence[LintFinding],
    *,
    unsafe: bool = False,
) -> str:
    """Apply non-overlapping :class:`TextEdit` patches from ``findings`` to ``source``.

    By default only ``safe_fix=True`` edits are applied (pass ``unsafe=True`` to also apply
    heuristic/opt-in fixes). Overlapping edits are skipped deterministically.
    """
    raw_edits: list[TextEdit] = []
    for f in findings:
        if f.edits and (unsafe or f.safe_fix):
            raw_edits.extend(f.edits)

    if not raw_edits:
        return source

    raw_edits.sort(key=lambda e: (e.span.start, e.span.end))

    accepted: list[TextEdit] = []
    last_end = -1
    for ed in raw_edits:
        if ed.span.start < 0 or ed.span.end > len(source) or ed.span.start > ed.span.end:
            continue
        if ed.span.start < last_end:
            continue
        accepted.append(ed)
        last_end = ed.span.end

    parts: list[str] = []
    cursor = 0
    for ed in accepted:
        parts.append(source[cursor : ed.span.start])
        parts.append(ed.replacement)
        cursor = ed.span.end
    parts.append(source[cursor:])
    return "".join(parts)


def fix_abc(
    source: str,
    *,
    is_body_only: bool = False,
    ignore: Collection[str] = (),
    unsafe: bool = False,
) -> tuple[str, list[LintFinding]]:
    """Parse ``source`` tolerantly, run the linter, and return ``(fixed_source, findings)``."""
    if is_body_only:
        body = parse_body(source, strict=False)
        findings = lint_body(body, ignore=ignore)
    else:
        doc = parse_tune(source, strict=False)
        findings = lint_tune(doc, ignore=ignore)
    return apply_fixes(source, findings, unsafe=unsafe), findings
