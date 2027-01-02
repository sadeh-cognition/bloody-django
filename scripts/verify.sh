#!/usr/bin/env bash
# Run from any path in a Linux checkout or under WSL.
set -euo pipefail
edge=0 browser=0 gettext=0 postgres=0 load=0
native_flags=()
for option in "$@"; do
  case "$option" in
    --edge) edge=1 ;;
    --browser) browser=1 ;;
    --gettext) gettext=1 ;;
    --postgres) postgres=1 ;;
    --load) load=1 ;;
    --all-sanitizers) native_flags=(--all-sanitizers) ;;
    *) printf 'Unknown verification flag %s\n' "$option" >&2; exit 2 ;;
  esac
done
ROOT="$(cd -- "$(dirname -- "$0")/.." && pwd)"
cd "$ROOT"
python3 scripts/test_native_reports.py
python3 scripts/test_pending.py
python3 scripts/test_postgres_ports.py
python3 scripts/test_gis_ports.py
python3 scripts/test_gettext_ports.py
python3 scripts/test_doc_ports.py
python3 scripts/test_cli_ports.py
python3 scripts/test_optional_ports.py
python3 scripts/test_platform_ports.py
python3 scripts/test_control_pairs.py
python3 scripts/test_pair_mutations.py
python3 scripts/test_helper_controls.py
python3 scripts/test_smtp_ports.py
python3 scripts/test_gettext_controls.py
python3 scripts/test_repeated_bodies.py
python3 scripts/test_review_dashboard.py
python3 scripts/test_replay_skips.py
python3 scripts/test_review_matches.py
python3 scripts/test_review_discovery.py
python3 scripts/test_remaining.py
python3 scripts/test_redis_startup.py
python3 scripts/test_qualify_local.py
python3 scripts/test_oracle_union.py
python3 scripts/test_runner_evidence.py
python3 scripts/check_runner_evidence.py
python3 scripts/test_depth_screen.py
python3 scripts/audit_test_depth.py
python3 scripts/test_sql_ports.py
python3 scripts/check_sql_ports.py
python3 scripts/test_unconditional.py
python3 scripts/test_dispositions.py
python3 scripts/check_dispositions.py
python3 scripts/test_project_workflow.py
python3 compatibility/port_status.py --check-index
python3 scripts/outstanding.py
cd "$ROOT/migrationwriter"
blood lint --frozen
BLOOD_NO_VERDICT_CACHE=1 blood test --frozen --engine native --release
BLOOD_NO_VERDICT_CACHE=1 blood test --frozen --engine native --asan
cd "$ROOT/framework"
blood --version | grep -F 'blood 0.0.26 '
blood pkg fetch
blood check --frozen
blood lint --frozen
cd "$ROOT/compatibility"
export UV_PROJECT_ENVIRONMENT="$HOME/.cache/briar/reference"
uv run --locked python upstream.py --ports
uv run --locked python port_status.py "${native_flags[@]}"
python3 ../scripts/port_report.py --csv reports/port-areas.csv --check-doc
python3 ../scripts/test_port_document.py
python3 ../scripts/test_runtime_report.py
python3 ../scripts/runtime_report.py --csv reports/runtime-areas.csv
python3 ../scripts/runtime_report.py --check
cd "$ROOT/framework"
blood build --frozen -o polls
cd "$ROOT"
python3 scripts/check_accounts.py
python3 scripts/check_storage.py
python3 scripts/check_fixture_compression.py
python3 scripts/check_serializer_data.py
(cd compatibility && uv run --locked python ../scripts/check_multivalue.py)
(cd compatibility && uv run --locked python ../scripts/check_route_segments.py)
python3 scripts/check_staticfiles.py
python3 scripts/check_mail.py
python3 scripts/check_apps.py
(cd compatibility && uv run --locked python -B ../scripts/check_project_workflow.py)
python3 -B scripts/test_snapshot.py
python3 -B scripts/check_snapshot.py
python3 -B scripts/check_concurrent_writers.py
if (( edge )); then
  python3 scripts/check_deployment.py
  python3 -B scripts/check_health_events.py
  python3 scripts/check_recovery.py --report compatibility/reports/recovery.json
fi
cd compatibility
BRIAR_WORKERS=0 uv run --locked python check.py --upstream --report reports/comparison.json
BRIAR_WORKERS=4 uv run --locked python compare.py --concurrency 16 --report reports/workercomparison.json
python3 ../scripts/check_comparisons.py
if (( browser )); then
  export UV_PROJECT_ENVIRONMENT="$HOME/.cache/briar/browser"
  uv run --locked --extra browser python browser_smoke.py
  uv run --locked --extra browser python popup_smoke.py
