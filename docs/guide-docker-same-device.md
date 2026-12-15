# Ranger: Docker on this PC

## Requirements

- Docker with Compose v2.
- About 3.7 GB for the image. The first build takes several minutes.

## Settings

`.env` is optional and sits next to `docker-compose.yml` (see `.env.example`).

| Variable | Default | Effect |
|---|---|---|
| `SERVICE_PORT` | `29406` | Published port. |
| `SERVICE_BIND` | `0.0.0.0` | Address the port is published on. A loopback address hides Ranger from ServiceHub. |
| `SERVICE_VERSION` | `0.1.1` | Firecrawl Local version to build. Rebuild after a change. |
| `SERVICE_SEARXNG_VERSION` | `2026.12.12-24d2ed53d` | SearXNG image tag for web search. Rebuild after a change. |

Everything else is set on the admin page. See [guide-web-ui.md](guide-web-ui.md).

## Start

```bash
docker compose up -d --build
docker compose logs ranger
```

Open `http://localhost:29406`, enter the setup code from the log and choose an admin password. Then make an access token.

## Updating

`docker compose up -d --build`. Settings, tokens and the key file are in the `ranger_data` volume. Back it up as one unit. `docker compose down -v` deletes it.

Compose also starts `searxng` for web search. It publishes no port. Its settings and generated secret key are in the `searxng_config` volume. That volume keeps the settings from the first start: remove it to take new ones from `searxng/settings.yml`.

## Inside another Compose project

Build the latest release straight from GitHub:

```yaml
build: https://github.com/ScutiToolServices/Ranger.git#release
```

Keep Ranger off networks that hold private services: it loads untrusted pages in a browser. Copy `seccomp_profile.json` and the rest of the service settings from `docker-compose.yml`. A container on the same network can share a token through `RANGER_INTERNAL_TOKEN_FILE`.

## Problems

| Symptom | What to do |
|---|---|
| A private or LAN address is refused | Intended. Turn on **Allow private and LAN addresses** only if you need it. |
| Search shows as offline or fails | `docker compose logs searxng`. Search engines sometimes block a server's address for a while. |
| Every API call is refused | Make an access token on the admin page. |
| Forgotten admin password | `docker compose exec ranger python -m scuti_ranger.service.reset_password` |
