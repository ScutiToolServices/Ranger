# Admin page guide

Open `http://<host>:29406`.

## First run

Enter the setup code from the log (`docker compose logs ranger`) and a new admin password of at least 12 characters.

## Engine status

Shows which engines work, and how many crawl jobs are running and waiting. Press **Refresh** to read it again.

## Engine settings

| Field | Meaning |
|---|---|
| Firecrawl mode | Built-in, a remote server, or off |
| Remote Firecrawl URL and token | Used only in remote mode. The token is stored encrypted and never shown again |
| Enable Scrapy engine | Fast reader without JavaScript |
| Enable stealth (Scrapling) | Headless browser for blocked pages |
| Stealth concurrency | 1 to 4 browser pages at once. More uses more memory |
| Allow private and LAN addresses | Off by default. A page with hidden instructions can steer an agent to internal addresses |
| Web search | Built-in SearXNG (the container Compose starts), your own SearXNG, or off |
| SearXNG URL | Shown for your own SearXNG. An http or https address without a password in it |

**Save settings** applies them without a restart.

## Access tokens

Name a token and press **Make new token**. It is shown once. Callers send it as `Authorization: Bearer <token>`. **Revoke** stops it at once. Without a token every API call is refused.

## Try it

Press **Read**. The token, URL and timeout are already filled in. The result is shown as plain text.

Signing in makes a token named `playground (temporary)`. It expires after 1 day and is removed on sign-out. Type another token in the field to test that one instead.

## Change password

Set a new admin password. If it is lost, run `python -m scuti_ranger.service.reset_password` in the container (`docker compose exec ranger ...`). It prints a new setup code.
