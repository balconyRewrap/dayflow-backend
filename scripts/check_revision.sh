#!/usr/bin/env bash
set -euo pipefail

check_kind=$1
commits_file=$2
failed=0

check_revision() (
  set -e
  cd "$1"
  uv sync --locked
  if [[ "$check_kind" == lint ]]; then
    uv run --locked ruff check .
    uv run --locked ruff format --check .
  else
    export DAYFLOW_DATABASE_NAME="ci_${2:0:16}"
    uv run --locked python -c '
import os
import psycopg
from psycopg import sql
with psycopg.connect(
    dbname="postgres",
    user=os.environ["DAYFLOW_DATABASE_USER"],
    password=os.environ["DAYFLOW_DATABASE_PASSWORD"],
    host=os.environ["DAYFLOW_DATABASE_HOST"],
    port=os.environ["DAYFLOW_DATABASE_PORT"],
    autocommit=True,
) as connection:
    connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(os.environ["DAYFLOW_DATABASE_NAME"])))
'
    uv run --locked python backend/manage.py check
    uv run --locked python backend/manage.py makemigrations --check --dry-run
    uv run --locked python backend/manage.py migrate --noinput
    uv run --locked python backend/manage.py spectacular --file "$RUNNER_TEMP/schema-$2.yaml" --validate --fail-on-warn
    uv run --locked pytest
  fi
)

if [[ "$check_kind" != lint && "$check_kind" != test ]]; then
  exit 2
fi

while IFS= read -r sha; do
  [[ "$sha" =~ ^[0-9a-f]{40}$ ]]
  worktree="$RUNNER_TEMP/dayflow-$sha"
  git worktree add --quiet --detach "$worktree" "$sha"
  printf 'Checking %s on %s\n' "$check_kind" "$sha"
  set +e
  check_revision "$worktree" "$sha"
  result=$?
  set -e
  if [[ "$result" != 0 ]]; then
    printf 'Failed %s on %s\n' "$check_kind" "$sha"
    failed=1
  fi
done < "$commits_file"

exit "$failed"
