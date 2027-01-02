# Queries over inherited IDs

Use `DbRelation.parent_key(child, name, parent)` only when the child ID is also a mandatory foreign key to the parent ID. The caller declares this database invariant. The constructor checks model names and field collisions. It does not install a constraint or repair inconsistent data. Use `DbRelation.forward` for other foreign keys.

~~~blood
let places = restaurants.objects().joined([
    DbRelation.parent_key(restaurants,"outlet",outlet)?,
    DbRelation.parent_key(outlet,"site",site)?,
])
let selected = places.matching("outlet__site",Q.compare("city",.Eq,"Leeds"))
let ids = selected.project(["id"])?
let ranked = selected.order_by(["outlet__position"])?.project(["id"])?
~~~

The first projection can join the site directly by ID. The second keeps the outlet because the order uses its position. The optimization requires an unselected shared-key step with a required shared-key successor. A scope, direct predicate, selected field, ordering use or ordinary child relation prevents the shortcut. Full eager loads retain the relation cache.

## Nullable membership

`Q.one_of_nullable("label",[.Some("tea"),.None])` matches the text `tea` and SQL NULL. A null value becomes an explicit `IS NULL` term. Applying `exclude()` negates the entire condition. An empty input matches no rows. The [regressions](../framework/db_parent_keys_tests.blood) exercise null-only and mixed inputs, duplicate nulls, the empty string, serialization, negative filtering and the join boundaries.

These APIs implement the desired outcomes in two Django expected-failure scenarios. They do not reproduce the incorrect SQL from the original expected failures.
