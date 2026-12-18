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
| `version` | The `VERSION` file of the install. |
| `paid` | `true` when a permission provider plugin is active (`access.provider_active()`), which tells a free install from a paid one. |

Headers: `Content-Type: application/json` and `User-Agent: JavisOS/<version>`. No cookie, no authorization header, no
redirect followed. The request goes through the machine's proxy (`HTTPS_PROXY` / `NO_PROXY`, read by urllib).

## When

- At most once per UTC day. The day of the last successful send is stored next to the id.
- Triggers: the server starting (startup hook `_install_count_on_start` in `main.py`) and every turn Javis binds
  (`turn_context.bind`): a chat turn on any channel, a Kanban task, a reminder, a loop, a team step, a webhook run.
  Not tied to the update check, which only runs when someone opens the dashboard.
- A pass runs on a daemon thread with a 5 second timeout. It never blocks a turn or the start and never raises. A
  failed send is tried again on activity an hour later; a pass that finds the switch off waits ten minutes before it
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

`install_ping.PING_URL` is empty until the counting server exists (task CL8), so nothing is sent today. The
environment variable `JAVIS_INSTALL_PING_URL` overrides it, for testing CL8 against a local server. Only `http://` and
`https://` addresses are used.

## What the counting server (CL8) must do

- Accept `POST` with the JSON above and answer 2xx. Anything else counts as a failure on the client.
- Never store the IP address of the request, in the database or in logs.
- Keep each id only as long as it takes to count distinct installs per day, then keep only daily totals (installs,
  paid installs, per version if wanted) with no ids.
- Delete everything older than 12 months.
- Reject bodies with other fields or an `id` that is not 32 hex characters.
- Once it runs, fill `PING_URL` in `server/install_ping.py` with its `https://` address in a PR of its own, and keep
  `PRIVACY.md` in step with anything it changes.
