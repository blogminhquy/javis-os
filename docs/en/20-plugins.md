# Plugins: adding native tools for every engine

*[Tiếng Việt](../20-plugins.md) · **English***

A plugin is how you add **new tools** to Javis without editing the source: a Python folder dropped in the right place, loaded automatically, and from then on every engine (Claude Code, ChatGPT/Codex, OpenRouter, OpenAI, Anthropic, Gemini) can call that tool.

This page covers reading the plugin list in the dashboard, turning each one on and off, understanding the 11 bundled plugins, and how to install your own with the safety rails you must know before you do.

## What this feature is

A plugin is **one folder** with 2 files:

- `plugin.yaml`: declares the name, slug, description, version, enabled state, minimum permission level, and the lists of tools and hooks.
- `plugin.py`: the Python code, which must have a `register(ctx)` function. Inside it you call `ctx.register_tool(...)` to add a tool, and/or `ctx.register_hook(...)` to add a hook.

A plugin gives Javis two things:

- **A tool**: something an engine can call, for example `javis_now` (asking what time it is in Vietnam) or `javis_generate_image` (creating an image). Plugin tools go through the MCP Hub, so **every engine can use them**, not only Claude Code.
- **A hook**: code that runs **around each tool call**. The current build supports two events around tools: `pre_tool_call` (before the tool runs) and `post_tool_call` (after it finishes). When no plugin registers a hook, Javis wraps nothing at all, so it costs nothing. A third event, `chatbot_turn_context`, runs once per dedicated-bot turn and lets a plugin add one line of context (see [below](#chatbot-turn-context-hook-chatbot_turn_context)).

Plugin tools **respect Javis's 3 permission levels** exactly like any other tool, so a loop running read-only cannot call a plugin's write tool.

## How a plugin differs from a Skill and an MCP

These three get mixed up often. Tell them apart by asking "what is actually missing":

| What is missing | What to use | What it really is |
|---|---|---|
| Javis does not know **how to do** a kind of work your way | **Skill** | A `SKILL.md` file with instructions. No code runs, it only teaches the AI the right procedure. See [Skills](06-skills.md). |
| You need a **real action** in Python (computation, data transformation, calling a simple API, reading or writing files under custom rules) that nothing else covers | **Plugin** | Real Python code, adding tools and hooks for every engine. |
| You need an **external data source** that already has a server (POS, ads, calendar, email, notes...) | **Connection (MCP)** | Attach the existing server on the Apps page, no code needed. See [Connections and business data](09-connections-and-business-data.md). |

In short: a skill is **know-how**, a plugin is **code that really runs**, an MCP is **an existing data source**. If what you need already has an MCP, do not write a plugin.

## Where to open it in Javis

Open the dashboard (default port 7777), look at the left navigation rail, click the **Capabilities** group to open it, then click **Plugins**. The page opens straight on the list of plugins.

Right under the heading are three introductory blocks:

1. A description line: "Plugins add native **tools** (callable by engines) and **hooks** to Javis without touching the core, usable on EVERY engine (Claude Code, Codex, API) through the hub, respecting the 3 permission levels like any other tool."
2. An orange warning box (shown only when this machine turns user plugins off): "**⚠ Plugins you installed are turned off on this machine.** This machine sets the environment variable `JAVIS_ENABLE_USER_PLUGINS=false` so global and brain plugins do not run. Remove it (or set it to true) and restart Javis. Bundled plugins keep running normally."
3. A grey signpost line: "Drop a GLOBAL plugin (used by EVERY brain) into `<the real path on your machine>` · each plugin is `plugin.yaml` + `plugin.py`. Or tell Javis in the chat box: 'create a plugin ...'."

The path on the third line is the **real** path on the machine running Javis, so copy it from the screen rather than typing it from the documentation.

Below is the list of plugin cards, ordered by source: Bundled first, then Global, then This brain; within each group they are ordered by name. With no plugins at all, the page reads "No plugins yet. Drop a plugin folder into `<path>` then reload."

## Reading a plugin card

Each plugin is a card. Read it top to bottom:

**First line (left):** the 🧩 icon, the plugin's display name, then the **slug** in small grey type (which is the folder name), then a source label:

| Source label | Meaning | Where it lives |
|---|---|---|
| **Bundled** (green) | A plugin shipped with the app, published by Javis, trusted | `system/plugins/<slug>/` in the install folder |
| **Global** (blue) | A plugin you installed, shared by **every brain** | Javis's state folder, `<JAVIS_STATE_DIR>/plugins/<slug>/` |
| **This brain** (orange) | A plugin you installed, used by **one brain** only | `<brain>/plugins/<slug>/` (an older brain may have `<brain>/Javis/plugins/<slug>/`) |

On a slug collision, the later source wins: a "This brain" plugin named `datetime-vn` replaces the "Bundled" one of the same name.

**First line (right):** the current status (see the table in "Quick reference of buttons and states").

**Description line:** the content of the `description` field in `plugin.yaml`.

**Information line:** joined with middle dots, containing "minimum level: ..." then the version (`v1.0.0`) then the author. For example: "minimum level: read only · v1.0.0 · Javis (bundled)".

**The chip row:** each tool the plugin provides is a chip with a 🔧 icon and the tool name; each hook is a 🪝 chip with the event name. These are exactly the names the engine will call, so to have Javis use a particular tool, mention the name on the chip.

**The button at the bottom of the card:** **Enable** or **Disable** (the label follows the current state).

The card of a plugin that is not running is dimmed. If the plugin errored, the reason appears in red right under the chip row.

## How to use it (step by step)

### Step 1: See which plugins are running

Go to **Capabilities > Plugins**. Look at the status column on the right of each card. Only cards reading **● running** actually expose tools to the engine. A dimmed card is unusable right now.

### Step 2: Enable or disable a plugin

1. Find the card you want to change.
2. Click **Enable** (or **Disable**) at the bottom of the card.
3. The list reloads and the status changes immediately.

For a **Bundled** plugin, Javis does not edit the app's files: your on/off choice is written to a `plugins.json` file in the state folder. That way updating Javis to a new version **does not lose** your choice.

For **Global** and **This brain** plugins, Javis writes `enabled: true/false` straight into that plugin's `plugin.yaml`.

Enabling and disabling takes effect immediately with no restart: Javis refreshes the hub's cache so the tool appears or disappears on the next chat turn, and the brain's capability index `Javis/index.md` is rebuilt too.

The one exception: if you enable a **Global/This brain** plugin on a machine that sets `JAVIS_ENABLE_USER_PLUGINS=false`, Javis shows a dialog saying it was enabled in the manifest BUT this machine turns user-installed plugins off, and to remove that variable (or set it to true) and restart. The card then switches to **⚠ off by env**.

### Step 3: Check that the tool reached the engine

Open the chat box and ask directly, for example "what time is it" (the `datetime-vn` plugin) or "list my Facebook Pages" (the `meta-pages-graph` plugin). Javis knows which plugins are running because the "Running plugins" list with their tool names is placed into the context of every chat turn.

If a tool is blocked by the permission level, the answer contains the error line verbatim, starting with `ERROR: tool '<name>' needs a higher permission level`. If a tool needs a connection you do not have, the error states which page to go to in order to attach it.

## The bundled plugins

These ship with the app (the **Bundled** label). All are on by default.

| Name on the card | slug | Tools provided | Minimum level | Default |
|---|---|---|---|---|
| Time and date (timezone picked in Settings) | `datetime-vn` | `javis_now`, `javis_date_add` | read only | On |
| Recurring jobs and reminders | `javis-schedule` | `javis_schedule` | write (safe) | On |
| Queue Kanban work | `javis-task` | `javis_task` | write (safe) | On |
| Attach another MCP | `javis-connect` | `javis_add_mcp` | write (safe) | On |
| Keys for coding | `javis-key` | `javis_key` | read only; running a command: full; owner only | On |
| Create and view images (ChatGPT) | `image-chatgpt` | `javis_generate_image`, `javis_describe_image` | write (safe); viewing: read only | On |
| Read YouTube videos | `youtube-read` | `javis_youtube_read` | read only | On |
| Facebook Pages (Graph API) | `meta-pages-graph` | `fb_pages_list`, `fb_page_posts`, `fb_page_comments`, `fb_page_scheduled`, `fb_page_post`, `fb_page_photo`, `fb_page_album`, `fb_page_video`, `fb_page_edit`, `fb_page_delete`, `fb_page_reply` | full power | On |

What each one does:

- **Queue Kanban work**: queue a background job straight from chat (`op=add`) and see how running work is going (`op=list`). Added in 0.17.1. Before that the only route was `POST /kanban/task`, and calling it required running machine commands, so only Claude Code and Codex could do it even though the documentation promised every brain could. This tool calls the in-process queue directly and opens no extra HTTP door. Two hard rails: it **cannot create `full`-level jobs** (the level that spends money, creates orders, sends messages, which you must set yourself on the Work page), and it defaults to `suggest`. Moving columns and approving pending work still happen on the Work page; cancelling a job works from chat too (`op=cancel`).
- **Attach another MCP**: have Javis attach a new MCP source right from chat, and it **appears on the Apps page** under "Connected" like an account you added by hand, shared by every brain. Before this plugin, Javis had no way to write into the connection store, so all it could do was run `claude mcp add`; that server landed in Claude Code's own configuration where the other six brains could not see it, and on the Apps page it did not sit under "Connected" but fell into the collapsed "Connections already in Claude Code and Codex" section (closed by default), so it looked as if nothing had been added. Three safety rails: the permission level defaults to **read only** (raise it yourself on the Apps page if you want writes); a source that runs a **local command** (stdio) is added **disabled** so you read the command before enabling it; and a service already in the Connections catalogue (Gmail, Calendar, POS...) makes Javis point at the right card rather than spawning a parallel hand-declared copy. If the connection test fails, the entry **stays** on the Apps page with the reason rather than vanishing silently.
- **Zalo extras (the `javis.zalo` pack on Javis Store)**: since 0.73.0 the Zalo tools that fill what the standard MCP lacks no longer ship inside the app, so people who do not use Zalo do not carry them. The pack has image and file sending (`zalo_send_image`), tagging the right people, notes, reminders and polls in a group (`zalo_group_members`, `zalo_send_mention`, `zalo_create_note`, `zalo_create_reminder`, `zalo_create_poll`) and reading group images (`zalo_read_images`). Javis offers it right after you scan the Zalo QR; on a machine that already used Zalo, the Apps page shows an install button. Details in [Zalo](12-zalo-agent-mcp.md).
- **Time and date (VN)**: tells Javis today's date, the time and the weekday in Vietnam time (UTC+7), and computes relative dates ("in 3 days", "last week"). Pure standard library, no network needed. It is also the simplest example plugin to read when you want to write your own.
- **Recurring jobs and reminders**: lets you create, list and cancel recurring jobs and reminders **right in a chat sentence**, with no YAML typing. Repeating, durable work is written to `Javis/loops/<slug>.md` (editable in Obsidian); one-off reminders or cron schedules go into the reminder store. Details in [Recurring jobs and reminders](08-recurring-jobs.md).
- **Create images (ChatGPT)**: generates images from a description using the **ChatGPT plan** you are signed in to (OAuth), with no OpenAI API key. Images are saved into the brain's `attachments/` then embedded straight into the answer. It requires ChatGPT connected on the **Models** page; without it the tool returns a sentence saying ChatGPT (OAuth) is not connected and telling you to sign in on the Models page and try again.
- **Read YouTube videos**: paste a video link into chat and ask for a summary. The plugin fetches the video's **real subtitles** (the route the YouTube player uses) so Javis reads the dialogue rather than guessing from the title. No API key, no YouTube sign-in, and it works on **every engine**, including API engines that cannot open a URL. When YouTube blocks the server it cycles through six player variants before falling back to yt-dlp, which gets past most robot-suspicion cases. A video with no subtitles, a private video or one YouTube blocks makes the tool state the reason plainly so Javis does not invent anything. A long video that got truncated continues when you ask it to "keep reading". Details in [Chat](02-chat-and-voice.md).
- **Per-chat Zalo rules**: set the behaviour for each Zalo group or customer in words (stay silent, report every message, report on keywords, nudge when a reply is over N minutes late). The rules are written to `Javis/zalo/<slug>.md` so they can be read and edited.
- **Safe Zalo sending**: sends Zalo messages in place of the raw tool. It locks onto the listening account and can only send to chats on the watch list; when a name matches several people it refuses and forces a question back. The two Zalo plugins are shared with [the Zalo channel](12-zalo-agent-mcp.md).
- **Meta Ads (Facebook & Instagram)** no longer ships inside Javis (since 2026-12-31): the four tools that read advertising figures (`meta_ads_accounts`, `meta_ads_insights`, `meta_ads_campaigns`, `meta_ads_get`, **read only, no spending**) come with the **Meta Ads (Facebook & Instagram)** card on Javis Store. A machine already connected to Meta Ads keeps its tools as before; when the card says there is a new version, update it and you are done.
- **Facebook Pages (Graph API)**: manages Pages. Reading the Page list, posts and comments is read-only; posting, uploading photos, albums and videos, editing text, deleting posts and replying to comments are **real, public** actions and need the full-power level. Uses the Pages connected on the Facebook Messenger card on the Apps page (or the store's Facebook Pages connection if installed earlier).
- **Facebook monitoring (Apify)** no longer ships inside Javis (since 2026-11-12): the `fb_monitor` tool comes with the **Facebook monitor (Apify)** pack in the Store. If you installed that pack before, update it and the tool is back; otherwise install the pack and paste your apify.com Personal API token on the Apps page.
- **Tool usage log** moved to Javis Store too (since 2026-12-31): the pack of the same name counts how many times **each** tool is called (through the `post_tool_call` hook) and shows the most used ones. On a machine that ever switched this plugin on it keeps running with its counts; install the pack from the Store and the old counts are copied over.

A note about the "Minimum level" column: that is the level declared for the **whole plugin** and what the card shows. Each tool inside still has its own level. For example `meta-pages-graph` says "full power" on the card, but its three post/comment reading tools only need read-only, and only the posting and deleting tools need full power.

## Plugins that come from a Package

Since 0.55.23, a **Package** installed on the **Capabilities > Install store** page can bring plugins along, meaning new tools rather than only connection services. Their cards appear on this page with the source label **From a package**.

They differ from the other three sources in three ways:

- **Enabling, disabling and removing all happen in the Install store**, not here. A plugin travels with its whole package, so toggling it separately only causes confusion. The card on this page has a button that takes you straight there.
- **`JAVIS_ENABLE_USER_PLUGINS` does not apply to packages.** A package goes through the installer, meaning you saw the screen listing every code file before clicking agree, and its code signature is checked on every load.
- **The code in the package is locked to its content.** At install time, Javis records a fingerprint of all the code in the package. On every load it recomputes and compares: one byte off and the plugin **does not run**, with the card stating that the code in the package changed since you agreed to install it. To keep using it, reinstall from the Install store to review and confirm again.

A note when editing by hand: opening a package's `plugin.py` in a Windows editor and saving is enough to shift the fingerprint, because many editors change the line endings. That is not a bug, the file content genuinely differs. To modify a plugin, edit it in your own plugin folder rather than inside a package.

A package **may not** carry a plugin whose name collides with one of Javis's bundled plugins. The installer refuses immediately and names the collision, so no package can quietly replace a core tool.

## Removing a plugin from the list entirely

The **Disable** button keeps the card visible; the **Remove** button makes it disappear from the main list. Both make the plugin's tools vanish from every brain, differing only in whether you still intend to use it.

Removing **does not delete the files** in the install. Javis only records the choice in the state folder, so updating Javis does not bring the plugin back, and reinstalling is one click in the **Removed** section at the bottom of the page (collapsed by default).

This applies to **Bundled** plugins shipped with Javis too. It is how you tidy the default set when you do not use one.

## The minimum permission level and run modes

Each plugin tool declares a minimum permission level; each Javis run has a permission ceiling. A tool only runs when the run's ceiling is high enough.

| The tool's minimum (the card label) | Meaning | Which mode it runs in |
|---|---|---|
| `readonly` - "read only" | Only reads or computes, changes nothing | Every mode |
| `safe` - "write (safe)" | Writes files or spends quota | Auto (drafts) mode and Full power |
| `full` - "full power" | A real outside action (posting, deleting, sending) | Full power mode only |

The chat box you type into runs at the full level, so all three kinds are callable. Conversely, a [recurring job](08-recurring-jobs.md) set to **Suggest** can only run read-only tools; meeting a higher-level tool it returns `ERROR: tool '<name>' needs a higher permission level (...)` and stops rather than acting recklessly. This is a hard block in code, not an instruction in the prompt, so no model can talk its way past it.

## Installing your own plugin

### Step 1: Choose where to put it

There are two places, depending on whether the plugin should be shared or private:

- **Global** (recommended): `<JAVIS_STATE_DIR>/plugins/<slug>/`. Every brain sees it and every engine can call it. The real path is already shown on the signpost line of the Plugins page, so copy it from there. `JAVIS_STATE_DIR` defaults to the project's `server/` folder; on Docker/VPS it is usually `/data/state`.
- **One brain only**: `<brain>/plugins/<slug>/`. Only that brain can use it. Suitable when the plugin is tightly bound to one brain's data.

`<slug>` is the folder name and must be lowercase ASCII without diacritics, starting with a letter or digit, containing only letters, digits, dots, underscores and hyphens. Get the character set wrong and Javis skips the plugin, reporting "invalid slug".

### Step 2: Write plugin.yaml

```yaml
name: Shipping calculator
slug: tinh-tien-ship
version: 1.0.0
description: Calculates the delivery fee by weight and area using the shop's price table.
author: You
enabled: false            # always create it DISABLED, enable it after re-reading the code
min_mode: readonly        # readonly | safe | full
tools: [tinh_tien_ship]
hooks: []                 # for example: [post_tool_call]
```

The `tools` and `hooks` fields here only exist **to display the chips on the card**. What actually creates the tool is the code in `plugin.py`, so keep these two lists matching the code to avoid confusion.

If the plugin uses something only a newer Javis has, add a line `requires_api: <number>`. Javis loads the plugin only when it offers that number; otherwise the plugin card says Javis needs an update. The current number is in `ctx.api_version` (1 today). Leave the line out and the plugin runs on every version.

When a new core drops an old number for good (a change that breaks plugins), a plugin stating that number is no longer loaded. Before updating, Javis checks every installed pack and plugin against the version it is about to install. If something would stop, Javis names each one and asks: update anyway, or wait for the pack to get a new version.

### Step 3: Write plugin.py

```python
def register(ctx):
    def handler(args, ctx):        # args is a dict; return a string. On failure return "ERROR: ..."
        kg = float((args or {}).get("kg") or 0)
        return f"Shipping fee: {int(kg * 5000)} dong"

    ctx.register_tool(
        name="tinh_tien_ship",
        description="Calculates the delivery fee by weight (kg). Use when a customer asks about shipping.",
        handler=handler,
        min_mode="readonly",
        schema={"type": "object",
                "properties": {"kg": {"type": "number", "description": "Parcel weight"}},
                "required": ["kg"]},
    )
```

A few things to remember while writing:

- A tool name must start with a lowercase letter and contain only lowercase letters, digits and underscores.
- The `description` is what the engine reads to decide **when** to call the tool, so state the situation and the parameters clearly. A vague description leaves the tool sitting unused.
- The handler can be an ordinary or an `async` function. Returning a string is simplest; returning a dict makes Javis convert it to JSON.
- `ctx` provides `ctx.slug`, `ctx.vault_root` (the working brain) and `ctx.data_dir` (a private folder for the plugin's state, which is **not** inside the brain so it does not pollute your notes).
- Call another Javis tool (Javis's own, a connection's, another plugin's) with `await ctx.call_tool("inbox_reply", {"conversation_id": 1, "text": "..."})` in an `async` handler; a plain (sync) webhook event handler uses `ctx.call_tool_sync(...)`. The call goes through the same permission gate as an AI's call, at the running turn's level but never above the `min_mode` of the tool or handler that is running: a tool declared `readonly` cannot send a message through another tool. An unknown tool name is refused; the result is text, an error starts with `ERROR:`.
- To make a tool refuse itself when prerequisites are missing (not signed in, no key), pass `check_fn=`, a function returning `None` when ready or an explanatory sentence when not.
- A plugin that keeps something per brain (such as who may open it) hears of a deleted brain with `ctx.on_brain_deleted(fn)`
  (since 2026-12-30): `fn(name)` gets the brain's folder name once the brain is gone, whether it was deleted here or on
  another machine of the owner. A brain made later under the same name is a new one, so drop everything kept for the old
  name. The function may run in a worker thread, and an error in it is only printed. One function per plugin, removed when
  the plugin is uninstalled or loaded again. Only a bundled plugin or a plugin of an installed pack may call it.
- A broken plugin **does not bring Javis down**: every load step, tool call and hook is wrapped, and the error appears only on that plugin's card.

### Step 4: Enable the plugin

Since 0.162.0, Javis **loads the plugins you install by default**: a plugin with `enabled: true` (you clicked **Enable** on its card) runs, no environment variable needed.

To block user plugins on a machine altogether (for example a shared server):

1. Open the `.env` file in the project root (create it if absent, see [.env configuration](16-env-configuration.md)).
2. Add one line: `JAVIS_ENABLE_USER_PLUGINS=false`
3. Save the file and **restart Javis**.

Off accepts `0`, `false`, `no` or `off` (case insensitive). The old name `JAVIS_ENABLE_VAULT_PLUGINS` still works, but when both are set the new name wins.

## Safety rails (read before installing an unfamiliar plugin)

This is the most important part of this page.

- **Plugins you install run real Python code, inside Javis's own server process.** They have that process's rights: reading and writing files, calling the network, reading environment variables. Since 0.162.0 the project owner chose to **load them by default**; the remaining guard is each plugin's own **Enable** switch (`enabled: true` in `plugin.yaml`).
- **Only enable a plugin once you have read its code.** Note: anyone who can write into a `plugins/` folder (including the model, since it can write into the brain) can also write `enabled: true`. On a shared server, or one that runs bots for strangers, set `JAVIS_ENABLE_USER_PLUGINS=false`.
- **Bundled plugins (the "Bundled" label) are not subject to this switch** because they ship with the Javis release. They keep working even when the machine sets `false`.
- **A plugin Javis creates from chat is always disabled** (`enabled: false`) and at the `readonly` level. Javis never enables it for you; you must read the code then click **Enable** yourself.
- **Do not write plugins that perform money, order, messaging or publishing actions.** Those should go through MCP connections and the permission system, where the blocks and logs already exist. A plugin should be `min_mode: readonly` unless you deliberately need otherwise.
- **Do not clone bundled plugins into a brain.** They travel with the app and update themselves; a copy in the brain shadows the original and stops being updated.

## Asking Javis to create a plugin in words

You do not have to type the two files yourself. Open the chat box and say it plainly, for example: "Create me a plugin that calculates shipping by weight, 5 thousand per kilo, rounding up below 1 kilo."

Javis first picks the right kind of capability (if only instructions are needed it writes a skill; if it is an existing data source it advises attaching an MCP), checks for duplicates against what the brain already has, and only then writes the plugin folder. When it finishes it reports the file names and reminds you the plugin is disabled and how to unlock it with the environment variable.

Then you do 3 things yourself: open `plugin.py` and read the code (using the **Files** page if the plugin is inside a brain), set the environment variable if it is not set, then go to **Plugins** and click **Enable**.

## Hooks: running around each tool call

Besides tools, a plugin can register hooks. The current build has two events:

| Event | When it fires | What it receives |
|---|---|---|
| `pre_tool_call` | Just before any tool runs | `tool_name`, `args`, `mode`, `vault_root`, `turn` |
| `post_tool_call` | Just after a tool finishes | plus `result` |

`turn` tells a hook **who is talking** in that tool call: `kenh` (the channel), `sender_id` (the id of whoever sent this message; in a group it is still the sender, not the group), `chat_type` (`private` or `group`), `chat_id` (the conversation) and `la_chu` (`true` on the dashboard and the owner's admin channels, always `false` for a dedicated bot). When it cannot be known (background work, an engine that cannot carry the turn key yet) `turn` is `None`: a hook that needs an identity must read `None` as "nobody", never as the owner.

A hook wraps **every** tool call, MCP tools and core tools included, not only that plugin's tools. Use it for logging, counting, alerting. When no plugin registers a hook, Javis wraps nothing, so there is no performance cost. The **Tool usage log** pack (`javis.tool-usage-log`) on Javis Store is a working example: install it and every tool call is counted into a file private to the plugin.

## Chatbot turn context hook (`chatbot_turn_context`)

The third event does not wrap tool calls. It runs **once per dedicated-bot turn**, just before the engine writes the reply. It solves something the model cannot do on its own: know **which account** is writing. The model only sees a display name, and anyone can type a name ("I'm An's mum"). The channel layer knows the real account id, and this hook hands that id to a plugin, not to the model.

The callback receives these keys (always declare `**kwargs`, new keys may be added later):

| Key | Meaning |
|---|---|
| `channel` | Channel of the turn: `zalo_personal`, `telegram`, `zalo`, `messenger`... |
| `account_id` | The channel account the bot answers through, empty when the bot has none |
| `bot_id` | The dedicated bot's id |
| `chat_type` | `private` or `group` |
| `chat_id` | The conversation (the group id in a group) |
| `sender_id` | The platform-assigned account id of whoever sent this message, never a display name. In a group it is still the sender. Empty for a member-join event |
| `vault_root` | Path of the bot's brain |
| `trial` | `true` on the **Try bot** turn |

The callback returns **one short line** or `None`. Javis puts that line in the system prompt of that turn only, inside a labelled block fenced with `<operator_context>`, which says this is information from the bot owner's system, not something the person claimed.

```python
def register(ctx):
    def _context(sender_id="", chat_type="", **kwargs):
        if chat_type != "private":
            return None                      # groups: say nothing
        return "Returning customer" if sender_id in REGULARS else None
    ctx.register_hook("chatbot_turn_context", _context)
```

Rails Javis enforces, which a plugin cannot loosen:

- **No plugin listening means the prompt is byte-for-byte** what it was before this hook existed.
- The core **never writes the sender id into the prompt itself**. Only the line a plugin returns goes in, so a plugin should return a verdict ("verified") rather than echo the id.
- Each line is forced to **one line**: newlines, control, bidi and zero-width characters become a space, and it is cut at **1,200 characters**. Several plugins give one line each, **1,600 characters** in total. A cut is written to the server log (at most one line an hour per plugin), never dropped silently. The text `<operator_context>` is stripped from a line so nobody can close the block.
- A callback that raises or takes longer than **2 seconds** is skipped and logged, and the reply goes on. A synchronous callback runs in a worker thread so it cannot stall other chats.
- Each callback gets **its own copy** of the keys: whatever one plugin edits, the next one does not see.

All three kinds of turn fire the hook: the live turn, the Inbox **Reply for me / Suggest a reply** turn (the sender is whoever wrote the last message of that chat), and the **Try bot** turn. A try turn carries `trial: true` and the try page's synthetic sender (`javis-try-user`, chat `javis-try`), the same stand-in a try turn already uses for every per-person check. That id matches nobody real, so a roster-style plugin shows its "stranger" path. A plugin that wants to treat try turns differently reads `trial`.

A plugin using this hook sits behind the usual rails: a user-installed plugin only runs with `JAVIS_ENABLE_USER_PLUGINS=true`, a Package plugin goes through the installer, and it should declare `min_mode: readonly` when it only reads.

## Own page and HTTP routes (since 0.64.26)

A plugin can open web routes of its own, under `/ext/<slug>/`. Use it for a settings page, or for an outside service to call in (webhook, OAuth door). The **Javis Gate** package (`javis.gate`) in the store is a working example.

```python
def register(ctx):
    ctx.register_http("", settings_page)                          # needs a dashboard login
    ctx.register_http("webhook", on_event, methods=("POST",),
                      public=True, no_cookie=True)                # an outside server calls in
    ctx.register_well_known("oauth-authorization-server", meta)  # /.well-known/...
```

- **A browser login is required by default.** An API token cannot open a plugin's page.
- **`public=True`**: no login needed, the plugin checks callers itself (signature, token). Applies only to the methods declared.
- **`no_cookie=True`** (only with `public`): exempt from the CSRF block, and Javis strips every cookie before handing the request over.
- **`register_well_known`**: GET only, public, no cookie. If two plugins claim one name, the one loaded first keeps it.
- Declare `page: ""` in `plugin.yaml` and the plugin card gets an **Open page** button.
- Only bundled plugins, plugins from an installed package and global plugins get routes. **A plugin inside a brain does not**, because the model can write into the brain.

## Javis Gate: an outside AI posts into a chat (since 0.440.0)

The **Javis Gate** package (`javis.gate`) opens an MCP door with OAuth for ChatGPT, Claude and other AIs. Besides the
tools Javis already has, that door carries five tools only the outside AI sees (`server/chat_bridge.py`):

| Tool | What it does | Access level |
|---|---|---|
| `javis_chat_find` | Find chats by title (accents ignored) or content | Any |
| `javis_chat_read` | Read the last messages of a chat | Any |
| `javis_chat_send` | Post into a chat as if the owner typed it (no `id` opens a new chat), wait for the answer | Full only |
| `javis_chat_result` | Read the answer when Javis takes long | Any |
| `javis_chat_note` | Save a note of the outside chat: what the owner said and decided (since 0.441.0) | Draft, Full |
| `javis_sync_setup` | Turn on Javis Sync on a coding agent's machine: returns one install command the AI runs | Draft, Full |
| `javis_brains` | List the brains: name, path, the default brain, the brain used last | Any |

- **Picking the brain (#1726):** claude.ai cannot send a header, so it cannot pick a brain that way. Every Gate
  tool that reads or writes a brain (files, notes, tasks, reminders...) takes an optional `brain`: a brain's name
  (case and accents ignored) or its path, matched only against the brains on this machine; an unknown name is refused
  with the list of valid names. Without `brain` the Gate uses the owner's **default brain**, the one starred in the
  brain picker (since 2026-12-14 the Gate has no selector of its own). The Javis Gate card of the Apps page only says
  "Writes to ★ <brain>"; to change it, star another brain. If the starred brain's folder is gone, the Gate falls back
  to the brain of the chat touched last. Every write result says which brain it used, and the Gate's instructions
  tell the AI to pass `brain` only when the owner names another brain. The rules live in `server/gate_brain.py`.

- **A posted message runs exactly like a typed one:** it goes through the dashboard's own chat loop, so the answer
  streams on every open tab, has a Stop button, is saved to History, written to `memory/conversations` and fed to
  self-learning. Its bubble is labelled **via ChatGPT** or **via Claude**.
- **A chat that is answering** takes the message as a follow-up, as when the owner types while Javis works.
- **Only the owner's chats** (main chat, partner chats). Customer chats and team chats can't be read or posted to.
- **A note does not run Javis:** `javis_chat_note` only saves, so it costs Javis's brain nothing, yet it goes
  through the same path as a chat turn: History, conversation log and self-learning. Each outside chat gets its own
  conversation **From ChatGPT: <title>** (in the interface language); with an `id` the note goes into that
  Javis chat instead. Javis can't read ChatGPT's or Claude's history, so this is how the outside AI sends over
  what is worth keeping.
- The five tools are **never** in Javis's own toolset: they appear only when the package's door calls
  `mcp_hub.tra_loi_jsonrpc(..., gate={"source": "<AI name>"})`.

### Saving Claude Code and Codex sessions automatically (Javis Sync)

A coding agent busy writing code almost never calls `javis_chat_note` by itself. **Javis Sync**
(`tools/javis-sync/javis_sync.py`) does it automatically: it runs on the machine with Claude Code or Codex, as Claude
Code's **Stop hook** and Codex's **notify** program. After each turn it sends the owner's prompt and the agent's final
answer (not the tool calls in between) to `POST /chat/external` on Javis.

- Each outside session gets its own conversation: **From Claude Code: <project folder>: <first prompt>** or **From
  Codex: ...**, saved through the normal chat path, so it lands in History, `memory/conversations` and self-learning.
  Javis runs no model for it and spends no quota.
- API keys in the text are masked before saving. Very long text is cut, with a line saying how much is missing.
- When Javis is off or unreachable, unsent turns are kept and sent on the next run; a turn Javis already has is
  skipped, never duplicated.
- The hook never breaks Claude Code or Codex: failures only go to `~/.javis-sync/sync.log`.

**Setup: just connect Gate.** As soon as Claude Code or Codex connects to Javis Gate, the Gate tells it to ask you
once: "Turn on Javis Sync?". Say yes and it calls the `javis_sync_setup` tool, runs the install command on its machine
and reports back. No command to type, no token to copy. To turn it on later, tell it "turn on Javis Sync".

- That tool creates a **save-only** token: it reaches `/chat/external` and nothing else, cannot run a chat turn and
  cannot read anything. It shows on the **Webhook & API** page, **API tokens** tab, named "Javis Sync (Claude Code)";
  revoke it there.
- Needs the Draft or Full level of the Gate door. Javis's address comes from the domain in **Settings** (or
  `DOMAIN_NAME`); when none is set, the AI takes it from the Gate address it connected to.
- Needs Python 3.8 or newer on that machine. Sessions already open pick the hook up after Claude Code or Codex
  restarts.

Manual setup (a machine not connected to Gate): create a token on the **Webhook & API** page, **API tokens** tab, then:

```bash
curl -fsSLO https://git.javisos.com/javis-os/raw/tools/javis-sync/javis_sync.py
python3 javis_sync.py install --url https://<your-javis-domain> --token jvs_...
```

`install` tests the connection first and installs nothing on a wrong URL or token. It copies the script to
`~/.javis-sync/`, adds the hook to `~/.claude/settings.json` and a `notify` line to `~/.codex/config.toml` (with a
`.bak` backup). If Codex already had a notify program, it keeps running. Only one side: add `--claude` or `--codex`.

- The first turn of a Claude Code session also sends what was said before the install.
- Status: `python3 ~/.javis-sync/javis_sync.py status`. Remove: `... uninstall` (restores Codex's previous notify).
- Never send one folder: add its path to `"exclude"` in `~/.javis-sync/config.json`. Pause one shell:
  `JAVIS_SYNC_OFF=1`.

## Quick reference of buttons and states

| What you see | Meaning / action |
|---|---|
| **● running** (green) | The plugin is loaded and its tools are available to the engine |
| **⚠ off by env** (orange) | You enabled the plugin but this machine sets `JAVIS_ENABLE_USER_PLUGINS=false` |
| **⚠ error** (red) | The manifest is broken or the code failed to load; the reason appears under the chip row |
| **○ off** (grey) | The plugin is present but disabled, exposing no tools |
| **● enabled (not loaded)** (orange) | A rare state: enabled but not loaded for some other reason. Reload the page, and if it persists check the server log |
| The **Bundled** / **Global** / **This brain** label | The plugin's source (app / the folder shared by every brain / one brain) |
| A **🔧 name** chip | A tool the plugin provides; this is the name the engine will call |
| A **🪝 name** chip | A hook the plugin registers (`pre_tool_call`, `post_tool_call` or `chatbot_turn_context`) |
| "minimum level: read only / write (safe) / full power" | The minimum permission level for the plugin's tools to be allowed to run |
| The **Enable** button | Enables the plugin (the card is off) |
| The **Disable** button | Disables the plugin (the card is on) |
| A dimmed card | The plugin is not running |
| The orange warning box at the top | User plugins are still locked; bundled plugins keep working |

## Tips

- Before deciding to write a plugin, ask again: is what is missing the **know-how** or the **action**? Missing know-how means writing a skill, which is far cheaper and easier to change.
- Read `system/plugins/datetime-vn/plugin.py` as a starting example: it is short, pure standard library, and enough to illustrate a read tool. For a hook example, read the plugin of the pack `javis.tool-usage-log` in the [javis-store](https://github.com/blogminhquy/javis-store/tree/main/packs/javis.tool-usage-log) repo.
- Put plugins in **Global** unless there is a clear reason to bind one to a brain. Global does not depend on the brain, so switching brains keeps it usable.
- If you do not use a plugin, **disable** it rather than deleting the folder, so re-enabling later is one click.
- Disabling unused plugins also shortens the tool list handed to the model, helping it pick the right tool.
- To see what capabilities Javis currently sees (agents, skills, workflows, loops, plugins), open the brain's `Javis/index.md` file through the **Files** page; it is rebuilt every time you enable or disable a plugin.

## Common problems

- **The card reads "⚠ off by env":** this machine sets `JAVIS_ENABLE_USER_PLUGINS=false`. Remove that line from `.env` (or set `true`) and restart Javis. The variable is only read at startup.
- **The environment variable is set and it is still blocked:** check that the `.env` file is in the project root, that the line has no leading `#`, and that the value is `true` (or `1`/`yes`/`on`). On Docker, set the variable in the container's Environment section rather than in a file on the host.
- **A newly dropped plugin does not appear on the page:** the folder must be **directly** inside the plugins folder (no extra nesting) and must contain `plugin.py` (or `__init__.py`). Without that, Javis does not consider it a plugin. The folder name must also be a valid slug (lowercase, no diacritics).
- **The card reads "⚠ error" with "plugin.py missing":** the folder has only `plugin.yaml`. Add the code file.
- **The card reads "⚠ error" with "manifest error: ...":** `plugin.yaml` has invalid YAML. Most often a description containing a colon without quotes.
- **The card reads "⚠ error" with "no register(ctx) function":** `plugin.py` has no `register` function, or you named it something else. It must be named exactly `register` and take one parameter.
- **The card reads "⚠ error" with a Python error name (`ModuleNotFoundError`, say):** the plugin code uses a library not installed in Javis's Python environment. Install it into the virtual environment Javis actually runs in, then restart.
- **The plugin is running but the engine does not see the tool:** most likely the tool name **collides** with an existing MCP or core tool. Javis does not let a plugin take a core tool's place, so it skips the colliding tool and writes a line to the server log. Rename the tool in `plugin.py` (a private prefix is the safest approach). Core names that cannot be reused: `javis_connections`, `javis_read_file`, `javis_list_dir`, `javis_write_file`, `javis_use_skill`.
- **The tool returns `ERROR: tool '<name>' needs a higher permission level`:** the run is permission-restricted. If it is a recurring job, raise that job's mode (see [Recurring jobs and reminders](08-recurring-jobs.md)); if it is your own plugin, review the `min_mode` declared in `register_tool`.
- **The tool returns "not connected ...":** the plugin needs a connection you have not attached. Follow the instruction in the error exactly, usually going to the **Apps** page (or **Models** for the image plugin).
- **Clicking Enable reports "plugin not found":** the list on screen is stale compared to disk (you just deleted or renamed the folder). Reload the page.
- **Clicking Enable reports "failed to write the manifest":** Javis cannot write to `plugin.yaml`, usually a folder permission issue or the file being locked by another program. See also [Troubleshooting and FAQ](17-troubleshooting.md).

## Related

- [Skills](06-skills.md) - when what you lack is know-how rather than running code.
- [Connections and business data](09-connections-and-business-data.md) - attaching external data sources; the Meta Ads, Facebook Pages and Apify plugins take their tokens from here.
- [Models and engines](10-models-and-engines.md) - why every engine can call plugin tools.
- [Recurring jobs and reminders](08-recurring-jobs.md) - the three permission levels of background work, and the `javis-schedule` plugin.
- [Zalo Agent MCP](12-zalo-agent-mcp.md) - Zalo now uses the MCP of Javis's own `javis-zalo` CLI and no longer has its own plugin.
- [.env configuration](16-env-configuration.md) - how to set an environment variable and restart.
- [Agents and Workflows](07-agents-and-workflows.md) - Javis's other kinds of capability.
