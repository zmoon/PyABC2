# Parser grammar

The {mod}`pyabc2.parse` subpackage uses a layered `pyparsing` PEG grammar targeting the
ABC v2.1 subset used in traditional music: a compact **basic** grammar for core melody
elements and a **full** grammar for complete tune documents.

These railroad diagrams are generated directly from the grammar definitions via
{func}`~pyabc2.parse.render_railroad_diagram`. Click any non-terminal box inside a
diagram to jump to its rule definition.

````{tab} Basic grammar

Core melody body grammar ({func}`~pyabc2.parse.parse_basic_body`).
<a href="railroad/basic.html" target="_blank" rel="noopener">Open full-page diagram ↗</a>

<iframe class="railroad-frame" src="railroad/basic.html" title="Basic ABC parser grammar railroad diagram"></iframe>

````

````{tab} Full grammar

Complete tune document grammar ({func}`~pyabc2.parse.parse_tune`).
<a href="railroad/full.html" target="_blank" rel="noopener">Open full-page diagram ↗</a>

<iframe class="railroad-frame" src="railroad/full.html" title="Full ABC parser grammar railroad diagram"></iframe>

````
