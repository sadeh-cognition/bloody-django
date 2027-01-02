# Windows template candidate paths

The [Django 5.2.20 test](https://github.com/django/django/blob/5.2.20/tests/template_tests/test_loaders.py) checks how a loader considers a requested path against two template roots. It tests the spelling of the candidate paths and the case-insensitive directory comparison. The predicate enables it on Windows even though the skip message is worded the other way.

[TemplateLoader.windows_sources](../winpaths/windows_template.blood) takes an explicit current drive. Supply an ordinary template key and a drive such as `C:`. The method preserves spelling and folds ASCII case at path boundaries. It rejects escaping paths, drive-relative keys, different drives, device names, network paths and alternate streams. It does not open files, resolve links or validate access permissions. Avoid using the candidate list to authorize reads.

## Paired verification

On Windows with CPython 3.12 or later run `python scripts/windows_paths.py --work NEWDIR`. For offline use supply the Django archive via `--archive` and the locked wheels via `--wheels`. The runner verifies the input digests before extraction, runs the original method and records the platform, path behavior and outcomes. Compare the resulting files to [the Windows run](../winpaths/reference) from CPython 3.12.10.

On Linux use `python3 -B compatibility/winpaths_ports.py`. This validates the recorded Windows reference and runs the Blood comparison plus two regressions in release and ASan. The Linux verifier cannot rerun the original Windows method or establish native Blood execution on Windows.
