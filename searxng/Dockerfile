# SearXNG for Ranger: builds on its own (docker build searxng) and from a git subfolder
# (build: https://github.com/ScutiToolServices/Ranger.git#release:searxng).
# The tag is the ARG default, so no build arg is needed; docker-compose.yml can override it.
ARG SEARXNG_VERSION=2026.12.12-24d2ed53d
FROM docker.io/searxng/searxng:${SEARXNG_VERSION}

# The image's entrypoint copies this template to /etc/searxng/settings.yml on first start and
# writes a generated secret key into it there, in the named volume. Nothing else is added: no
# own entrypoint script, so the upstream image stays the only thing to keep up to date.
COPY --chown=977:977 settings.yml /usr/local/searxng/settings.template.yml
