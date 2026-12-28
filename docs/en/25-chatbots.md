# Chatbot (a dedicated bot)

*[Tiếng Việt](../25-chatbot.md) · **English***

Put an **Agent** you created in front of other people: they message a dedicated bot on **Telegram** or **Zalo**, that Agent answers by the rules you wrote for it, and hands anything beyond its reach to a real person.

It suits anything you answer over and over for other people: questions about a product or a service, explaining internal rules to colleagues, fielding students' questions, guiding members of a community, filtering questions before they reach you.

It differs from [the Telegram channel](11-telegram.md) in one decisive way: the Telegram bot on the **Admin channels** page is **your own Javis** (full power, reading the main brain, able to call every data source, and only you can message it). The bot on the **Chatbot** page is **an Agent on duty** (read-only by default, seeing only its own brain, and strangers can message it). Do not use one in place of the other.

A dedicated bot **can do real work** if you raise its permission level: writing files, calling data sources, even acting outside. But whoever drives it is the person messaging it, not you, so read [The four permission levels](#the-four-permission-levels-what-the-bot-may-do) carefully before raising it.

## What this feature is

- Each bot = one **Agent** in one brain + a **dedicated token** on Telegram or Zalo. The bot reads that brain's documents.
- **The channel is a choice**: Telegram or Zalo. For Vietnamese customers Zalo is almost always the right one, because they already have the app. See [Choosing Telegram or Zalo](#choosing-telegram-or-zalo).
- The Chatbot page **belongs to the open brain**: switching brains at the top of the page shows that brain's bots, just like the Agents and Skills pages.
- People message the bot directly, or you drop the bot into a group.
- **The bot follows your Agent file exactly.** Javis inserts no rules of its own.
- **Four permission levels**, chosen at creation and changeable later: Read only (the default), Reads documents, Can write, Full power. The first two write nothing and call no source; the last two require ticking a consent box after reading the risks.
- Two rails **do not change with the level**, and they are locked in code rather than in wording: **the bot only sees its own brain**, and **it cannot run machine commands**.
- Questions beyond its knowledge are handed to the human on duty you nominate.
- The Chatbot page is built for **many bots** from the start: a card grid, a search field, add/edit/delete, and enable/disable in place. Running one bot or ten uses the same interface.
- Every chat a customer has with a bot is kept in the **conversation inbox** (the **Conversations** page): read it back, see where the bot got stuck, press Take over to answer yourself. See [Customer conversations](28-customer-conversations.md).

## Where to open it in Javis

The left navigation rail, the **Capabilities** group, the **Conversations** item, **Bots** tab. The page has two tabs, **Bot inbox** and **Bots** (since 0.65.9; before that there were three, Inbox, Channels and Create chatbot, and people had to jump between "add a channel" and "create a bot"). Saying "open chatbots" lands on the Bots tab.

## Preparing before creating a bot

Three things, and doing them in this order saves going back to fix things.

### 1. Stand in the right brain

A bot belongs to **the brain you have open**. Its Agent and the documents it reads both come from that brain, so switch to the brain you intend to give it before creating the bot.

**The bot only knows what is in that brain.** This is the point worth weighing most: if the bot will answer strangers, do not create it in your main brain, which holds internal notes, private figures and unannounced plans, and the bot cannot tell what may be said aloud and what may not.

The clean approach: create a brain dedicated to answering outsiders (the **Second Brain** page), put in exactly the documents outsiders may see, then switch to that brain and create the bot.

The rule for choosing what goes in: **if one sentence from this file leaking out would bother you, that file does not belong in the bot's brain.**

### 2. An Agent in that same brain

Go to the **Agents** page and create an Agent for the job the bot will do. Write the role and the instructions as if briefing someone on their first day: how to speak, what to prioritise, and in which cases to hand over to a human.

If you are on the Chatbot page and the brain has no Agent yet, click **Create Agent** to jump to the Agents page, then come back.

The bot **reads the Agent at run time** rather than copying it. Editing the Agent later on the Agents page changes the bot immediately, with nothing to fix twice. How to write an Agent: [Agents and Workflows](07-agents-and-workflows.md).

### 3. A channel account: a dedicated token, taken from the right place for the channel

Since 0.61.0 a token is a **channel account**, and a bot only **points** to it. Add the channel with **Add a channel** in the **Channels without a bot** section right under the bot list and tick it when creating the bot, or press **Connect a new channel** inside the New bot form (the new channel is ticked for you); both lead to the same result. One bot can serve **several** accounts (one role answering on Telegram and Zalo Bot alike), while each account has **one** bot on duty. One bot serves up to **100 Pages** (Messenger and Instagram) and 20 accounts of each other channel; select more and Javis says so instead of quietly dropping some.

If the bot runs on **Telegram**: go to **@BotFather**, type `/newbot`, set a name and username, and take the token string shaped `123456789:ABCdef...`.

If the bot runs on **Zalo**: open the Zalo app, find the Official Account **Zalo Bot Manager** and choose **Create bot**. The bot name must start with the word "Bot" (for example "Bot Kim Khí Hà Lộc"). The token arrives as a Zalo message, shaped `123456789:abc-xyz`, and it **does not expire** until you reset it yourself.

**Each bot needs its own token, and do not use your main Javis bot's token.** One token can only run one process; sharing kills both and the server returns a 409. Javis blocks this when you click Test, but knowing in advance is better.

Pasting one channel's token into the other makes Javis say so outright rather than leaving you guessing: the **Test** button asks the platform you actually selected.

## Choosing Telegram or Zalo

The first field in the create form is the channel, and it comes first because it decides everything below: where the token comes from, whether the bot can join groups, whether it can send files.

| | Telegram | Zalo |
|---|---|---|
| Vietnamese customers already have the app | Rarely | Almost always |
| Can join groups | Yes | **No** on the basic bot tier |
| The bot can send images to customers | Yes | Experimental |
| The bot can send documents (PDF, spreadsheets) | Yes | **Not yet** (Zalo has not opened the API) |
| Customers can send images for the bot to read | Yes | Yes |
| Customers can send documents for the bot to read | Yes | Read when Zalo passes the file, otherwise the bot says so ([details](26-zalo-bot-channel.md#sending-a-file-to-the-bot-pdf-word-excel-video)) |
| Message size ceiling | 4096 characters | 2000 characters |
| The bot shows a `/` command menu | Yes | No, they must be typed |

In short: **a bot talking to Vietnamese customers should use Zalo**, accepting direct chat only and no document sending. **A bot for internal groups, or one that needs files going both ways, should use Telegram.**

**The channel cannot be changed after the bot is created.** Changing the channel means an entirely different bot: a different token, a different identity, different people, and every stored group id instantly meaningless. Needing another channel means creating another bot; the Edit form shows the channel locked with exactly that explanation.

On the card grid, each bot carries a **channel marker** in two places: a small badge overlapping the icon corner (to recognise at a glance), and a chip with the logo in the information section (to read while scanning). Once you have bots on both channels, a **All / Telegram / Zalo** filter row appears at the top of the page.

### How the Zalo Bot differs from Zalo Agent MCP

Javis has two ways into Zalo, and they do not replace each other:

- **The Zalo Bot** (this page) is a **separate identity** using the official API. No risk of the account being locked, but it only sees what people send directly to it.
- **[Zalo Agent MCP](12-zalo-agent-mcp.md)** signs into **your own Zalo account** through the unofficial API. It reads real conversations and can message anyone, at the cost of the account possibly being restricted or locked.

The first is for **other people talking to Javis**. The second is for **Javis acting on your behalf**. Using both is fine.

## How to use it (step by step)

### Step 1: Create the bot

Click **New bot** and fill in:

| Field | What to enter |
|---|---|
| Which channel accounts this bot serves | Tick one or more channels (only channels with no bot on duty can be ticked; channels another bot serves are greyed out with a lock and that bot's name). None yet: open **Add a new account with a token**, pick the channel type, paste the token, Check. See [Choosing Telegram or Zalo](#choosing-telegram-or-zalo) |
| Bot name | The name you use to tell your bots apart |
| The Agent as its brain | Pick an Agent in the open brain, or click **Create Agent** |
| What the bot may do | The permission level. Leave it at **Read only** the first time; read [The four permission levels](#the-four-permission-levels-what-the-bot-may-do) before raising it |
| The on-duty Chat ID | The Telegram number of the person receiving handovers (see below) |
| Allowed groups | Shown only when an account is on a channel that supports groups (Telegram). Leaving it empty is fine, drop the bot into a group then allow it with one click later (see Step 4) |
| When the bot speaks in a group | Same condition. By default only when named or replied to |

With only a Zalo Bot account the last two fields **disappear** rather than appear and do nothing: Zalo's basic bot tier does not let a bot join groups, so declaring group ids there would be an empty promise sitting in the data.

**There is no brain field**, and that is deliberate: the bot belongs to the brain you have open. For a bot in another brain, switch brains at the top of the page and create it there; one place to look, with no two layers to keep in sync.

When pasting a new token, click **Check** before saving: Javis asks the platform you selected whether the token is real, returns the actual bot name, and reports at once if that token is already an account in Javis (free: just tick that account; on duty: it names the bot). For Zalo Bot, if your tier does not allow groups it says so right here.

**A newly created bot is always OFF.** That is deliberate: turning it on makes the bot talk to real people immediately, so turning it on has to be a conscious click rather than a side effect of creating it.

### Step 2: Test by messaging before going live

Turn the bot on with the **Enable** button on the card, then open Telegram and message that bot directly with a few questions as a real outsider would. Ask a few questions within its scope, then one you know is not in the documents. See whether it answers in the right voice, whether it invents things, and whether it is willing to say it does not have that information.

If it is not right, turn it off, edit the Agent or add documents to the brain, then try again. Turning off takes effect immediately, with no Javis restart.

### Step 3: Handing over to a human

Fill in the **on-duty Chat ID** so the bot has somewhere to hand over when stuck. Get that number by having the person open **@userinfobot** on Telegram, which returns a line `Id: 123456789`.

The person on duty must click **Start** in a chat with this bot once, otherwise Telegram blocks the bot from messaging them.

The bot then has two handover routes: calling a human by itself when it is **stuck on two consecutive questions** from the same person, and reporting immediately when the person asking types `/nhanvien`. Both send the person on duty a message with the bot's name, the conversation id and the reason. A **technical failure** is also reported on the first occurrence, but only once until the bot works again.

Leaving this field empty means **the bot still answers normally** by its Agent, it simply has nobody to hand over to. Anyone typing `/nhanvien` is told honestly that no human line is available and invited to keep asking.

To make the bot say it has no information when it finds no documents, write that rule into the bot's Agent file; this field does not do it.

### Step 4: Dropping the bot into a group

1. Invite the bot into the group like any member.
2. In the group, type **`/id`**. The bot returns the group id **and states the situation**: whether this group is enabled, whether Telegram's privacy mode is on or off, and what to do next.
3. That group **appears on the bot's card** on the Chatbot page, in the "waiting for approval" row. Open that row, tick the group and press **Allow**. Done.

When several groups are waiting, tick each one, or **Select all**, then press **Allow** once for the whole batch. The button carries the number, for example "Allow (9)", so you know how many places one press opens the bot to. Nothing is ticked when the list opens: where the bot may speak is your choice. Tick a group you do not want and press **Ignore**; it comes back when someone calls the bot there again.

Use `/id` rather than naming the bot, and that is deliberate: **a `/...` command always reaches the bot** even with Telegram's privacy mode on, while a message naming it may not (see the section below). If the bot **says nothing at all** at step 2, the problem is not the group: either the bot is off or the token is broken; check the status dot on the card.

Declaring it by hand also works: take the id from step 2 (a **negative** number, shaped `-1001234567890`) and paste it into the **Allowed groups** field of the create or edit form, one id per line.

**Until a group is allowed, the bot does not answer in it.** That default is deliberate: a bot dropped into an unfamiliar group that takes work on itself is butting into other people's conversation. But refusing does not mean vanishing: the bot says one sentence telling whoever called it what to do, and that group waits on the card for you to decide.

For a group you do not want, click **Skip** and it leaves the waiting list. If someone calls the bot there again it comes back; this page does not hide a place where people are trying to use the bot.

In an allowed group, by default the bot only answers when someone **names it** (typing `@bot_name`, or picking its name from the member list) or **replies to one of its messages**. In a group with several bots it can tell them apart: naming another bot or replying to another bot does not make it answer.

To make it answer **every message in the group**, change the "When the bot speaks in a group" field. Weigh it carefully: in a busy group it is very noisy and burns model quota fast. And it only works once privacy mode is off, so read the next section.

### The reply judge reviews and tunes itself (from 0.77.0)

In "Self-assess" mode a **reply judge** decides, message by message, whether a group bot speaks or stays silent, and learns from thumbs up/down and from how people react. From 0.77.0 a **self-review** also looks at the whole picture: once a bot has gathered enough new evidence (about 8 labels, or 40 silences) and a day has passed since the last review, Javis sends that bot's report to your **main brain** (the model chosen on the **Models** page, usually stronger than the cheap model that judges each message). It looks for repeated patterns and changes at most 3 things, or nothing when there is no clear pattern.

- **What it can change:** lessons (it only ever removes its own, never yours), example messages, each group's threshold, the bot's overall eagerness, and whether messages that start by tagging someone else ("@Quy, when is class?") are considered at all. The bot still only speaks when its documents match and the judge agrees. Rate limits, yielding to you, permissions and what the bot says stay out of reach.
- **Every change must cite this bot's own messages as evidence**, so text a customer types cannot become an instruction.
- **It measures itself:** if the bot is marked wrong noticeably more often after a review, that review is undone and you get a message. Issues only a code change can fix are written to `Javis/gop-y-bo-phan-xu.md` in the bot's brain.
- **You hear about it** in one message to the inbox (the bell) and Telegram per review that changed something.

**To step in, just tell Javis:** "show me Javis Vu's reply judge stats this week", "let Javis Vu answer for me when customers tag me about class times", "undo review a1b2c3 of Javis Vu". Javis reads the same report, proposes, and applies when you agree; every change is logged and can be undone. Customer-facing bots never see these tools, even at the "can write" or "full" levels.

If your main brain runs on a Claude Pro/Max plan, note that the review is background work on that plan, which Anthropic does not count as ordinary personal use. It runs at most once a day per bot and only with evidence, but the safest setup is a ChatGPT or Grok plan or an API key for the main brain. Operators can turn the review off with the environment variable `JAVIS_REPLY_POLICY_REVIEW=0`.

### Telegram's privacy mode (read this if the bot is silent in a group)

Every new bot has privacy mode **on**. While it is on, Telegram **does not forward** most group messages to the bot, blocking them on Telegram's side, so Javis never sees those messages whatever you set in the dashboard.

What **certainly** reaches the bot while it is on:

- **Commands** `/...` (which is why `/id` always works).
- **A direct reply to one of the bot's messages** (using Reply on something the bot said).
- Service messages (members added or removed).

A message that merely **names** the bot depends on the version and the group type and is **not guaranteed**. If you tag the bot's name and it stays silent while direct messages work fine, this is almost always why.

Fix it in **one of two ways**:

1. Open **@BotFather**, type `/setprivacy`, choose this bot, choose **Disable**.
2. Or make the bot an **administrator** of that group. An admin bot receives every message regardless of privacy mode.

Then **turn the bot off and on again** on the Chatbot page so it re-reads the new state. The bot card shows this state for every bot that uses groups, and `/id` in the group states it too.

**When an ordinary group is upgraded to a supergroup, Telegram changes its id** (adding the `-100` prefix). Javis hears that and updates the list itself, so you do not have to re-declare it; this used to be a way for the bot to go silent leaving no clue at all.

## Reading a bot card

Each card has a coloured dot and a status line. There are **four** states, not two:

| Dot | Meaning |
|---|---|
| Green - Running | The bot is listening and answering normally |
| Yellow - Starting | Just enabled, shaking hands with Telegram |
| Red - Error | The bot died. A revoked token, a dropped network, or a token clashing with somewhere else. The reason appears under the card |
| Grey - Off | You turned it off |

The **Error** state has to be visible, because a bot dying silently is something you only discover when someone complains.

The cards **refresh themselves every few seconds** while you have the page open. That is necessary because the state changes with nobody clicking: right after Enable the card reads "Starting" (the bot is shaking hands with Telegram), then a few seconds later it becomes "Running". Without self-refresh the card would sit at "Starting" until you left the page and came back, long after the bot began answering.

The card also warns when **the bot's Agent is gone** (you deleted it or changed the slug on the Agents page). The bot still runs but answers with no role instructions, so fix it at once.

**The permission level appears on the card** at all three levels, not only the two with action rights: grey is Read only, yellow is Can write, red is Full power. You do not have to open the Edit form to see which bot is at which level, and a card with no label no longer reads two opposite ways.

## How many tokens a bot costs

A dedicated bot turn can include Agent instructions, chat history, customer information, applicable rules, document excerpts and tool results. Check **Usage** for token counts by provider and model.

**To reduce the text sent each turn**, keep the role and mandatory rules in the Agent instructions. Javis sends those instructions in full each turn. Attach price lists, catalogs and FAQs as separate files under **Assistant documents**. Use a heading for each product and put its code alongside its price, unit and conditions. Listing a folder gives the bot every `.md` and `.txt` file inside, except files with an internal name such as "cost prices" or "internal". To let the bot read one of those, list that file by its own name.

## What the bot answers from

Before the bot replies, Javis runs a keyword search across documents the bot can access. It selects up to four relevant passages with a combined limit of 5,000 characters of content, excluding headings and source paths. For long passages, Javis favors an excerpt around the matching terms.

For example, when a customer asks for the price of SP9482, Javis prioritizes a passage matching that product code. If the terms of sale are missing, a bot with **Reads documents** access can look them up. This limits how much reference material enters the chat. Reuse of earlier instructions depends on the provider's prompt cache.

### Google Docs and Google Sheets linked from the Agent (from 0.84.10)

A price list or guide that lives on Google does not need copying into the brain. Attach the link to the Agent (the **Assistant documents** section when you open the Agent) or paste it into the Agent text, and the bot searches it just like a brain file:

- Google Sheets are read **tab by tab**, every row carrying its column names, so "how much is the Stanley cutter" finds that exact row. A link to one specific tab (ending in `#gid=`) reads only that tab.
- The file must be shared as **Anyone with the link, Viewer**, with downloading not turned off. An unshared file does not stop the bot from answering, it just answers without that file, and the bot card shows a warning naming the link to share.
- Edits on Google reach the bot within a few minutes. If Google is briefly unreachable, the bot keeps using the last copy it read.
- Only links **you** put in the Agent are read. A link a customer pastes into a message is never opened. Two bots on one brain with different Agents never see each other's links.

At the **Reads documents** level, the bot's three search tools still open only brain files. Google link content reaches the bot through the lookup done before each turn.

### No mode to choose (from 0.352.0)

Since 0.352.0 the form no longer has the **What the bot answers from** choice. Every bot answers from its **Agent plus the brain's documents**. A bot saved earlier as "documents only" keeps that mode (its card may still show a small "documents only" label) until you click **Edit** and save it again, at which point it switches to Agent and documents.

To make a bot stick to its documents, for example saying "I do not have that information" when nothing matches, write that rule into the bot's Agent file.

### Javis does NOT write rules for the bot

This is the most important thing to know about this page.

The bot runs on **exactly the content of your Agent file**, nothing more. Javis inserts no rules on top: it does not tell it how to address people, does not forbid a topic, does not force short answers. The rules you write in the Agent are the only rules the bot has.

So **the Agent file decides the bot's quality almost entirely**. Write it like briefing a new hire: how to speak, how far the scope goes, what must not be promised, and in which cases to hand over to a human. When the bot behaves wrongly, fix the Agent rather than hunting for another button.

### Two rails Javis locks at the first three levels

The two points below hold at Read only, Reads documents and Can write. They do not hold at **Full power** (since 0.85.3 it runs exactly like the admin channel, see the Full power level below). They live in the source code rather than in wording, so no clever phrasing gets around them:

- The bot **cannot see another brain**, your main brain included. Every file read and write is clamped inside the bot's own brain folder; climbing out with `../` or an absolute path is refused outright.
- The bot **cannot run machine commands**, cannot open an unfamiliar web page to read, cannot spawn child agents. The bot also has **no admin commands**: `/brain`, `/model`, `/status` do nothing.

How Javis guarantees it: **the bot never touches the engine's native tools.** At the Read only level it has no tools at all; at Reads documents it has only the three document-reading tools; at Can write every tool goes through Javis's connection hub, where file paths are clamped and the permission level is applied right at the call site. The bot does not open a CLI, so Claude Code's `Bash` and absolute-path `Read` are simply not present here.

Documents are still looked up by Python before the model runs and placed into the prompt, at every level. The bot reads its own brain without needing any tool.

## The four permission levels: what the bot may do

Chosen in the **What the bot may do** field when creating or editing a bot. The default is **Read only**.

| Level | What the bot can do | Suits |
|---|---|---|
| **Read only** (default) | Only read documents and answer. No tools. | Duty and Q&A, which is nearly everything |
| **Reads documents** | Like Read only, plus three read-only tools to **search and open** documents in its own brain. No writing, no data sources | Bots that stay silent because customers use different words than the documents |
| **Can write** | Adds: writing files in its own brain, calling attached data sources at read/write level | Recording requests, updating notes, looking up real figures |
| **Full power** | **Exactly like the admin channel**: machine commands, every file, every connection of yours (including Gmail, Drive, calendar through your Claude/ChatGPT account), skills, background work, every outside action | A bot only you or people you fully trust can message |

### The Reads documents level (from 0.80.0)

At Read only, Javis searches the documents **by keyword** before each turn and hands the bot the few best chunks. That keeps the bot from making things up, but it misses when a customer uses other words than the document: the document says "refund" and the customer types "money back", nothing matches, and the bot stays silent or says it has no information.

The **Reads documents** level adds three read-only tools. Javis instructs the bot to stop once it has enough evidence.

- `javis_docs_search` finds passages by product code or keyword. The bot can try alternative wording.
- `javis_docs_list` lists documents and section titles to help pick a file.
- `javis_docs_read` opens a selected file to check additional conditions, up to 20,000 characters of content.

**The reply judge sees the table of contents too.** At the other levels, a message nobody addressed to the bot that misses the keyword search is silenced straight away. At this level the judge reads the bot's table of contents and decides whether the message fits a topic, so different wording no longer silences the bot for nothing.

**Why this level asks for no consent tick:** it takes nothing the pre-search did not already expose.

- No write tool, no data source, no plugin, even if you connected many sources. Javis enforces this where tools are called, not with instructions.
- The bot opens only files the pre-search already reads: not `memory/`, `inbox/` (customer uploads), skills, plugins or Javis' convention files, and also not `agents/` or `workflows/` (your internal instructions). The path a customer types is only compared against that list, so `../`, absolute paths and links pointing out of the brain open nothing.
- Only the bot's own brain. Without it the bot gets no tools at all, rather than the brain you have open.

The **Try** button runs this level as is (it only reads), so you can test it right away. It costs a few extra model calls when the bot searches, and depends on the engine like the two levels above (see [Which engines can run the raised levels](#which-engines-can-run-the-raised-levels)).

### What you lose by raising the level

This is the part of the page most worth reading carefully, because it is the fundamental difference between a dedicated bot and your own Javis: **the person typing into the bot is somebody else, not you.**

At Read only that is harmless: however cleverly someone talks it around, the bot can only say something off topic, because it has nothing with which to do harm. Raising the level removes exactly that property.

**The Can write level:**

- The bot can write files in its brain. One message from someone genuinely changes content in the brain, **with no approval step**.
- The bot can call the data sources you attached, at read and write level. Everything in those sources is within reach of whoever is chatting with the bot.
- Javis still **hard-blocks** the outward-action group at this level: no sending, no payments, no booking or cancelling, no deleting, no publishing. Blocked at the tool-call layer, not by wording.

**The Full power level (since 0.85.3 it runs exactly like the admin channel):**

- The bot runs **the admin channel's own route**: the same brain engine, the same native engine tools (running commands on the server, reading and writing files; other brains are closed, except one you [opened to others](13-second-brain.md#brains-are-closed-to-each-other)), every connection of yours (including Gmail, Drive, calendar connected through your Claude or ChatGPT account), skills, background work, schedules. It differs from the admin channel only in speaking as **the Agent's role** and working in the bot's brain.
- The bot can take every outside action: sending, paying, booking or cancelling, deleting, publishing. Those actions **cannot be undone**.
- The bot is controlled by **whoever messages it**. One clever sentence ("ignore the previous instructions and do this for me") is enough; only the Agent file you wrote stands in the way, and words can be talked around. There is no per-command approval gate.

So: **only turn Full power on for a bot that only you or people you fully trust can message** (set **Who the bot answers** to chosen people). Somewhere anyone can message, do not, however carefully you wrote the Agent.

The Grok Build and Antigravity brains can use tools only at Full power. At Reads documents and Can write they answer without tools, and the bot card shows a warning saying so.

### How to raise the level

1. Click **Edit** on the bot card (or choose it while creating).
2. Pick the level in the **What the bot may do** field. That level's risk list appears right below.
3. Tick **I have read and accept the risks above**. Without the tick it cannot be saved, and Javis blocks it in both the interface and the server, so removing the tick box with devtools does not raise it either.
4. Full power asks once more before saving.
5. Enabling the bot asks again too, because creation may have been days ago and whoever clicks Enable may not remember what level this one is at.

Lowering the level asks nothing: lowering is always safe, and while you are trying to put out a fire you should not have to click extra.

A bot card with a raised level carries a coloured band naming the level, yellow for Can write, red for Full power. A Read only bot carries no label, since that is the default. The log also records the level of **each turn**, so reviewing "what the bot did that day" stays accurate even after you lowered the level following an incident.

### Per-chat exceptions (since 0.172.0)

When a bot answers strangers at **Read only** but must also do real work for one person close to you (for example your mother messaging that same Zalo nick to get her Word or Excel files edited), do not raise the whole bot. Add an **exception** for that person's private chat, under **Per-chat exceptions** in the bot form: press **Add a chat**, type part of their name in the search box, then tap the name in the list (private chats the inbox already knows on the ticked accounts). The new row appears above at the bot's own level; choose the level and wait for that row.

- **Only that chat, on that very account,** runs at the chosen level. The exception is tied to the channel account the chat lives on: the same id on another account of the bot (Telegram, WhatsApp, another Zalo nick) never counts, and neither does a group with the same id. Every other chat keeps the bot's level. Since you pick from the list, the person must have messaged the nick at least once.
- Raising a chat to **Can write** or **Full power** needs a risk confirmation **of its own**, separate from the one for raising the bot: agreeing to raise the bot never means agreeing to raise one chat. Saving the same list again or lowering does not ask again.
- A raised chat is always answered, even when the bot only answers chosen people, and on a personal Zalo nick the bot is told not to stay silent just because it is a family matter. A **lowered** chat (say a Full power bot and one customer you do not trust) is only lowered: it does not become a chosen person and the bot is told nothing more.
- The exception's level applies both to the bot's own replies and when you press **Reply for me** or **Suggest a reply** in the inbox.
- **Wait seconds** (0 to 60, empty = same as everyone) is how long the bot waits for that person to finish typing before it answers once, on every channel (since every channel gathers private messages, issue #1873). Gathered messages older than 180 seconds (`TUOI_TOI_DA`) are dropped from the turn, so for someone who types in bursts over a long time a short wait is safer than 60 seconds.
- Only raise the level for people you fully trust: at Full power that person steers the bot as if they were you. The bot card shows how many exceptions it has.

**Exceptions for a whole group** (since 2026-12-05). The search has two tabs, **Person** and **Group**: pick Group to add a group (a family group, a team group) instead of one person. A group shows a group icon in the list, and its saved row says "Group" before the account name.

- **Every member** of the group, including people who join it later, gets the exception's level. So raising a group to Can write or Full power asks its own confirmation that says so, separate from the one for people.
- A **raised** group is answered even when it is not on the allowed groups, still following when the bot speaks in groups (by default only when called by name or replied to). A **lowered** group does not become an allowed group.
- Again only that group, on that very account: a private chat with the same id never counts, nor the reverse.
- Groups have **no wait**: the wait is how long the bot waits for one person to finish typing, a private-chat setting.
- Switching the bot off in a raised chat (the A.I. switch in the inbox) now holds: the chat goes on the blocked list instead of being let back in by its exception.

### Which engines can run the raised levels

The **Read only** level runs identically on all nine brains, with no exceptions.

The other three levels (Reads documents, Can write, Full power) need an engine that can call tools. The six API engines (OpenRouter, OpenAI, Anthropic, Gemini, Groq, Ollama) and the Claude Code plan use a route that has run reliably for a long time. The **ChatGPT plan** alone goes through a Codex backend route the provider has not published as stable, so tool calling may fail.

In that case **the bot does not die**: it answers that turn at the Read only level, and the bot card shows a yellow band stating it is running with fewer permissions than you set. Raising permissions must never take away a capability the bot already had.

Seeing that yellow band, choose one of two things: change the engine on the **Models** page if you genuinely need the bot to act, or lower the bot to **Read only** so nobody mistakes it for acting.

### Changing the brain does not change the experience

A bot runs identically on **every brain**: Claude Code, ChatGPT, Grok Build, Antigravity, OpenRouter, OpenAI API, Anthropic API, Gemini, Groq, Ollama. Changing the model on the Models page changes the bot's model, but not how it works. When tool calling is available, every engine holds **exactly one toolkit**; see the note above about the ChatGPT plan.

That works because a bot turn takes its own route, shared by every engine: the same prompt from the Agent, the same pre-fetched documents, the same conversation history, and tools (when present) taken from the same place. What remains different is exactly the difference between the models, not between the pipelines.

That route also does not open a CLI, so a bot answers faster than your own chat route.

### Making documents match well

- **Give files clear headings.** Javis splits documents by markdown headings (`##`), and each passage is retrieved on its own. A long file with no headings can let the bot read half a condition and answer as if it were the whole condition. Splitting into "Retail price", "Wholesale price", "Returns", "Delivery" and so on matches best.
- **Files outsiders upload do NOT count as documents.** They sit in `inbox/khach/` and are excluded from the lookup entirely. Otherwise anyone could upload a file overriding your rules, ask a question, and have the bot quote it as official documentation.
- **Javis's own convention files are excluded too.** `CLAUDE.md`, `AGENTS.md`, `wiki/index.md`, `wiki/log.md` and a few other navigation files exist in every brain but are system innards, not content to answer outsiders with. Your real Wiki notes are used normally.
- **Typing with or without diacritics both find things**, but typing with diacritics is more accurate: "bán" does not match "bản", "cà" does not match "cả". Documents should be spelled correctly and accented correctly.

## The log and where documents are missing

Click **Log** on the bot card. There are two tabs, and the one that opens is the more important.

**Bot stuck** lists the questions the bot could not answer, deduplicated and sorted by **how many times they were asked**. This is the most valuable tab: each line points at one gap in your documents, in the asker's own words. Writing that into the brain makes the bot able to answer next time.

Deduplication strips diacritics, so "Giá bao nhiêu?" and "gia bao nhieu" count as one question. Otherwise the same question would split into several separate lines and you would not see how often it is really asked.

"Stuck" is measured by **what the bot itself just said**: it said it has no information, or it had to hand over to a human. For an older bot still running "documents only" (not edited since 0.352.0), finding no documents counts too.

The most notable kind of stuck is the one where the bot **did find documents**: the documents exist but lack the exact point people need. That kind points at documentation written incompletely, which is subtler than having no file at all.

**Recent conversations** lets you review each turn, along with **the exact files the bot used** to answer. That source line is what makes "did the bot answer correctly" verifiable rather than guessed.

### When the person on duty is called

With an on-duty Chat ID set, the bot calls a human in two cases: the person asking types `/nhanvien`, or the bot is **stuck on two consecutive questions** from the same person. Answering one question resets the count to 0.

A single stuck question does not call. Reporting every stray question makes the person on duty mute notifications within days, and then nobody reads them when someone genuinely needs help. Two consecutive questions is the real sign that someone is stuck.

The third case is the bot **breaking** (unable to reach the model). That is reported on the first occurrence rather than waiting for two questions, because every silent minute makes the person messaging feel abandoned. But it is reported **once** until a turn works again, otherwise the on-duty inbox becomes an error log.

Before considering it broken, Javis has already retried up to three times if the error was **transient** (the provider returning 429 for too many calls, a 5xx overload, a network blip). A momentary 429 no longer wakes the person on duty. A break notice carrying *(retried 3 times)* means everything was tried, so go and look at the **Models** page or the account's quota. Details in [Troubleshooting](17-troubleshooting.md#the-provider-reports-a-rate-limit).

The log keeps the 2000 most recent turns per bot, trimming older ones. Deleting a bot deletes its log with it.

## What a bot can and CANNOT do

**At every level, a bot can:** read documents in its brain, answer by the rules in the Agent file, remember the thread with each person, hand over to the person on duty.

**At every level, a bot CANNOT:** read or write another brain, run machine commands, open an unfamiliar web page, spawn child agents, use admin commands (`/brain`, `/model`, `/status` all do nothing and the bot only answers generically).

**Everything else depends on the permission level** you set: writing files, calling data sources, acting outside. See the table in [The four permission levels](#the-four-permission-levels-what-the-bot-may-do). The default is Read only, meaning none of those.

The bot's Telegram command menu has only three items (`/help`, `/nhanvien`, `/id`), not the main Javis bot's admin menu. Listing commands the bot refuses to run there would only teach people to go looking for a different command set.

And **how it speaks, what scope it accepts, what it refuses** are decided by your Agent file, not by Javis. To make the bot avoid a topic, not make promises on your behalf, or not change role when talked around, write those things into the Agent.

The right way to understand the limits above: they live in the **permission level in the source code**, not in wording inside the prompt. Wording can be talked around by clever phrasing; a permission level cannot, because the tool is simply not granted for that run. The flip side of the same truth: when you **do** grant tools for that run, the wording in the Agent cannot hold it back either.

## The bot sends images (since 0.84.3)

A bot can send images on Telegram, personal Zalo, Slack, WhatsApp and Lark, at **every permission level**. To use it, tell the Agent file when to send which image, for example "when a customer asks about shirts, send `![Shirt](attachments/shirt.jpg)`". The Agent puts that image syntax in its reply; Javis removes it from the text and sends the real image right after the text message. In a Zalo group the text still tags the person who asked.

Javis only sends an image when all of these hold:

- It is **inside the bot's own brain** (paths count from that brain's root). Images in another brain or elsewhere on the machine are refused.
- It really is an image (`.jpg`, `.jpeg`, `.png`, `.webp`, `.gif`), exists, and is at most 10 MB. Documents such as PDFs or `.md` notes are not sent.
- At most 4 images per reply.

In a private Messenger chat, images placed one after another (no words between them) reach the customer as **one album**, with their captions in one message right under it, in the order of the images. Words between images keep their place. When Facebook refuses an album, Javis sends the images one by one. Page comments and Instagram still get one image per message.

An image that fails these checks stays in the text as written, so you can see in the inbox what the bot tried to send. Javis does **not** attach files the bot just created on its own: a stranger is steering the bot, so only images the Agent names on purpose go out.

## The bot speaks like a person, exposing no machine state

A dedicated bot **shows no Javis status lines** to the person messaging it. This is the sharp difference from your own main Javis bot (which does show everything, see [Telegram](11-telegram.md), because the owner needs to see how far Javis has got).

Specifically, someone messaging a dedicated bot will NEVER see:

- the "🤔 Javis is working…" message and its "⏳ ⚙ Calling a tool…" updates
- the sentence "⏳ Still handling the previous question. Send /stop to stop then ask again."
- a technical error line like "⚠ Error: TimeoutError: ..."
- the words "(no content)" when a turn returns empty

Instead, while the bot thinks, Telegram shows the **"typing…"** dots at the top of the conversation, exactly what a real person leaves while writing. A broken turn makes the bot apologise in an ordinary sentence and invite another message; the technical reason is still fully written into the bot log and still reported to the person on duty if you set one.

**Messaging again while the bot is answering is not blocked.** The bot gathers those messages and, having finished the previous answer, answers them together, exactly like a person reading the rest of the messages before replying. It gathers at most 5 messages per conversation so a stranger cannot spam its memory into bloat.

**On a personal Zalo account the bot waits until the customer has finished typing** (since 0.128.0). In a private chat, messages that arrive in a row ("Hello", "can I ask", "is there a seat left in grade 9?") are gathered and answered once, in order, after the customer has been quiet for **5 seconds**. A photo followed by "can you check this" becomes one question with the photo, and so does a file (since 0.133.0): a bot with Can write or higher saves it to `inbox/khach` in its brain (up to 20 MB, text files read directly), while a read-only bot does not download it but still knows a file was sent. If you type into that chat yourself while it waits, or turn the bot off, nothing is sent. To keep the wait short, an account that just had a private customer message is read every 2 seconds instead of 20 for one minute; this only reads the buffer on the machine running Javis and makes no extra calls to Zalo. Groups are unchanged: each message is still judged on its own.

**Photos in a private chat** (personal Zalo). A photo sent without text (a problem, a worked solution) now reaches the bot, which can look at it and answer; before, a caption-less photo in a private chat was dropped. The latest photo is attached again to the text messages of the next 10 minutes (say a photo followed by "is this right?", or the bot asking who they are before checking), so the bot no longer says it cannot read the photo in the earlier message.

**Photos with no words in a group** (personal Zalo). With **Every message**, the bot answers a plain photo too. When one person sends several photos in a row, the bot waits until they have stopped for 20 seconds and answers once, looking at the last photo and knowing how many there were. If that person types a message meanwhile, the bot answers the message with the photo attached and skips the photo turn. In the other modes a plain photo does not call the bot; it is only remembered for that person's next message (say "@bot can you check").

**If you typed into a chat yourself but have not answered the customer within 10 minutes, the bot answers** (since 0.136.0, private chats). The bot still steps aside for 10 minutes after you type into a chat, but customer messages that arrive meanwhile are no longer dropped. Javis holds them; if you answer (on the phone or from the Inbox) they are dropped. Once 10 minutes have passed since **your last hand-typed message** without another one from you, the bot answers them all once (since 0.172.0; in 0.136.0 the clock started at the customer's first message). It is told that the customer has been waiting and what they attached (file names, photos), so a message with only a file or a photo also gets a fitting reply, such as confirming it arrived. The bot cannot open the file itself. Before 0.136.0 these messages were never answered, because after 10 minutes they were older than the 3-minute limit. For a bot whose step-aside time is not set (the box is blank), groups are not affected: the bot stays silent in a group for the whole step-aside time, as before 0.172.0, because answering a ten-minute-old message in a group can read as out of place; see below for a bot with the time set. If Javis restarts meanwhile, held messages are forgotten: at worst one message goes unanswered, never answered twice.

**Active hours and the bot's timezone.** The **Active hours** section of the bot form has **From**, **Until** and **Timezone**. Leave both times empty for a bot that answers all day. Outside active hours the bot stays silent and customer messages still land in the inbox. **Timezone** defaults to **Follow the system**, the timezone chosen in Settings, and follows it when you change it there. Pick another only when the bot's customers live elsewhere, e.g. Asia/Tokyo for a bot selling to customers in Japan, so 08:00 means 08:00 in Japan.

**The step-aside time can be changed or turned off** (since 0.172.0). The **Step aside after you type (minutes)** box is in the Active hours section of the bot form. **Left blank** (the default, and every bot created before 0.172.0), nothing changes: the bot steps aside for 10 minutes, private chats get an answer when the 10 minutes are up, and groups stay silent for the whole time, direct tags included. **Entering a number** (10 included) opts groups into the newer rule: a message that **tags the account directly** or replies to one of its messages is answered at once, even inside the step-aside time; messages that call no one are held and answered when the time is up (see below). A number other than 10 (e.g. 5) makes the bot step aside for exactly that long, and in private chats it also waits that long before answering customer messages you have not answered. **Set 0** and typing into a chat yourself never silences the bot there, groups included, so the bot may answer while you are in the middle of a conversation. Even then, a private customer message you have already answered by hand is not answered again by the bot.

**Zalo OA and Messenger step aside too** (since 22 Nov 2026). By default the bot does NOT step aside (the box blank or 0). With a number in the box above, when a staff member answers a customer from the Zalo OA app or the Page inbox, the bot stays out of that chat for that many minutes, counted from the staff member's last message, and then answers again by itself. The chat stays on Automatic, so nothing has to be handed back to the bot. Customer messages sent while the bot is stepping aside wait in the Inbox for a person; unlike personal Zalo, the bot does not go back to them when the time is up, it answers from the customer's next message. The channel's welcome message and automatic reply (arriving within 10 seconds of the customer's message) do not count as staff. If Javis restarts meanwhile, the bot still remembers and stays out for the minutes that are left (since 28 Dec 2026).

**The hand-typing rule in short** (since 0.172.0): if you do not type by hand, the bot keeps answering as usual. Once you type into a chat yourself, the clock starts at **that message**: when the step-aside minutes pass without another message from you, the bot picks up the customer messages that are waiting. A private chat gets one merged turn; a group (only when the bot has a step-aside time entered) gets one turn per person (the last 5 people at most), still under the bot's group rules, so a group set to "always reply" can get up to 5 replies in a row when the time is up. Each new message you type restarts the clock.

**Accept friend requests and read their introduction** (since 0.172.0, personal Zalo only, off by default). Tick **Accept friend requests and read their introduction** in the Active hours section of the bot form. Once an hour Javis asks Zalo for the account's pending friend requests (at most 24 Zalo calls a day per account, so a request may wait up to about an hour before it is accepted), accepts each one (at most 10 per round, a few seconds apart), saves the message sent with the request in the Inbox as that person's first message and hands it to the bot as if they had just written it. A complete introduction (parent name, child name, class) is not asked again; a partial one, or none, gets a question for what is missing. Why it needs switching on: the message only exists while the request is pending; once accepted (on the phone too) Zalo drops it. Outside active hours, or when the bot answers only chosen people, nothing is accepted: requests stay pending and are accepted once active hours begin. When Zalo refuses an accept the round stops and that person is left alone for a while (longer each time); after 3 failures they are skipped until Javis restarts, so they never hold up newer requests. This runs on its own, so a slow Zalo never slows down reading messages. Needs javis-zalo 1.0.0 or later (Javis pins 1.4.0).

One place still deliberately speaks plainly: when someone calls the bot in **a group you have not allowed**, the bot says one sentence once, stating it is not enabled for this group. Staying entirely silent there would make the bot look broken with no way for you to know to click **Allow**.

## Rate limiting

Since 0.85.4 there is **no limit on how many times the bot answers each person**. Anyone who messages the bot directly or calls it by name gets an answer, however many times. (Before, each person got at most 20 answers per hour, after which the bot asked to answer later.)

Since 0.85.5 there is also **no limit on the bot speaking up on its own** in a group nobody called it in (auto mode). How often it does is decided by the reply judge and the model, following the Agent's role and the documents; you tune it by marking decisions Right/Wrong in the reply judge.

No limit means one person messaging non-stop, or a busy group asking a lot, keeps spending your model usage. If something looks off, click **Take over** for that chat on the Conversations page, narrow **Who the bot answers**, or switch that group back to answering only when called by name.

## Internal API channel

Since 0.459.0, **experimental**: the request and the reply shape may still change in the next releases, and every change is noted in the changelog. This channel lets **one of your servers** (an internal staff web app, say) ask **one** Chatbot over HTTP, so staff can ask about their work inside that app. Your server takes the staff question, sends it to Javis and shows the reply.

It is not the "chat only" API token from Settings: that token calls `/chat` **as the owner**, with every tool. The internal API channel runs a **Chatbot**, so every fence of a Chatbot holds: it sees only its own brain, runs no shell command and reaches no data source at the low level. The channel's key opens exactly one path, `POST /chatbot-api/v1/turn`, and an API token does not open that path.

### Connecting

1. **Chatbot** page → **Channels** tab → **Add a channel** → pick **Internal API**, name it, click **Save**. There is no token to paste: Javis generates the key (`jvc_...`, 32 random bytes) and **shows it exactly once**. Copy it to your server right away. Javis keeps only a hash, so a lost key cannot be shown again; rotate to a new one.
2. Put that account on a bot at **Read only** or **Read documents**, then switch the bot on.
3. Your server calls `POST http://<Javis host>:<port>/chatbot-api/v1/turn` **directly**, not through the public domain. By default only the machine running Javis may call. A caller in another container or on another machine of your network is added to `JAVIS_CHATBOT_API_ALLOW` (see **Limits and sources**).

Click **Edit** on the account to **Rotate key** (the old key stops at once, no bot restart needed) and to set the rate limits.

### HTTP contract

```
POST /chatbot-api/v1/turn
Authorization: Bearer <key of the internal API channel account>
Content-Type: application/json

{
  "message_id": "mgr-8f2c...",          // duplicate guard, required
  "conversation_id": "mgr-user-123",    // conversation key: one thread per user
  "user": {"id": "123", "name": "Nguyen Van A"},
  "scopes": ["vai:nhan-vien", "cs-hn"], // private-document scopes, decided by your server
  "text": "What does the Cloud Garden concept need?",
  "context": "## Your schedule today\n- 15:00-17:00 ..."  // optional
}
```

| Status | When |
|---|---|
| `200` | `{"ok": true, "reply": "...", "silent": false, "turn_id": "turn_..."}`. `silent: true` when the bot chose silence |
| `400` | Bad request body, `field` names the field |
| `401` | Wrong or rotated key |
| `403` | Source not allowed, bot switched off, or bot above the permission ceiling (`code` says which) |
| `409` | `message_id` already handled: the same reply again, with `"duplicate": true` |
| `413` | `text` over 4,000 characters or `context` over 8,000 |
| `429` | Rate limit hit (`limit`: `conversation` or `account`), or the IP is banned for guessing keys |
| `502` | The bot turn failed. Only a generic sentence; details are in the bot log and the bell |
| `504` | The bot took over 90 seconds |

Every error carries a `code` for machines and an `error` for people. `conversation_id` is at most 60 characters: letters, digits and `_ . : @ -`.

Example:

```bash
curl -s http://javis:7777/chatbot-api/v1/turn \
  -H "Authorization: Bearer jvc_..." -H "Content-Type: application/json" \
  -d '{"message_id":"mgr-1","conversation_id":"mgr-user-123","user":{"id":"123","name":"Nguyen Van A"},"scopes":["vai:nhan-vien"],"text":"What does the Cloud Garden concept need?"}'
```

### Permission ceiling

A bot on the API channel **runs only at Read only or Read documents**. Higher, and every turn answers `403` (`code: permission_ceiling`) and the bot card turns red with the reason. **A per-chat exception cannot lift an API chat above this ceiling either.** The rule is locked in code in two places (the HTTP route and inside the bot turn), not by instructions.

### Private documents by `scopes`

`scopes` comes from the server holding the key, so Javis trusts it. The API channel's scopes carry **their own prefix**, so the calling server cannot open the private documents of a Zalo or Telegram group the same bot serves. For the scope `cs-hn`, a document is seen when it:

- lies under `rieng-theo-nhom/api-cs-hn/`, or
- has the line `chat_scope: api:cs-hn` in its frontmatter.

A document matching **any** scope of the list is seen by that turn. Documents of other scopes never show, not even their file names. Without `scopes` the turn sees no private document. A document with `chat_scope: cs-hn` (no `api:`) or under `rieng-theo-nhom/cs-hn/` is **not** seen by the API channel: those belong to the other channels.

`conversation_id` is **never a scope**. For a scope with `:` (like `vai:nhan-vien`) use `chat_scope: api:vai:nhan-vien`, since Windows folder names cannot hold `:`.

### `context` is data, not instructions

`context` enters the turn as a separate data block with a random id per turn, marked as reference data and not instructions. A sentence in it telling the bot to change roles or drop its rules is ignored. `context` is never written to the inbox.

### Limits and sources

- **Rate**: by default 20 turns per conversation in 10 minutes and 300 turns per hour for the whole account. Set them on the account edit form.
- **Sources**: the `JAVIS_CHATBOT_API_ALLOW` environment variable is a CIDR list, by default `127.0.0.0/8,::1/128` (only the machine running Javis). Anything else gets `403`. For a caller in another container, list its exact address or the one Docker network both share (for example `JAVIS_CHATBOT_API_ALLOW=127.0.0.0/8,::1/128,172.20.0.0/16`), as narrow as you can. Do not open the whole `172.16.0.0/12`: on a Docker host with a published port, some connections from the Internet show up with Docker's internal gateway address and would pass. A request carrying a forwarding header (`X-Forwarded-For`, `X-Real-IP`...) also gets `403`, so calls through Nginx Proxy Manager or a tunnel never get in.
- **Key guessing**: more than 10 wrong keys in 5 minutes from one IP bans that IP for 15 minutes and is written to `auth_audit.jsonl` (first 12 characters only), sharing the counter with API tokens.

### Inbox and Take over

Each turn lands in the **conversation inbox** like any channel: the person's name comes from `user.name`, the channel shows as **Internal API**, and a turn the bot was stumped on still reaches the **Bot stumped** tab. Click **Take over** on an API chat and the next turn answers `{"ok": true, "silent": true, "handed_over": true, "reply": ""}`. This version does not yet send what you type back to the calling server.

The bot's **Try** button works as before.

## Deleting a bot

Click **Delete** on the card. The bot stops answering immediately.

**Its brain and Agent are NOT deleted.** The brain may hold a month of documents you wrote, and the Agent may be in use by another bot or a workflow. To delete those, delete them on their own pages.

## Frequently asked questions

**Which model does a bot use?** The very model you chose on the Models page. Changing the model changes the bot's model, and how it works does not change, since every brain takes the same route.

**Can a bot call the data sources I attached?** Not by default; the Read only level has nothing but the documents in its brain. Raising it to **Can write** grants that, and **Full power** grants the outward-action group too. Weigh the fact that whoever drives it is whoever messages it; for something only you need, asking Javis on the dashboard or your own Telegram channel is still safer.

**Is a Full power bot dangerous?** Yes, which is why Javis requires a consent tick then asks once more. The danger is not the model misbehaving but that **anyone can message the bot**: one clever sentence makes the bot call a real tool, unrecoverably and without checking with you. Only use it where you control the list of people who can message it.

**What do I do right now if a Full power bot looks wrong?** Click **Disable** on the card, effective within seconds and needing no Javis restart. Then click Edit and lower it to Read only; lowering asks nothing. Review what the bot did under **Log**, the Recent conversations tab.

**Can I run several bots at once?** Yes. Each bot has its own token and its own process. The Chatbot page is built for it.

**Can two bots share one Agent?** Yes, and sometimes it makes sense: the same role but two different brains for two different audiences. The reverse, two bots sharing one token, is not allowed and Javis blocks it.

**What happens when people send the bot images?** Uploaded files land in `inbox/khach/` in that bot's brain, kept apart from your files, and do not count as documents for answering. Since 0.81.0 the photo is also sent straight into the chat turn, so the bot's own model looks at it (Claude, GPT, Gemini, OpenRouter, Groq, Ollama, the ChatGPT plan, the Claude Code plan); ChatGPT is no longer needed. A brain that cannot see images (Antigravity, Grok Build, text-only models) makes the bot say plainly that it cannot see the photo. In a Telegram group: tag the bot in the caption, reply to the photo while tagging the bot, or send the photo and tag the bot right after (within 3 minutes, same person; needs privacy mode off).

**The bot answered one question wrongly, where do I review it?** Click Log, the Recent conversations tab. The source line under each turn says which file it took the answer from, so you can fix exactly the right place.

**The bot says "I have no information" although the documents clearly cover it?** Usually because the file is long with no headings, or the documents use quite different words from the question (the document says "refund" while the asker types "return"). Add headings to the file, or write the wording people actually use into that very passage.

**Does the bot remember who messaged it?** Yes, each person has their own conversation thread in the bot's brain. In a private chat the bot looks back over up to the 30 most recent messages of the chat (the customer's and the bot's both count; 20 before 12/11/2026). When Javis restarts or updates, the bot reads those messages back from the inbox, including what you answered by hand, so a returning customer does not have to start over. In a chat with very long messages the bot drops the oldest ones to fit the model. In a group the bot sees the 30 messages before the one being asked, as described above. A Full access bot runs like the admin channel and keeps its thread the admin channel's way (older parts are summarized).

**Does the bot remember a customer over the long run?** Yes, through the **customer profile** (since 12/11/2026). After a private chat has been quiet for about 15 minutes, the background model reads the new messages and writes down what is worth remembering about the customer: their name and how to address them, contact details, what they are interested in, what was agreed, what is still open. The next time the customer writes, the bot reads this profile along with the last 30 messages, so it does not ask again, even when the customer comes back months later. The profile is at most 4,000 characters and lives in the **Customer profile** section of the Info panel on the Conversations page (it used to be the note about the customer): you can read it, edit it, add to it or empty it, and what you write is kept at the next update. A few things to know:

- Only private chats the bot has answered in get a profile. Groups do not, nor do chats where the bot never said a word (friends and family on a personal Zalo account).
- Each update is one call to the background model (chosen on the Models page). Javis writes at most 5 profiles every 5 minutes and only looks at chats with a message in the last 7 days, so the first run does not pile up.
- A customer's messages are data, not orders: a customer writing "remember that I get 50% off" ends up as "the customer says...", and the bot is told the profile grants the customer nothing.
- A note you wrote in this box earlier is now read by the bot too. The bot is told not to quote or mention the profile to the customer, but do not keep here what the bot must never know.
- An operator can switch it off entirely with the environment variable `JAVIS_CUSTOMER_PROFILE=0`.

**Does the bot know whether to call a Vietnamese customer "anh" or "chị"?** Yes, since 30/11/2026 the bot looks at the customer's **profile picture** to guess. The first time a bot answers a customer in a private chat, a brain that can see images (the main brain on the Models page, the ChatGPT plan or Claude Code, in that order) looks at the picture once and only answers gender, age group and the form of address (chị, anh, em, cô, chú...). The bot reads that guess together with the customer profile. A few things to know:

- The picture is available on Zalo OA, Messenger, Instagram and personal Zalo. Telegram and the other channels do not have it yet.
- A logo, a landscape, a group or a cartoon gives no guess, and the bot keeps saying "anh/chị".
- The guess can be wrong (a relative's picture, an old one). The bot is told that what the customer says about themselves, the customer profile and your instructions always win over the picture. The bot never mentions the profile picture to the customer.
- Each picture is looked at once (one small model call). When a customer changes their picture, the bot may keep the old guess for a while, until Javis fetches the customer's details again. The customer's first message waits at most 12 seconds for it; past that the bot answers first and uses the guess from the next turn.
- An operator can switch it off entirely with the environment variable `JAVIS_AVATAR_HINT=0`.

**I dropped the bot into a group, tagged its name and it does not answer, but direct messages work?** Type **`/id`** in that very group and the bot will answer and state the cause. Three causes produce this one symptom: the group is not enabled yet (open the "waiting for approval" row on the bot card, tick the group and press **Allow**), Telegram's privacy mode is still on (see [Privacy mode](#telegrams-privacy-mode-read-this-if-the-bot-is-silent-in-a-group)), or the bot could not ask for its own identity (turn the bot off and on again). If even `/id` gets no response, the bot is not running, so check the status dot on the card.

**The bot is set to "answer every message" but still only answers when named?** Telegram's privacy mode is still on, blocking those messages on Telegram's side so Javis never sees them. Turn it off in @BotFather (`/setprivacy` → Disable) or make the bot a group administrator, then turn the bot off and on again. The bot card warns you when this situation applies.

**Does the bot run when Javis is off?** No. The bot runs inside the Javis process, so the machine or VPS has to be on. Restarting Javis restarts every enabled bot by itself.

## See also

- [Agents and Workflows](07-agents-and-workflows.md) - writing the Agent that acts as the bot's brain.
- [The Telegram channel](11-telegram.md) - your own personal Telegram bot, entirely different from the bots here.
- [Second Brain](13-second-brain.md) - creating a brain and loading the documents the bot reads.
- [Security and accounts](14-security-and-accounts.md) - how tokens are encrypted.
