#!/bin/sh
# TRACE staging image entry point: one image, four process modes (TRACE_PROCESS_MODE).
# Only present in images built with --build-arg TRACE_UV_GROUPS=platform; the public demo
# image keeps its own CMD and never runs this file. Docs: docs/infrastructure/staging-image.md
#
#   api       (default) uvicorn, exactly the demo image's command; exec'd (PID 1)
#   worker    job worker(s) for TRACE_WORKER_QUEUES; one queue is exec'd, several supervised
#   combined  uvicorn + workers in one container, supervised (fail fast, see supervise.py)
#   migrate   one-off: alembic upgrade head as TRACE_MIGRATION_DATABASE_URL, then exit
#
# Migrations never run as a side effect of api/worker/combined: several replicas starting
# together must not race on the schema. Run `migrate` once per release, before the rollout.
set -eu

APP_DIR=/app/backend
SUPERVISOR=/app/ops/staging/supervise.py
MODE=${TRACE_PROCESS_MODE:-api}
QUEUES=${TRACE_WORKER_QUEUES:-cpu io}
PORT=${PORT:-8000}

die() {
    printf 'start.sh: %s\n' "$*" >&2
    exit 2
}

is_true() {
    case $(printf '%s' "${1:-}" | tr '[:upper:]' '[:lower:]') in
        1 | true | t | yes | y | on) return 0 ;;
        *) return 1 ;;
    esac
}

# The dev identity seam is refused by the API in production; refuse it here for every mode.
if is_true "${TRACE_DEV_AUTH:-}" && [ "${TRACE_ENV:-production}" = production ]; then
    die "TRACE_DEV_AUTH is test-only and forbidden in production"
fi

need_database() {
    [ -n "${TRACE_DATABASE_URL:-}" ] || die "mode '$MODE' needs TRACE_DATABASE_URL (app role)"
}

check_queues() {
    [ -n "$(printf '%s' "$QUEUES" | tr -d ' ')" ] || die "TRACE_WORKER_QUEUES is empty"
    for q in $QUEUES; do
        case $q in
            cpu | io) ;;
            *) die "unknown queue '$q' in TRACE_WORKER_QUEUES (cpu, io)" ;;
        esac
    done
}

run() { # every mode runs from the backend directory (alembic.ini, app package)
    cd "$APP_DIR"
    exec "$@"
}

case $MODE in
    api)
        run uvicorn app.main:app --host 0.0.0.0 --port "$PORT" --workers 1 --proxy-headers
        ;;
    worker)
        need_database
        check_queues
        set --
        for q in $QUEUES; do
            set -- "$@" python -m app.jobs.worker --queue "$q" ::
        done
        if [ $# -eq 6 ]; then # one queue: no supervisor, the worker is PID 1
            run "$1" "$2" "$3" "$4" "$5"
        fi
        run python "$SUPERVISOR" "$@"
        ;;
    combined)
        need_database
        check_queues
        # The API starts first; workers start once it listens (TRACE_START_TIMEOUT_S).
        set -- --wait-port "$PORT" \
            uvicorn app.main:app --host 0.0.0.0 --port "$PORT" --workers 1 --proxy-headers ::
        for q in $QUEUES; do
            set -- "$@" python -m app.jobs.worker --queue "$q" ::
        done
        run python "$SUPERVISOR" "$@"
        ;;
    migrate)
        [ -n "${TRACE_MIGRATION_DATABASE_URL:-}" ] ||
            die "mode 'migrate' needs TRACE_MIGRATION_DATABASE_URL (migration role, not the app role)"
        run alembic -c "$APP_DIR/alembic.ini" upgrade head
        ;;
    *)
        die "unknown TRACE_PROCESS_MODE '$MODE' (api, worker, combined, migrate)"
        ;;
esac
