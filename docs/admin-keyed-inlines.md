# Editing related rows with custom primary keys

Use `AdminInlineEditor.view` on the admin add and change routes of a registered parent. Keep the framework's CSRF middleware in front of this handler. It checks an active staff superuser session and uses the existing admin permission, history and page types. It provides a separate editor for a parent with one editable `name` column. Use only application-controlled declarations for the models and child tables.

~~~blood
let editor = AdminInlineEditor { parent: collector,groups: [
    AdminKeyedInline { table: "widget",foreign: "owner" },
    AdminKeyedInline { table: "doohickey",foreign: "owner",primary: .Text,key: "code",key_length: 10 },
    AdminKeyedInline { table: "category",foreign: "collector",value: "order",positive_integer: true },
] }
let page = editor.view(site,request,mut db)?
~~~

The application creates the tables and their constraints. The [collector fixture](../framework/admin_keyed_tests.blood) shows the required schema for the three groups above and examples with an explicit automatic key, an integer key named `index` and a separate inherited row.

* Each group edits one value. A group can also include a checkbox and a required file. With `.ParentLink` the shared value lives in the base table with an integer `id`. Set `foreign_on_base` if the reference to the parent lives there too. Identical group prefixes receive a suffix beginning at `-2`.
* `get_formset_kwargs` receives the request, parent id (zero for a new parent), group and resolved prefix. It can supply an initial value and an extra form count. Submitted values take precedence on redisplay.
* The handler accepts at most 24 groups and 100 forms per group. It verifies the management counts and matches submitted keys against the current children of that parent. Existing keys are immutable. Changes to group membership require a fresh form. The editor does not detect concurrent changes to the values of an existing row.
* Parent changes, parent history and related records use one SQLite transaction. This editor supports additions and updates. Inline deletion, row-level permission callbacks, arbitrary child forms and detailed per-child log entries are outside its scope.
* For file fields, supply a non-overwriting `FileStorage` with an application-owned private root. New files get opaque generated names. Previous references survive an empty file input. The handler attempts to remove new files if the transaction fails. A crash, a failed cleanup or a later rollback of an outer transaction can leave an orphan. Plan reconciliation and retain existing files while another record might still reference them.

Run `blood test --frozen --engine native admin_keyed*tests.blood` from `framework`. The [file tests](../framework/admin_keyed_files_tests.blood) and [shared parent tests](../framework/admin_keyed_join_tests.blood) exercise validation, redisplay, edit isolation and rollback.
