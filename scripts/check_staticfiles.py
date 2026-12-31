"""Exercise the public static-file API in a generated site on a private Linux filesystem."""
from __future__ import annotations

import os
from pathlib import Path
import re
import stat
import tempfile

from check_apps import POLLS, command


BLOOD = r'''namespace site

test "a generated site collects files and binds a loaded manifest across the package boundary" {
    provide { std.sys.Host } {
        let cfg = briar.StaticSettings {
            dirs: [briar.StaticLocation { root: "__HOST__/project" }],
            apps: ["__HOST__/polls"],
            root: .Some("__HOST__/dist"),
        }
        let plan = cfg.collectstatic(briar.CollectOptions { dry_run: true, manifest: true })?
        assert plan.copied.len() == 2 && !std.sys.Fs.exists("__HOST__/dist")?
        let report = cfg.collectstatic(briar.CollectOptions { manifest: true })?
        assert report.copied == plan.copied
        let paths = briar.StaticManifestStore { root: "__HOST__/dist" }.load_manifest()?
        let urls = briar.StaticUrls { manifest: .Some(paths.clone()) }
        let ctx = briar.Context.new()
        urls.bind(mut ctx)
        let rendered = briar.render_template("{% load static from static %}{% static 'css/site.css' %}",ctx)?
        assert rendered.starts_with("/static/css/site.") && rendered.ends_with(".css")
        assert urls.url("polls/⊗.txt")?.contains("%E2%8A%97")
        assert std.sys.Fs.read_text("__HOST__/dist/polls/⊗.txt")? == "asset"
        let cache = briar.StaticFinderRegistry.new(cfg)
        let finder = cache.get_finder("django.contrib.staticfiles.finders.FileSystemFinder")?
        assert finder.find("css/site.css")?.paths.len() == 1
        for location in ["filelinks","dirlinks","hardlinks"] {
            cfg.dirs = [briar.StaticLocation { root: "__HOST__/$location" }]
            assert (try cfg.collectstatic()) is .Err(.UnsafePath)
        }
        cfg.dirs = [briar.StaticLocation { root: "__HOST__/project" }]
        cfg.root = .Some("__HOST__/outputlinks")
        assert (try cfg.collectstatic()) is .Err(.UnsafePath)
        assert !std.sys.Fs.exists("__HOST__/outside/site.css")?
        assert std.sys.Fs.read_text("__HOST__/outside/marker")? == "keep me"
    }
}
'''


def verify(work: Path) -> None:
    if (
        work.stat().st_uid != os.getuid()
        or stat.S_IMODE(work.stat().st_mode) != 0o700
        or not re.fullmatch(r"/tmp/briar-statics-[a-zA-Z0-9_-]+", str(work))
    ):
        raise RuntimeError("Expected a private Linux temporary directory")
    for folder in (
        "project/css", "polls/static/polls", "outside", "filelinks", "dirlinks",
        "hardlinks", "outputlinks",
    ):
        (work / folder).mkdir(parents=True)
    (work / "project/css/site.css").write_text("body { color: red }", encoding="utf-8")
    (work / "polls/static/polls/⊗.txt").write_text("asset", encoding="utf-8")
    marker = work / "outside/marker"
    marker.write_text("keep me", encoding="utf-8")
    (work / "filelinks/alias").symlink_to(marker)
    (work / "dirlinks/css").symlink_to(marker.parent, target_is_directory=True)
    (work / "hardlinks/alias").hardlink_to(marker)
    (work / "outputlinks/css").symlink_to(marker.parent, target_is_directory=True)
    site = work / "site"
    command(POLLS, "startproject", site)
    case = site / "app/host_static_tests.blood"
    case.write_text(BLOOD.replace("__HOST__", str(work)), encoding="utf-8")
    command("blood", "test", "--frozen", "--engine", "native", cwd=site)
    assert marker.read_text(encoding="utf-8") == "keep me"
    assert list(marker.parent.iterdir()) == [marker]
    assert (work / "dist/staticfiles.json").is_file()
    print("PASS  generated site collects static files, renders versioned URLs and refuses filesystem links")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="briar-statics-", dir="/tmp") as directory:
        verify(Path(directory))
