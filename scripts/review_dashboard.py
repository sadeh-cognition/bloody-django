"""Build a standalone HTML and CSV review directory from verified reports."""
import argparse
from collections import Counter, defaultdict
import contextlib
import csv
import hashlib
import io
import json
from pathlib import Path
import re
import shutil
import subprocess

import check_remaining
import plan_progress
import postgres_report as reports
import replay_skips

ROOT = Path(__file__).resolve().parents[1]
TABLES = ("combined-outstanding", "replacement-status", "repeated-bodies", "port-status")
SUMMARIES = ("native", "gis-ports", "gettext-ports", "docutils-ports", "smtp-ports", "cli-ports", "images-ports", "jinja-ports", "yaml-ports", "watchman-ports", "oldsqlite-ports", "mysql80-ports", "geomysql-ports", "postgis-ports", "thirdparty-ports", "oracle-ports", "georuntime-ports", "tracing-ports", "maria105-ports", "gdal39-ports", "winpaths-ports", "zoned-ports", "memcached-ports", "redis-ports", "mariadb-ports", "changelist-ports", "arrays-ports", "docviews-ports", "hashers-ports", "annotations-ports", "postgres-ports-16", "postgres-ports-17")


def records(directory, name):
    with (directory / (name + ".csv")).open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def named_rows(ports, postgres, gis, unresolved, reviews, translations=None, docs=None, smtp=None, cli=None, extensions=None):
    """Match each verified adapter case to its direct source location."""
    index = {p["source_name"]: p for p in ports}
    entries = {p["source_name"]: ("core", "framework/" + p["native_file"], p["line"])
               for p in ports if p["status"] == "ported"}
    for kind, methods in (("postgres", postgres), ("gis", gis), ("gettext", translations or {}),
                          ("docutils", docs or {}), ("smtp", smtp or {}), ("cli", cli or {}), *(extensions or {}).items()):
        for name, (file, line) in methods.items():
            if name in entries:
                raise ValueError(f"Duplicate implementation for {name}")
            folder = "framework" if kind in ("docutils", "cli") else kind
            if kind == "zoned" and file == reports.zoned_ports.FORM_FILE:
                folder = "framework"
            entries[name] = (kind, f"{folder}/{file}", line)
    missing = {p["method"] for p in unresolved}
    flagged = {p["method"] for p in reviews}
    names = set(entries)
    if (len(ports) != len(index) or len(missing) != len(unresolved) or names & missing
            or set(index) != (names | missing) or not flagged <= names):
        raise ValueError("Method inventory does not reconcile with the open list and body review")
    for name in sorted(entries):
        kind, path, line = entries[name]
        review = "Repeated body" if name in flagged else "No match"
        yield (name, kind, path, str(line), index[name]["upstream"], review)


def export_open(out, revision, remaining, historical, probes):
    """Emit one row per open definition even if it appeared in several audits."""
    reviews = defaultdict(set)
    for entry in historical:
        reviews[entry["method"]].add(entry["review"])
    url = f"https://github.com/sadeh-cognition/bloody-django/blob/{revision}/framework/"
    with (out / "open-methods.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(("method", "status", "reference_pass", "django_sqlite", "django_postgres",
                         "supplement", "original_skip", "supplement_details", "audits", "upstream", "blood"))
        for row in remaining:
            method = row["method"]
            source = f'{url}{row["blood_file"]}#L{row["line"]}'
            sqlite, pg = row["django_sqlite"], row["django_postgres"]
            result, reason, details = probes.get(method, ("", "", ""))
            observed = "original" if "passed" in (sqlite, pg) else (
                "supplement" if result == "passed" else "unconfirmed")
            writer.writerow((method, row["status"], observed, sqlite, pg, result, reason, details,
                             " | ".join(sorted(reviews.get(method, []))), row["upstream"], source))


