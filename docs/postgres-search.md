# PostgreSQL search in Blood

The optional PostgreSQL adapter adds `pg_search()` to a QuerySet. Use an active `sql.Db` provider. Each operation executes one SQL statement and propagates `sql.Error`. For example, given an articles queryset with fields `title`, `body` and `author_id`, and the author model with field `name`, search a weighted document and return matches in ID order.

```blood
let plan = articles.pg_search()
plan.join("author","author_id",author_model)?
let title = PgSearchVector.new(["title"],.Named("english"),.Some(.A))
let body = PgSearchVector.new(["body","author__name"],.Named("english"),.Some(.D))
let vector = title.add(body)
let words = PgSearchQuery.new("rain garden",.Phrase,.Named("english"))
let query = words.and_q(PgSearchQuery.new("plastic").negate())
let ids = plan.search(vector,query)?
```

The plan snapshots the input queryset. Filtering, slicing and distinctness apply **before** search. Each join must target a direct forward foreign key. A left join keeps articles with no author. The adapter checks names against model metadata and binds text, configuration names and terms as parameters. Use `plan.statement(vector,query)?` to inspect the SQL and parameter list separately.

* `PgSearchQuery.new` accepts `.Plain`, `.Phrase`, `.Web` and `.Raw`. Raw syntax goes to PostgreSQL's `to_tsquery` parser. Prefer plain or web queries for user input. Compose with `and_q`, `or_q` and `negate`. For row-specific queries, use `PgSearchQuery.field("saved_query")`.
* Configuration can be `.Default` (database setting), `.Named("french")` or `.Field("language")`. `plan.lookup("body", query)?` uses the query's configuration for the vector. `plan.find(vector, term)?` builds a plain query with the first vector's configuration.
* A vector casts columns to text, treats nulls as empty strings and separates inputs with spaces. Use `PgSearchVector.expressions([.Value("notice"),.Field("title")])` for literals. Adding vectors preserves each one's configuration and weight.
* For a stored vector, create a native `tsvector` column separately. Declare it as `.Text` in the model metadata for name resolution only. Use `articles.pg_search().refresh("index_text", PgSearchVector.new(["body"]))?` to update selected rows, then `PgSearchVector.stored("index_text")` for search. Refresh requires a plan without joins. Keep this column out of ordinary text projections. Extension installation, indexes, schema creation and automatic refresh triggers are separate database administration tasks.

## Ranking and snippets

```blood
let scores = plan.rank(vector,query,PgRankOptions {
    cover_density: true, normalization: 2, above: .Some(0.0),
    descending: true, limit: .Some(10),
})?
let snippets = plan.headlines("body",query,PgHeadlineOptions {
    config: .Named("english"), start_sel: .Some("<mark>"), stop_sel: .Some("</mark>"),
    max_fragments: .Some(2), min_words: .Some(4), max_words: .Some(15),
})?
```

Ranking and headlines annotate all input rows independently of `search()`. A rank threshold is strict. A nonzero rank alone does not guarantee a full query match. Default ranking sorts ascending by score and ID, and custom weights follow PostgreSQL order D, C, B, A. `headlines` returns nullable text in ID order. Treat its output as untrusted text. Escape document content before rendering, even with custom markers.

## Trigram similarity

Install `pg_trgm` in the application database before using trigram comparisons. The runtime never installs or removes extensions.

```blood
let near = plan.trigram("title","gardn",PgTrigramOptions {
    scoring: .Word, distance: true, threshold: .Some(0.7), limit: .Some(12),
})?
```

Each hit contains the ID, original text and score. Whole-string, word and strict-word similarity have distinct comparison operators and thresholds. `matching` enables the optional database lookup using its configured threshold. `scoring` selects the independent similarity or distance metric. An explicit `threshold` is inclusive, an upper bound on distance or lower bound on similarity. Results sort by best score first, then ID. `concat` can combine literal prefixes and field expressions while retaining the original field in the result.

## Verification scope

The search tests use temporary tables inside pinned transactions. The trigram tests run against both varchar and text, creating and removing the extension only if absent in the disposable test database. The named tests cover 59 Django 5.2.20 search methods and 10 trigram methods. The [headline annotations](postgres-headline.md) use original text with the same token positions and fragment boundaries. Django produced the same six expected snippets on the replacement text on PostgreSQL 16 and 17. Separate native regressions cover custom markers, nulls and fragment delimiters.
