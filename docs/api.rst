===
API
===

.. currentmodule:: pyabc2

Note types
==========

.. autosummary::
   :toctree: api/

   PitchClass
   Pitch
   Note

Key attributes:

.. autosummary::
   :toctree: api/

   PitchClass.value
   Pitch.value

Alternative initializers:

.. autosummary::
   :toctree: api/

   PitchClass.from_name
   PitchClass.from_pitch

   Pitch.from_name
   Pitch.from_class_name
   Pitch.from_class_value
   Pitch.from_etf
   Pitch.from_helmholtz
   Pitch.from_pitch_class

   Note.from_abc
   Note.from_pitch

Conversion:

.. autosummary::
   :toctree: api/

   PitchClass.to_pitch
   PitchClass.unicode

   Pitch.to_pitch_class
   Pitch.to_note
   Pitch.unicode
   Pitch.helmholtz
   Pitch.equal_temperament_frequency
   Pitch.piano_key_number

   Note.to_pitch
   Note.to_abc
   Note.with_duration

Interval types
==============

.. autosummary::
   :toctree: api/

   pitch.SimpleInterval
   pitch.SignedInterval

Key type
========

.. autosummary::
   :toctree: api/

   Key

.. autosummary::
   :toctree: api/

   Key.tonic
   Key.from_abc
   Key.relative

Tune type
=========

.. autosummary::
   :toctree: api/

   Tune

Some tune attributes derived from parsing the ABC header
are available as instance attributes:

.. autosummary::
   :toctree: api/

   Tune.reference_number
   Tune.title
   Tune.titles
   Tune.type
   Tune.key
   Tune.meter
   Tune.unit_duration
   Tune.url

Other metadata from the ABC can be found in the :attr:`Tune.header`
(:class:`~pyabc2.HeaderInfo`) mapping, and the original ABC is present at
:attr:`Tune.abc`.

.. autosummary::
   :toctree: api/

   HeaderInfo
   HeaderInfo.get_all
   Tune.header
   Tune.abc

These methods/properties parse the tune body lazily and support playback,
validation, linting, and formatting:

.. autosummary::
   :toctree: api/

   Tune.is_parsed
   Tune.parse
   Tune.doc
   Tune.measures
   Tune.play
   Tune.iter_notes
   Tune.print_measures
   Tune.validate
   Tune.lint
   Tune.format

ABC parser
==========

.. module:: pyabc2.parse

The :mod:`pyabc2.parse` subpackage provides the PEG parser, AST, measure resolution,
playback unfolding, validation, formatting, and linting tools backing :class:`~pyabc2.Tune`.
See :doc:`grammar` for interactive railroad diagrams of the parser grammars.

Parsing
-------

.. autosummary::
   :toctree: api/

   parse_tune
   parse_header
   parse_body
   parse_basic_body
   ABCParseError
   render_railroad_diagram

Measures & resolution
---------------------

.. autosummary::
   :toctree: api/

   Measure
   Measure.notes
   Measure.duration
   Meter
   Meter.from_abc
   Meter.duration
   Meter.is_compound
   ResolvedNote
   ResolvedRest
   ResolvedChord
   extract_measures
   extract_measures_from_tune
   parse_note
   parse_key
   parse_meter
   parse_unit_duration
   default_unit_duration

Playback
--------

.. autosummary::
   :toctree: api/

   play_measures
   play_tune
   parse_part_order
   iter_notes

Validation
----------

.. autosummary::
   :toctree: api/

   Diagnostic
   validate_tune
   validate_body
   validate_measures
   validate_lyrics
   validate_ast
   tokenize_lyric_line

Formatting
----------

.. autosummary::
   :toctree: api/

   FormatConfig
   FormatConfig.preserve
   format_tune
   format_body
   format_header

Linting & autofix
-----------------

.. autosummary::
   :toctree: api/

   LintFinding
   TextEdit
   lint_tune
   lint_body
   apply_fixes
   fix_abc

Information fields & AST
------------------------

See :mod:`pyabc2.parse.fields` for the full ``INFO_FIELDS`` table and allowed-location sets,
and :mod:`pyabc2.parse.ast` for the full set of AST node dataclasses.

.. autosummary::
   :toctree: api/

   ast
   fields
   InfoField
   Span
   TuneDocument
   TuneHeader
   TuneBody

Tune sources
============

.. module:: pyabc2.sources

The :mod:`pyabc2.sources` namespace contains a few general tools.

.. autosummary::
   :toctree: api/

   load_example_abc
   load_example
   load_url

Others are found in source-specific submodules.
For example::

   from pyabc2.sources import norbeck

See examples in :doc:`/examples/sources`.

Norbeck
-------

.. automodule:: pyabc2.sources.norbeck

Functions:

.. currentmodule:: pyabc2.sources

.. autosummary::
   :toctree: api/

   norbeck.load
   norbeck.load_url

The Session
-----------

.. automodule:: pyabc2.sources.the_session

Functions:

.. currentmodule:: pyabc2.sources

.. autosummary::
   :toctree: api/

   the_session.load
   the_session.load_meta
   the_session.load_url

Eskin ABC Tools
---------------

.. automodule:: pyabc2.sources.eskin

Functions:

.. currentmodule:: pyabc2.sources

.. autosummary::
   :toctree: api/

   eskin.load_meta
   eskin.load_url
   eskin.abctools_url_to_abc
   eskin.abc_to_abctools_url

Bill Black
----------

.. automodule:: pyabc2.sources.bill_black

Functions:

.. currentmodule:: pyabc2.sources

.. autosummary::
   :toctree: api/

   bill_black.load_meta

Paul Hardy
----------

.. automodule:: pyabc2.sources.hardy

Functions:

.. currentmodule:: pyabc2.sources

.. autosummary::
   :toctree: api/

   hardy.load_meta

abcjs tools
===========

.. module:: pyabc2.abcjs

See examples in :doc:`/examples/widget`.

Widget
------

.. automodule:: pyabc2.abcjs.widget

.. autosummary::
   :toctree: api/

   ABCJSWidget
   interactive


Headless rendering
------------------

.. automodule:: pyabc2.abcjs.headless

.. autosummary::
   :toctree: api/

   svg
   svg_to
   build

HTML page generation
--------------------

.. automodule:: pyabc2.abcjs.htmlgen

.. autosummary::
   :toctree: api/

   html
   open_html
