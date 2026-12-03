"""
Note class (pitch + duration)
"""

from fractions import Fraction

from .key import Key
from .pitch import Pitch

_ACCIDENTAL_ASCII_TO_ABC = {"#": "^", "b": "_", "=": "="}
_ACCIDENTAL_ABC_TO_ASCII = {v: k for k, v in _ACCIDENTAL_ASCII_TO_ABC.items()}

_DURATION_FRAC_TO_HTML = {
    Fraction("1"): "&#119133;",
    Fraction("1/2"): "&#119134;",
    Fraction("1/4"): "&#119135;",
    Fraction("1/8"): "&#119136;",
    Fraction("1/16"): "&#119137;",
    Fraction("1/32"): "&#119138;",
    Fraction("1/64"): "&#119139;",
    Fraction("1/128"): "&#119140;",
}


def _octave_from_abc_parts(note: str, oct: str | None = None, *, base: int = 4):
    """
    Parameters
    ----------
    base
        The octave number of the uppercase notes with no `,` or `'` (C, D, E, F, ...).
    """
    doctave_from_case = 0 if note.isupper() else 1
    if oct is not None:
        doctave_plus = oct.count("'")
        doctave_minus = oct.count(",")
    else:
        doctave_plus = doctave_minus = 0

    return base + doctave_from_case + doctave_plus - doctave_minus


_DEFAULT_OCTAVE_BASE = 4
_DEFAULT_KEY = Key("Cmaj")
_DEFAULT_UNIT_DURATION = Fraction("1/8")


