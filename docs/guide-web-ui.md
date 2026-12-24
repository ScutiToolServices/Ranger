# Admin page guide

Open `http://<host>:29406`.

## First run

Enter the setup code from the log (`docker compose logs ranger`) and a new admin password of 12 to 200 characters.

The password is kept in the page only. After a reload, log in again.

## Overview

Shows whether Ranger can read pages, how many crawls are running and waiting, and the state of each engine and of the web search. It refreshes by itself every 10 seconds.

| State | Meaning |
|---|---|
| Online | Works |
| Offline | Turned on, but does not answer |
| Off | Turned off in **Engines** |

## Playground

Press **Read**. The address and the time limit are already filled in, and the access token is made for you. The response is shown as plain text. **Stop** ends the wait. **Same request with curl** gives the command for a terminal.

The first read makes a token named `playground (temporary)`. It expires after 1 day and is removed on sign-out. Type another token in **Access token** to test that one instead.

## Engines

| Field | Meaning |
|---|---|
| Firecrawl | **Built in**, **Own server** or **Off** |
| Server address and token | Used only with **Own server**. The token is stored encrypted and never shown again |
| Remove the saved token | Shown when a token is saved. Deletes it on **Save** |
| Web search | **Built in** (the SearXNG container Compose starts), **Own server** or **Off** |
| SearXNG address | Used only with **Own server**. An http or https address without a password in it |
| Scrapy | Fast reader without JavaScript |
| Scrapling stealth | Headless browser for blocked pages |
| Stealth pages at once | 1 to 4. More uses more memory |
| Allow private and LAN addresses | Off by default. A page with hidden instructions can steer an agent to internal addresses |

**Save** applies them without a restart.

## Tokens

Press **New token**, name it and choose after how many days it expires, or leave that empty. The token is shown once. Callers send it as `Authorization: Bearer <token>`. The bin icon revokes a token at once. Without a token every API call is refused.

## Settings

- **Admin password**: set a new one. If it is lost, run `python -m scuti_ranger.service.reset_password` in the container (`docker compose exec ranger ...`). It prints a new setup code.
- **Appearance**: light, dark or the same as your device. The button above **Sign out** switches it too.
