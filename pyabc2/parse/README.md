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

## Supported ABC v2.1 features

Targets the [ABC v2.1 spec](https://abcnotation.com/wiki/abc:standard:v2.1/) subset used for melodies of traditional Celtic and Celtic-adjacent dance music (Irish, Scottish, English, Swedish, etc.):

* **Notes & rests:** pitches, accidentals (`^`, `^^`, `_`, `__`, `=`), octaves (`,`, `'`), shorthand durations (`2`, `/`, `//`, `/3`, `3/`, `3/2`), visible/invisible/multi-measure rests (`z`, `x`, `Z`, `X`), and spacers (`y`)
* **Rhythm & articulation:** broken rhythms (`>`, `<`, `>>`, `<<`, `>>>`, `<<<`), general `(p:q:r` tuplets (including compound `6/8`/`9/8`/`12/8` defaults), ties (`-`, merged by default in `iter_notes`), nested/dotted slurs (`()`, `.()`), grace notes (`{g}`, `{/g}`), and backticks (`` ` ``)
* **Decorations & chords:** shorthand (`~`, `.`, `H`, `L`, `M`, `O`, `P`, `S`, `T`, `u`, `v`, plus abcjs `J` slide-up), delimited (`!deco!`, `+deco+`), `U:` user-defined decorations, chord symbols (`"G"`), and simultaneous chords (`[CEG]`, `[D2d]2`)
* **Structure & repeats:** all ABC v2.1 bar lines and repeat signs (including `::` and `::|` / `|::` triple repeats), short/bracketed/range/quoted variant endings (`|1`, `:|2`, `[1-3`, `[1,3`, `["Last"`), header `P:` playing order (`P:ABABCDCD`, `P:(AB)2C`) + in-body `P:` labels, and separate header/body parsing
* **Context & metadata:** line and inline `K:` (including `none`, `HP`/`Hp`, clefs/modifiers), `M:` (`C`, `C|`, `(2+3)/8`, `none`), and `L:` changes, bar-scoped accidentals, `w:`/`W:` lyrics, `%`/`%%` comments, and `+:` field continuations
* **Tooling:** tolerant `strict=False` unparsed-token tracking, measure duration & lyric validation, opinionated + lossless AST formatting/reflow (`FormatConfig`), Ruff-like linting with surgical span-based autofixes, and `render_railroad_diagram()`

## Next steps

* **ABC files / tunebooks:** multi-tune `.abc` file parsing (`parse_file` with file headers and tune splitting, replacing ad-hoc splitting in `sources/`) and file-level linting (e.g. unique `X:` reference numbers)
* **Playback & melody:** `chord_strategy="closest"` (pick chord note nearest neighboring melody pitches), opt-in D.S./D.C./Coda/Fine jump unfolding, and an optional `iter_melody()` / `Rest` stream if explicit silence gaps are needed alongside `iter_notes()`
* **Measures & display:** musical `Measure.number` (pickup = 0, 1-based full bars) alongside 0-based `Measure.index`, measure slice selection and corresponding replacement (for applying variations) by number or part-based label (e.g. `A-M6`, `B-M2`, using explicit `P:` labels, repeat/double-bar sections, or tune-type + measure-count heuristics when written without section bars), full-fidelity AST/span measure formatting (matching `format_tune`), and prettier `Tune.print_measures` display
* **Formatter:** header field sorting (respecting ABC v2.1 `X` first, `T` second, `K` last with a clean canonical order like `X, T, C, ..., R, M, L, ..., K`), meter-aware beam grouping (`B A G` ↔ `BAG`, directly via `BeamBreakNode` without adding beam groups to the AST), `I:linebreak $` mode (marking original staff breaks with `$` while reflowing source lines independently via `bars_per_line`), and backtick insertion/stripping
* **Linter:** heuristic detection of missing repeat signs (e.g. `|1 ... :|2` without opening `|:`), single-tune vs. file-level `X:` handling, and optional autofix for missing required header fields (`X:`, `T:`, `K:`)
* **Testing:** differential validation of `play_measures()` / `iter_notes()` pitches and durations against `abcjs` without browser audio or DOM via `ABCJS.parseOnly(abc)[0].setUpAudio({ chordsOff: true })` (using the existing `nodejs_wheel` + `abcjs` setup in `pyabc2/abcjs/headless`)
* **CLI:** command-line entry point (`pyabc2 lint` / `pyabc2 format` / `pyabc2 check`)
* **Performance:** optional faster parser backend (e.g. Rust/PyO3) targeting the same `pyabc2.parse.ast` dataclasses if full-corpus throughput ever needs a boost

## Out of scope

**Not planned:**
* Full ABC spec compliance or lossless conversion to MusicXML/MIDI
* Engraving/layout semantics (`%%` stylesheet directives, `I:linebreak` layout rules) — `%%` directives are captured as `CommentNode(is_pseudo=True)` for round-tripping
* Performance-rendering semantics for dynamics (`!p!`, `!f!`) or tempo (`Q:`) — parsed as decorations / info fields
* Microtonal accidentals

**Not currently targeted (parsed into the AST, could revisit later):**
* Multiple voices (`V:` lines, `[V:...]` inline fields, and `&` voice overlays are captured and flagged with `info` diagnostics; overlays are ignored in single-voice playback)
* `K:` pitch transposition modifiers (`transpose=`, `octave=`, `clef=treble-8` — stripped during key resolution rather than shifting sounding pitch)

## Reference: ABC construct order

Per [ABC v2.1 §4.18 (Order of ABC constructs)](https://abcnotation.com/wiki/abc:standard:v2.1/#order_of_abc_constructs):

> The order of abc constructs for a note is: _\<grace notes>_, _\<chord symbols>_, _\<annotations>_/_\<decorations>_ (e.g. Irish roll, staccato marker or up/downbow), _\<accidentals>_, _\<note>_, _\<octave>_, _\<note length>_, i.e. `~^c'3` or even `"Gm7"v.=G,2`.
>
> Each tie symbol, `-`, should come immediately after a note group but may be followed by a space, i.e. `=G,2- `. Open and close chord delimiters, `[` and `]`, should enclose entire note sequences (except for chord symbols), e.g. `"C"[CEGc]|`, `|"Gm7"[.=G,^c']`, and open and close slur symbols, `()`, should do likewise, e.g. `"Gm7"(v.=G,2~^c'2)`.