class Note(Pitch):
    """A note has a pitch and a duration.

    Parameters
    ----------
    value
        Chromatic distance from C0 in semitones (half steps).
        For example, C4 (middle C) is 48, A4 is 57.
    duration
        The duration of the note,
        e.g. ``1/8`` (``Fraction('1/8')``) for an eighth note,
        which is the default.

    Examples
    --------
    >>> from pyabc2 import Note
    >>> from fractions import Fraction
    >>> Note(48)
    Note(value=48, name='C4', duration=1/8)
    >>> Note(48, Fraction('1/2'))
    Note(value=48, name='C4', duration=1/2)

    >>> Note.from_abc('C')
    Note(value=48, name='C4', duration=1/8)
    >>> Note.from_abc('C4')  # 4x unit duration
    Note(value=48, name='C4', duration=1/2)

    >>> Note.from_abc('D,3', octave_base=3)
    Note(value=26, name='D2', duration=3/8)

    >>> from pyabc2 import Pitch
    >>> p = Pitch.from_name('E#3')
    >>> Note.from_pitch(p)
    Note(value=41, name='E#3', duration=1/8)
    >>> Note(41)
    Note(value=41, name='F3', duration=1/8)
    """

    def __init__(self, value: int, duration: Fraction = _DEFAULT_UNIT_DURATION):
        # TODO: accept string duration as well and convert to Fraction?
        super().__init__(value)

        self.duration = duration
        """Note duration. By default, 1/8, an eighth note."""

    def __str__(self):
        return f"{self.name}_{self.duration}"

    def __repr__(self):
        return (
            f"{type(self).__name__}("
            f"value={self.value}, name={self.name!r}, duration={self.duration}"
            ")"
        )

    def _repr_html_(self):
        p = super()._repr_html_()
        d = self.duration
        d1, nd1 = d / d.numerator, d.numerator

        if nd1 == 3 and d1 <= 0.5:
            # Go up one level and add dot
            return f"{p}{_DURATION_FRAC_TO_HTML[d1*2]}."
        elif nd1 == 1:
            return f"{p}{_DURATION_FRAC_TO_HTML[d1]}"
        else:
            # 2 or more whole notes (biggest duration)
            # or whole note(s) + additional
            # or 5 1/8 notes
            # etc.
            # TODO: ties or adding multiples
            return f"{p}({nd1}{_DURATION_FRAC_TO_HTML[d1]})"

    def unicode(self):
        """*not implemented*"""
        raise NotImplementedError

    def __eq__(self, other):
        if not isinstance(other, Note):
            return NotImplemented

        return self.value == other.value and self.duration == other.duration

    @classmethod
    def from_abc(
        cls,
        abc: str,
        *,
        key: Key = _DEFAULT_KEY,
        octave_base: int = _DEFAULT_OCTAVE_BASE,
        unit_duration: Fraction = _DEFAULT_UNIT_DURATION,
    ) -> "Note":
        """Parse ABC string to note.

        The default context is:

        * C major
        * octave 4
        * eighth note unit duration

        but this can be adjusted using the keyword arguments.
        """
        from .parse import parse_note

        return parse_note(abc, key=key, octave_base=octave_base, unit_duration=unit_duration)

    def to_abc(
        self,
        *,
        key: Key = _DEFAULT_KEY,
        octave_base: int = _DEFAULT_OCTAVE_BASE,
        unit_duration: Fraction = _DEFAULT_UNIT_DURATION,
    ) -> str:
        """Convert to ABC notation string."""
        octave = self.octave
        note_name = self.class_name

        # Mark natural if necessary in the key context
        pc = self.to_pitch_class()
        if not pc.acc and pc not in key.scale:
            note_name += "="

        # Accidental(s). Hack for now
        if len(note_name) == 1:
            note_nat = note_name
            acc = ""
        elif len(note_name) == 2:
            note_nat = note_name[0]
            acc = _ACCIDENTAL_ASCII_TO_ABC[note_name[1]]
        else:
            raise NotImplementedError(f"note name longer than 2 chars {note_name!r}")

        # Adjust for key sig
        assert acc in {"", "^", "_", "="}
        if acc in {"^", "_"} and note_nat in key.accidentals:
            acc = ""
        if acc == "=" and note_nat in [str(pc) for pc in key.scale]:
            acc = ""

        # Lowercase letter if in 2nd octave or more
        if octave > octave_base:
            note_nat = note_nat.lower()

        # Octave marks
        if octave < octave_base:
            octave_marks = "," * (octave_base - octave)
        elif octave in (octave_base, octave_base + 1):
            octave_marks = ""
        else:
            octave_marks = "'" * (octave - octave_base + 1)

        # Duration
        relative_duration = self.duration / unit_duration
        if relative_duration == 1:
            s_duration = ""  # relative duration 1 is implied so not needed
        elif relative_duration.numerator == 1:
            s_duration = f"/{relative_duration.denominator}"  # numerator 1 implied so not needed
        else:
            s_duration = str(relative_duration)

        return f"{acc}{note_nat}{octave_marks}{s_duration}"

    @classmethod
    def from_pitch(cls, p: Pitch, *, duration: Fraction = _DEFAULT_UNIT_DURATION) -> "Note":
        """From pitch instance."""
        # TODO: accept string pitch name as well?
        note = cls(p.value, duration)
        note._class_name = p._class_name
        note._octave = p._octave

        return note

    def to_pitch(self) -> Pitch:
        """Convert to pitch, preserving the class name."""
        p = Pitch(self.value)
        p._class_name = self._class_name

        return p

    def to_note(self):
        """*not implemented*"""
        raise NotImplementedError

    @classmethod
    def from_name(cls, *args, **kwargs):
        """*not implemented*"""
        raise NotImplementedError

    @classmethod
    def from_etf(cls, *args, **kwargs):
        """*not implemented*"""
        raise NotImplementedError

    @classmethod
    def from_helmholtz(cls, *args, **kwargs):
        """*not implemented*"""
        raise NotImplementedError

    @classmethod
    def from_pitch_class(cls, *args, **kwargs):
        """*not implemented*"""
        raise NotImplementedError

    @classmethod
    def from_class_name(cls, *args, **kwargs):
        """*not implemented*"""
        raise NotImplementedError

    @classmethod
    def from_class_value(cls, *args, **kwargs):
        """*not implemented*"""
        raise NotImplementedError