def export_areas(out):
    """Count each definition once across all adapters and overlapping audits."""
    areas = defaultdict(Counter)
    seen = set()
    for table in ("open-methods", "named-adaptations"):
        for row in records(out, table):
            name = row["method"]
            if name in seen:
                raise ValueError(f"Duplicate definition in area summary: {name}")
            seen.add(name)
            counts = areas[name.split(".", 1)[0]]
            counts["definitions"] += 1
            if table == "open-methods":
                counts["open"] += 1
                counts[row["reference_pass"]] += 1
                counts["open_audit_findings"] += bool(row["audits"])
                counts["open_placeholders"] += "placeholders-" in row["audits"]
            else:
                counts["named"] += 1
                counts[row["implementation"]] += 1
                counts["repeated_bodies"] += row["review"] == "Repeated body"
    keys = ("definitions", "open", "original", "supplement", "unconfirmed", "open_audit_findings",
            "open_placeholders", "named", "core", "postgres", "gis", "gettext", "docutils", "smtp", "cli", "images", "jinja", "yaml", "watchman", "oldsqlite", "mysql80", "geomysql", "postgis", "thirdparty", "oracle", "georuntime", "tracing", "maria105", "gdal39", "winpaths", "zoned", "memcached", "redis", "mariadb", "changelist", "arrays", "docviews", "hashers", "annotations", "repeated_bodies")
    with (out / "area-summary.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(("area", *keys))
        for area, counts in sorted(areas.items(), key=lambda item: (-item[1]["open"], item[0])):
            if (counts["open"] != sum(counts[k] for k in ("original", "supplement", "unconfirmed"))
                    or counts["named"] != sum(counts[k] for k in ("core", "postgres", "gis", "gettext", "docutils", "smtp", "cli", "images", "jinja", "yaml", "watchman", "oldsqlite", "mysql80", "geomysql", "postgis", "thirdparty", "oracle", "georuntime", "tracing", "maria105", "gdal39", "winpaths", "zoned", "memcached", "redis", "mariadb", "changelist", "arrays", "docviews", "hashers", "annotations"))):
                raise ValueError(f"Unrecognized reference outcome or adapter in {area}")
            writer.writerow((area, *(counts[k] for k in keys)))


def render(out, revision, remaining, historical, repeated, named, probes=None, notes=None, plan=""):
    if not re.fullmatch(r"[a-f0-9]{7,40}", revision):
        raise ValueError("Use a hexadecimal Git revision")
    probes = probes or {}
    notes = notes or {}
    export_open(out, revision, remaining, historical, probes)
    open_rows = records(out, "open-methods")
    with (out / "open-placeholders.csv").open("w", newline="", encoding="utf-8") as file:
        with (out / "open-methods.csv").open(encoding="utf-8") as src:
            columns = next(csv.reader(src))
        writer = csv.DictWriter(file, columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(r for r in open_rows if "placeholders-" in r["audits"])
    rows = []
    for r, details in zip(remaining, open_rows, strict=True):
        rows.append([0, r["method"], r["status"], "framework/" + r["blood_file"], r["line"],
                     r["upstream"], r["django_sqlite"], r["django_postgres"], *probes.get(r["method"], ("", "", "")), details["audits"],
                     *[notes.get(r["method"], {}).get(key, "") for key in
                       ("category", "detail", "constraint", "parents", "evidence", "classification")]])
    for r in historical:
        tab = {"placeholders": 1, "repetitions": 2, "literals": 5, "fixtures": 6, "rechecks": 7}[r["review"].split("-", 1)[0]]
        rows.append([tab, r["method"], r["status"], r["source"], r["line"], r["upstream"],
                     r["finding"], r["implementation"], r["previous_source"]])
    for r in repeated:
        rows.append([3, r["method"], "inspect", r["source"], r["line"], r["upstream"],
                     r["body_sha256"][:12], r["group_size"], ""])
    for name, kind, path, line, upstream, review in named:
        rows.append([4, name, "ported", path, line, upstream, kind, review, ""])
    n = len(remaining) + len(named)
    counts = f"{len(named):,} of {n:,} methods have named adaptations. {len(remaining):,} remain open"
    observed = sum("passed" in (r["django_sqlite"], r["django_postgres"]) for r in remaining)
    extra = sum(result[0] == "passed" for result in probes.values())
    detail = (f"{observed:,} open methods passed in the original database runs. "
              f"Another {extra:,} passed with additional dependencies. "
              f"{len(remaining)-observed-extra:,} have no pass in the recorded comparison suites. "
              f"A separate review flags {len(repeated):,} credited methods with repeated test bodies.")
    strict = "The strict gate fails." if remaining or repeated else "No open cases in the current inventory."
    payload = json.dumps(rows, separators=(",", ":")).replace("<", r"\u003c")
    html = (TEMPLATE.replace("PLANPANEL", plan).replace("REV", revision).replace("COUNTS", counts)
            .replace("OPENDETAILS", detail).replace("STRICTSTATUS", strict).replace("DATA", payload))
    (out / "index.html").write_text(html, encoding="utf-8")
    with (out / "named-adaptations.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(("method", "implementation", "source", "line", "upstream", "review"))
        writer.writerows(named)
    export_areas(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path, help="New directory for HTML, CSV and evidence")
    parser.add_argument("--revision", help="Source commit for links when running outside a Git checkout")
    args = parser.parse_args()
    rev = args.revision or subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    src = reports.ports.FILES
    audit = io.StringIO()
    with contextlib.redirect_stdout(audit):
        unresolved = reports.verify()
    remaining, historical, repeated, ports = [records(src, table) for table in TABLES]
    names = list(named_rows(ports, reports.postgres_ports.audit(), reports.gis_ports.audit(), remaining, repeated,
                            reports.gettext_ports.audit(), reports.doc_ports.audit(), reports.smtp_ports.audit(), reports.cli_ports.audit(), reports.extensions_audit()))
    discovery = records(src, "discovery")
    expected = {(r["method"], r["upstream"]) for r in remaining
                if {"unobserved", "expected failure"} & {r["django_sqlite"], r["django_postgres"]}}
    if len(discovery) != len(expected) or {(r["method"], r["upstream"]) for r in discovery} != expected:
        raise ValueError("Stale discovery review. Run scripts/review_discovery.py with --archive and --write")
    out = args.destination
    out.mkdir(parents=True, exist_ok=False)
    baseline, extended = ("skips-42e6c3b", "expanded-42e6c3b")
    py314 = "py314-42e6c3b"
    selenium = "selenium-42e6c3b"
    audits = src.parent / "audits"
    for name, digest in (
        (py314, "acb71218a6f98c2abd2c0b0b48202f85ee7175f47bae8c5a95ce3e4d135cd564"),
        (selenium, "ccefedd5c59aaad548dd30306d550e933148d7e5fe8f0d01804ac0ed30716caf"),
        (baseline, "0c34916986f8433d39aea3bf1462f46b6503461595ccbfef2b275918df44dd34"),
        (extended, "a353cf27bfa071b2deb645b6a3313c029dc9464e1e3cccd5d93bdfb3c22dea33"),
    ):
        data = (audits / (name + ".csv")).read_bytes().replace(b"\r\n", b"\n")
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"Historical Django skip data changed for {name}")
    results = replay_skips.supplement(records(audits, extended), records(audits, selenium),
                                      "Selenium with Chrome", "No browsers specified.")
    for row in records(audits, py314):
        environment = ("Python 3.14 · Oracle client arguments only"
                       if row["defining_method"].startswith("dbshell.test_oracle.") else "Python 3.14")
        results = replay_skips.supplement(results, [row], environment)
    probes = replay_skips.review(records(audits, baseline), results,
                                 records(src, "django-runtime"), remaining)
    _, maria_passes = reports.mariadb_ports.baseline()
    for row in remaining:
        name = row["method"]
        if name in maria_passes:
            _, reason, previous = probes.get(name, ("", "", ""))
            detail = "MariaDB 10.11.14" + (" · previously " + previous if previous else "")
            probes[name] = ("passed", reason, detail)
    check_remaining.verify()
    import check_dispositions
    import audit_test_depth
    if check_dispositions.REPORT.read_text() != check_dispositions.render():
        raise ValueError("Stale control evidence")
    if audit_test_depth.REPORT.read_text() != audit_test_depth.render()[0]:
        raise ValueError("Stale test-depth review")
    notes = check_remaining.keyed(audits / "remaining-review.csv")
    plan = plan_progress.export(out, names, notes)
    render(out, rev, remaining, historical, repeated, names, probes, notes, plan)
    shutil.copyfile(audits / "remaining-review.csv", out / "remaining-review.csv")
    shutil.copyfile(audits / "helper-observations.csv", out / "helper-observations.csv")
    for name in ("definition-verdicts", "runner-fixtures", "nested-runner", "helper-controls", "gis-consumer",
                 "runner-evidence", "shared-5083def", "shallow-5083def", "test-depth-review"):
        shutil.copyfile(audits / (name + ".csv"), out / (name + ".csv"))
    for profile in ("xe", "free"):
        shutil.copyfile(audits / "oracle-union" / profile / "union.json", out / f"union-{profile}.json")
    for name in (baseline, extended, selenium, py314):
        shutil.copyfile(audits / (name + ".csv"), out / (name + ".csv"))
    for name in ["discovery.csv", *(t + ".csv" for t in TABLES), *(s + ".json" for s in SUMMARIES)]:
        shutil.copyfile(src / name, out / name)
    plan_progress.summary(out, rev, names, remaining, repeated, unresolved)
    status = "Incomplete Django coverage." if unresolved else "No open methods or repeated bodies."
    (out / "strict.log").write_text(audit.getvalue() + status + "\n", encoding="utf-8")
    print(audit.getvalue(), end="")
    print(out / "index.html")


TEMPLATE = r"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Django port review · Briar</title>
<style>
*{box-sizing:border-box}body{margin:0 auto;padding:30px 4vw 55px;max-width:1450px;background:#f8f8f5;color:#182b28;font:15px/1.5 system-ui,sans-serif}
header,footer,.line,nav{display:flex;align-items:center;justify-content:space-between;gap:14px;flex-wrap:wrap}
h1{font-size:clamp(26px,4vw,48px);letter-spacing:-.05em;margin:.4em 0 .1em;line-height:1.15}p{margin:.5em 0 1em;color:#435652;max-width:84ch}a{color:#006458;text-underline-offset:3px;overflow-wrap:anywhere}
.plan{padding:10px 14px;border:1px solid #becac6;border-radius:6px;margin:14px 0;background:#fff}
.plan summary{font-weight:650;color:#005a4c;cursor:pointer}
.plan table{table-layout:auto}.plan td,.plan th{width:auto;padding:6px 8px}
nav{justify-content:flex-start;gap:3px;border-bottom:1px solid #becac6;margin-top:22px}
button,input,select{font:inherit;background:white;padding:8px 11px;border:1px solid #bbc9c1;border-radius:6px;color:inherit;max-width:100%}button{cursor:pointer}button:disabled{color:#718582;cursor:default}
nav button{background:transparent;font-weight:600;border:0;border-bottom:3px solid transparent;border-radius:0}nav [aria-pressed=true]{color:#005a4c;border-color:#067365}
.line{justify-content:flex-start;margin:16px 0;gap:8px}input{flex:1;min-width:190px}
table{width:100%;border-collapse:collapse;table-layout:fixed}td,th{padding:10px 12px;text-align:left;border-bottom:1px solid #dfe5df;vertical-align:top;overflow-wrap:anywhere}td{background:#fff;font-size:14px}td:first-child{font-family:ui-monospace,monospace;font-size:13px}th{font-size:12px;background:#ebf0ec;color:#4a605b}th:first-child{width:47%}th:last-child{width:15%}footer{margin-top:16px}footer strong{margin-right:auto}.good{color:#006655}.pending{color:#8e4513}
@media(max-width:670px){th,td{font-size:12px;padding:8px 4px}td:first-child{font-size:11px}th:first-child{width:38%}th:last-child{width:18%}nav button{font-size:13px;padding:8px 4px}}
</style>
<header><strong>BRIAR &nbsp; / &nbsp; DJANGO 5.2.20</strong><a href="https://github.com/sadeh-cognition/bloody-django/tree/REV">Revision REV</a></header>
<h1>Remaining Django work</h1>
<p>COUNTS. A named adaptation links a passing Blood test to a Django method. It does not establish full behavior or production readiness.</p>
<p>OPENDETAILS <b>STRICTSTATUS</b></p>
PLANPANEL
<p><a href="definition-verdicts.csv">All roles and controls</a> · <a href="union-xe.json">XE vertex comparison</a> · <a href="union-free.json">Free vertex comparison</a> · <a href="https://github.com/sadeh-cognition/bloody-django/blob/REV/docs/verification-checkpoint.md">Linux and SQLite qualification</a></p>
<p><a href="summary.md">Review summary</a> · <a href="open-methods.csv">Download open methods and evidence</a> · <a href="remaining-review.csv">Reasons and parent tests</a> · <a href="helper-observations.csv">Observed helper calls</a> · <a href="open-placeholders.csv">Open original placeholders</a> · <a href="area-summary.csv">Summary by area</a> · <a href="discovery.csv">Discovery review</a> · <a href="native.json">Core results</a> · <a href="gis-ports.json">GIS</a> · <a href="gettext-ports.json">GNU gettext</a> · <a href="docutils-ports.json">Admin docs</a> · <a href="smtp-ports.json">SMTP</a> · <a href="cli-ports.json">CLI</a> · <a href="images-ports.json">Images</a> · <a href="jinja-ports.json">Jinja</a> · <a href="yaml-ports.json">YAML</a> · <a href="watchman-ports.json">watchman</a> · <a href="oldsqlite-ports.json">SQLite 3.34</a> · <a href="mysql80-ports.json">MySQL 8.0.28</a> · <a href="geomysql-ports.json">Spatial MySQL</a> · <a href="tracing-ports.json">Blood traces</a> · <a href="georuntime-ports.json">GIS runtime</a> · <a href="oracle-ports.json">Oracle</a> · <a href="thirdparty-ports.json">Firebird and ClickHouse</a> · <a href="postgis-ports.json">PostGIS</a> · <a href="maria105-ports.json">MariaDB 10.5</a> · <a href="gdal39-ports.json">GDAL 3.10</a> · <a href="winpaths-ports.json">Windows paths</a> · <a href="zoned-ports.json">zoned</a> · <a href="memcached-ports.json">memcached</a> · <a href="redis-ports.json">redis</a> · <a href="mariadb-ports.json">mariadb</a> · <a href="changelist-ports.json">changelist</a> · <a href="arrays-ports.json">arrays</a> · <a href="docviews-ports.json">docviews</a> · <a href="hashers-ports.json">hashers</a> · <a href="annotations-ports.json">annotations</a> · <a href="postgres-ports-16.json">PostgreSQL 16</a> · <a href="postgres-ports-17.json">PostgreSQL 17</a> · <a href="skips-42e6c3b.csv">Original skips</a> · <a href="expanded-42e6c3b.csv">Expanded replay</a> · <a href="selenium-42e6c3b.csv">Selenium</a> · <a href="py314-42e6c3b.csv">Python 3.14</a> · <a href="strict.log">Strict check</a> · <a href="https://github.com/sadeh-cognition/bloody-django/blob/REV/docs/verification-scope.md">Limits</a></p>
<nav aria-label="Report"><button>Open methods</button><button>Original placeholders</button><button>Repeated helpers</button><button>Current body review</button><button>Named adaptations</button><button>Literal checks</button><button>Fixture checks</button><button>Rechecked methods</button></nav>
<p id="info"></p>
<div class="line"><input type="search" id="search" aria-label="Search methods" placeholder="Search a test name or Blood file">
<select id="area" aria-label="Test area"></select><select id="state" aria-label="Filter results"></select><select id="role" aria-label="Filter open methods by role"></select>
<select id="review" aria-label="Filter open methods by audit">
<option value="">All audit histories</option><option value="any">Flagged in any audit</option>
<option value="placeholders">Original placeholders</option><option value="repetitions">Repeated helpers</option>
<option value="literals">Literal checks</option><option value="fixtures">Fixture checks</option>
<option value="rechecks">Rechecked methods</option><option value="unflagged">Outside these audits</option>
</select><button id="reset">Reset</button></div>
<header><strong aria-live="polite" id="count"></strong><a id="download" href="combined-outstanding.csv" download>Download CSV</a></header>
<table><thead><tr><th>Django method</th><th id="col1">SQLite</th><th id="col2">PostgreSQL</th><th>Blood</th></tr></thead><tbody id="results"></tbody></table>
<footer><strong id="page"></strong><button id="prev">Previous</button><button id="next">Next</button></footer>
<script>
const data=DATA;
const q=x=>document.getElementById(x), tabs=[...document.querySelectorAll('nav button')], per=35;
const search=q('search'),area=q('area'),state=q('state'),role=q('role'),review=q('review');
let which=0,page=0,source=[],filtered=[];
function link(text,url){let a=document.createElement('a');a.textContent=text;if(url.startsWith('https://github.com/'))a.href=url;a.rel='noopener';a.target='_blank';return a}
function show(){
  q('results').replaceChildren();const start=page*per;const end=Math.min(start+per,filtered.length);
  q('count').textContent=filtered.length.toLocaleString('en-US')+' methods';
  q('page').textContent=filtered.length?(start+1)+'–'+end+' of '+filtered.length:'No matches';
  q('prev').disabled=!page;q('next').disabled=end>=filtered.length;
  for(let r of filtered.slice(start,end)){
   const tr=q('results').insertRow(),a=tr.insertCell(),b=tr.insertCell(),c=tr.insertCell(),d=tr.insertCell();
   a.append(link(r[1],r[5]));if(which===1||which===2||which===5||which===6||which===7)b.append(link(r[6],r[8]));else b.textContent=r[6];
   if(!which && r[12]){
     const section=document.createElement('details'), title=document.createElement('summary');
     title.textContent=[r[17],r[12],r[13]].filter(Boolean).join(' · ');
     section.append(title);
     for(const text of [r[14],r[16],r[15]?'Parent tests · '+r[15]:'']){
       if(text){const p=document.createElement('p');p.textContent=text;section.append(p)}
     }
     a.append(section);
   }
   if(!which && r[11]){
     const history=document.createElement('p');
     history.textContent='Audit · '+r[11].split(' | ').map(x=>x.split('-')[0]).join(', ');
     a.append(history);
   }
   if(!which && r[8]){
     const reason=document.createElement('p');
     reason.textContent='Original skip · '+r[9];
     const result=document.createElement('p');
     result.textContent='Extra run · '+r[8]+(r[10]?' ('+r[10]+')':'');
     a.append(reason,result);
   }
   c.textContent=r[7]||(which?'Pending':'Unobserved');
   const target=link(which===3?'Inspect':r[2]==='ported'?'Adapted':r[2]==='partial'?'Partial':'Open','https://github.com/sadeh-cognition/bloody-django/blob/REV/'+r[3]+'#L'+r[4]);
   target.title=r[3]+' line '+r[4];target.className=r[2]==='ported'&&r[7]!=='Repeated body'?'good':'pending';d.append(target)
  }
}
function inReview(row){
 if(which || !review.value)return true;
 const found=row[11];
 if(review.value==='any')return Boolean(found);
 if(review.value==='unflagged')return !found;
 return found.split(' | ').some(name=>name.startsWith(review.value+'-'));
}
function filter(){
 page=0;let term=search.value.toLowerCase().trim();
 filtered=source.filter(r=>inReview(r)&&(!role.value||r[17]===role.value)&&(!term||[r[1],r[3],r[6],r[9],r[10],...r.slice(12)].join(' ').toLowerCase().includes(term))&&(!area.value||r[1].startsWith(area.value+'.'))&&
 (!state.value||(which===4?(state.value==='inspect'?r[7]==='Repeated body':r[6]===state.value):which?(state.value==='adapted')===(r[2]==='ported'):state.value==='expanded'?r[8]==='passed':state.value==='original'?(r[6]==='passed'||r[7]==='passed'):(state.value==='observed')===(r[6]==='passed'||r[7]==='passed'||r[8]==='passed'))));show()
}
function choose(index){
 which=index;tabs.forEach((b,i)=>b.setAttribute('aria-pressed',String(i===index)));source=data.filter(r=>r[0]===index);
 review.hidden=index!==0;review.value='';
 role.hidden=index!==0;role.replaceChildren(new Option('All roles',''));
 if(!index){
  const groups=new Map();
  for(const row of source)if(row[17])groups.set(row[17],1+(groups.get(row[17])||0));
  for(const [name,n] of [...groups].sort((a,b)=>b[1]-a[1]))role.add(new Option(name+' ('+n+')',name));
 }
 search.value='';area.replaceChildren(new Option('All test areas',''));state.replaceChildren(new Option('All results',''));
 for(let s of [...new Set(source.map(r=>r[1].split('.')[0]))].sort())area.add(new Option(s,s));
 state.disabled=index===3; if(index===4){for(const option of ['core','postgres','gis','gettext','docutils','smtp','cli','images','jinja','yaml','watchman','oldsqlite','mysql80','geomysql','postgis','thirdparty','oracle','georuntime','tracing','maria105','gdal39','winpaths','zoned','memcached','redis','mariadb','changelist','arrays','docviews','hashers','annotations','inspect'])state.add(new Option(option==='inspect'?'Needs review':option,option))} else if(index===3){} else if(index){state.add(new Option('Still open','open'));state.add(new Option('Adapted','adapted'))}
 else{state.add(new Option('Passed in Django','observed'));state.add(new Option('Original database passes','original'));state.add(new Option('Passed with extra dependencies','expanded'));state.add(new Option('No passing run','absent'))}
 q('col1').textContent=index===4?'Implementation':index===3?'Body digest':index?'Previous check':'SQLite';q('col2').textContent=index===4?'Body review':index===3?'Uses':index?'Implementation':'PostgreSQL';
 q('download').href=index===4?'named-adaptations.csv':index===3?'repeated-bodies.csv':index?'replacement-status.csv':'combined-outstanding.csv';
 q('download').textContent=index===4?'Download named tests':index===3?'Download review CSV':index?'Download audits':'Download open methods';
 q('info').textContent=index===4?'Follow the Django method and Blood source links to compare individual assertions. The body review only detects repeated text.':index===3?'Credited cases that share a test body. Search for a digest to compare its uses. These methods are separate from the open list.':index?'Historical audit with current results. Follow a previous check to its original source. Audit findings can overlap each other and the open list.':'The database columns show the original Django results. Search a method, source file or skip reason. Extra runs use optional tools and Python versions. They give no Blood credit.';
 filter()
}
tabs.forEach((b,i)=>b.onclick=()=>choose(i));q('reset').onclick=()=>choose(which);
area.onchange=state.onchange=role.onchange=review.onchange=search.oninput=filter;
q('prev').onclick=()=>{page--;show()};q('next').onclick=()=>{page++;show()};choose(0);
</script></html>"""


if __name__ == "__main__":
    main()
