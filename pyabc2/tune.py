"""
High-level :class:`Tune` and :class:`HeaderInfo` classes backed by :mod:`pyabc2.parse`.
"""

from __future__ import annotations

import re
import warnings
from collections.abc import Collection, Iterator, Mapping
from fractions import Fraction
from typing import Literal

from .key import Key
from .note import Note
from .parse import (
    FIELD_NAME_TO_KEY,
    INFO_FIELDS,
    Diagnostic,
    FormatConfig,
    InfoFieldNode,
    LintFinding,
    Measure,
    Meter,
    Span,
    TuneBody,
    TuneDocument,
    TuneHeader,
    default_unit_duration,
    extract_measures,
    format_tune,
    iter_notes,
    lint_tune,
    parse_body,
    parse_header,
    parse_key,
    parse_meter,
    parse_tune,
    parse_unit_duration,
    play_measures,
    validate_tune,
)

__all__ = (
    "HeaderInfo",
    "Tune",
)

_RE_HEADER_LINE = re.compile(r"^[ \t]*([A-Za-z+]):(?![|:])")


def _split_header_body(abc: str) -> tuple[str, str, bool]:
    """Split raw ABC into ``(header_text, body_text, has_key_line)`` without parsing the body."""
    lines = abc.splitlines(keepends=True)
    header_end = 0
    saw_field = False
    for idx, line in enumerate(lines):
        stripped = line.strip()
        if not stripped or stripped.startswith("%"):
            header_end = idx + 1
            continue
        m = _RE_HEADER_LINE.match(line)
        if m is None:
            if not saw_field:
                # Body-only ABC with no header fields.
                return "", abc, False
            return "".join(lines[:header_end]), "".join(lines[header_end:]), False
        saw_field = True
        header_end = idx + 1
        if m.group(1) == "K":
            return "".join(lines[:header_end]), "".join(lines[header_end:]), True
    if not saw_field:
        return "", abc, False
    return abc, "", False


class HeaderInfo(Mapping[str, str]):
    """Read-only view of an ABC tune header.

    Supports lookup by **either** canonical field name (e.g. ``header['tune title']``,
    ``header['key']``, case-insensitive) **or** ABC single-letter key (e.g. ``header['T']``,
    ``header['K']``, ``header['K:']``). Use :meth:`get_all` for multi-valued fields like
    ``T:`` or ``N:``, and :attr:`fields` for the raw parsed :class:`InfoFieldNode` objects.
    """

    def __init__(self, header: TuneHeader) -> None:
        self.fields: tuple[InfoFieldNode, ...] = header.fields
        grouped: dict[str, list[str]] = {}
        ordered_keys: list[str] = []
        last_key: str | None = None

        for field in header.fields:
            if field.key == "+":
                if last_key is not None and field.value:
                    grouped[last_key][-1] = f"{grouped[last_key][-1]} {field.value}".strip()
                continue
            if field.key not in grouped:
                grouped[field.key] = []
                ordered_keys.append(field.key)
            grouped[field.key].append(field.value)
            last_key = field.key

        self._by_key: dict[str, tuple[str, ...]] = {k: tuple(v) for k, v in grouped.items()}
        self._ordered_keys: tuple[str, ...] = tuple(ordered_keys)
        seen_names: set[str] = set()
        ordered_names: list[str] = []
        for k in ordered_keys:
            name = INFO_FIELDS[k].name if k in INFO_FIELDS else k
            if name in seen_names:
                name = k
            seen_names.add(name)
            ordered_names.append(name)
        self._ordered_names: tuple[str, ...] = tuple(ordered_names)

    def _resolve_key(self, key: str) -> str:
        if key in self._by_key:
            return key
        if key.endswith(":") and key[:-1] in self._by_key:
            return key[:-1]
        mapped = FIELD_NAME_TO_KEY.get(key.lower())
        if mapped is not None and mapped in self._by_key:
            return mapped
        raise KeyError(key)

    def __getitem__(self, key: str) -> str:
        return self._by_key[self._resolve_key(key)][0]

    def __contains__(self, key: object) -> bool:
        if not isinstance(key, str):
            return False
        try:
            self._resolve_key(key)
        except KeyError:
            return False
        return True

    def __iter__(self) -> Iterator[str]:
        return iter(self._ordered_names)

    def __len__(self) -> int:
        return len(self._ordered_names)

    def get_all(self, key: str) -> tuple[str, ...]:
        """Return all values for ``key`` (by letter or canonical name), or ``()`` if absent."""
        try:
            resolved = self._resolve_key(key)
        except KeyError:
            return ()
        return self._by_key[resolved]

    def as_dict(self) -> dict[str, str]:
        """Return a plain ``dict`` mapping canonical field names to their first values."""
        return {
            name: self._by_key[k][0] for k, name in zip(self._ordered_keys, self._ordered_names)
        }

    def __repr__(self) -> str:
        return f"{type(self).__name__}({self.as_dict()!r})"


