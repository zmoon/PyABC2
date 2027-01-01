# Release notes

## v0.2.0 (unreleased)

* Initial PEG parser, lazy {class}`~pyabc2.Tune` parsing, and lint/validate/format tools ({pull}`121`)
* Set min Python to 3.11 ({pull}`121`)

### Breaking changes

* Replace the legacy regex parser in `pyabc2/parse.py` with a full PEG parser subpackage
  ({mod}`pyabc2.parse`) built on `pyparsing ~=3.3` (now a required core dependency).
* Move {class}`~pyabc2.Tune` into its own module (but still available at top level).
* {class}`~pyabc2.Tune` now parses only the ABC header eagerly and parses the music body lazily
  via {meth}`~pyabc2.Tune.parse` (or on first access to {attr}`~pyabc2.Tune.doc`,
  {attr}`~pyabc2.Tune.measures`, {meth}`~pyabc2.Tune.play`, {meth}`~pyabc2.Tune.iter_notes`,
  {meth}`~pyabc2.Tune.validate`, {meth}`~pyabc2.Tune.lint`, or {meth}`~pyabc2.Tune.format`).
* {attr}`~pyabc2.Tune.measures` now returns written (source-order) {class}`~pyabc2.parse.Measure`
  objects instead of unfolded `list[list[Note]]`. Use {meth}`~pyabc2.Tune.play` for unfolded
  measures with repeats, variant endings, and `P:` part order expanded; {meth}`~pyabc2.Tune.iter_notes`
  continues to yield the unfolded melody stream.
* {attr}`~pyabc2.Tune.header` is now a {class}`~pyabc2.HeaderInfo` mapping supporting lookup by
  either field name (e.g. `tune.header["key"]`) or ABC letter (`tune.header["K"]` / `tune.header["K:"]`),
  plus {meth}`~pyabc2.HeaderInfo.get_all` for repeated fields instead of numbered `"tune title 2"` keys.
* Remove `pyabc2.note.RE_NOTE` (use {meth}`pyabc2.Note.from_abc`, {func}`pyabc2.parse.parse_note`,
  or `pyabc2.parse.tokens.BASIC_NOTE.re`).
* Move `Key.parse_key` to a private module-level helper;
  use `Key(name)` or {meth}`~pyabc2.Key.from_abc` / {func}`pyabc2.parse.parse_key` instead.

### Improvements & fixes

* {class}`~pyabc2.Tune` now accurately honors `L:` unit note lengths (and ABC v2.1 meter-based
  defaults), bar-scoped accidentals, broken rhythms, general `(p:q:r` tuplets, chords, tied notes
  (merged into a single sounding note by default in {meth}`~pyabc2.Tune.iter_notes`; pass
  `merge_ties=False` for individual notated notes), and 3+ variant endings.
* All Norbeck archive tunes (including chords) now load cleanly without expected failures.
* {meth}`~pyabc2.Note.to_abc` now supports double accidentals (`^^`/`__`) and an optional
  `bar_accidentals` context of SPN strings or {class}`~pyabc2.Pitch` instances.

### New features

* Add {meth}`~pyabc2.Key.from_abc` (and {func}`pyabc2.parse.parse_key`, {func}`~pyabc2.parse.parse_note`,
  {func}`~pyabc2.parse.parse_unit_duration`) for ABC-specific `K:` / note / `L:` parsing while keeping
  {class}`~pyabc2.Key` focused on music theory.
* Add {attr}`~pyabc2.Tune.reference_number`, {attr}`~pyabc2.Tune.meter`,
  {attr}`~pyabc2.Tune.unit_duration`, {class}`~pyabc2.parse.Meter` (preserving written
  numerators/denominators and `C`/`C|` symbols), {attr}`~pyabc2.parse.Measure.notes` and rich
  Jupyter measure display, and {meth}`~pyabc2.Note.with_duration`.
* Parser-independent ABC v2.1 AST ({mod}`pyabc2.parse.ast`), layered pedagogical + full PEG grammars,
  and optional railroad diagram rendering ({func}`~pyabc2.parse.render_railroad_diagram`).
