"""
AST-to-ABC formatter and reflow pass for ``pyabc2.parse``.

Serializes :class:`~pyabc2.parse.ast.TuneHeader`, :class:`~pyabc2.parse.ast.TuneBody`,
and :class:`~pyabc2.parse.ast.TuneDocument` back to ABC text with opinionated default
formatting (:class:`FormatConfig`) or opt-in lossless round-tripping
(:meth:`FormatConfig.preserve`).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Literal, assert_never

from ..pitch import pitch_class_value
from .ast import (
    BacktickNode,
    BarLineNode,
    BeamBreakNode,
    BlankLine,
    BodyItem,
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
    MusicLine,
    NoteNode,
    RestNode,
    SlurEndNode,
    SlurStartNode,
    SpacerNode,
    TuneBody,
    TuneDocument,
    TuneHeader,
    TupletNode,
    UnparsedNode,
    VariantEndingNode,
    VoiceOverlayNode,
)
from .measures import _format_duration_fraction, _octave_from_abc_parts, _pick_chord_item
from .validate import _line_has_aligned_lyrics

__all__ = (
    "FormatConfig",
    "format_body",
    "format_header",
    "format_tune",
)

_SECTION_CLOSE_BARS = frozenset({":|", ":||", ":|]", "::|", "::", ":|:", ":||:", "||", "|]"})
_ACC_SEMIS: dict[str, int] = {"^": 1, "^^": 2, "_": -1, "__": -2, "=": 0}


@dataclass(frozen=True, slots=True)
class FormatConfig:
    """Formatting options for :func:`format_tune`, :func:`format_body`, and :func:`format_header`.

    Default values apply clean, opinionated whitespace and ABC v2.1 line-break formatting
    while preserving musical line breaks. Use :meth:`preserve` for lossless round-tripping.

    Parameters
    ----------
    header_spacing
        Spacing after the colon in header/inline fields: ``'single'`` (default), ``'none'``,
        or ``'preserve'``.
    bar_spacing
        Spacing around bar lines: ``'around'`` (default), ``'none'``, or ``'preserve'``.
    bars_per_line
        If set, reflow consecutive lyric-free music lines to this many measures per line.
    strip_continuations
        If ``True``, join lines connected by trailing ``\\`` continuations.
    inline_line_break
        How to format inline line-break tokens (``!`` or ``$``) already present in the music body:
        ``'newline'`` (default, split onto a new line), ``'dollar'`` (normalize to ``$``),
        ``'preserve'``, or ``'strip'``.
    strip_grace_notes
        If ``True``, remove grace notes (``{g}``).
    strip_decorations
        If ``True``, remove shorthand and delimited decorations (``~``, ``!roll!``, etc.).
    strip_chord_symbols
        If ``True``, remove quoted chord symbols / annotations (``"G"``).
    flatten_chords
        How to handle simultaneous chords (``[CEG]``): ``'keep'`` (default), ``'top'``,
        ``'first'``, or ``'bottom'``.
    exclude_parts
        Optional set of ``P:`` part labels to omit from the formatted body.
    """

    header_spacing: Literal["preserve", "single", "none"] = "single"
    bar_spacing: Literal["preserve", "around", "none"] = "around"
    bars_per_line: int | None = None
    strip_continuations: bool = False
    inline_line_break: Literal["preserve", "newline", "dollar", "strip"] = "newline"
    strip_grace_notes: bool = False
    strip_decorations: bool = False
    strip_chord_symbols: bool = False
    flatten_chords: Literal["keep", "top", "first", "bottom"] = "keep"
    exclude_parts: frozenset[str] | None = None

    @classmethod
    def preserve(cls) -> FormatConfig:
        """Return a lossless round-trip configuration that preserves original formatting."""
        return cls(
            header_spacing="preserve",
            bar_spacing="preserve",
            bars_per_line=None,
            strip_continuations=False,
            inline_line_break="preserve",
        )


# === Node serializers ===


def _format_comment(comment: CommentNode) -> str:
    prefix = "%%" if comment.is_pseudo else "%"
    return f"{prefix}{comment.text}"


def _format_duration(spec: DurationSpec | None) -> str:
    return spec.raw if spec is not None else ""


def _format_note(node: NoteNode) -> str:
    acc = node.accidental or ""
    dur = _format_duration(node.duration)
    tie = "-" if node.tied else ""
    return f"{acc}{node.letter}{node.octave_marks}{dur}{tie}"


def _note_pitch_key(node: NoteNode) -> int:
    octv = _octave_from_abc_parts(node.letter, node.octave_marks)
    semis = _ACC_SEMIS.get(node.accidental or "", 0)
    return pitch_class_value(node.letter.upper()) + 12 * octv + semis


def _format_decoration(node: DecorationNode) -> str:
    if node.kind == "delimited":
        return f"{node.delimiter}{node.symbol}{node.delimiter}"
    return node.symbol


def _format_chord(node: ChordNode, cfg: FormatConfig) -> str:
    if cfg.flatten_chords != "keep":
        notes = node.notes
        chosen = _pick_chord_item(notes, cfg.flatten_chords, _note_pitch_key)

        # ABC v2.1 §4.11: chord rhythmic duration is that of its first note times chord suffix.
        base_dur = notes[0].duration
        if node.duration is not None and base_dur is not None:
            dur_str = _format_duration_fraction(
                base_dur.to_fraction() * node.duration.to_fraction()
            )
        elif node.duration is not None:
            dur_str = node.duration.raw
        else:
            dur_str = _format_duration(base_dur)

        decos = (
            ""
            if cfg.strip_decorations
            else "".join(_format_decoration(d) for d in node.decorations)
        )
        acc = chosen.accidental or ""
        tie = "-" if (node.tied or chosen.tied) else ""
        return f"{decos}{acc}{chosen.letter}{chosen.octave_marks}{dur_str}{tie}"

    parts: list[str] = []
    for sub in node.items:
        if isinstance(sub, DecorationNode):
            if not cfg.strip_decorations:
                parts.append(_format_decoration(sub))
        else:
            parts.append(_format_note(sub))
    dur = _format_duration(node.duration)
    tie = "-" if node.tied else ""
    return f"[{''.join(parts)}]{dur}{tie}"


def _field_spacing(original: str, value: str, cfg: FormatConfig) -> str:
    match cfg.header_spacing:
        case "preserve":
            return original
        case "single":
            return " " if value else ""
        case "none":
            return ""
        case _:
            assert_never(cfg.header_spacing)


def _format_info_field(node: InfoFieldNode, cfg: FormatConfig) -> str:
    spacing = _field_spacing(node.spacing, node.value, cfg)
    base = f"{node.key}:{spacing}{node.value}"
    if node.comment is not None:
        sep = " " if base and not base.endswith((" ", "\t")) else ""
        return f"{base}{sep}{_format_comment(node.comment)}"
    return base


def _format_inline_field(node: InlineFieldNode, cfg: FormatConfig) -> str:
    spacing = _field_spacing(node.spacing, node.value, cfg)
    return f"[{node.key}:{spacing}{node.value}]"


def _format_item(item: BodyItem, cfg: FormatConfig) -> str | None:
    match item:
        case NoteNode():
            return _format_note(item)
        case RestNode():
            return f"{item.kind}{_format_duration(item.duration)}"
        case BarLineNode():
            return item.symbol
        case VariantEndingNode():
            return f"[{item.raw}" if item.bracketed else item.raw
        case BeamBreakNode():
            return item.raw if cfg.bar_spacing == "preserve" else " "
        case ChordNode():
            return _format_chord(item, cfg)
        case GraceNotesNode():
            if cfg.strip_grace_notes:
                return None
            slash = "/" if item.acciaccatura else ""
            inner = "".join(_format_note(n) for n in item.notes)
            return "{" + slash + inner + "}"
        case DecorationNode():
            if cfg.strip_decorations:
                return None
            return _format_decoration(item)
        case ChordSymbolNode():
            if cfg.strip_chord_symbols:
                return None
            escaped = item.text.replace('"', '\\"')
            return f'"{escaped}"'
        case SlurStartNode():
            return ".(" if item.dotted else "("
        case SlurEndNode():
            return ")"
        case TupletNode():
            return item.raw
        case BrokenRhythmNode():
            return item.symbol
        case InlineFieldNode():
            return _format_inline_field(item, cfg)
        case BacktickNode():
            return "`"
        case SpacerNode():
            return f"y{item.width}" if item.width is not None else "y"
        case LineBreakNode():
            match cfg.inline_line_break:
                case "preserve":
                    return item.symbol
                case "dollar":
                    return "$"
                case "newline":
                    return "\n"
                case "strip":
                    return None
                case _:
                    assert_never(cfg.inline_line_break)
        case VoiceOverlayNode():
            return "&"
        case UnparsedNode():
            return item.raw
        case _:
            assert_never(item)


def _normalize_items_spacing(items: Sequence[BodyItem], cfg: FormatConfig) -> list[BodyItem]:
    """Filter dropped items and normalize whitespace around bar lines and endings."""
    filtered: list[BodyItem] = []
    for it in items:
        if isinstance(it, GraceNotesNode) and cfg.strip_grace_notes:
            continue
        if isinstance(it, DecorationNode) and cfg.strip_decorations:
            continue
        if isinstance(it, ChordSymbolNode) and cfg.strip_chord_symbols:
            continue
        if isinstance(it, LineBreakNode) and cfg.inline_line_break == "strip":
            continue
        filtered.append(it)

    if cfg.bar_spacing == "preserve":
        return filtered

    # Collapse consecutive BeamBreakNodes and trim leading/trailing whitespace.
    compact: list[BodyItem] = []
    for it in filtered:
        if isinstance(it, BeamBreakNode):
            if not compact or isinstance(compact[-1], BeamBreakNode):
                continue
        compact.append(it)
    while compact and isinstance(compact[-1], BeamBreakNode):
        compact.pop()

    if cfg.bar_spacing == "none":
        # Remove BeamBreakNodes directly adjacent to BarLineNodes or VariantEndingNodes.
        out: list[BodyItem] = []
        n = len(compact)
        for idx, it in enumerate(compact):
            if isinstance(it, BeamBreakNode):
                prev_it = compact[idx - 1] if idx > 0 else None
                next_it = compact[idx + 1] if idx + 1 < n else None
                if isinstance(prev_it, (BarLineNode, VariantEndingNode)) or isinstance(
                    next_it, BarLineNode
                ):
                    continue
            out.append(it)
        return out

    # bar_spacing == "around": single space around bars, keeping `|1` / `:|2` / `|[1` glued to bar.
    out = []
    n = len(compact)
    for idx, it in enumerate(compact):
        if isinstance(it, BeamBreakNode):
            prev_it = compact[idx - 1] if idx > 0 else None
            next_it = compact[idx + 1] if idx + 1 < n else None
            # Don't put a space between a bar line and its immediately following variant ending.
            if isinstance(prev_it, BarLineNode) and isinstance(next_it, VariantEndingNode):
                continue
            out.append(it)
            continue

        if isinstance(it, BarLineNode):
            if out and not isinstance(out[-1], BeamBreakNode):
                out.append(BeamBreakNode(" ", it.span))
            out.append(it)
            next_it = compact[idx + 1] if idx + 1 < n else None
            if (
                next_it is not None
                and not isinstance(next_it, (BeamBreakNode, VariantEndingNode))
                and not (isinstance(next_it, LineBreakNode) and cfg.inline_line_break == "newline")
            ):
                out.append(BeamBreakNode(" ", it.span))
            continue

        if isinstance(it, VariantEndingNode):
            out.append(it)
            next_it = compact[idx + 1] if idx + 1 < n else None
            if next_it is not None and not isinstance(next_it, (BeamBreakNode, BarLineNode)):
                out.append(BeamBreakNode(" ", it.span))
            continue

        out.append(it)

    return out


def _render_music_items(
    items: Sequence[BodyItem],
    cfg: FormatConfig,
    *,
    continuation: bool = False,
    comment: CommentNode | None = None,
) -> list[str]:
    norm = _normalize_items_spacing(items, cfg)
    pieces: list[str] = []
    first_non_ws = True
    for it in norm:
        if isinstance(it, VariantEndingNode) and first_non_ws and not it.bracketed:
            # A short-form ending (`2` from `:|2`) at line start must be bracketed (`[2`) in ABC.
            pieces.append(f"[{it.raw}")
            first_non_ws = False
            continue
        text = _format_item(it, cfg)
        if text is not None:
            pieces.append(text)
            if not isinstance(it, BeamBreakNode):
                first_non_ws = False
    raw_line = "".join(pieces)

    # Split if `inline_line_break == "newline"` produced embedded newlines; drop empty parts
    # from a line-ending/leading `!` or `$` so we don't insert spurious blank lines.
    if "\n" in raw_line:
        sub_lines = [part.strip(" \t") for part in raw_line.split("\n")]
        sub_lines = [part for part in sub_lines if part] or [""]
    else:
        sub_lines = [raw_line]
    if cfg.bar_spacing != "preserve":
        sub_lines = [ln.rstrip(" \t") for ln in sub_lines]

    if continuation and not cfg.strip_continuations:
        sep = (
            " "
            if cfg.bar_spacing != "preserve"
            and sub_lines[-1]
            and not sub_lines[-1].endswith((" ", "\t"))
            else ""
        )
        sub_lines[-1] = f"{sub_lines[-1]}{sep}\\"
    if comment is not None:
        sep = " " if sub_lines[-1] and not sub_lines[-1].endswith((" ", "\t")) else ""
        sub_lines[-1] = f"{sub_lines[-1]}{sep}{_format_comment(comment)}"
    return sub_lines


# === Reflow helpers ===


def _split_items_into_bars(items: Sequence[BodyItem]) -> list[list[BodyItem]]:
    """Split a flat item sequence into bar-terminated measure chunks for reflowing."""
    chunks: list[list[BodyItem]] = []
    cur: list[BodyItem] = []
    has_content = False

    for it in items:
        if isinstance(it, BarLineNode):
            cur.append(it)
            if has_content:
                chunks.append(cur)
                cur = []
                has_content = False
        elif isinstance(it, VariantEndingNode):
            if has_content:
                chunks.append(cur)
                cur = [it]
                has_content = False
            else:
                cur.append(it)
        else:
            cur.append(it)
            if not isinstance(it, BeamBreakNode):
                has_content = True

    if cur:
        chunks.append(cur)
    return chunks


def _chunk_closes_section(chunk: Sequence[BodyItem]) -> bool:
    for it in reversed(chunk):
        if isinstance(it, BarLineNode):
            return it.symbol in _SECTION_CLOSE_BARS
        if not isinstance(it, BeamBreakNode):
            return False
    return False


def _chunk_starts_with_ending(chunk: Sequence[BodyItem]) -> bool:
    for it in chunk:
        if isinstance(it, VariantEndingNode):
            return True
        if not isinstance(it, BeamBreakNode):
            return False
    return False


def _reflow_music_items(items: Sequence[BodyItem], cfg: FormatConfig) -> list[str]:
    assert cfg.bars_per_line is not None and cfg.bars_per_line > 0
    chunks = _split_items_into_bars(items)
    out_lines: list[str] = []
    line_items: list[BodyItem] = []
    bar_count = 0

    for idx, chunk in enumerate(chunks):
        line_items.extend(chunk)
        has_bar = any(isinstance(it, BarLineNode) for it in chunk)
        if has_bar:
            bar_count += 1
        next_is_ending = idx + 1 < len(chunks) and _chunk_starts_with_ending(chunks[idx + 1])
        if bar_count >= cfg.bars_per_line or (_chunk_closes_section(chunk) and not next_is_ending):
            out_lines.extend(_render_music_items(line_items, cfg))
            line_items = []
            bar_count = 0

    if line_items:
        out_lines.extend(_render_music_items(line_items, cfg))
    return out_lines


# === Public entry points ===


def format_header(header: TuneHeader, config: FormatConfig | None = None) -> str:
    """Format a parsed :class:`~pyabc2.parse.ast.TuneHeader` into ABC text."""
    cfg = config if config is not None else FormatConfig()
    out: list[str] = []
    for line in header.lines:
        if isinstance(line, InfoFieldNode):
            out.append(_format_info_field(line, cfg))
        elif isinstance(line, CommentLine):
            out.append(_format_comment(line.comment))
        elif isinstance(line, BlankLine):
            out.append("")
        else:
            assert_never(line)
    return "\n".join(out)


def format_body(body: TuneBody, config: FormatConfig | None = None) -> str:
    """Format a parsed :class:`~pyabc2.parse.ast.TuneBody` into ABC text."""
    cfg = config if config is not None else FormatConfig()
    if cfg.bars_per_line is not None and cfg.bars_per_line <= 0:
        raise ValueError(f"bars_per_line must be positive, got {cfg.bars_per_line}")

    lines = body.lines
    out: list[str] = []
    active_part: str | None = None
    reflow_buf: list[BodyItem] = []

    def _extend_reflow(new_items: Sequence[BodyItem]) -> None:
        if (
            reflow_buf
            and new_items
            and not isinstance(reflow_buf[-1], (BeamBreakNode, BarLineNode))
            and not isinstance(new_items[0], (BeamBreakNode, BarLineNode))
        ):
            reflow_buf.append(BeamBreakNode(" ", new_items[0].span))
        reflow_buf.extend(new_items)

    def _flush_reflow() -> None:
        nonlocal reflow_buf
        if reflow_buf:
            out.extend(_reflow_music_items(reflow_buf, cfg))
            reflow_buf = []

    idx = 0
    while idx < len(lines):
        line = lines[idx]

        # Part filtering (e.g. `exclude_parts=frozenset({"variations"})`)
        if isinstance(line, InfoFieldNode) and line.key == "P":
            _flush_reflow()
            active_part = line.value
            if cfg.exclude_parts and active_part in cfg.exclude_parts:
                idx += 1
                continue
            out.append(_format_info_field(line, cfg))
            idx += 1
            continue

        if cfg.exclude_parts and active_part in cfg.exclude_parts:
            idx += 1
            continue

        if isinstance(line, MusicLine):
            # Join `\`-continued music lines when requested (and safe wrt comments).
            if cfg.strip_continuations and line.continuation and line.comment is None:
                merged_items: list[BodyItem] = list(line.items)
                j = idx + 1
                final_comment: CommentNode | None = None
                while j < len(lines) and isinstance(lines[j], MusicLine):
                    nxt = lines[j]
                    assert isinstance(nxt, MusicLine)
                    merged_items.extend(nxt.items)
                    final_comment = nxt.comment
                    j += 1
                    if not nxt.continuation or nxt.comment is not None:
                        break
                if (
                    cfg.bars_per_line is not None
                    and final_comment is None
                    and not _line_has_aligned_lyrics(lines, idx)
                ):
                    _extend_reflow(merged_items)
                else:
                    _flush_reflow()
                    out.extend(_render_music_items(merged_items, cfg, comment=final_comment))
                idx = j
                continue

            if (
                cfg.bars_per_line is not None
                and line.comment is None
                and not line.continuation
                and not _line_has_aligned_lyrics(lines, idx)
            ):
                _extend_reflow(line.items)
                idx += 1
                continue

            _flush_reflow()
            # Avoid splitting a line with attached `w:` lyrics via `inline_line_break="newline"`.
            line_cfg = (
                replace(cfg, inline_line_break="preserve")
                if cfg.inline_line_break == "newline" and _line_has_aligned_lyrics(lines, idx)
                else cfg
            )
            out.extend(
                _render_music_items(
                    line.items, line_cfg, continuation=line.continuation, comment=line.comment
                )
            )
            idx += 1
            continue

        _flush_reflow()
        if isinstance(line, InfoFieldNode):
            out.append(_format_info_field(line, cfg))
        elif isinstance(line, LyricLine):
            spacing = _field_spacing(line.spacing, line.text, cfg)
            base = f"{line.kind}:{spacing}{line.text}"
            if line.comment is not None:
                sep = " " if base and not base.endswith((" ", "\t")) else ""
                base = f"{base}{sep}{_format_comment(line.comment)}"
            out.append(base)
        elif isinstance(line, CommentLine):
            out.append(_format_comment(line.comment))
        elif isinstance(line, BlankLine):
            out.append("")
        else:
            assert_never(line)
        idx += 1

    _flush_reflow()
    if cfg.bar_spacing != "preserve":
        while out and out[-1] == "":
            out.pop()
    return "\n".join(out)


def format_tune(doc: TuneDocument, config: FormatConfig | None = None) -> str:
    """Format a complete :class:`~pyabc2.parse.ast.TuneDocument` into ABC text."""
    cfg = config if config is not None else FormatConfig()
    hdr = format_header(doc.header, cfg)
    body = format_body(doc.body, cfg)
    if hdr and body:
        return f"{hdr}\n{body}"
    return hdr or body
