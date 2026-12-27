# Zalo Agent MCP

*[Tiếng Việt](../12-zalo.md) · **English***

> **Javis touches Zalo in THREE places, do not mix them up.** This page covers the first:
> signing in with **your own Zalo account** so Javis can act on your behalf. The other two
> use the official API, which is safe, but they only see what people send directly to the bot.
>
> | | Zalo Agent MCP (this page) | [Zalo Bot channel](26-zalo-bot-channel.md) | [Chatbot](25-chatbots.md) |
> |---|---|---|---|
> | Who it is | You yourself | A separate bot | A separate bot, under an Agent's name |
> | API | Unofficial (zca-js) | Official | Official |
> | Risk of account lockout | Yes | No | No |
> | Can read old conversations | Yes | Only messages sent to the bot | Only messages sent to the bot |
> | Can message someone who never contacted the bot | Yes | No | No |
> | Used for | Javis working on your behalf | **You** messaging Javis | **Customers** messaging Javis |
>
> Running all three at once is fine, they do not collide.

Javis connects a personal Zalo account through the MCP of
[`javis-zalo`](https://git.javisos.com/javis-zalo), Javis's own Zalo CLI. There is a single
MCP process: sign in by QR, read or search conversations and send messages through its tools.

> `javis-zalo` uses the unofficial Zalo API via `zca-js`. Zalo does not support this way
> of connecting and the account may be restricted or locked. Use a secondary account, avoid
> automated bulk sending, and accept the risk yourself.

## What you need

- Node.js 20 or newer on the machine or VPS running Javis, able to download from GitHub (first run).
- A phone already signed in to the Zalo account you want to connect.
- Javis started and you able to sign in to the dashboard.

Javis pins `javis-zalo` to a release tag (currently `v1.2.0`) and installs it straight from that
tag's tarball on GitHub, with no npm account or Git needed. Only the `zca-js` library underneath
follows its official npm releases. Since 0.83.0 Javis runs this build instead of the third-party
`zalo-agent-cli` 1.6.2; connections signed in earlier switch over without a new QR scan.

## Connecting by QR

1. Open **Apps** → find **Zalo Agent MCP** → click **Connect**.
2. Read the risk warning, type a memorable name if you want, then click **Show QR code**.
3. In the Zalo app on your phone, open the QR scanner and scan the code on the dashboard.
4. When the account card appears under **Connected**, the connection is ready.
5. To attach another account, click **＋ Add account**. Each account uses its own session
   folder so they never overwrite one another.

The **Guide on GitHub** button in the Zalo card always opens this documentation page:

<https://git.javisos.com/javis-os/blob/docs/en/12-zalo-agent-mcp.md>

## Importing old messages into the Inbox (since 0.174.0)

Right after you sign Zalo in to Javis, the Inbox only holds messages from the moment **Record conversations** was switched on. To bring in older ones, press **Import old messages** on the Zalo account card on the Chatbot page, Bots tab, under Channels without a bot. If Zalo already has a bot, press the Zalo chip on that bot's card.

- Javis takes the messages javis-zalo pulls in on every connect: about the last **2 weeks**, since Zalo does not allow going further back. At most 5,000 messages per run.
- A chat with **no message yet** gets everything. A chat that **already has messages** gets only those **older than its first message**, placed above it in time order (before this release such chats were skipped).
- The bot **does not answer** these messages, they are **not counted as unread**, and groups still keep only their latest 1,000 messages as usual.
- Right after scanning the QR code, wait a few minutes for Zalo to finish loading old messages before pressing it. Pressing again never duplicates anything.

## The MCP tools

| Tool | What it does | Action level |
|---|---|---|
| `zalo_get_messages` | Read new messages in the buffer, supports a cursor | Read |
| `zalo_get_history` | Fetch the history of one chat (groups too), paginated, with `replyTo` and `mentions` | Read |
| `zalo_search_history` | Search history across every chat by sender or date range | Read |
| `zalo_get_group_joins` | Who joined a group and when, filtered by group, person or date range | Read |
| `zalo_list_join_requests` | Who is waiting to join a group that requires approval | Read |
| `zalo_review_join_requests` | Approve or reject people waiting to join | Dangerous |
| `zalo_list_threads` | List the chats currently in the buffer | Read |
| `zalo_search_threads` | Find a group or person by name. Each hit says how it matched (`exact` the whole name, `words` whole words, `partial` only part of a word) and `best` is the one chat safe to message; with no `best` Javis asks back (javis-zalo 1.15.0 and later) | Read |
| `zalo_get_labels` | The tags (labels) the owner set on chats in the Zalo app, for one chat or all (javis-zalo 1.6.0 and later) | Read |
| `zalo_edit_labels` | Create, rename, recolour, delete labels and put them on or take them off chats, in Zalo itself (javis-zalo 1.18.0 and later) | Dangerous |
| `zalo_view_media` | Download/open an image, audio or video on the server (the brain does not see it, see `zalo_read_images` below) | Read |
| `zalo_mark_read` | Mark as handled up to a cursor | Write |
| `zalo_send_message` | Send a message to a person or group | Dangerous |
| `zalo_send_file` | Send files (Excel, PDF, Word...) with a message, only files in the session outbox (see "Sending images and files") | Dangerous |

The list follows the `javis-zalo` 1.5.0 source. History only covers what arrived since the MCP
connected, plus what Zalo replays on connect (roughly the last two weeks); nothing older is
available through any API.

### When a message may be missing (since 0.183.0, javis-zalo 1.5.0)

The three read tools only read what javis-zalo captured itself: messages that arrive while it is
connected, plus Zalo's replay each time it connects. There is no way to ask Zalo for a DM's history
later. So a message that arrives during an outage (a Javis restart or update, a dropped network,
another Zalo Web session holding the connection) is only seen if the replay brings it back.

- History is now **kept on disk** (30 days) in the account's session folder, so a restart no longer
  wipes it.
- Every read result carries `sync`. `sync.complete: false` means the connection was down during
  part of that period and the replay did not cover it (`sync.gaps` says when): a message may be
  missing, which is **not** the same as the contact not replying. Javis then keeps the waiting step
  (approval, publishing) on hold and tells the owner.
- Messages from an outage that the replay brings back go to the live feed, flagged
  `recovered: true`, so the Inbox has them too.

## Approving join requests

Since Javis 0.84.7 (javis-zalo 1.2.0), for groups that require approval:

- **Javis tells you when someone asks to join**, through the inbox bell and your Telegram: one message per group,
  with the applicants' names and the group name.
- **You decide, Javis acts.** Ask "who is waiting to join Zoom | Javis OS?" and Javis lists them; say "approve
  everyone" or "approve Lan, reject Minh" and Javis does it and reports the outcome for each person.
- **A dedicated bot never approves on its own.** Join requests do not reach bots.
- The Zalo account you scanned must be the group's **owner or a deputy**, or Zalo refuses. Approving is a dangerous
  action (it changes who is in the group), so the Zalo connection must be at Full access.

## New members joining a group

Since Javis 0.84.2 (javis-zalo 1.1.0), Javis knows who just joined a group and **when**,
including people your own account added:

- **You can ask.** "Who joined Zoom | Javis OS this week?" makes the brain call
  `zalo_get_group_joins` and answer with names and join times. The log lives in
  `~/.zalo-agent-cli/group-joins.jsonl` inside the connection's session folder, keeps the latest
  5000 joins, and survives restarts.
- **A dedicated bot receives the event.** In a group the bot is allowed in, each newcomer is an
  event sent to the bot's Agent, whatever the "reply when" setting says. The Agent follows its own
  instructions (for example a welcome and a question), and what it sends tags the newcomer.
  Javis has **no greeting of its own**: if the Agent's instructions say nothing about newcomers,
  the bot stays silent. When many people join at once and the bot has hit its rate limit, it also
  stays silent instead of saying "you are typing too fast".
- **Limits.** Zalo only reports this while connected, and the member list carries no join date.
  People who joined before this feature, or while the machine running Javis was off, are not in
  the log.

## The Zalo extras pack (Javis Store)

The three groups of tools below (reading images, sending images and files, tagging people plus
notes, reminders and polls) fill exactly what the standard MCP lacks. Since 0.73.0 they live in
the **`javis.zalo`** pack on Javis Store instead of shipping inside the app, so people who do not
use Zalo do not carry them:

- **Right after you scan the Zalo QR, Javis offers the pack** through the store's own consent
  screen: it lists every code file, with the "run now" switch on because you just connected
  Zalo yourself. Press Install and every tool is there.
- **On a machine that connected Zalo earlier**, the Apps page shows a reminder with an
  **Install companion pack** button. Javis never installs a code pack without asking.
- The Zalo connection, the Inbox and the Zalo chatbot stay in the app and keep working without
  the pack. Without it you only miss the extra tools.

## Reading images in a group

The Zalo MCP only returns a **link** to an image, keeps messages for 2 hours, and
`zalo_view_media` opens the image in the server's own image viewer instead of handing it to the
brain. So the `javis.zalo` pack has the `zalo_read_images` tool:

| Tool | What it does | Action level |
|---|---|---|
| `zalo_read_images` | Fetches the images people post in a group into the brain and tells the brain what is in them | Write (saves images to the brain) |

Just ask in chat, for example "look at the receipt Lan just posted in the Sales group".

- **Images come straight from Zalo**, not from the MCP's 2-hour buffer: Javis asks Zalo for the
  group's recent messages (30 by default, at most 100) and takes up to the 8 newest images. For a
  private chat, only images still in the MCP buffer can be fetched.
- **Images are saved to `attachments/zalo/<group id>/`** in the brain, so they show right in chat.
- **Every brain can "see" them.** Claude Code and Codex open the image file themselves. The API
  engines (OpenRouter, Gemini...) cannot view images, so ChatGPT on the plan you are signed in to
  looks at them and describes them, copying any text and numbers verbatim. Without ChatGPT signed
  in on the Models page the images are still fetched, just without the description.

The part where ChatGPT looks at images lives in the app (the bundled `image-chatgpt` plugin, tool
`javis_describe_image`), so it can view any other image in the brain too, with or without the
Zalo pack.

## Sending images and files

`zalo_send_message` above **only sends text**. To send an image (say one Javis just generated)
or a file (a PDF report, a spreadsheet), use the `zalo_send_image` tool from the `javis.zalo`
pack. It uses exactly the Zalo account you scanned the QR with.

| Tool | What it does | Action level |
|---|---|---|
| `zalo_send_image` | Send an image or file with a message | Dangerous (Full power level) |

Just say it in chat, for example "send this image to the Sales group" or "send the July report
to Nam over Zalo".

Three things worth knowing:

- **Only files inside the brain in use can be sent.** This is a deliberate safety rail: without
  it, one cleverly worded chat message could make Javis send any file on the server outside, and
  a Zalo message cannot be recalled.
- **One send carries one kind**, either all images or all files, up to 10 files. Mixing them
  makes Zalo display the wrong type, so Javis reports back instead of guessing.
- **With several Zalo accounts attached, Javis asks** which one to send from. Sending from the
  wrong account means sending under someone else's identity, so this is not a place to guess.

Node.js 20+ is required on the machine running Javis, same as for the Zalo connection itself.

### Why files take a different path from images (since 0.139.0)

An image uploaded to Zalo gets its link right away. A file (Excel, PDF, Word, zip, video, even a
`.bmp` image) does not: Zalo reports "uploaded" only over the account's **live connection**.
Before 0.139.0 Javis sent files with a one-shot command that never opens that connection, so the
command waited until it was cut at 120 seconds and the file never arrived. Opening an extra
connection does not work either: Zalo keeps one Web connection per account and would evict the
one serving the inbox.

Since 0.139.0 files go through the `zalo_send_file` tool of the MCP process that holds the
connection:

- Javis copies the file into the Zalo session outbox (`.zalo-agent-cli/outbox/` in the session
  folder), calls the tool, then deletes the copy. The tool accepts only files in that outbox, so
  a model calling it directly cannot send any other file on the server.
- **If Zalo does not confirm within 60 seconds, you get a clear error and NOTHING is sent**, even
  if the confirmation arrives later. Retrying is safe. A dropped live connection is reported at
  once, without waiting.
- Images (jpg, png, webp, gif) keep the old path.
- If the Zalo connection still runs an older `javis-zalo` without this tool, Javis says to update
  Javis and switch the Zalo connection off and on again (no new QR scan).

The command-line `javis-zalo msg send-file` fails at once when no live connection is open.
`--listen` makes it open one for that send, but only use it on a machine NOT running the Zalo
MCP, since the new connection evicts it.

## Inbox tags and the labels in the Zalo app are the same

For every personal Zalo account the Inbox follows, the tags in Javis and the labels in the Zalo app are kept the same both
ways. Create, rename, recolour, delete, put on or take off on one side and the other follows. There is nothing to turn on.

- **From Javis to Zalo:** a few seconds after the edit.
- **From Zalo to Javis:** about a minute while the Chatbot page is open, five minutes when nobody has it open.
- **One label per chat.** Zalo allows one label on a chat, so on a Zalo chat a new tag replaces the old one. Messenger,
  Telegram and the other channels still take several tags.
- **The first sync loses nothing:** a chat with a label in Zalo gets that tag added, a chat with a tag in Javis and no
  label gets the label. The same name on both sides becomes one.
  So does a chat that is new in the Inbox later on.
- **Both sides changed the same thing** before a sync: Javis wins. A label deleted on one side is gone on both.
- **Several Zalo accounts** share one tag list. An edit in Javis reaches every account that has the label. An edit in one
  account's app changes that account's chats only. A tag no Zalo chat carries does not show in the app yet.
- **Deleting a tag in Javis deletes the label in Zalo**, also when it sits on chats the Inbox does not have.

It stops when the Zalo connection is set to Draft or Read only, or when the tool `zalo_edit_labels` is blocked on the Apps
page, because it changes labels on the real account.

## Tagging people, notes, reminders and polls

`zalo_send_message` only sends text, so it cannot tag anyone, and the Zalo MCP has no notes, reminders or polls either. The
`javis.zalo` pack fills exactly those gaps with five tools that every brain can call:

| Tool | What it does | Action level |
|---|---|---|
| `zalo_group_members` | List the members of a group (id with name), or look one person up by name | Read |
| `zalo_send_mention` | Send a message to a group and tag the right people | Dangerous (Full power level) |
| `zalo_create_note` | Create a group note, can be pinned | Dangerous (Full power level) |
| `zalo_create_reminder` | A reminder shown inside Zalo, with a time and repeat (daily, weekly, monthly) | Dangerous (Full power level) |
| `zalo_create_poll` | A poll for the group: multiple answers, anonymous, closing time | Dangerous (Full power level) |

Just say it in chat, for example "message the Sales group and tag @minhquy: meeting at 9am" or "create a poll in the Javis class group: what for lunch".

Four things worth knowing:

- **You only need to say a name to tag.** "@minhquy" or "Minh Quý" both work, ignoring case and accents. Javis looks up the real Zalo
  id among the people who already spoke in that group first, then in Zalo's member list. **If a name is ambiguous or not found, Javis
  asks back with the candidates** instead of guessing, because a wrong tag cannot be undone. `@All` only when you ask for it explicitly.
- **This reminder is not Javis's own reminder** (`javis_schedule`): it shows up inside Zalo, so the whole group sees it. Times use Javis's timezone.
- **If the group locks note or poll creation for members**, Zalo refuses and Javis reports that reason as is. If a command times out,
  Javis says it is **not sure whether it was created** and asks you to check the group before trying again, so you do not get two polls.
- **With several Zalo accounts attached, Javis asks** which one to use, same as for sending images.

## Bold, coloured text and "typing..." (since 0.413.0)

A bot answering on personal Zalo now writes more like a person:

- **Bold, italic, strikethrough and coloured text.** When the bot writes `**85.000đ**`, the customer sees bold text, not the stars. Colours are written `{red:50% off}`, with `red`, `orange`, `yellow`, `green`, plus `{big:...}` and `{small:...}` for the size. A `- ` line becomes `•`, a heading becomes a bold line. The bot is told to stress only one or two things, as a person texting would.
- **"Typing...".** In private chats the customer sees the typing indicator while the bot writes its reply. This needs javis-zalo 1.9.0 or later; with an older one the bot answers as usual, only without the indicator. Groups never show it, since the bot chooses to stay silent on many messages there.

Formatted messages go through `javis-zalo msg send --style`. If that command fails, the message still goes out as plain text with the symbols removed.

## Using it in chat

You can speak naturally:

- "Find the Sales group on Zalo."
- "Read the 20 most recent messages in the Sales group."
- "Any new Zalo messages?"
- "Send the Sales group: meeting at 9am tomorrow."

When sending, state the name or `threadId` clearly, the content, and whether it is a person or a
group. If the search returns several chats with the same name, Javis must ask back rather than
guess. If exactly one result matches, Javis sends right away with `zalo_send_message`; no
listener has to be enabled, the recipient does not have to message first, and nothing depends on
a watch list.

## Permissions

A new connection defaults to **Full power** so that `zalo_send_message` can be used.

- **Read only**: only the five read tools.
- **Draft writes**: adds `zalo_mark_read`, still blocks sending.
- **Full power**: allows sending (`zalo_send_message`, `zalo_send_image`) and the tools that tag people or create notes, reminders and polls.

You change the level in the menu of the account chip on the **Apps** page. Background
work running at a restricted level is still blocked from sending by the MCP Hub, even when the
account is set to Full power.

## Differences from the old Zalo integration

The new flow dropped the `listen --webhook` sidecar, the `/hook/zalo` endpoint, the "Listen
continuously" panel, the per-chat rules file and the two plugins `javis_zalo_rule` and
`javis_zalo_send`. No listener process turns the MCP connector off and back on any more.

Because of that, Javis does not forward Zalo messages to Telegram in the background. When you
want to check messages, ask Javis; MCP can use `zalo_get_messages` for buffered messages or
`zalo_get_history` for history.

## Troubleshooting

- **No QR appears**: check that `node --version` is 20 or higher and that the machine can reach
  npm and GitHub (`codeload.github.com`).
- **QR expired**: close the connection window and click **Connect** to generate a new code.
- **A chat is missing**: try `zalo_search_threads`; for older messages use `zalo_get_history`
  rather than only `zalo_get_messages`.
- **The send tool is blocked**: open the account chip menu and switch the level to **Full
  power**.
- **It reports the session is in use elsewhere**: close Zalo Web or another `javis-zalo`
  (or old `zalo-agent-cli`) process using the same account, then try again.
- **You want to sign in from scratch**: delete the connection on the dashboard, then connect and
  scan the QR again. Other connections' session folders are unaffected.

## References

- [The `javis-zalo` repository](https://git.javisos.com/javis-zalo)
- [zca-js](https://github.com/RFS-ADRENO/zca-js), the library that talks to Zalo underneath
- [Connections and MCP permissions in Javis](09-connections-and-business-data.md)
