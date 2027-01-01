# PostgreSQL search snippets

The [optional adapter](../postgres/) can annotate several fields with PostgreSQL's `ts_headline` in one query. Start with a [search plan](postgres-search.md) under a live `sql.Db` provider. This example assumes a queryset named `articles` with `title` and `body` fields.

```blood
let plan = articles.pg_search()
let query = PgSearchQuery.new("orchard",.Plain,.Named("english"))
let title = PgHeadlineExpression.plain("title","orchard","english")
let body = PgHeadlineExpression.new(.Field("body"),query,PgHeadlineOptions {
    config: .Named("english"),
    start_sel: .Some("<mark>"), stop_sel: .Some("</mark>"),
    max_fragments: .Some(2), min_words: .Some(4), max_words: .Some(15),
    fragment_delimiter: .Some(" … "),
})
let matching = PgHeadlineMatch {
    vector: PgSearchVector.new(["title","body"],.Named("english")),
    query: query.clone(),
}
let rows = plan.annotate_headlines([title,body],.Some(matching))?
```

Rows are ordered by ID. Each `PgHeadlineRow` contains an `id` and a `snippets` vector in expression order. A null document produces a missing snippet. Omit the second argument to annotate all rows selected by the base queryset. When given, the additional match applies after the queryset's filters and slice.

The plain constructor converts the column name to a field reference and the term to a plain query using the database's default parser. Its third argument configures the snippet parser independently. The typed constructor accepts a field, a joined column or a bound literal such as `.Value("Orchard notes")`. Use `PgSearchQuery.field("saved_term")` for row-specific terms. Use `highlight_all` to return the full document or `short_word` to control fragment boundaries.

`plan.headline_statement(expressions,matching)?` returns the statement and its parameter list separately. The adapter checks identifiers and binds document literals, query values, named configurations and options. Marker strings follow the same restrictions as `plan.headlines`. **Treat snippets as untrusted text.** They can contain source HTML. Escape before inserting them into an HTML page.

## Verification

The [six additional Django 5.2.20 ports](../postgres/pg_headline_tests.blood) use synthetic text and new query words. They preserve all 36 token lengths, capitalization, English stop-word positions, punctuation, matched occurrences and fragment boundaries. Their checks compare complete expected snippets or the upstream highlight-all substring with its trailing space. The pinned Django originals run separately with their own fixture. Three adapter regressions cover parameter binding, invalid input, nulls, multiple expressions and separate matching. Run `python3 postgres/test_pg.py --version 16 --upstream` and repeat with version 17.
