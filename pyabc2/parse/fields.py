"""
ABC v2.1 information field metadata table.

Provides :class:`InfoField`, :data:`INFO_FIELDS`, and the allowed-location key sets
used by the parser, header wrapper, and linter.
"""

from __future__ import annotations

import re
from typing import NamedTuple

__all__ = (
    "FILE_HEADER_FIELD_KEYS",
    "FIELD_NAME_TO_KEY",
    "INFO_FIELDS",
    "InfoField",
    "TUNE_BODY_FIELD_KEYS",
    "TUNE_HEADER_FIELD_KEYS",
    "TUNE_INLINE_FIELD_KEYS",
)


class InfoField(NamedTuple):
    # http://abcnotation.com/wiki/abc:standard:v2.1#information_fields

    key: str
    """Field key. Single-letter identifier."""

    name: str
    """Field name."""

    allowed_in_file_header: bool
    allowed_in_tune_header: bool
    allowed_in_tune_body: bool
    allowed_in_tune_inline: bool

    type: str
    """Data type: ``string``, ``instruction``, or ``-``."""


def _bool_yn(s: str) -> bool:
    s = s.lower()
    assert s in ("yes", "no")
    return s == "yes"


def _gen_info_field_table() -> dict[str, InfoField]:
    raw = """
Field name          file header  tune header  tune body  inline  type
A:area              yes          yes          no         no      string
B:book              yes          yes          no         no      string
C:composer          yes          yes          no         no      string
D:discography       yes          yes          no         no      string
F:file url          yes          yes          no         no      string
G:group             yes          yes          no         no      string
H:history           yes          yes          no         no      string
I:instruction       yes          yes          yes        yes     instruction
K:key               no           yes          yes        yes     instruction
L:unit note length  yes          yes          yes        yes     instruction
M:meter             yes          yes          yes        yes     instruction
m:macro             yes          yes          yes        yes     instruction
N:notes             yes          yes          yes        yes     string
O:origin            yes          yes          no         no      string
P:parts             no           yes          yes        yes     instruction
Q:tempo             no           yes          yes        yes     instruction
R:rhythm            yes          yes          yes        yes     string
r:remark            yes          yes          yes        yes     -
S:source            yes          yes          no         no      string
s:symbol line       no           no           yes        no      instruction
T:tune title        no           yes          no         no      string
U:user defined      yes          yes          yes        yes     instruction
V:voice             no           yes          yes        yes     instruction
W:words             no           yes          yes        no      string
w:words             no           no           yes        no      string
X:reference number  no           yes          no         no      instruction
Z:transcription     yes          yes          no         no      string
    """.strip()

    info_field_keys: dict[str, InfoField] = {}
    for line in raw.split("\n")[1:]:
        key = line[0]
        # https://github.com/campagnola/pyabc/blob/4c22a70a0f40ff82f608ffc19a1ca51a153f8c24/pyabc.py#L85
        m = re.match(r"(.+)\s+(yes|no)\s+(yes|no)\s+(yes|no)\s+(yes|no)\s+(.+)", line[2:])
        if m is not None:
            fields = m.groups()
        else:  # pragma: no cover
            raise RuntimeError("issue parsing the info field table")
        info_field_keys[key] = InfoField(
            key,
            fields[0].strip(),
            _bool_yn(fields[1]),
            _bool_yn(fields[2]),
            _bool_yn(fields[3]),
            _bool_yn(fields[4]),
            fields[5].strip(),
        )

    return info_field_keys


INFO_FIELDS: dict[str, InfoField] = _gen_info_field_table()
"""Dict mapping single-letter field keys to :class:`InfoField` metadata."""

FILE_HEADER_FIELD_KEYS: frozenset[str] = frozenset(
    k for k, v in INFO_FIELDS.items() if v.allowed_in_file_header
)
TUNE_HEADER_FIELD_KEYS: frozenset[str] = frozenset(
    k for k, v in INFO_FIELDS.items() if v.allowed_in_tune_header
)
TUNE_BODY_FIELD_KEYS: frozenset[str] = frozenset(
    k for k, v in INFO_FIELDS.items() if v.allowed_in_tune_body
)
TUNE_INLINE_FIELD_KEYS: frozenset[str] = frozenset(
    k for k, v in INFO_FIELDS.items() if v.allowed_in_tune_inline
)
# Lowercase canonical field name -> single-letter key (preferring `W` over `w` for "words" in headers).
FIELD_NAME_TO_KEY: dict[str, str] = {v.name.lower(): k for k, v in INFO_FIELDS.items() if k != "w"}
