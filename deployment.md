# Deployment

## Docker

From a clone of the repo, on the `release` branch for the latest release:

```bash
git clone -b release https://github.com/ScutiToolServices/Ranger.git
cd Ranger
docker compose up -d --build
docker compose logs ranger
```

Open `http://<host>:29406`, enter the setup code from the log and choose an admin password. Then make an access token.

The image is about 3.7 GB and the first build takes several minutes.

## Settings before start

`.env` is optional. See `.env.example`.

| Name | Default | Meaning |
|---|---|---|
| `SERVICE_PORT` | `29406` | Host port |
| `SERVICE_BIND` | `0.0.0.0` | Address the port is published on. A loopback address hides Ranger from ServiceHub |
| `SERVICE_VERSION` | `0.1.1` | Firecrawl Local version to build. Rebuild after a change |

Everything else is set on the [admin page](docs/guide-web-ui.md).

## Update

```bash
git pull
docker compose up -d --build
```

## Inside another Compose project

Build the latest release straight from GitHub:

```yaml
build: https://github.com/ScutiToolServices/Ranger.git#release
```

Keep Ranger off networks that hold private services: it loads untrusted pages in a browser. Copy `seccomp_profile.json` and the rest of the service settings from `docker-compose.yml`. A container on the same network can share a token through `RANGER_INTERNAL_TOKEN_FILE`.

## Data

Settings, tokens and the key file are in the `ranger_data` volume. Back it up as one unit. `docker compose down -v` deletes it.
