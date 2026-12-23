#!/bin/bash
# Create the initial Pterodactyl admin once the panel has finished its migrations.
# Panel 1.x migrates on startup; panel 2.x never does, so a new 2.x panel is migrated here.
# Skips both if any user already exists, so redeploys never change users or the schema.
# Never fails the deploy: the panel is usable and an admin can be created manually.

if [ -f ./.env ]; then
  set -a
  . ./.env
  set +a
fi

panel_url="http://127.0.0.1:${PORT:-3000}/auth/login"
migrate_cmd="php artisan migrate --seed --force --isolated=1 --no-interaction"

query_panel_db() {
  docker compose exec -T -e MYSQL_PWD="$MYSQL_PASSWORD" database \
    mysql -u pterodactyl -N -B "$@" panel 2>/dev/null | tr -d '[:space:]'
}

# Load the schema of a new 2.x panel. Returns 1 if there is no usable panel to add an admin to.
migrate_new_panel() {
  local users_table="" user_count="" http_code="" output=""

  # Any HTTP response means the entrypoint is done (app key written, caches built). Query the
  # database over TCP: the temporary server used while MariaDB initializes only has a socket.
  while [ "$SECONDS" -lt 150 ]; do
    http_code=$(curl -s -o /dev/null -m 10 -w '%{http_code}' "$panel_url")
    users_table=$(query_panel_db -h 127.0.0.1 -e "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = 'panel' AND table_name = 'users'")
    if [ "$http_code" != "000" ] && [ -n "$users_table" ]; then
      break
    fi
    sleep 5
  done

  if [ "$http_code" = "000" ] || [ -z "$users_table" ]; then
    echo "Panel or database is not ready, skipping migrations and admin creation."
    echo "For a new panel, run: docker compose exec --user nginx panel $migrate_cmd"
    return 1
  fi

  if [ "$users_table" != "0" ]; then
    user_count=$(query_panel_db -h 127.0.0.1 -e "SELECT COUNT(*) FROM users")
    if [ "$user_count" != "0" ]; then
      echo "Users already exist or count unknown (${user_count:-unknown}), skipping migrations and admin creation."
      echo "If you changed the panel version, the database may need migrations: back it up first, then follow https://docs.pterodactyl.io/v2/upgrading/upgrading-from-v1 (from 1.x)"
      echo "or run (from 2.x): docker compose exec --user nginx panel $migrate_cmd"
      return 1
    fi
  fi

  echo "Running the first-start migrations of panel $PTERODACTYL_PANEL_VERSION."
  # As nginx, so that log files created here stay writable for the panel.
  if ! output=$(docker compose exec -T --user nginx panel $migrate_cmd 2>&1); then
    echo "$output" | tail -n 40
    echo "Migrations failed, skipping admin creation. Retry with: docker compose exec --user nginx panel $migrate_cmd"
    return 1
  fi
  echo "Migrations finished."
}

case "${PTERODACTYL_PANEL_VERSION:-}" in
  v2*) migrate_new_panel || exit 0 ;;
esac

# 1.x starts nginx only after its migrations finished, so wait for the login page.
# Stop before POST_START_TIMEOUT (300), which includes the time spent on migrations above.
ready=0
for i in $(seq 1 54); do
  if [ "$SECONDS" -ge 280 ]; then
    break
  fi
  if [ "$(curl -s -o /dev/null -w '%{http_code}' "$panel_url")" = "200" ]; then
    ready=1
    break
  fi
  sleep 5
done

if [ "$ready" != "1" ]; then
  echo "Panel is not ready at $panel_url, skipping admin creation."
  exit 0
fi

user_count=$(query_panel_db -e "SELECT COUNT(*) FROM users")

# Create the admin only on an empty users table; on any other or unknown result do nothing.
if [ "$user_count" != "0" ]; then
  echo "Users already exist or count unknown (${user_count:-unknown}), skipping admin creation."
  exit 0
fi

if docker compose exec -T panel php artisan p:user:make \
  --email="$ADMIN_EMAIL" \
  --username="$ADMIN_USERNAME" \
  --password="$ADMIN_PASSWORD" \
  --name-first=Admin \
  --name-last=User \
  --admin=1 \
  --no-interaction >/dev/null; then
  echo "Created Pterodactyl admin user $ADMIN_USERNAME."
else
  echo "Could not create the admin user, create one with: docker compose exec panel php artisan p:user:make"
fi

exit 0
