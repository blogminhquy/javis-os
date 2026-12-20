# Daily install count (E5b, decided 2026-12-14)

How many machines run Javis, and how many of them are paid installs. Code: `server/install_ping.py`. User-facing text:
`PRIVACY.md`, section "Daily install count".

## What is sent

One HTTP `POST` with a JSON body, nothing else:

```json
{"id": "3f9c0a7e5b1d4c2a8e6f0b9d7c5a3e1f", "version": "0.758.0", "paid": false}
```

| Field | Meaning |
| --- | --- |
| `id` | 32 lowercase hex characters from `secrets.token_hex(16)`, made the first time it is needed. Random: not derived from the hardware, the user, the network or anything on the machine. |
| `version` | The `VERSION` file of the install (`X.Y.Z`). |
| `paid` | `true` when a permission provider plugin is active (`access.provider_active()`), which tells a free install from a paid one. |

Headers: `Content-Type: application/json` and `User-Agent: JavisOS/<version>`. No cookie, no authorization header, no
redirect followed. The request goes through the machine's proxy (`HTTPS_PROXY` / `NO_PROXY`, read by urllib).

## When

- At most once per UTC day. The day of the last successful send is stored next to the id.
- Triggers: the server starting (startup hook `_install_count_on_start` in `main.py`) and every place that starts a
  turn, where `install_ping.poke("activity")` sits right before `turn_context.bind`: a chat turn on any channel (web,
  member, Telegram, Zalo and the other channels, customer bots), a Kanban task, a reminder, a loop, a team step, an
  agent pulse, a webhook run or AI triage. Not inside `turn_context.bind`: `turn_context.py` is pinned by the native profile
  evidence (`improvement_claude.PROFILE_SOURCES`). The web chat turn pokes from `luot_dang_chay.bat_dau`, which both
  web paths call as the turn starts, because tests run the extracted turn body of `_chat_socket` with their own
  globals. A new place that starts a turn adds the same line; the list in `test_install_ping.py` checks the known ones.
  Not tied to the update check, which only runs when someone opens the dashboard.
- A pass runs on a daemon thread with a 5 second timeout. It never blocks a turn or the start and never raises. A
  failed send is tried again on activity an hour later. A 4xx answer (the server refused the message), or the third
  failure in one UTC day, waits for the next UTC day instead. A pass that finds the switch off waits ten minutes before it
  looks again (the Settings save clears that wait).

## The switch

Settings key `install_ping`, default `true`. The owner changes it with the switch at the bottom of the Settings page
(General tab, next to the version), saved through `POST /settings` section `general` (owner only). Members never see
it: the member dashboard has no Settings page. Off means no request at all, not even an "off" message, and no file is
written.

## Where the state lives

`STATE_DIR/install_ping.json`, mode 0600 where the system allows it: `{"id": "...", "day": "YYYY-MM-DD"}`. Created
only when a count is about to be sent (switch on and a URL configured). The id stays the same across restarts and
updates; deleting the file makes a new one.

## The address

`install_ping.PING_URL` is `https://api.javisos.com/api/ping`, the counting server (task CL8, live since 2026-12-18).
The environment variable `JAVIS_INSTALL_PING_URL` replaces it whenever it is set, even to an empty value: a
self-hosted counter, a local stand-in for tests, or `""` for no address (nothing sent, no file written). Only `http://`
and `https://` addresses are used.

Tests never reach the real server: `tests/python/_paths.py` and `tests/run.py` set `JAVIS_INSTALL_PING_URL=""` for
every test file, and `test_install_ping.py` points it at a local server and refuses any other address in its sender.

## What the counting server (CL8) does

What it promises, which `PRIVACY.md` repeats:

- Accepts `POST` with exactly the JSON above (`Content-Type: application/json`, at most 256 bytes) and answers 204.
  Anything other than 2xx counts as a failure on the client. It rate-limits per address (20 requests per 10 seconds),
  which the once-a-day rule stays far below.
- Never stores the IP address of the request, in the database or in logs.
- Keeps each id only as long as it takes to count distinct installs per day, then keeps only daily totals (installs,
  paid installs, per version if wanted) with no ids.
- Deletes everything older than 12 months.
- Rejects bodies with other fields, an `id` that is not 32 lowercase hex characters, or a `version` that is not
  `X.Y.Z`.
- A change on the server side that touches any of this needs `PRIVACY.md` changed in step.