class Tune:
    '''ABC tune with eager header metadata and lazy body parsing.

    Parameters
    ----------
    abc
        String of a single ABC tune.
    strict
        Default strictness when parsing the tune body via :meth:`parse` or lazy properties.
        When ``False`` (default), unrecognized tokens are captured as
        :class:`~pyabc2.parse.ast.UnparsedNode` rather than raising
        :class:`~pyabc2.parse.tokens.ABCParseError`.
    chord_strategy
        Default note selection strategy for simultaneous chords in :meth:`iter_notes`.
    rest_strategy
        Default rest handling strategy in :meth:`iter_notes`: ``'skip'`` (default),
        ``'extend'``, or ``'error'``.

    Examples
    --------
    >>> from pyabc2 import Tune
    >>> Tune("""\\
    ... T: G major scale
    ... K: G
    ... GABc defg | fedc BAG2 ||
    ... """)
    Tune(title='G major scale', key=Gmaj, type='?')

    >>> from pyabc2.sources import load_example_abc
    >>> Tune(load_example_abc("Tell Her I am"))
    Tune(title='Tell Her I Am', key=Gmaj, type='jig')
    '''

    def __init__(
        self,
        abc: str,
        *,
        strict: bool = False,
        chord_strategy: Literal["first", "top", "bottom", "error"] = "top",
        rest_strategy: Literal["skip", "extend", "error"] = "skip",
    ) -> None:
        self.abc: str = abc
        """Original ABC string."""

        self.url: str | None = None
        """Relevant URL for this particular tune/setting."""

        self._default_strict = strict
        self._chord_strategy: Literal["first", "top", "bottom", "error"] = chord_strategy
        self._rest_strategy: Literal["skip", "extend", "error"] = rest_strategy
        self._doc: TuneDocument | None = None
        self._parsed_strict: bool | None = None
        self._measures: list[Measure] | None = None
        self._played_measures: list[Measure] | None = None

        header_text, body_text, has_key_line = _split_header_body(abc)
        self._body_text = body_text
        self._has_key_line = has_key_line

        if header_text:
            self._header_ast = parse_header(header_text)
        else:
            self._header_ast = TuneHeader((), Span(0, 0))

        self.header: HeaderInfo = HeaderInfo(self._header_ast)
        """Parsed header metadata (supports lookup by field name or ABC letter)."""

        self.reference_number: int = 1
        """Reference number from ``X:`` field, falling back to ``1`` if absent, empty, or invalid."""

        x_raw = self.header.get("X")
        if x_raw is not None:
            try:
                ref = int(x_raw.strip())
                if ref < 0:
                    raise ValueError(f"reference number must be non-negative, got {ref}")
                self.reference_number = ref
            except ValueError:
                if strict:
                    raise

        self.title: str | None = self.header.get("T")
        """Primary tune title (first ``T:`` field in the header)."""

        self.titles: list[str] = list(self.header.get_all("T"))
        """All tune titles in header order."""

        self.type: str = self.header.get("R", "?")
        """Tune type/rhythm from ``R:`` (or ``'?'`` if absent)."""

        self.key: Key = Key("C")
        """Key (tonic and mode) from ``K:`` field,
        falling back to C major if absent or invalid.
        """

        key_raw = self.header.get("K")
        if key_raw is not None:
            try:
                self.key = parse_key(key_raw)
            except ValueError:
                if strict:
                    raise

        self.meter: Meter | None = None
        """Meter from ``M:`` field, or ``None`` if absent or invalid."""

        meter_raw = self.header.get("M")
        if meter_raw is not None:
            try:
                self.meter = parse_meter(meter_raw)
            except ValueError:
                if strict:
                    raise

        self.unit_duration: Fraction = default_unit_duration(self.meter)
        """Unit duration from ``L:`` field, or default based on meter if absent or invalid."""

        unit_raw = self.header.get("L")
        if unit_raw is not None:
            try:
                self.unit_duration = parse_unit_duration(unit_raw)
            except ValueError:
                if strict:
                    raise

    @property
    def is_parsed(self) -> bool:
        """Whether the tune body has been parsed into an AST."""
        return self._doc is not None

    def parse(self, *, strict: bool | None = None) -> TuneDocument:
        """Parse (or return cached) :class:`~pyabc2.parse.ast.TuneDocument` AST."""
        if strict is None and self._doc is not None:
            return self._doc
        use_strict = self._default_strict if strict is None else strict
        if self._doc is not None and self._parsed_strict == use_strict:
            return self._doc

        if self._has_key_line:
            doc = parse_tune(self.abc, strict=use_strict)
        elif not self._body_text:
            doc = TuneDocument(
                header=self._header_ast,
                body=TuneBody((), Span(len(self.abc), len(self.abc))),
                span=Span(0, len(self.abc)),
            )
        else:
            body_ast = parse_body(self._body_text, strict=use_strict)
            doc = TuneDocument(
                header=self._header_ast,
                body=body_ast,
                span=Span(0, len(self.abc)),
            )

        self._doc = doc
        self._parsed_strict = use_strict
        self._measures = None
        self._played_measures = None
        return doc

    @property
    def doc(self) -> TuneDocument:
        """Parsed :class:`~pyabc2.parse.ast.TuneDocument` AST (parsed lazily on first access)."""
        return self.parse()

    @property
    def measures(self) -> list[Measure]:
        """Written (source-order) resolved :class:`~pyabc2.parse.measures.Measure` objects.

        Computed lazily on first access. For unfolded playback (repeats, variant endings,
        and ``P:`` part order expanded), call :meth:`play`.
        """
        if self._measures is None:
            self._measures = extract_measures(
                self.doc.body,
                key=self.key,
                meter=self.meter,
                unit_duration=self.unit_duration,
            )
        return self._measures

    def play(self, *, max_passes: int = 16) -> list[Measure]:
        """Return unfolded :class:`~pyabc2.parse.measures.Measure` objects in played order."""
        if max_passes == 16 and self._played_measures is not None:
            return self._played_measures
        part_order = self.header.get("P")
        played = play_measures(self.measures, part_order=part_order, max_passes=max_passes)
        if max_passes == 16:
            self._played_measures = played
        return played

    def iter_notes(
        self,
        *,
        merge_ties: bool = True,
        chord_strategy: Literal["first", "top", "bottom", "error"] | None = None,
        rest_strategy: Literal["skip", "extend", "error"] | None = None,
    ) -> Iterator[Note]:
        """Yield a monophonic :class:`~pyabc2.note.Note` melody stream from :meth:`~Tune.play`."""
        c_strategy = self._chord_strategy if chord_strategy is None else chord_strategy
        r_strategy = self._rest_strategy if rest_strategy is None else rest_strategy
        return iter_notes(
            self.play(),
            merge_ties=merge_ties,
            chord_strategy=c_strategy,
            rest_strategy=r_strategy,
        )

    def print_measures(
        self,
        n: int | None = None,
        *,
        played: bool = False,
        note_format: str = "ABC",
    ) -> None:
        """Print measures to inspect parsing.

        Parameters
        ----------
        n
            Maximum number of measures to print (default: all).
        played
            If ``True``, print unfolded played measures from :meth:`play`; otherwise print
            written source-order :attr:`measures`.
        note_format
            Output format (currently only ``'ABC'``).
        """
        if note_format != "ABC":
            raise ValueError(f"invalid note format {note_format!r}")

        ms = self.play() if played else self.measures
        nd = max(len(str(len(ms))), 1)
        for i, measure in enumerate(ms[:n], start=1):
            print(f"{i:0{nd}d}: {measure}")

    def validate(self) -> list[Diagnostic]:
        """Run AST, lyric, and measure-duration validation on this tune."""
        return validate_tune(self.doc, measures=self.measures)

    def lint(self, *, ignore: Collection[str] = ()) -> list[LintFinding]:
        """Run data-driven lint checks on this tune."""
        return lint_tune(self.doc, ignore=ignore)

    def format(self, config: FormatConfig | None = None) -> str:
        """Format this tune back to ABC text."""
        return format_tune(self.doc, config=config)

    def __repr__(self) -> str:
        return f"{type(self).__name__}(title={self.title!r}, key={self.key}, type={self.type!r})"

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, type(self)):
            return NotImplemented
        return other.abc == self.abc

    def __hash__(self) -> int:
        return hash(self.abc)

    def _repr_html_(self) -> None:  # pragma: no cover
        try:
            from IPython.display import display

            from .abcjs.widget import ABCJSWidget
        except ImportError:
            warnings.warn(
                "The 'abcjs-widget' extra is required for HTML representation of tunes via abcjs."
            )
        else:
            display(ABCJSWidget(abc=self.abc))