* Measure resolution ({func}`~pyabc2.parse.extract_measures`), playback
  ({func}`~pyabc2.parse.play_measures`, {func}`~pyabc2.parse.iter_notes` with
  `merge_ties=True` by default plus `chord_strategy` and `rest_strategy`), and validation
  ({func}`~pyabc2.parse.validate_tune`: measure durations with pickup rules, `w:` lyric alignment, structural AST checks).
* AST formatter/reflow ({func}`~pyabc2.parse.format_tune`, {class}`~pyabc2.parse.FormatConfig`)
  and Ruff-like data-driven linter with surgical span-based autofixes
  ({func}`~pyabc2.parse.lint_tune`, {func}`~pyabc2.parse.fix_abc`).

## v0.1.7 (unreleased)

* Improve Eskin error diagnostics and CI reliability for Eskin and The Session
  ({pull}`125`, {pull}`126`)

## v0.1.6 (2026-12-03)

* Update Eskin CCE San Diego ({pull}`118`)
* Update Bill Black tunefolders ({pull}`119`)

## v0.1.5 (2026-11-03)

* Update Bill Black ({pull}`117`)

## v0.1.4 (2026-10-06)

* Updates for Eskin and Bill Black ({pull}`112`)

## v0.1.3 (2026-04-17)

* Improve styling of abcjs containers, pandas dataframes, and ipywidgets
  in the docs ({pull}`103`).
  You can now activate abcjs responsive mode in
  {class}`~pyabc2.abcjs.widget.ABCJSWidget`,
  but non-responsive is still the default.
* Update for changes in <https://www.capeirish.com/ittl/tunefolders/> ({pull}`104`).
* Add Paul Hardy to sources ({mod}`pyabc2.sources.hardy`; {pull}`105`).
* Update abcjs version from 6.4.4 to 6.6.2 (late Feb 2026; {pull}`106`).
  Integrate the new chord grid option into the widget.

## v0.1.2 (2026-02-03)

* Update Norbeck to the current 2026-01 version ({pull}`96`)
* Various Bill Black fixes ({pull}`96`)
* Add zlib-based compression support
  for Eskin ABC Transcription Tools URL decoding and URL creation ({pull}`95`).
  It is the default in the Eskin tools as of 2026-02-02,
  but for now, in {func}`~pyabc2.sources.eskin.abc_to_abctools_url`
  you have to opt in using `lzw=False`.

## v0.1.1 (2026-01-20)

* Fix loading The Session sets data ({pull}`77`)
* Fix HTML display of pitch classes with double accidentals ({pull}`76`)
* Fix Norbeck URL gen for multi-word tune types (e.g., slip jig, set dance)
* Add initial support for loading Eskin ABC Transcription Tools tunebooks ({pull}`86`)
* Update NumPy/pandas pins to v2 and min Python to 3.10 ({pull}`87`)
* Use [anywidget](https://anywidget.dev/) for abcjs tune display in notebooks
  and add additional abcjs-based tools ({mod}`pyabc2.abcjs`; {pull}`89`, {pull}`91`)
* Add initial support for loading tunes from Bill Black ({pull}`92`)
* Mark the note regexes as non-private, towards less awkward usage ({pull}`93`)
* Add a few more The Session web API capabilities, including loading sets ({pull}`94`)

## v0.1.0 (2025-07-02)

I've recently cleaned up a few things and added docs ({pull}`68`, {pull}`69`),
but otherwise {mod}`pyabc2` has been pretty much the same for a few years now.
I wanted to preserve this state of the project before making breaking changes.

Compared to [campagnola/pyabc](https://github.com/campagnola/pyabc),
a major inspiration for this project, {mod}`pyabc2` (thus far at least):

```{currentmodule} pyabc2

```

* doesn't really attempt tokenization, just focuses on extracting the melody notes
* takes into account repeats and endings in order to extract the full melody
  ({attr}`Tune.measures`, {meth}`Tune.iter_notes`)
* has separate {class}`Pitch` and {class}`PitchClass` classes
* has {class}`Note` inherit from {class}`Pitch` instead of a token class
* includes tools for fetching tune data from Norbeck, in addition to from The Session
* implements HTML reprs, including using [abcjs](https://www.abcjs.net/)
  to display tunes in the Jupyter notebook
  ({doc}`examples <examples/types>`)
* makes use of type annotations
* adds more methods/properties for pitch/note and key classes
* is available [on PyPI](https://pypi.org/project/pyabc2/)
