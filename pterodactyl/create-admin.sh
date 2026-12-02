#!/bin/bash
# Create the initial Pterodactyl admin once the panel has finished its migrations.
# Skips creation if any user already exists, so redeploys never change users.
# Never fails the deploy: the panel is usable and an admin can be created manually.

if [ -f ./.env ]; then
  set -a
  . ./.env
  set +a
fi

panel_url="http://127.0.0.1:${PORT:-3000}/auth/login"

# nginx starts only after the migrations finished, so wait for the login page.
ready=0
for i in $(seq 1 54); do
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

user_count=$(docker compose exec -T -e MYSQL_PWD="$MYSQL_PASSWORD" database \
  mysql -u pterodactyl -N -B -e "SELECT COUNT(*) FROM users" panel 2>/dev/null | tr -d '[:space:]')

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
