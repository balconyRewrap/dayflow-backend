# Backend deployment

The production Compose file starts PostgreSQL, Django via Gunicorn, and Caddy. Only Caddy publishes ports. Use a private environment file for deployment. Generate a random secret and database password and set the variables below.

| Variable | Value |
|---|---|
| `DAYFLOW_ALLOWED_HOSTS` | Explicit API hostname, or `localhost` for the local rehearsal. |
| `DAYFLOW_SITE` | Public hostname for automatic TLS, or `localhost` for Caddy's local CA. |
| `DAYFLOW_SECRET_KEY` | Random Django secret of at least 50 characters. |
| `DAYFLOW_DATABASE_PASSWORD` | Random password for the PostgreSQL deployment. |
| `DAYFLOW_BIND` | Defaults to `127.0.0.1`. Set the authorized public interface for deployment. |
| `DAYFLOW_LLM_API_KEY`, `DAYFLOW_STT_API_KEY` | Server-side provider credentials. Keep out of the repository and logs. |
| `DAYFLOW_LLM_MODEL`, `DAYFLOW_STT_MODEL` | Optional configured provider models. |

```sh
docker compose --env-file /path/to/private.env -f compose.production.yaml config --quiet
docker compose --env-file /path/to/private.env -f compose.production.yaml build api
docker compose --env-file /path/to/private.env -f compose.production.yaml run --rm api python backend/manage.py migrate --noinput
docker compose --env-file /path/to/private.env -f compose.production.yaml run --rm api python backend/manage.py check --deploy --fail-level WARNING
docker compose --env-file /path/to/private.env -f compose.production.yaml up -d --wait
```

Check `/healthz` and `/readyz` over HTTPS. For a local rehearsal, copy the proxy's `/data/caddy/pki/authorities/local/root.crt` with Compose and pass it to curl with `--cacert`. For a public deployment, point the site's DNS to the authorized host and route ports 80 and 443 to Caddy. [Caddy HTTPS behavior](https://caddyserver.com/docs/automatic-https).

## Backup, restore and rollback

Use the running deployment's environment file and project name for each command. Store database backups with restricted permissions and an explicit expiration. Test restores in a new database or an isolated deployment before relying on them.

```sh
umask 077
docker compose --env-file /path/to/private.env -f compose.production.yaml exec -T db pg_dump -Fc -U dayflow dayflow > dayflow.dump
docker compose --env-file /path/to/private.env -f compose.production.yaml exec -T db createdb -U dayflow dayflow_restore_check
docker compose --env-file /path/to/private.env -f compose.production.yaml exec -T db pg_restore --exit-on-error -U dayflow -d dayflow_restore_check < dayflow.dump
```

Record and verify the current image and backup before applying migrations. For a compatible rollback, restart the prior image and verify readiness. For a schema-breaking rollback, restore the pre-upgrade backup into an isolated PostgreSQL volume first, verify the prior image against it, then use the restored deployment according to the host's cutover procedure.

Schedule `python backend/manage.py purge_expired` as a maintenance command. It deletes expired credentials and retained assistant details. Preserve study history according to the account's existing controls. Apply the deployment's retention policy to backups and reapply documented deletions after a restore.
