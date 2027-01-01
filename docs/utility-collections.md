# Tree nodes, dynamic collections and text conversion

The APIs below are part of `briar`. They work with native Blood data and callbacks. See [HTML utilities](utilities.md) for fragment formatting and escaping.

## Build a condition tree

```blood
let tree = NodeTree.new()
let first = tree.create([.Value(.Text("active"))],"AND")?
let _ = tree.add(first,.Value(.Text("editor")),"OR")?
assert tree.text(first)? == "(OR: (AND: active), editor)"
let second = tree.deepcopy(first)?
tree.negate(second)?
assert !tree.equal(first,second)?
```

Keep each `NodeId` with the `NodeTree` that issued it. Each tree owns its nodes until it is dropped. A shallow copy shares the original child list. `create` with a copied list creates a new list referring to the original children. `deepcopy` duplicates the descendants and preserves shared child identifiers within the new branch. Use `shares_children` to check whether two nodes share their list.

`add` combines adjacent compatible nodes and preserves grouping for mixed connectors or negated children. Attempts to add an ancestor are rejected. Tree display and comparison have depth and traversal limits. The `hash` method returns a deterministic structural fingerprint. It does not expose a process-specific Python integer. Do not retain a fingerprint as an identifier after mutating a tree.

## Collections

`DataValue` represents tagged values, including tuples, lists, sets, bytes and mappings. Mapping keys are strings. Construct the set variants from distinct members in the desired iteration order. `make_hashable` recursively converts mutable sequences to tuples and mappings to tuples of sorted key/value pairs.

```blood
let fields = MultiValueDict.new<DataValue>()
fields.update_data([.Mapping([("tag",.Text("book"))])])?
fields.update_data([],[("tag",.Text("paper"))])?
assert fields.getlist("tag") == [.Text("book"),.Text("paper")]
assert fields.dict() == .Mapping([("tag",.Text("paper"))])
```

- `MultiValueDict.update_data` accepts one mapping or iterable of pairs followed by keyword pairs. It validates the source before applying changes. `dict` projects the last values in key order. For a typed dictionary of any element type, `edit_list` provides scoped mutable access through a callback.
- `CaseInsensitiveMapping.from_data` checks the shape of incoming pairs and requires string keys. `matches` compares against a tagged mapping. `ImmutableList` provides a tuple-style representation and a custom warning. The two immutable collections expose `apply` for rejecting dynamically supplied mutation requests with structured errors.
- `DictWrapper` transforms values on prefixed lookups and supports named `%(key)s` substitutions. `OrderedSet.repr` takes an element formatter.

## Normalize a route pattern

```blood
let forms = normalize_regex(r"^post(?:/(?P<id>\d+))?/$")?
assert forms == [("post/",[]),("post/%(id)s/",["id"])]
```

`normalize_regex` extracts representative reverse patterns and parameter names. It understands positional and named captures, named backreferences, noncapturing groups and optional sections. Character classes choose a representative item. Lookaround assertions contribute no output. Top-level alternatives yield a single empty form. Always verify a proposed URL against the forward route. The limits are 65,536 bytes of input, 64 levels of nesting, 1,024 variants, 4,096 repeats and an expansion work budget. `LazyRegex` compiles on first use and retains its matcher.

## Convert text and bytes

```blood
let codec = TextCodec.new(.Ascii,.Ignore)
assert codec.force_bytes(.Text("voilà"))? == .Bytes(std.bytes.of_str("voil"))
let lazy = codec.register(gettext_lazy("Home"))
assert codec.smart_str(.Promise(lazy))? == .Promise(lazy)
assert codec.force_str(.Promise(lazy))? == .Text("Home")
```

The codec supports UTF-8, Latin-1 and ASCII with strict, ignore or replacement policies. `force_bytes` assumes existing byte strings are UTF-8 when transcoding. `force_view` copies a borrowed byte slice verbatim. Keep message handles with their original codec. Smart conversions preserve these handles, so later changes to the translator remain visible. Set `strings_only` to preserve dates and numeric values. The structured decoding error includes the input bytes. Avoid disclosing that diagnostic if the data is private.

## Normalize and truncate

```blood
assert normalize_nfc("oü") == "oü"
assert Truncator.new("café time").chars(4)? == "caf…"
let headline = Truncator.new("<strong>News and events</strong>")
assert headline.words(2,"…",true)? == "<strong>News and…</strong>"
```

Plain character truncation performs canonical composition and ignores nonzero combining classes when counting length. This differs from counting complete user-perceived grapheme clusters. For trusted HTML set the third argument to `true`. It keeps original start tags, decodes entities, escapes text nodes and closes still-open tags on truncation. It accepts up to 5,000,000 input bytes and 512 open elements. This mode preserves markup and must not be used to sanitize untrusted input. The supplied replacement string is application-controlled. `%(truncated_text)s` marks where to place the shortened content.

Use `LoremGenerator.new(seed)` to produce repeatable placeholder words, sentences and paragraphs. You can supply `randint`, `choice` or `sample` callbacks to control generation. Their mutable record belongs to that generator.

## Multi-value mappings

`CaseInsensitiveMapping.duplicate()` borrows the same immutable mapping. `MultiValueDict.duplicate()` gives each copy its own rows. For nested handles, `deep_duplicate` accepts a mutable object store and a callback that copies each referenced object. The callback can memoize aliases. `from_mapping` accepts typed scalar, null and list entries. `from_text_mapping` additionally implements Django’s raw string indexing convention. A raw string is indexed by Unicode character and retains its scalar representation. Use `getlist_or` to distinguish a missing key from a stored null and an empty list.

`MultiValueDict<str>.pickle()` writes the ordered list state used by Django. `MultiValueDict.unpickle` parses the single-frame text mapping layout of protocols 4 and 5 with a 65,535-byte input limit and 1 MiB budget for repeated strings. It rejects other classes, callbacks, trailing data and non-list state. Use this narrow interchange format only for trusted application data. Broader Python serialization, including multiple frames and arbitrary objects, remains outside this codec.

From `compatibility`, run `uv run --locked python ../scripts/check_multivalue.py` for the two-way Django/Blood comparison.

## Reproduce the checks

Use Python 3.12 with Unicode 15.0.0 to regenerate the checked-in canonical tables. The runtime has no Python dependency. The [Unicode license](../compatibility/LICENSE.Unicode) covers the data. The [Django license](../compatibility/LICENSE.Django) covers the ported test fixtures.

```sh
python3.12 compatibility/unicode_norm.py --check
cd framework
blood test --frozen --engine native utils_{collections,encoding,lorem,nfc,regex,tree,truncator}*tests.blood
```

Omit `--check` to write a fresh table. The test command uses Bash brace expansion.
