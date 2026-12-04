# Parser (`pyabc2.parse`)

PEG parser using [pyparsing](https://pyparsing-docs.readthedocs.io/) [v3.3](https://pyparsing-docs.readthedocs.io/en/latest/whats_new_in_3_3.html#new-features),
producing a typed, parser-independent abstract syntax tree (AST) that backs `pyabc2.Tune` ([`../tune.py`](../tune.py)).

## Architecture

The package is structured as a layered pipeline:

* [`fields.py`](fields.py) — ABC v2.1 information field metadata table (`InfoField`, `INFO_FIELDS`, and allowed header/body/inline key sets) shared by the parser, linter, and `HeaderInfo`.

* [`ast.py`](ast.py) — Parser-independent, frozen `@dataclass(slots=True)` AST nodes with source `Span(start, end)` offsets (pure Python stdlib, so downstream passes stay decoupled from `pyparsing` if a faster Rust/Python backend is ever introduced).
* [`tokens.py`](tokens.py) — Shared public `pyparsing` leaf/compound tokens (`NOTE`, `REST`, `BAR_LINE`, `CHORD`, `GRACE_NOTES`, etc.), `ABCParseError`, and leaf value parsers.
* [`basic.py`](basic.py) — Pedagogical core PEG parser (~90 lines) composing the basic tokens for notes, rests, bar lines/repeats, variant endings, and beam breaks (`parse_basic_body`).
* [`parser.py`](parser.py) — Full traditional-music PEG parser composing tokens into headers, bodies, and complete tunes (ties, slurs, tuplets, broken rhythms, decorations including abcjs `J` slide-up shorthand, grace notes, chords, chord symbols, inline and body info fields, `w:`/`W:` lyrics, `%`/`%%` comments, `y` spacers, `x`/`Z`/`X` rests, `&` voice overlay tokens, quoted variant endings, line breaks/continuations, tolerant `strict=False` capture, and railroad diagram rendering: `parse_header`, `parse_body`, `parse_tune`, `render_railroad_diagram`).
* [`measures.py`](measures.py) — Measure grouping and musical resolution (`extract_measures`, `extract_measures_from_tune`, `parse_meter`, `parse_key`, `parse_note`, `parse_unit_duration`, `default_unit_duration`): active `K:`/`M:`/`L:`/`P:` context, bar-scoped accidentals, broken rhythms, general `(p:q:r` tuplets, chords, and multi-measure rests.
* [`playback.py`](playback.py) — Repeat, variant-ending, and `P:` part-order unfolding plus monophonic melody extraction (`play_measures`, `play_tune`, `parse_part_order`, `iter_notes` with tie merging, chord selection, and rest handling strategies).
* [`validate.py`](validate.py) — Diagnostics over AST and resolved measures (`validate_measures`, `validate_lyrics`, `validate_ast`, `validate_body`, `validate_tune`): measure durations with pickup/complementary-bar rules, `w:` syllable/bar alignment, unclosed slurs, undeclared `U:` decorations, multi-voice/overlay notices, and `strict=False` unparsed tokens.
* [`format.py`](format.py) — AST-to-ABC formatter and reflow pass (`format_header`, `format_body`, `format_tune`, `FormatConfig` with opinionated defaults and `FormatConfig.preserve()` for lossless round-tripping): header/bar spacing, bars-per-line reflow (lyric-safe), continuation joining, line-break modernization, ornament/chord simplification, and `P:` part filtering.
* [`lint.py`](lint.py) — Data-driven ABC linter and Ruff-like surgical span-based autofixer (`lint_body`, `lint_tune`, `apply_fixes`, `fix_abc`, `LintFinding`, `TextEdit`) targeting real-world mistakes (`space-before-tie`, `space-in-ending-list`, `non-ascii-whitespace`, `fullwidth-tilde`, `triplet-syntax`, `midline-unbracketed-field`, `incomplete-decoration`, `informal-decoration`, `stray-prose`, `cross-bar-tuplet`, and header checks).

Visual grammar documentation can be generated directly from the live `pyparsing` definitions via `render_railroad_diagram()` (keeping docs derived from code rather than hand-maintained EBNF).

### PEG disambiguation notes

Because PEG ordered choice (`|`) commits to the first matching branch, the grammar relies on a few key disambiguation rules:

1. **Bracket `[` prefix**: `[|` / `[|:` (bar line) → `[X:...]` (inline info field) → `[1` / `[1,3` / `[1-3` / `["Last time"` (variant ending) → `[CEG]` (chord).
2. **Short vs. bracketed endings**: `BAR_AND_ENDING` (e.g. `|1`, `:|2`, `||1`) emits `[BarLineNode, VariantEndingNode]`, matching the AST sequence of bracketed forms (`|[1`, `| [1`, `[1`) so every `VariantEndingNode` sits *after* its bar line (at the start of the measure it labels) while preserving `bracketed: bool`.
3. **Parenthesis `(` prefix**: `(2`–`(9` (with optional `:q:r` tuplet spec) before `(` / `.(` (slur start).
4. **Dot `.` prefix**: `.|` (dotted bar) and `.(` (dotted slur) before `.` (staccato shorthand decoration).
5. **Exclamation `!` prefix**: `!deco!` (delimited decoration, no internal whitespace) before standalone `!` followed by whitespace/EOL (deprecated ABC v2.0 line break).
6. **Line-start `<letter>:`**: body info field lines restrict keys to valid body field letters and guard `:(?![|:])` so a music line starting with `A:|` or `G::` is never misclassified as an info field.
7. **Comments (`%` / `%%`)**: captured directly inside the line grammar so `"100%"` inside chord symbols and escaped `\%` in field values are not truncated, and source `Span` offsets / `ParseException.explain()` carets stay exact.

High-level lazy tune wrapping (`Tune`, `HeaderInfo`) lives in [`pyabc2/tune.py`](../tune.py).

## Goals

Supporting the most common features of the [ABC v2.1 spec](https://abcnotation.com/wiki/abc:standard:v2.1/) that are used for representing the melodies of traditional Celtic and Celtic-adjacent dance music (Irish, Scottish, English, Swedish, etc.).

Basic ABC features that we need include:

* notes and rests
* [bar lines and repeat signs](https://abcnotation.com/wiki/abc:standard:v2.1/#repeat_bar_symbols), including `|1 ` and `:|2 ` endings

Many tunes can be represented with just these features.
Additional features include:

* `~` [decoration](https://abcnotation.com/wiki/abc:standard:v2.1/#decorations) preceding note for indicating rolls
* [chord notation](https://abcnotation.com/wiki/abc:standard:v2.1/#chords_and_unisons) (e.g. `[Dd]` for indicating a double stop)
* [triplet notation](https://abcnotation.com/wiki/abc:standard:v2.1/#duplets_triplets_quadruplets_etc) (e.g. `(3BAG`) for indicating triplets
* endings
* [ties and slurs](https://abcnotation.com/wiki/abc:standard:v2.1/#ties_and_slurs) (`-` following a note ties to the next note, which may be in the following measure; `()` groups, which can be nested, indicate slurs)
* [shorthand duration notation](https://abcnotation.com/wiki/abc:standard:v2.1/#note_lengths) (e.g. `/` = `/2`; `//` = `/4`)
* [broken rhythm](https://abcnotation.com/wiki/abc:standard:v2.1#broken_rhythm) shorthand (`<` or `>` in between two notes)
* [chord symbols](https://abcnotation.com/wiki/abc:standard:v2.1/#chord_symbols) (e.g. `"G"BAG` for indicating a G chord that plays with the `B`)
* key (`K`) and/or meter (`M`) changes [within the tune body](https://abcnotation.com/wiki/abc:standard:v2.1/#use_of_fields_within_the_tune_body) (though on The Session a tune has one primary key/meter, this info is needed for extracting the correct melody and for correctly validating measure durations; can be [inline within `[]`](https://abcnotation.com/wiki/abc:standard:v2.1/#inline_field_definition) or on own line)
* [grace notes](https://abcnotation.com/wiki/abc:standard:v2.1/#grace_notes), often used to indicate piping ornaments
* in-body [part](https://abcnotation.com/wiki/abc:standard:v2.1/#pparts) labels (e.g. `P:A`), which can be combined with usage in header (e.g. `P:ABABCDCD`) to change the playing order
* D.S., D.C., Coda repeat structures
* shorthand repeat notation (`::` = `:| ... |:`, `::|` repeat 2x)
* [variant endings](https://abcnotation.com/wiki/abc:standard:v2.1/#variant_endings) (e.g. `[1-3 <notes> :|`)

The [header](https://abcnotation.com/wiki/abc:standard:v2.1/#tune_header_definition) can be parsed separately from the body. The Session stores the body ABC separately (metadata needed for selected header fields stored separately).

Some things we'd like to be able **to do with the parser**:

* "Play through" the tune (according to repeats, endings, etc.), extracting the full melody
* Extract measures of notes/rests, validate measure durations
* Track what we are _not_ parsing in the input, so that we can log/warn about it
* Create linter and formatter tools for ABC files
* [Generate railroad diagram](https://pyparsing-docs.readthedocs.io/en/latest/HowToUsePyparsing.html#generating-railroad-diagrams)

### Linter/formatter ideas

* Normalizing whitespace usage (configure whether to include space around bar lines or not, space between key and value in header lines, etc.)
* Normalizing note groupings ("beams"; e.g. `B A G` vs `BAG`)
* Putting in repeat signs where they appear to be missing (or just warn)
* Identify/fix incorrect triplet notation (e.g. `3BAG`, `(3BAG)`)
* Remove EOL `\` continuations (optionally)
* Replace `!` (deprecated [symbol for line-break](https://abcnotation.com/wiki/abc:standard:v2.1/#line-breaking_dialects) though recognized by abcjs) with the new `$ ` or real newline (`\n`), or input `I:linebreak` directive
* Optionally remove grace notes, decorations, chords, etc. to focus on the melody
* Optional back ticks between beam elements, to "increase legibility"
* Optionally check for or add the required `X:` (reference number), `T:` (title), `K:` (key) fields to the header (though abcjs has defaults for all of these)
  > For processing as an abc tune, the parsing code is notionally assumed to add empty `X:`, `T:` and `K:` fields, if these are missing. However, since the processing generally takes place internally within a software package, these need not be added in actuality.
* Checking for info fields that override a previous, which ones are allowed to be specified multiple times (like `T:`), etc.

## Not goals

Supporting the entire ABC spec is not a goal.
For example, we don't aim to support transforming into MusicXML or MIDI while preserving all information.

At this time, not aiming to support:

* multiple voices (`V:` lines, `[V:...]` inline fields, and `&` voice overlays are parsed into AST nodes and flagged with `info` diagnostics; overlay voices are ignored in single-voice playback/validation)
* dynamics markings (semantics; `!p!`, `!f!`, etc. are parsed as delimited decorations)
* tempo markings (`Q:` is parsed as an info field node)
* microtonal accidentals
* `%%` stylesheet directive semantics (captured as `CommentNode(is_pseudo=True)`)

Note: `%` comments, `w:`/`W:` lyrics, and `(p:q:r` tuplets are captured in the AST.

## misc.

Note information [parse order](https://abcnotation.com/wiki/abc:standard:v2.1/#order_of_abc_constructs):

> The order of abc constructs for a note is: _\<grace notes>_, _\<chord symbols>_, _\<annotations>_/_\<decorations>_ (e.g. Irish roll, staccato marker or up/downbow), <accidentals>, <note>, <octave>, <note length>, i.e. `~^c'3` or even `"Gm7"v.=G,2`.
>
> Each tie symbol, -, should come immediately after a note group but may be followed by a space, i.e. =G,2- . Open and close chord delimiters, [ and ], should enclose entire note sequences (except for chord symbols), e.g.
> ```
> "C"[CEGc]|
> |"Gm7"[.=G,^c']
> ```
> and open and close slur symbols, (), should do likewise, i.e.
> ```
> "Gm7"(v.=G,2~^c'2)
> ```

Useful new features of pyparsing v3:

* [supports](https://pyparsing-docs.readthedocs.io/en/latest/whats_new_in_3_0_0.html#support-for-left-recursive-parsers) left-recursive and packrat techniques
* PEP-8--compatible (snake case) [names](https://pyparsing-docs.readthedocs.io/en/latest/whats_new_in_3_0_0.html#pep-8-naming)
* [making railroad diagrams](https://pyparsing-docs.readthedocs.io/en/latest/whats_new_in_3_0_0.html#railroad-diagramming)
* type annotations
* improved warning/debug message control (`.set_debug()`, `enable_diag()`, `enable_all_warnings()`, `ParseException.explain()` instance method, etc.)
* `Tag` ParserElement for inserting metadata ([v3.1](https://pyparsing-docs.readthedocs.io/en/latest/whats_new_in_3_1.html#new-features))
* AI best-practices included (v3.3): `pyparsing.show_best_practices()`, `python -m pyparsing.ai.show_best_practices`, or on the web [here](https://raw.githubusercontent.com/pyparsing/pyparsing/refs/heads/master/pyparsing/ai/best_practices.md)
