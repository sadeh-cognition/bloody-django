# Concurrent PostgreSQL indexes

Run concurrent index operations as separate migration steps on a top-level
`sql.pg.Pooled` provider in autocommit. The schema must already exist.
This example creates a B-tree index on a `Model` called `article`.

```blood
let index = DbIndex { name: "article_topic_idx",table: article.table.clone(),fields: ["topic"] }
let definition = PgOnlineIndex { index,fillfactor: .Some(70) }
let change = PgIndexChange { model_name: "Article",definition }
let proposed = change.state_forwards(article,[])?
change.apply(article,.Auto)?
```

Pass the current index definitions to `state_forwards` and keep the returned
state only once the database change succeeds. Keep the full definition when
removing an index so that reversal can restore its options. For a removal use
`remove: true`. For reversal of either operation call
`change.apply(article,.Auto,true)?`. An explicit transaction scope raises
`PgIndexFailure.Atomic`. Do not bind the provider to an ambient transaction.
The adapter verifies the relation before a drop. Serialize schema changes
and use the same schema search path on every connection in the pool.

B-trees support a fillfactor from 10 to 100. BRIN requires ascending,
non-unique columns without a fillfactor. `reduce` folds an adjacent rename,
or cancels a matching add and removal. `None` leaves both unchanged.
The [adapter tests](../postgres/pg_online_index_tests.blood) verify the
server's index method, field, options and validity before reversal.

There is no automatic integration with the atomic `pg_migrate` runner.
Concurrent DDL is not transactional. Inspect the catalog after interrupted
builds and resolve any invalid indexes before retrying.