fi
if (( gettext )); then
  export UV_PROJECT_ENVIRONMENT="$HOME/.cache/briar/reference"
  uv run --locked python gettext_ports.py
fi
if (( postgres )); then
  python3 ../postgres/test_pg.py --upstream --version 16
  python3 ../postgres/test_pg.py --upstream --version 17
  expected_work=$(mktemp -d)
  uv run --locked --extra postgres python -B expected_failures.py --reports "$expected_work/replay"
  cp "$expected_work/replay/expected-failures.json" ../expected/
  python3 -B ../scripts/test_expected_failures.py
  export UV_PROJECT_ENVIRONMENT="$HOME/.cache/briar/reference"
  uv run --locked --extra postgres --extra gis python gis_ports.py
  uv run --locked --extra postgres --extra gis python -B georuntime_ports.py
  spatial_work=$(mktemp -d)
  uv run --locked --extra postgres --extra gis python -B ../scripts/check_spatial_project.py --reports "$spatial_work/results"
  cp "$spatial_work/results/spatial-project.json" ../examples/spatial/observations.json
fi
if (( postgres || gettext )); then
  export UV_PROJECT_ENVIRONMENT="$HOME/.cache/briar/reference"
  uv run --locked --with docutils==0.23.2 python doc_ports.py
  uv run --locked --with Pillow==13.0.0 python optional_ports.py images
  uv run --locked --with Jinja2==3.1.6 python optional_ports.py jinja
  uv run --locked --with PyYAML==6.0.5 python optional_ports.py yaml
  uv run --no-project --python 3.14.2 --with Django==5.2.20 --with numpy==2.6.0 python -B optional_ports.py arrays
  uv run --locked --with docutils==0.23.2 python -B optional_ports.py docviews
  uv run --locked --with bcrypt==5.1.0 --with argon2-cffi==25.1.0 python -B optional_ports.py hashers
  uv run --locked --with bcrypt==5.1.0 --with argon2-cffi==25.1.0 python -B ../scripts/check_account_interop.py
  uv run --no-project --python 3.14.2 --with Django==5.2.20 python -B optional_ports.py annotations
  uv run --no-project --python 3.14.2 --with 'asgiref>=3.8.1,<4' --with sqlparse --with oracledb==26.2.0 python -B cli_ports.py
  uv run --locked --with aiosmtpd==1.4.6 python smtp_ports.py
  uv run --locked --with aiosmtpd==1.4.6 python smtp_comparison.py
  python3 ../scripts/check_browser_fixtures.py
  uv run --locked --with selenium==4.55.0 --with Pillow==13.0.0 --with tzdata==2026.6 python -B changelist_ports.py
  if (( postgres )); then
    uv run --locked python -B mariadb_ports.py
  fi
  python3 -B watchman_ports.py
  if (( postgres )); then
    python3 -B oldsqlite_ports.py
    uv run --locked python -B gdal39_ports.py
  fi
  uv run --locked python -B tracing_ports.py
  uv run --locked python -B control_pairs.py
  uv run --locked python -B control_pairs.py --probe-slice
  python3 -B winpaths_ports.py
  if (( postgres )); then
    uv run --locked python -B mysql80_ports.py
    uv run --locked python -B geomysql_ports.py
    uv run --locked --extra postgres python -B postgis_ports.py
    uv run --locked python -B maria105_ports.py
    python3 -B thirdparty_ports.py
    uv run --locked --with oracledb==26.2.0 --with Pillow==13.0.0 python -B oracle_ports.py
    uv run --locked --with oracledb==26.2.0 python -B ../scripts/check_oracle_project.py
  fi
  uv run --locked python -B zoned_ports.py
  uv run --locked python -B ../scripts/check_zoned_templates.py
  python3 -B redis_ports.py
  python3 -B memcached_ports.py
  uv run --no-project --python 3.13.11 --with Django==5.2.20 --with redis==5.2.1 python3 -B ../scripts/check_redis_interop.py
fi
# The combined report consumes fresh evidence from both groups.
if (( postgres && gettext )); then
  python3 ../scripts/postgres_report.py --write
  python3 ../scripts/check_remaining.py
else
  printf '%s\n' 'Partial verification. Combined reports were not refreshed. Use both --postgres and --gettext to rebuild them.' >&2
fi
if (( load )); then
  python3 ../scripts/check_load.py --seconds "${BRIAR_LOAD_DURATION:-120}" --report reports/load.json
  python3 ../scripts/test_workload.py
fi
