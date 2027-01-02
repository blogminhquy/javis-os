# Changelog

*[Tiếng Việt](CHANGELOG.md) · **English***

Javis OS release history, newest first. You can also read it inside the app under **Settings → Updates**.

English entries start at 0.66.0. Every earlier release is described in the Vietnamese [CHANGELOG.md](CHANGELOG.md), which remains the maintainer's original; the in-app Updates page shows those older entries in Vietnamese.

Format: each release is a `## [x.y.z] - date` block, with changes grouped under `### Added / Fixed / Improved / Security`.

## [0.825.1] - 2027-01-02
### Fixed
- On iPhone, use Save to Files from the share sheet or download directly. Downloads include the latest saved edits.
- Excel cells show results for supported formulas. Tap a cell to inspect the formula. Excel files named .xlxs download as .xlsx.

## [0.825.0] - 2027-01-02
### Added
- **Edit individual Excel and CSV cells** in chat or Files. Select Download to get the saved file.
- Open an older .xls file and make an editable .xlsx copy of its cell values without changing the original.

## [0.824.0] - 2027-01-01
### Added
- **See Javis as one of your people does.** On a machine with staff (the Javis Business pack), the owner can open the whole screen as that person sees it: menu, chats, tasks, customer inbox. The orange bar on top always says whose screen it is, and Leave takes you back.
- **Looking changes nothing of theirs.** Sending, editing and deleting are held back, and Javis says that nothing has changed. You can try a chat, and only you see that test chat.
- **They are told.** Their bell says who looked and when. Their password, keys and AI accounts stay closed.
- **Nothing changes on a machine you use alone.**

## [0.823.0] - 2027-01-01
### Added
- **Staff have the owner's Partners page.** With Javis Business, a staff member now chats with each partner right on the Partners page: picture, last message time, unread dot, a ring while it answers, a history per partner, search, tag filter and pins of their own. Those allowed to make partners make and edit their own in the owner's editor, and others can use them once the owner approves. Rights stay with the owner: staff do not see the instructions of a partner they may only use, nor anyone else's chats, and only the owner runs workflows. Nothing changes without Javis Business.
- **Staff can search their own chats.** Their history column has a search box, on the Chat page and inside each partner.
### Improved
- **Partners answer staff more closely.** A partner now knows the names of the skills and documents picked for it when staff ask, and opens them when needed, still within what that person may read.
- **A partner's instructions are better kept.** Javis no longer reads, lists or searches the files of partners and workflows a staff member did not make when they ask it to. Once the owner deletes a partner or makes it anew, whoever made the old one has no say in it, and a draft waiting for approval shows all of its text.

## [0.822.0] - 2027-01-01
### Added
- **Staff pick the model and Effort right in the chat box.** People who share your Javis get the model and Effort buttons under the chat box as you do, with only the models you granted them. A pick changes the open chat only, and the grant is checked again on every message.
- **No grant is said plainly.** The two buttons show the model in use with a lock; tapping one says to ask the owner for access.
### Fixed
- **An Effort picked before the first message counts from that message.** The first message could run before the level just picked was saved.

## [0.821.3] - 2027-01-01
### Fixed
- **The owner's chat page holds only the owner's chats.** Staff chats no longer mix into the history, the search, the unread dots, projects and Archived. To read someone's chats, open the viewer for that person. Nothing changes on an install with no staff accounts.
- **No more typing into a staff chat by mistake.** A tab still open on one says whose chat it is, with a button to the viewer, and what was typed goes back to the input box.
- **Customers' chats with a chatbot no longer carry a staff member's name.** When a staff member had just switched a chatbot on, the chats that followed sat in that person's history. They are now where they belong, in the history of the partner linked to the chatbot.

## [0.821.2] - 2026-12-31
### Fixed
- **Dictation: a sentence that was heard right is no longer corrected into a wrong one.** After you press stop, the model may only change what sounds close to what you said, like "cloud code" to "Claude Code". A word it dropped, added or swapped for another goes back to the way it was heard.
### Improved
- **Plain Vietnamese sentences land sooner.** On a computer, when the browser and the ear write the same sentence, Javis takes it at once without calling a model: no wait, no quota spent.

## [0.821.1] - 2026-12-31
### Security
- **A new staff member starts on a new, empty chat.** Opening an invite link or signing in inside a browser the owner was still using used to show the owner's last chat. Each account now sees only its own.
- **Switching accounts signs the previous person out for good.** Their open tabs reload, and their notifications no longer show on that device.
- **Nothing to do on your side.** After the update, when a staff member opens Javis again, what the owner left in that browser is cleared. That first time they start on a new chat; their earlier chats are still in the list.

## [0.821.0] - 2026-12-31
### Added
- **One Team page for the whole company.** With a plugin that adds staff (Javis Business), staff have Team in their menu: the same page and the same chat as the owner. Without such a plugin the Team page stays as it was.
- **Add people to a team right on the Team page.** The Team tab lists the people, with Add people, Make team lead and Remove from team. A team of people only, with no AI assistant, can be made too.
- **Files, replies, mentions, search, mute and taking a message down for everybody in a team.** What each person may do follows their rights in the team, and somebody new reads only from the moment they joined.
- **Staff give each other tasks right in the team chat.** The plus button by the message box, then Give a member a task; it shows as a card in the chat and on the Tasks page of whoever got it.
- **AI assistants answer staff who mention them with @.** The answer runs with the rights and the AI of whoever asked, and says so under the message. The assistant only looks things up and answers; it does nothing outside.
- **A permission plugin can keep the people of a team.** New question kind `team`, `ctx.teams()`, `ctx.register_team_people()` and the place `team.settings` in a team's settings.
### Improved
- **The create-team box loads with the Team page**, so the app starts a little lighter.

## [0.820.0] - 2026-12-31
### Added
- **The mic writes down what you say without any API key.** With a Vietnamese interface Javis downloads a light ear of about 40 MB by itself and writes down what you say in a chat box on the machine it runs on, with no plan quota. A sentence takes about a second. This ear is now asked first.
- **The other ears stay behind it.** What the new ear cannot hear goes to your ChatGPT plan or your Groq, OpenAI or Gemini key. With many English words in a Vietnamese sentence a few may come out less exact than before: press **Remove** on the Plugins page, under Software on this machine, to go back, and Javis does not download it again.
- **The ear keeps itself up to date.** A better version comes with a Javis update; the machine downloads what changed and keeps hearing with the old version meanwhile.
### Improved
- **It takes the place of the Whisper ear of about 1 GB.** A machine that already has Whisper keeps it. With an English interface Javis does not download the new ear by itself, and you can install either one.
### Fixed
- **The list of software on this machine reads well on a phone.** Install and Remove sit under the text instead of squeezing it into a narrow column.

## [0.819.0] - 2026-12-31
### Added
- **A "Team" tab on the Tasks page.** One card per member: what they are doing, where they are stuck, what is overdue, how much is done today. Press a person to see all their tasks, answer, change the due date or hand the task to someone else. The tab shows only when a plugin grants rights to staff accounts (Javis Business, for example); every other install keeps the Tasks page as it was.
- **Staff accounts have a task list of their own.** Given tasks and their own notes sit in one place, with due dates, repeats, subtasks and reminders. Start, Done or Stuck reaches whoever gave the task at once. A task marked Private is seen by nobody else.
- **Give each other tasks in a team chat.** Press + or the button on a message, choose people of the same team and a due date. The chat shows one task card whose state keeps itself up to date.

## [0.818.0] - 2026-12-31
### Improved
- **Three things few people use moved to Javis Store, so Javis is lighter.** They are the tools that read Meta Ads figures, the Tool usage log and the HTML to Webcake skill. Install them from the Store if you need them.
- **If you use them, you lose nothing.** A machine connected to Meta Ads reads its figures as before, a Tool usage log you ever switched on keeps running with its counts, and a brain that already has the HTML to Webcake skill keeps it.
- **Moving to the Store version is one press.** Update the Meta Ads card and its tools come along; install the Tool usage log pack and the counts so far are copied over.

## [0.817.0] - 2026-12-31
### Added
- **Let someone else run one brain.** When the permission plugin you installed allows it, that person gets a Settings page of their own: make and edit chatbots, add bot accounts, connect apps with a key, rename the brain and switch keeping memories on or off. All of it inside that brain only. Their chatbots stay at the two read-only levels, and a pasted key can never be read back. Without a permission plugin nothing changes.
- **Apps connected for one brain.** An app connected by the person who runs a brain is used in that brain only, and your Apps page says so with the line "Used in ... only". Every app you connect is still shared as before.
- **See who made it, and it sleeps when they leave.** Chatbots, bot accounts and apps made by the person who runs a brain say "Made by ..." on your pages. When that person no longer runs the brain, or the brain is deleted, they go to sleep and say why, and nothing is lost. Switch one on or save it and it is yours. Your own work uses an app they connected only after you press **Use it too**.

## [0.816.1] - 2026-12-31
### Fixed
- **The Javis Store no longer says "this is the latest" by mistake.** When the code of a paid pack stops working, its card says to sign in again to get new versions, with a Sign in again button, and you can update right after signing in. Without a network the card says it could not check.

## [0.816.0] - 2026-12-31
### Added
- **An installed pack can bring the company's own logo.** It shows in the menu, on the sign-in screen, on the browser tab and as the app icon, and a wide logo is no longer cropped. Without such a pack nothing changes, and the picture uploaded in Settings works as before.

## [0.815.2] - 2026-12-31
### Improved
- **The Javis star has new eyes.** The logo, the app icon and the mascot get bigger eyes that glance up to the right,
- **The browser tab icon loses its black background.** Only the star is left, on a transparent background. A logo you

## [0.815.1] - 2026-12-31
### Improved
- **An installed pack can bring its own logo and icons.** While Javis Business is active, the tab icon, the logo in the

## [0.815.0] - 2026-12-31
### Added
- **Code in the cloud with an assistant.** In a private chat, select **+ → Choose project**, pick a GitHub repository and branch, then choose **Cloud** with Codex or Claude Code. New chats with that project keep the same assistant. Javis sends the assistant’s name, role and instructions when the session starts. Memory and pinned documents stay local.
- **Spot cloud chats at a glance.** A cloud icon appears before the title in chat history and search results on both the Chat and Partners pages.
### Fixed
- **Open the Codex thread from the project bar.** The button uses the thread’s web link when available. When Codex returns only a thread ID, the button opens the Codex desktop app. You can also copy the ID from **Cloud**.

## [0.814.0] - 2026-12-29
### Added
- **Cloud chats run at the effort you pick.** The **Effort** button of the chat now works for Claude and Codex on Cloud. Until now Cloud ignored it and used the default of the model, usually Medium. Change it at any time: the next message runs at the new level.
### Improved
- **A higher effort uses up your plan faster.** A chat where you changed nothing is set to High, so work on Cloud now thinks harder and uses more of your plan than before. Pick **Medium** to keep it as it was. Codex needs version 0.180.0 or later, which you get on the **Models** page.

## [0.813.1] - 2026-12-28
### Fixed
- **ChatGPT Live calls no longer get stuck on a 404.** When OpenAI does not accept the call the usual way, Javis tries two other ways to open it. If none works, the call moves to the next path at once, and about 30 minutes later Javis tries ChatGPT Live again.
- **Call errors are in plain words.** The screen no longer shows OpenAI's address and long codes.

## [0.813.0] - 2026-12-28
### Added
- **Send more while a cloud chat is running.** With Claude, the message goes straight into the session at work: Claude reads it at its next step, or handles it right after. Codex takes no message halfway, so Javis holds it and runs it as soon as the turn ends. Press **Send now** to cut the running turn short and have it done first.
- **Several messages, pictures and files too.** A message that still waits can be taken back, and it survives a reload of the page or a restart of Javis. A message with pictures for Claude also waits for the turn to end.
### Improved
- **No more notice under the message box while a cloud chat runs.** One icon at the end of the **Cloud** bar opens that very session on Claude instead. With Codex it opens the Codex page of ChatGPT. The branch, CI and the changes are in the panel behind **Cloud**. The line now appears only when something went wrong or needs you.

## [0.812.2] - 2026-12-28
### Fixed
- **The open chat no longer gets lines about jobs from other chats.** A job that is done with points not met still shows in the notification bell, and its card still waits in that job's own chat.

## [0.812.1] - 2026-12-28
### Fixed
- **Pictures and files you sent stay visible when you reopen a cloud chat.** Until now a reload left only the words. Files stay for 3 days, as in chats on this machine. Messages sent before this version cannot get theirs back.
- **Javis says so when a project blocks a message.** When a hook in the project refuses a message to Claude in the cloud, the chat gives the reason of the hook and a button for a new chat, instead of an English line that looked like an answer of Claude.
- **The "New chat with this project" button under the message box no longer moves the chat to this machine.**

## [0.812.0] - 2026-12-28
### Added
- **Scripts of one brain can read the bots of another, when you allow it.** In the menu of the brain with the bots, under "Let coworkers of other brains read this one", there is now "Customer chats and bot logs too". Off by default, read only, and closed at once when you untick it (#2743).
### Fixed
- **Scripts can read the bot logs of their own brain again.** That file was closed together with the logs of the other brains (#2743).

## [0.811.1] - 2026-12-28
### Fixed
- **Invited accounts see the pictures an assistant sends.** A picture in a brain the account may read now shows in the chat; before, it was a broken picture box. Other files and the owner's private folders (customer inbox, chat logs) stay closed as before (#2763).

## [0.811.0] - 2026-12-28
### Added
- **See details for every pack in the Javis Store.** It shows what the pack may do, its tools with the permission level of each, and what it adds to Javis. For a pack you have not installed it shows what the Store has published; the full list still comes before you agree to install.
- **Javis Business has its own logo** on its card and in the details window.
### Improved
- **Store cards are shorter and equally tall.** Each card keeps its main button and See details. Change code, Remove code and Back to the previous version are in the details window.

## [0.810.0] - 2026-12-28
### Improved
- **One way to run Claude in the cloud.** Projects that were linked with the four steps move over when you update. There is nothing to press, and old chats go on. The old linking steps are gone from the dialog.
### Fixed
- **No more "Claude took the task but cannot report back".** Javis reads the answer from the session instead of waiting for a report. Answers of the last 7 days that got stuck this way come into the chat after the update, unless the chat has a newer message.

## [0.809.1] - 2026-12-28
### Fixed
- **Code inside bold text no longer turns into a number on Telegram.** A machine name, file name or command inside bold text, a heading or a link now shows as written. A heading with bold words no longer shows stray asterisks. Shared public pages had the same bug with code or an image inside a link, fixed too.

## [0.809.0] - 2026-12-28
### Added
- **See at once which bot answer did not reach the customer.** When Messenger, WhatsApp, Telegram, Zalo OA, Zalo Bot, Slack, Discord, Lark, Threads or WeChat refuses a bot's message, that answer is marked in red in the inbox with the reason. An answer that went out only half way, or whose outcome is unclear, says so too. A chat whose last answer was refused goes back to the ones that need a reply. Before, it looked sent while the customer kept waiting.
- **The bell rings when a bot cannot deliver**, at most once per bot in 3 hours, with how many more failed since. A customer who blocked the Page or the bot is only marked, without a bell.
### Fixed
- **Messenger gives the right reason when another app holds the chat**, instead of a general line about permissions. The server log now has Meta's detailed error codes, also when a photo or a file fails.
- **Restarting Javis no longer makes the bot talk over a staff member.** When someone on your team has just answered a customer, the bot still stays out for the minutes you set after an update or a restart.

## [0.808.2] - 2026-12-28
### Fixed
- **Self-learning no longer loses what is already in your skills.** After a learning run, a long skill with exact commands could be replaced by a short summary. What was learned is now appended to a learned additions section at the end of the skill, and the rest stays as it is. A rewritten version that lacks even one old line is dropped, and the Learning log says why. A skill that was shortened before this version can be brought back with Undo the latest learning run, or from the brain's git history.

## [0.808.1] - 2026-12-28
### Fixed
- **Telegram no longer receives Javis's internal files.** When Javis saves a memory or edits a skill while doing something else, those files are not sent to Telegram, Slack or another chat app any more. Reports, images and documents made for you are still sent as before. If you want one of the internal files, ask Javis to send it.

## [0.808.0] - 2026-12-28
### Added
- **The Groups column of the Javis Store always has an Updates item.** Its number counts the packs to update of every kind. Press it to see them all in one list; on a phone, pick it in the Groups box.
### Improved
- **After updating one pack you stay on that list.** Refresh keeps you there too, instead of going back to the whole Store.

## [0.807.1] - 2026-12-28
### Fixed
- **Reading cached Zalo history no longer blocks order confirmations.** Cached reads and outgoing messages now have separate rate limits.

## [0.807.0] - 2026-12-28
### Added
- **Enter keys and tokens in a box of their own, not in the chat.** When coding on the machine that runs Javis needs a key, a box opens over the chat for you to paste it, and Javis goes on once it is saved. The AI only knows the name of the key; Javis hands the key straight to the command that needs it and hides it in the output.
- **A Private keys card on the Apps page.** Every key is in one place to see its name, replace it or delete it. For the key of a service, Javis works out how to connect and fills in the connection; a new value reaches the connection, and deleting the key switches it off.
- **Only the owner's own chats can use a key.** Chatbots answering customers, other accounts and background work cannot. It does not work with Grok Build, an older Antigravity or code that runs on a cloud yet.

## [0.806.0] - 2026-12-28
### Added
- **Take back a message sent while Javis works.** It has an X until Javis reads it: one tap and it leaves the chat and is never done. If Javis has just read it, the chat says it was too late.
- **Send now.** The button next to it cuts the running step short so Javis reads the message at once, then finishes the work in progress. Also in the agent panel of the Conversations page.
### Fixed
- **The status box no longer jumps while tools run.** It stays one line tall and one width, a long name ends in "...", and the seconds stay at the right edge.

## [0.805.3] - 2026-12-28
### Fixed
- **OpenRouter runs GPT-6 Luna by default.** OpenAI ends the old default, GPT-4o mini, on 2027-01-14. The new one costs less.
- **A card that still has GPT-4o mini saved moves to GPT-6 Luna on that day by itself**, with nothing for you to do. Any other model you picked stays.
- **The label under an answer and the Usage page name the model that ran** when the OpenAI, Groq or DeepSeek card has no model picked, instead of "?".
- **Thinking switched off now really is off for GPT models on OpenRouter.** They used to think anyway, which was slower and cost more.

## [0.805.2] - 2026-12-28
### Improved
- **A dictation into a chat on Claude is rewritten by Claude** and no longer spends the ChatGPT plan's quota on that step. A chat on ChatGPT, Groq, OpenAI, Gemini, OpenRouter or DeepSeek is rewritten by its own vendor too.
- **The discussion with an Agent on the Chatbot page** hears and rewrites with that Agent's model, like the main chat.
- Hearing the voice in a chat on Claude still uses the best ear on the machine, because Claude offers no Vietnamese speech-to-text to other apps yet.

## [0.805.1] - 2026-12-28
### Security
- **A customer's message is only ever read as text.** For a bot on Claude Code, a message written in Claude Code's own syntax could make it open a file on the server by itself, although the bot had no right to read files. That no longer happens. Update soon if you have a bot answering customers on Claude Code.
- **It covers every turn outside your own chat:** bots at every permission level, webhooks, reminders, loops and background jobs, also when a job reports back into the chat. What you type in your own chat does not change.

## [0.805.0] - 2026-12-28
### Added
- **A picture sent to a Zalo group can really mention people.** Ask Javis to send a picture with @Name in the caption and that person is notified. Needs the Zalo extras pack 2.2.0 from the Store.
### Fixed
- **A recalled Zalo message shows as recalled in the Inbox at once.** Before, it stayed there as if nothing had happened.
- **A location sent over Zalo keeps its coordinates.** The bot and the Inbox read the spot the customer pinned, not just the word "location".

## [0.804.1] - 2026-12-28
### Fixed
- **Retired Gemini models are no longer called.** Google retired Gemini 2.5 Flash and 2.5 Pro on 2026-12-01, so voice calls through OpenRouter on the default model failed. The default is now Gemini 3.5 Flash-Lite, at the same price.
- **A card that still has a retired model saved runs its replacement by itself**, on both the Gemini and the OpenRouter card; Gemini 4 Argon on the Gemini card runs Carbon. The card keeps the name you saved, and the label under the answer names the model that really ran.

## [0.804.0] - 2026-12-28
### Improved
- **Page bots send several photos as one album.** A customer in a private chat gets photos that follow each other in one message instead of one message per photo. Their captions come together in one message right under the album.
- When the bot writes words between photos (a name or price for each item), the order stays as before. Page comments and Instagram still get one photo per message.
### Fixed
- **Albums sent by hand from the Conversations page** are now uploaded the way Facebook asks. When Facebook refuses an album, Javis sends the photos one by one.

## [0.803.0] - 2026-12-27
### Added
- **Send images to Claude in the cloud.** Paste or attach them in the first message or any later one, and Claude sees them in the session. About 3 MB of images per message, Javis shrinks heavy ones for you.
- **Merge PR button in cloud chats.** Once CI has passed, one press merges. If CI has not passed or the PR has conflicts, Javis tells you why.
### Improved
- **Chat images are much lighter.** Javis turns them into WebP, longest edge 1920, before they are uploaded and stored. GIF and SVG images stay as they are.
- **Post WebP images to a Facebook Page.** Javis converts them to JPEG or PNG first.

## [0.802.0] - 2026-12-27
### Added
- **Staff get a Models page of their own**, with the same cards as the owner's. Each person orders the vendors and picks the model, the thinking level and the account, within what the owner allows.
- It shows only while a pack that manages staff is on (Javis Business, for example). An install with one person sees no change.
### Improved
- The "AI accounts" card of a staff member's Account page moved to the Models page, so everything about AI is in one place.

## [0.801.0] - 2026-12-27
### Added
- **A shorter Models page: all your AI providers fit on one screen.** A card shows only its name, one state line and its badges. Tap it to open its settings: background work, model, accounts, sign-in, version, disconnect.
- **Every account has its own quota ring** (Claude Code, ChatGPT). Press the ring to see how much of the 5 hours and of the week is used.
### Improved
- **Reorder with two small arrows** on each card and each account, in place of the Swap button. Dragging still works.
- **A card that needs you says so in the list** (out of quota, not signed in, a locked account, a token about to end), with one button.

## [0.800.5] - 2026-12-27
### Fixed
- Staff who may set reminders and background jobs now have a **Tasks** item in the left menu, instead of a card at the bottom of the Account page.
- The page lists that person's own work: switch it on or off, cancel it, and one button to ask Javis for something new in chat.

## [0.800.4] - 2026-12-27
### Improved
- **Fixes reach you sooner.** New code finishes its checks faster before a release, with every test still run. Nothing in the app itself changes in this version.

## [0.800.3] - 2026-12-27
### Fixed
- **Send more while Javis works on this machine.** A chat with a project that runs here takes another message mid-turn like any other chat, and no longer claims to be running in the cloud.
- **Cloud answers keep their code.** A line with the word token, password or cookie is no longer replaced. Javis hides only a value that really is a key, and now also knows the keys of Stripe, GitLab, AWS, Slack and npm. A message that only mentions "token:" is no longer refused.
- **No lost answers.** Commands with a lot of output, a restart of Javis, GitHub out of reach or a disk that fails for a moment no longer cost the result. An answer that is too long loses only its middle, and says so.
- **A pushed branch is not reported as missing** when GitHub fails once: Javis looks again later. Work done after a pull request was merged shows as new work.
- **The line under the chat box says the right thing at the right time.** "Press send again" no longer gets stuck, the reason of a failure stays, a waiting message is shown and can be edited, and an empty quota says when it opens again.
- **Projects linked to Claude with a report file.** Stop and answers also survive a restart of Javis. Older chats stay connected when you unlink and link again within a day. In a project that was linked before, press Update the report file in the link box.

## [0.800.2] - 2026-12-27
### Fixed
- **Invite links no longer break half way.** Reloading the page, "Open in browser" from a chat app, and a new link opened in the same tab all work.
- **Links sent out carry the right address** while remote access through Cloudflare is on, even with no domain set in Settings.
### Improved
- **Once the password is set, the page shows the sign-in name** for the next device. Whoever opens a used link again gets a Sign in button, and a link that lost its end says what to do.

## [0.800.1] - 2026-12-27
### Improved
- **Older messages show their full date.** Under each message in the chats with Javis, assistants, Coding and Team, a message from today still shows only the time, and one from another day shows its date next to it, for example 22:58 · 22/12/2026. On a phone, tap the message to see it.
- **Team on a phone shows when a message was sent.** Hold a message: its time and date sit on top of the Reply and Copy card.

## [0.800.0] - 2026-12-27
### Added
- **Pick Claude Code, pick Cloud, send.** Javis opens the session on claude.ai with the Claude plan you are signed in to. The four linking steps are gone.
- **Follow it in the chat.** Each step, the full answer, follow-up messages and Stop all work. A restart of Javis does not lose the session.
### Improved
- **Linking the hook file is now optional.** Projects that are already linked work as before.
- **Errors say how to fix them.** When Claude may not open a project, a button leads to the right permission page.

## [0.799.0] - 2026-12-27
### Added
- **Bookmarks on the Browser page.** Press the star to save a page, put it in a folder, open it again from the bookmarks bar or a new tab. Bookmarks import from Chrome, Edge and Firefox.
- **Chrome extensions on the Browser page.** Open an extension on the Chrome Web Store and press "Install in Javis's browser", or install from a .crx or .zip file. Javis says what the extension may do before it is installed. This needs the full Chromium, with a download button right there when it is missing.
### Improved
- **The Browser page is much smoother, above all with Javis on a VPS.** The picture follows your hand at about 30 frames a second instead of 4 to 10, and the page stops when you stop scrolling instead of drifting on for seconds.
- **The pet no longer covers buttons** while a panel is open on the Browser page.

## [0.798.1] - 2026-12-27
### Fixed
- **Speech that mixes Vietnamese and English comes out right more often.** A correct transcript is no longer thrown away because the browser heard the English words as something else, and ordinary Vietnamese words are no longer turned into product names.
- **What you said no longer disappears.** A recording is no longer cut short when the browser's own recognizer gives up, and it is sent again when the transcriber does not answer. If that fails too, a note says so.
### Improved
- **Every chat box records the same way:** the main chat, partners, teams, customer replies and the talk with an agent all have the X to drop it, the sound wave, the timer, stop and Send. The box says whether the microphone is opening, listening or writing.
- **The sentence is rewritten from two transcripts** (the transcriber's and the browser's), and numbers and negations are kept. A machine that only has the ChatGPT plan and no API key now gets this step right after transcribing too.

## [0.798.0] - 2026-12-27
### Added
- **A tag in the Inbox and a label in the Zalo app are now one thing.** Create, rename, recolour, delete, put on or take off on one side and the other follows. For personal Zalo accounts, nothing to turn on.
- **The first sync loses nothing.** Labels you have in Zalo show up as tags in Javis, tags you set in Javis show up as labels in Zalo.
- **Bots stay quiet where you told them to.** When a label is renamed, the list of labels a bot must not answer in follows.
### Improved
- **A Zalo chat carries one tag.** Zalo allows one label per chat, so a new tag replaces the old one. Other channels still take several.
- **Up to 200 tags** (60 before).
### Fixed
- **The bell shows a new notice at once, also for the chat you opened last.** Its number could stand still until the next reload.
- **A notice counts as read by itself only while you are looking at that chat.** On another page or in a hidden tab the red dot stays.

## [0.797.6] - 2026-12-27
### Improved
- **A scheduled script that fails says why first:** the message opens with the reason, for example "Script watch.py failed: the shop key expired", and says the error is in the script, not in Javis. The technical details fold away underneath; press to open them.
- **A failure that repeats is one card in the bell:** a script running every 10 minutes used to add a message every 10 minutes. Now the card counts, "8 times, last at 11:20". The chat and Telegram hear it once, then again after almost a day if it still fails. A new reason, an edited script or a run you start yourself is told at once.
- When the script works again its card says so and stops asking.

## [0.797.5] - 2026-12-27
### Fixed
- **A notice you open leaves the list right away.** On a slow connection it no longer comes back with its red dot.
- **The red number on the bell always matches the list.** Older unread notices are listed too, so the badge is never on with an empty panel.
- **Several notices about one customer:** opening one marks the others of that customer read.
- **Staff who look after a channel:** pressing a notice about a customer opens that customer's chat.

## [0.797.4] - 2026-12-27
### Improved
- **On a phone you can read the chat's name.** The top of a chat has two rows: the buttons, then the name with the outline button. The Chat, Coding and Partners pages now look the same, and the buttons are further apart so they are harder to mix up.
- **The outline button is there from the first question** on a phone, to get back to the top of a long answer.

## [0.797.3] - 2026-12-27
### Fixed
- **An edited assistant is followed at once:** a customer already chatting with a **Full access** bot (on Claude Code or Antigravity) kept getting answers by the old rules until Javis restarted. Now the next message follows the new rules, and the bot still remembers the conversation. Your own chats with an assistant do the same.
- **Notify several assistants at once:** "Tell Mai and Lan: we meet at 9" now reaches both. Before, the second one was always refused.
- Just "Mai" is enough for an assistant named "Mai - Accountant". The message can be a question: "Tell Mai: is this order done?"

## [0.797.2] - 2026-12-27
### Fixed
- Project chats accept the first message when you select a GitHub repository outside the project's default list.

## [0.797.1] - 2026-12-27
### Improved
- The Usage page has a new table, "Hungriest chats"; tap a name to open that chat. There is no switch to set (#2659).
- A scheduled script that opens the data of another brain now says that brains are closed to each other and what to do, instead of only an unclear SQLite error (#2743).
### Fixed
- Deleting a connection (a Zalo account named "shop", say) no longer deletes the sign-in of one with a similar name ("shop 2").

## [0.797.0] - 2026-12-27
### Added
- **List a whole folder in an assistant and its bot reads every document inside.** When a customer asks something short like "how much is that one", the bot also searches for the item it just talked about. Files with an internal name, such as "cost prices" or "internal", are left out.
- **A video in the brain plays when you open it.** .mp4, .webm, .mov and .m4v files play right in the file viewer, from the Files page and from a link in a chat too.
### Fixed
- **Gemini models work with every connection.** Before, one tool with an incomplete description made Gemini refuse the whole answer.
- **A busy machine no longer freezes Javis for a minute, and the offline ear (Whisper) hears again.** Updating is enough, nothing to reinstall.

## [0.796.0] - 2026-12-27
### Improved
- **The OpenAI (API) card on "default" now runs `gpt-6-luna`**, because OpenAI shuts down `gpt-4o`, `gpt-4o-mini`, `gpt-4.1` and `gpt-4.1-mini` on January 14, 2027. A card that has one of the four saved switches by itself on that day; you do not have to do anything.
### Fixed
- **Newer OpenAI models can use tools with thinking on.** GPT-6 on the OpenAI (API) card used to answer error 400 to every message that needed a tool.
- **Dictation cleanup and next message suggestions work with OpenAI models that think.** They used to be refused or cut short.

## [0.795.15] - 2026-12-27
### Fixed
- **Adding a channel is easier to follow on phone and computer.** Picking a channel leaves only that one, with its form right below instead of at the end of the list. Pick another channel goes back.
- **The personal Zalo card no longer squeezes its text into a narrow column.** It now looks like the other channels, and picking it shows the Open Apps button.

## [0.795.14] - 2026-12-27
### Fixed
- **A lead assistant that hands out several parts in one answer no longer loses any** when a closing mark is missing in between.
- **Saying "go on" in a team now opens the job**, instead of getting the same request to assign it again. Finished parts are not done twice.
- **Approval cards say which assistant each command belongs to**, one command per line, and long commands can be read in full.
- **Invited accounts can send pictures and files in the chat**, and Javis sees the pictures as it does for the owner. The team member list shows your own photo.

## [0.795.13] - 2026-12-27
### Added
- **Bots that read documents add up prices exactly.** Javis does the sum for a quote with several items, with the amount in words, instead of the bot adding in its head.
- **A bot on Zalo knows which group it is in**, so instructions for one group work. It also judges opening hours by the time of the newest message.
### Fixed
- **Coloured text a bot sends on Zalo shows its colour** in Conversations instead of `{orange:...}`. A video inserted like a picture plays in the chat.
- **The chatbot's group picker lists every group** of the account, it used to stop at 80. The Messenger privacy page no longer blocks Meta's review bot.

## [0.795.12] - 2026-12-27
### Fixed
- **The per-account usage test no longer fails after midnight.** Its sample lines for "today" now always sit after local midnight, so CI stops failing between 0:00 and the UTC date change.

## [0.795.11] - 2026-12-27
### Improved
- **Customer bots use less of your plan.** A bot's instructions are now identical for every message, so the brain reuses its cached copy. Documents, customer profiles and Zalo tags still reach the bot with each message, and a customer cannot fake them.
### Fixed
- **A cancelled or finished goal no longer waits for you.** Its open requests and questions are closed with it, leftovers from older versions included.
- **Queueing a stuck job again takes the old card off the board**, and jobs waiting for the old card wait for the new one.
- **Every connection that signs in by QR code can sign in again from its card**, with its name and permissions kept. Scanning another account or cancelling loses nothing.

## [0.795.10] - 2026-12-26
### Fixed
- **A cleaner chat box.** Open the + menu and select Choose project. The project, branch and run location appear above the message box once selected.

## [0.795.9] - 2026-12-26
### Fixed
- **Switching from Cloud to local** before sending keeps the selected repository in a project with multiple repositories.
- Send source code and UTF-8 text to Codex Cloud or linked Claude projects. Codex Cloud also accepts PNG, JPEG and WebP images.
- The one-time Claude handoff appears above the connection instructions.

## [0.795.8] - 2026-12-26
### Fixed
- **Choosing an assistant model on a phone** opens the keyboard only when you tap the search field. The list and search results show only connected providers.

## [0.795.7] - 2026-12-25
### Fixed
- **Bots on Antigravity go silent less often over `read_file`.** When the role says to read a file, the bot is told which Javis tool to use. If the model opens a file in its own empty folder, or the description of the bot's own Javis tools, the turn goes on. The bot still cannot read any file beyond its access.
- **The error notice points to the right fix** for a bot that has tools, instead of advising it to answer only from documents.

## [0.795.6] - 2026-12-25
### Fixed
- **Background jobs on Antigravity no longer end empty.** When a step that is not allowed stops the turn, Javis asks once more so the job gets finished. If it still fails, you see which step was refused.
- **The server no longer freezes when it starts a child process** on Linux and Mac, and `agy` no longer replaces itself while it is in use.
- **Codex and Antigravity updates check the copy they just installed.** One that cannot run is installed again or replaced by the old copy, with the real error shown. Codex installed with npm on Apple Silicon updates again.
- **A schedule told to stay silent stays silent**, a finished job is no longer blocked because its data is "not good enough", and asking Javis in chat to notify an assistant works.

## [0.795.5] - 2026-12-25
### Improved
- **git.javisos.com keeps the ten newest Docker images.** Installs that follow `latest` update as before. For one exact older version, use `ghcr.io/blogminhquy/javis-os:<version>`.

## [0.795.4] - 2026-12-25
### Fixed
- **A coworker no longer loses the settings in the middle of its work.** Since 0.791.0, on the Docker image and some Linux

## [0.795.3] - 2026-12-25
### Fixed
- **Automatic customer follow-up runs again.** Since 0.791.0, a scheduled job whose script reads customer chats stopped with "unable to open database file". Such a script now reads its own brain's chats as before, with nothing to change. The chats of other brains stay closed.

## [0.795.2] - 2026-12-25
### Fixed
- People allowed to use partners and workflows now have a **Partners** item in the left menu, instead of a card on the Account page.
- Fixed: **Chat** and **Delete** on a partner failed for staff and managers. The chat that opens now carries the partner's name.
- When someone's role or rights change while Javis is open, the menu updates without a reload.

## [0.795.1] - 2026-12-24
### Added
- **Staff accounts have a Log out button.** It sits right under the profile picture on the Account page.
### Fixed
- **Saving a Javis Business code now installs the pack.** The form used to close and nothing followed, as if the code was not saved. Javis now downloads the pack and asks to install it.
- **A wrong or expired code is now explained.** With a button to change the code or open my.javisos.com.

## [0.795.0] - 2026-12-24
### Added
- **AI accounts for staff.** Every AI account on the Models page now has a holder. With a Javis Business version that supports it turned on, the owner picks who may use each account right on its card, staff see the accounts they may use on their Account page, and sign in their own when allowed. Each person's turns rotate only over the accounts that person may use. Without the pack nothing changes.

## [0.794.0] - 2026-12-24
### Added
- **Paid packs install and update right in the Javis Store.** A paid pack's card has Buy (the shop, with this install's id and the way back) and Enter code. Enter the code once, then Install and Update work like any other pack. The code goes only to api.javisos.com and never back to the browser, the Settings page included.
- **Coming back from the shop fills in the code.** After paying, the shop's button back to Javis brings the code; Javis asks once, then saves it.
- **Clear words when the code is wrong or no longer works**, with a Change code button or a link to my.javisos.com. A version the server does not have is named as such.
- **Upgrade on the Staff item** opens the Javis Business card in the Store when the pack is sold there.

## [0.793.0] - 2026-12-24
### Added
- **"I already bought it" on a paid pack's card and on the Staff item.** Type the email you bought with, get a 6-digit code by mail, type it and you are done. No key needed; a key still works through "Use a key instead".
- **The pack installs right after sign-in**, with three steps on screen: account confirmed, pack downloaded, opening. Then a button opens the Staff page.
- **Moving machines:** when the plan runs on another machine, Javis asks "Move to this machine?" with when that machine was last seen and the moves left.
- **Coming back from the shop** opens the pack on this machine after one question, nothing to type.
- **Javis Business is in the Javis Store** even though the public catalog does not list it: its card has a Buy button that opens the shop. After sign-in, Javis takes the newest release from the Javis server.
- **New versions of a paid pack** show in the bell and on the Update button in the Store. More than 7 days after the plan ends they stop, with no nagging.
- **A paid pack from the Store installs only with Javis's signature.** Free packs install as before.

## [0.792.3] - 2026-12-24
### Fixed
- **Assistants with many rules now follow your newest ones.** When the list grew too long, only the oldest rules were loaded, so a correction you had just given could have no effect. Voice calls with an assistant are fixed too. Say an old rule again and it becomes the newest one.
- **Older rules are easier to find again.** Each message brings along up to 12 older rules on its topic, and when two rules disagree the newer one wins.
- **Rules needed on every turn:** put them in a section at the top of the assistant's memory whose name ends with `(always)`.

## [0.792.2] - 2026-12-24
### Fixed
- **A full-access bot recognizes its owner on every message in a group.** A bot on Claude Code or Antigravity used to keep the sender label of the first message, so a person set as bot owner could still be treated as a stranger.
### Improved
- **In a group, the bot sees the name and ID of the person it is answering,** so rules written by ID in the Agent file work. Applies to Zalo, Telegram, Slack, Discord and Lark.

## [0.792.1] - 2026-12-24
### Fixed
- **Coworkers with a long guide no longer stop midway on Claude Code.** Javis used to give every chat the same amount of room, so a coworker with a long guide and memory was almost full before it started, then stopped with "Autocompact is thrashing". A long guide now gets room of its own, and an ordinary chat stays as it was to save quota.
- **A run that fills up carries on, and no work is lost.** When a request reads too much data, Javis makes more room and goes on from where it stopped, and the steps already done do not run again. Javis stops only when the model really has no more room, and says so in plain words.

## [0.792.0] - 2026-12-24
### Added
- **Claude Code runs in the cloud right inside a Javis chat.** Link a project to Claude once, then send and get the answers in place, on your Claude plan.
- **Each chat keeps one Claude session.** Later messages go into the same session, so Claude remembers what it did.
- **See what Claude is doing.** The chat shows the command, the open file and the minutes, with a link to view it on Claude. A notice comes when a long turn ends.
- **Stop works for Claude in the cloud.** Claude stops after the current command, and the session stays for your next message.
### Improved
- **Without a link you can still use the Claude page.** Send asks whether to link the project or to send on the Claude page this time.

## [0.791.0] - 2026-12-24
### Added
- **A switch that opens a brain to the others.** Click the brain's name at the top, press the pencil, then tick **Let coworkers of other brains read this one**. Elsewhere can read it, never change it.
### Security
- **Coworkers of one brain no longer read another.** A coworker running on Claude Code, Codex, Grok Build or Antigravity could read, search and change the files of every brain on the machine. Coworkers, workflows, Teams, chatbots and background work now use their own brain only. You, chatting with Javis directly, still read every brain.
- **On Windows, macOS and Linux installed directly, Codex, Grok Build and Antigravity are only told, not stopped.** The brain picker says so when your machine is one of these. With Docker on Linux the operating system itself refuses.
- **Work that reads another brain on purpose needs that switch.** After the update it is refused until you tick the box on the brain to open.
- **The guard on secret files works again in Claude Code chats.** It was skipped when Javis kept Claude Code running for a faster answer.

## [0.790.0] - 2026-12-23
### Added
- **A dropped connection or a restart of Javis no longer loses a Codex cloud result.** The work goes on in the cloud, and Javis brings the answer into the same chat when Codex is done.
- **A notice when a long Codex cloud turn ends.** Like any other chat and by your bell settings, also when the turn ended early.
### Improved
- **See what Codex is doing while you wait.** The chat shows the command it runs, the file it edits and what Codex says along the way. The steps and the minutes are still there after you reopen the app.
- **Stop on a cloud chat shows that it is stopping.** A message you send meanwhile waits and goes out as soon as it has stopped, instead of coming back to the box.
- **A chat that has to wait says so.** With 6 chats running in the cloud, the next one shows that it is waiting for its turn.

## [0.789.2] - 2026-12-23
### Fixed
- **Sending to the cloud no longer reports an attachment that is not there.** With a live call voice chosen in Settings, typed messages were blocked too, with no call and no file. They now go through. When a message is held back, Javis names the real reason: a file, a voice call, or a command that only runs locally.
### Improved
- **Clearer notes when Claude Code runs in the cloud.** Before you send, Javis says that the work runs on the Claude page and that you press send there too.

## [0.789.1] - 2026-12-23
### Security
- **On Claude Code, Grok Build and Antigravity, Read-only and Auto jobs keep to their scope.** They work on files in Javis's brains, in the folder the job works in and on files you sent in a chat; jobs that were given a shell, and Grok Build or Antigravity jobs in a folder of their own, are as before. For a file elsewhere, copy it into a brain or set the job to Full access. Full access is unchanged.
- **An image from an outside site Javis does not know shows as a button to load it.** Tap once, and images from that site show by themselves on this device. Images in the brain and from the big services still show at once.
- **When many places keep typing wrong passwords, Javis for a while only takes sign-ins from a network the owner has signed in from before**, and tells you once. Anyone already signed in is not affected.
- **The GitHub commands that queue work, review or rerun CI work only from your own chat.** Background jobs can still read the state.
- **Words in emails, web pages and customer messages are treated as data to read.** When they tell Javis to do something, Javis tells you instead of doing it.

## [0.789.0] - 2026-12-23
### Added
- **Pick Cloud once and it works.** With Codex, Send runs in the cloud right away, with no connect and check step. Javis remembers the choice for next time.
- **Claude Code in the cloud opens on the right project.** Send opens the Claude page with the project and your message filled in, and you press send there. The vendor does not let other apps start a cloud session yet, so the answer stays on the Claude page.
### Fixed
- **The button beside the project name shows where the chat really runs.** The line saying the code runs on this machine no longer stays on screen.
- **Codex answers are no longer lost.** A warning or a network reconnect used to throw away a finished answer.
- **Cloud chats no longer get stuck.** After a lost connection or a Javis update, send again to go on. If the first turn fails, you can choose the place again.
### Improved
- **What is missing is named, with a button to fix it.** For example a missing login, a used up quota, or a project Codex cannot open.
- **Codex in the cloud can be stopped.** The Stop button now also stops a turn running in the cloud, on Linux and macOS.

## [0.788.1] - 2026-12-23
### Fixed
- **Pressing "Check again" on the Update page shows a new release right away.** If Javis had checked by itself in the ten minutes before, the button used to ask nothing and show the old answer, so a release just published did not appear however often it was pressed. Every press now really asks.
- **A check started by the button no longer gets an older copy from the release server's cache.** The scheduled check every six hours is unchanged.

## [0.788.0] - 2026-12-23
### Added
- **Hand over when a person leaves.** The Javis Business pack can see what that person holds (partners, workflows, loops, reminders, board jobs) and move it to someone else or to the owner. Loops are switched off, reminders paused, and board jobs wait for the receiver to read them before they run. An own Sub Brain can move to another person too.

## [0.787.0] - 2026-12-23
### Added
- **Accounts can use partners and workflows.** When the Javis Business pack allows it, people chat with a partner, give it a task, read workflow history, and create, edit or delete partners of their own. Without the pack nothing changes.
- **The owner approves partners others write.** A partner someone on the team writes is a draft that nothing of the owner's runs. The Partners page has an Approve button to read it and put it into the brain, and a Restore button for what they deleted.
- **Hand a channel to one person.** The person looking after it edits that channel's bot from their Account page and gets a bell notice when a customer needs a person, as the owner does. Tapping the notice opens that chat.
- **A place for packs on the Chatbot page.** The Channels tab has a spot where an installed pack can show who looks after a channel.

## [0.786.4] - 2026-12-23
### Security
- **A bot that answers customers works only with the shop's documents and those of that conversation.** Memory, partners, workflows, your own tasks and appointments, and the files and pictures other customers sent stay yours. A bot at Full access is unchanged.
- **A reminder a customer asks a bot to set is a name, a text and a time.** Who receives it, a call, a voice note and scripts are yours to choose.
- **A pack in the Store must be readable code.** One that carries compiled files is refused at the preview, with the file's name.
- **Signing in to a connection opens web addresses only.** If the server gives any other kind, Javis shows an error instead of opening it.
- **Buttons in a card work only in an answer from Javis.** The same card in a file, a preview or a message is there to read.
- **The tools that open apps on the computer are the owner's only, and open by path only files made for viewing**, such as documents, pictures, sound, video and archives.
- **`javis_code` scripts run in a tighter sandbox**, and can now read dates with `strptime`.
### Fixed
- **`JAVIS_RESET_2FA` and `JAVIS_REQUIRE_SETUP_CODE` work on Docker Compose and Hostinger installs.** With an older compose file, add the line to the `environment` block, see Security and accounts.

## [0.786.3] - 2026-12-22
### Security
- **The Admin channels on Slack, WhatsApp, Discord and Lark check the sender before anything else.** Someone not allowed yet only gets a pairing code, whether they send a message, a command or a file. People already allowed notice no change.
- **Customer bots and the group judge on Grok Build no longer use Grok's own tools.** The bot still answers on the model you picked. If a bot's model reaches for a tool twice in a row, you get a notice with what to change.
- **The HTML preview only takes in the page's own images, fonts, styles and scripts from the brain.** A page someone sent into inbox is shown without any other file, and a page outside the brain only takes in files from its own folder.
- **Deleting a chat only clears that chat's own folder.**
- **The Docker install notes now say how to keep the owner account yours.** Set the admin password in advance, or create the account right after installing.

## [0.786.2] - 2026-12-22
### Fixed
- **A brain with more than 2,000 notes no longer looks full.** The graph used to stop reading at note 2,000, so the brain picker said "2000+" and the statistics line stayed at 2000. Javis now reads and counts every note, and the numbers shown are the real ones.
- **Notes past the 2,000 mark no longer drop off the graph with their links.** When a brain has more than 2,000 notes, the picture takes the 2,000 best-connected notes instead of the first 2,000 in folder order, and the statistics line says so, for example "5025 Nodes · 14692 Links · drawing 2000".

## [0.786.1] - 2026-12-22
### Fixed
- **The Auto switch on the Partners page changes as soon as it is saved.** The server had saved it, but the switch kept showing the old state until the whole list was read again. On a slow server that took seconds, and when that read failed the switch stayed put as if nothing had been pressed.
- **A late list read no longer puts a switch back to its old state.** When Auto was switched for several partners in a row, an older read of the list arriving last could overwrite the newer state.
- **The page says so when the browser blocks the confirmation question.** Turning Auto on did nothing at all when the browser did not show the question. A line now gives the reason and the way out: reload the page and try again.

## [0.786.0] - 2026-12-22
### Added
- **A locked Staff item in the System group.** It opens a short intro page: before Javis Business is out, a Tell me when it is out button, and Javis rings the bell once when the Store lists it; after that, an Upgrade button opens the pack's page. Only the owner sees this item.
- **A plugin can unlock an item.** A plugin that ships with Javis or comes in an installed pack writes `unlocks: staff` in the `menu` of its `plugin.yaml`; its item takes the locked item's place and the lock is gone.

## [0.785.0] - 2026-12-22
### Improved
- **The Share links page is now the Sharing page, in the Work group.** Everything shared with other people sits in one place. Each row says whom it is shared with (a public link says "Anyone with the link") and can be revoked right there.
### Added
- **A plugin can show what it shared with a team or a person on the Sharing page.** A plugin that ships with Javis or comes in an installed pack calls `ctx.register_share_source`; each kind gets its own filter chip and Revoke button.

## [0.784.0] - 2026-12-21
### Added
- **Duplicate an assistant.** The settings of an assistant (Partners page) now have a `Duplicate` button: one press makes a new assistant with the same role, instructions, skills, documents, links, model, thinking level, tags and picture, named with "(copy)". Chats, memory and team memberships are not copied. Javis Core cannot be duplicated.

## [0.783.1] - 2026-12-21
### Fixed
- **The terminal no longer keeps a shell nobody watches forever.** If the terminal page closed right as it opened, the shell on the server was never cleaned up, and four of those used up every terminal slot. It is now cleaned up after 30 minutes like any abandoned shell.
- **The built-in browser always stops when left idle.** When restoring tabs failed during start-up, Chromium kept running and holding memory with no idle timer.
### Security
- **When a sign-in session ends, its open connections close too.** After you signed out, removed a device, changed the password, locked an account or the session expired, a tab that was already open could keep chatting, typing in the terminal and driving the browser. The server now closes those connections at once, and that tab returns to the sign-in screen within a few seconds.
- **Other devices and running work are not affected.** The device that changes the password reconnects by itself within a few seconds without signing in again, and a chat turn in progress still finishes and saves its result, as when you close a tab.

## [0.783.0] - 2026-12-21
### Improved
- **Team chat: one member answers each message, and only that member reads the context.** A message that names nobody now goes through the leader's router: one small call on the background model that reads only the new message, the last few messages and the member list, then picks exactly one member. Before, the leader always answered with the whole context and other members could then join in.
- **Easy messages think less.** The router rates each message: a "thank you" runs at a low thinking level, a planning request runs at the member's own level. The level only goes down, never above what is set for the member.
- **Naming a member (@) skips the router.** The message goes straight to that member as before. If the router fails or is slow, the leader answers as it used to, so no answer is lost.

## [0.782.3] - 2026-12-21
### Improved
- **Partner cards are tidier, with no row of tag chips under the name.** To see one tag, pick it in the "All agents" filter above the list. The full tag list still shows when you hover a card and in its (i) panel.

## [0.782.2] - 2026-12-21
### Fixed
- **Desktop installs no longer fetch their history from the release server piece by piece.** The Windows and macOS installers download Javis in a compact form, so every look at the change history meant thousands of small downloads. Javis now downloads the missing part once (about 100 MB, in the background a few minutes after it starts) and does not need to ask the server again. Docker installs are not affected.

## [0.782.1] - 2026-12-21
### Fixed
- **Javis no longer keeps asking the release server.** The newest version number is asked once every six hours (each machine at a slightly different time) and once when Javis starts, and the answer is kept on the machine. Before, every page load asked again, and some machines asked thousands of times a day.
- **The changelog and community news download only when a new release is out.** The Update page and the news bell read the kept copy, so they open faster. A new community post now arrives with the next release. The `Check again` button can still ask early, at most once every 10 minutes.
- **A connection that fails to start no longer downloads its package every 20 seconds.** For connections run through `npx` (such as Zalo), automatic retries now spread out: 1 minute, 5 minutes, 30 minutes, then 6 hours. Pressing test, saving the connection or signing in again retries at once.

## [0.782.0] - 2026-12-21
### Added
- **Set up Cloud in GitHub chat.** Click Local and choose Cloud. Javis checks the account and project, guides you through connecting Codex or Claude Code and keeps your draft intact. No Docker or environment changes are required.

## [0.781.2] - 2026-12-21
### Improved
- **Choose Cloud or Local in GitHub chat.** Select a repository to see the picker after updating. It defaults to Local when Cloud is off. No Docker changes are required to see it.
### Fixed
- **GitHub chat in the cloud.** Codex gets an empty Git repository for new and resumed turns. Claude Code checks the environment and uses a dedicated verified session for Anthropic-hosted runs.

## [0.781.1] - 2026-12-21
### Security
- **After signing out, the browser no longer keeps chat content.** After a sign-out the browser could still hold a copy of the main chat, the goals set for a chat, a message typed but not yet delivered, and lists of chat ids. All of it is now removed together, by all three sign-out buttons (the Settings window, the Account page, the set-password screen).
- **Other open tabs leave too.** With Javis open in two tabs, signing out in one makes the other reload to the sign-in screen, and it no longer writes the chat back into the browser, even when an answer arrives at that very moment.

## [0.781.0] - 2026-12-21
### Added
- **Choose where to run code in GitHub chat.** With the experimental picker enabled, choose Local or a verified Cloud connection. The chat keeps its repository, branch and model after the first accepted message.

## [0.780.1] - 2026-12-21
### Fixed
- Chatbots now excerpt long passages around matching terms. Price lists that repeat common words are less likely to crowd out a matching product code.

## [0.780.0] - 2026-12-21
### Added
- **OpenCode Go on the OpenAI Compatible card.** Pick OpenCode Go from the list and paste the API key to use the Go plan's OpenAI-format models (GLM, Kimi, DeepSeek...). Javis sends the `x-opencode-session` header OpenCode Go requires, one id per conversation, so there is no 400 MissingSessionID and no header to add by hand.

## [0.779.1] - 2026-12-21
### Fixed
- **Quick clicks across partners no longer bring extra requests along.** After 0.776.5, every partner clicked past still left one read in the next chat open. The next open now reads only the chat being opened.
### Security
- **Signing out removes the chats kept in the browser.** On a shared machine, the sign-out button in the Settings window used to leave the chat copies kept in the browser, and both sign-out buttons (the Settings window and the Account page) left the main chat's latest messages, the partner on screen and each partner's last chat. These are now removed on sign-out. A few smaller notes, such as a chat's goal, still stay. Nothing changes on the server.

## [0.779.0] - 2026-12-21
### Added
- Set separate bot hours for each weekday. In private Messenger and Zalo OA chats in AI mode, opt into an off-hours reply after a customer has waited for staff.
- See dates while scrolling. Agent discussions default to chat-specific rules and distinguish private chat access from permission to teach the bot in groups.
- Local MCP sign-in can use a short callback path for selected hosts.
### Fixed
- Messenger bots preserve the order of text and photos. Bots can combine new messages before sending when no tool ran during composition.
- Reports with a deduplication key track each delivery channel separately. Javis retries eligible Telegram reports after connection failures.
- Personal Zalo can handle delayed messages after reconnecting. Update Pancake Chat to 1.4.0 to distinguish groups, staff and automated messages.
- Antigravity isolates permissions between turns and checks account availability. Teams retain more context and select a compatible model on quota exhaustion.
- Claude Code can finish a reply when a timed-out command automatically moves to the background. Ollama Local retries an empty streamed reply after a tool call.

## [0.778.0] - 2026-12-21
### Improved
- **The interface no longer slows down with background work.** On a machine with few cores (a 2-core VPS, say), many engines and background jobs running together made every click wait in line for the CPU, and a chat could fail to open. The engines (Claude Code, Codex, Grok, Antigravity), the shell commands they run and scheduled scripts now step back from the CPU in favour of the web server. Background work hardly slows down, since it only yields at the moment the interface needs the CPU. Works on Linux and macOS, for processes started after the update. The engine that answers in a voice call keeps its priority.

## [0.777.1] - 2026-12-21
### Fixed
- Chatbot settings now show the correct version for tag filtering. Update the Pancake chat pack to 1.3.3 or later before enabling the filter.

## [0.777.0] - 2026-12-21
### Added
- In chatbot settings, enter tag names to answer only Pancake private chats with at least one matching tag. Leave blank to keep existing behavior. Filtering requires Pancake chat 1.3.2 or later to read tags.
- Play new Messenger voice notes and videos in the inbox when Javis can download them, even without transcription.
- Send 2 to 30 photos together in a Messenger Page chat. Javis can fall back to individual photos when Meta rejects the album format.

## [0.776.5] - 2026-12-21
### Fixed
- **The Partners page no longer shows "Could not open conversation" because one request to the server failed.** The partner's remembered chat stays on screen, readable and ready for a message, instead of being cleared with an error.
### Improved
- **Switching partners is much lighter on the server.** Each click used to carry the chats of the partner just left (quick clicks could reach 40 reads per click). Now it is 5 to 9 reads, all for the chat being opened.
- **After a page reload, a click on a partner shows its chat at once.** Javis remembers each partner's latest chat in the browser, Javis Core included, so the click no longer waits for two requests in a row.

## [0.776.4] - 2026-12-21
### Security
- **Workflow history shows an account only the runs of brains it may open.** The `javis_workflow` tool now checks the brain of each run: a run in another brain reads as an unknown id, and the list for a brain the account cannot open is empty. The owner still sees every run as before.
- **Customer bots no longer get `javis_workflow`.** A stranger chatting with a bot could ask it to list and read the owner's workflow runs in the bot's brain. The tool is now owner-only.

## [0.776.3] - 2026-12-21
### Fixed
- Saving workflow steps after switching languages in another tab preserves both versions of the name and description.
- Imported Agency Agents assistants keep custom roles. Telegram and project commands recognize both original and translated assistant names.

## [0.776.2] - 2026-12-21
### Fixed
- Bots hold the whole reply when an owner handoff marker includes Vietnamese accents. Read-only bots in private chats on the shared queue can combine follow-up questions while a reply is being drafted. Personal Zalo skips the typing indicator for reactions alone.
- The inbox shows all photos in a batch and readable Zalo sticker and contact labels. Voice messages retain transcripts and hide internal instructions. Agent discussions use the configured time zone.
- Long single-line tool results take less time to process.
- A local GitHub check timeout blocks the push without starting a code repair. Each repository can set its own time limit through the API.

## [0.776.1] - 2026-12-21
### Fixed
- Store packages with translations now show assistant names, roles, workflows and connection instructions in your interface language. Assistants use your selected reply language for assignments.

## [0.776.0] - 2026-12-21
### Added
- **Password links go straight to the person's own Telegram or Zalo.** A user-management pack can now have Javis send an invite or reset link to the private chat that person linked with the owner's bot, so whoever pressed reset never sees the link. If it cannot be sent, no link is made and the old password stays.
- **A pack can leave a notice in one person's bell.** Only that person sees it, not the owner.
### Fixed
- **Background results of other accounts now reach their linked Telegram or Zalo chat.** They were refused because that chat is not on the owner's list, so they only showed in the bell.

## [0.775.0] - 2026-12-21
### Added
- **An action log and usage per person** for the user management pack: who called which connection, when, allowed or refused, plus each day's turns, tokens and cost. Never the content of chats or what was sent.
- **The owner can read a person's chats, read only**, on the page `/view-as?id=<account>`. Nothing is sent or changed.
- **Every look is recorded and the person is told**: one line in the security log for each read, and a notice in their bell (at most once an hour), in their own language.

## [0.774.1] - 2026-12-21
### Fixed
- **Opening the Terminal in Javis no longer hangs the whole server.** Starting the shell used to run on the web server's main loop and could block forever when another thread held a lock at that moment: the site stopped answering and Docker reported unhealthy. The shell now starts on its own thread, in a way that cannot get stuck like that; Ctrl-C works as before.
- **`javis-guard` restarts a hung Javis.** When the container keeps running but stays unhealthy for 2 minutes, the guard restarts it (at most once every 15 minutes). Machines installed earlier need one Redeploy with the new compose file to get the new guard.

## [0.774.0] - 2026-12-21
### Added
- **Members set their own background work.** When the user-management pack allows it, a person other than the owner asks Javis in chat for reminders and one-off jobs; at the higher level also loops, in their own sub brain.
- **My background work** on a member's Account page: see, switch and cancel their own items only.
### Security
- A member's background work always runs as that person, on their own confined chat path: only the connections and levels they were granted, no shell. Results go only to their own chats (any other recipient falls back to their bell). A lock, a removal or access taken back pauses the work; it is never handed to the owner. Each person keeps at most 20 reminders, 5 loops and 20 waiting jobs, runs one job at a time, and repeats no faster than every 15 minutes.
- **Whose model and plan:** a member's background work runs on the main model they picked (if granted), otherwise on the background model the owner set on the Models page, and always spends the owner's API key or subscription plan. A plan (Claude, ChatGPT, Grok, Antigravity) used for several people's work is shared-account use its terms may not allow; set the background model to an API key.

## [0.773.0] - 2026-12-21
### Added
- **Accounts other than the owner get their own Bot inbox.** When the user-management pack allows it, an account sees the Chatbot page with only the bots shared with it: at View only it reads their chats, at Reply it gets a box to answer the customer. A reply carries the sender's name and never takes the chat away from its bot. In chat, that account's `inbox_find` and `inbox_reply` reach only those bots too. An older user-management pack that does not declare the inbox permission changes nothing.

## [0.772.0] - 2026-12-21
### Added
- **Invite links to set a password.** The person opens the link, picks a password and goes straight into Javis; nobody else ever knows it. A link works once, runs out after 7 days, and also replaces a forgotten password.
- **Temporary passwords must be changed at the first sign-in.** Signing in with one shows only the "Set your password" screen until the person sets their own.
- **Members change their own password** in the Security section of their Account page.
### Security
- The code in an invite link sits after the `#`, so it never reaches the server or its logs; it is stored hashed, bound to the exact account it was made for, taken back when the account is locked, every failure gets the same answer and tries are limited. Setting a new password signs that account out everywhere else.

## [0.771.0] - 2026-12-21
### Added
- **User management gets four new permission questions:** view or reply to customers in one bot account's inbox,
- **Older packs are not affected.** A pack is asked a new question only when it declares that it answers it. For a

## [0.770.1] - 2026-12-21
### Security
- **A person's own Sub Brain opens only for them and the owner.** Before, another account could read it when granted
- **Removing a person no longer opens their own Sub Brain to others.** The folder stays, open only to the owner, until
- **The brain permission question now says whether a brain is a main brain or a Sub Brain.**

## [0.770.0] - 2026-12-21
### Improved
- **New accounts start in English.** Existing language choices stay in place. In Settings, choose whether replies follow the interface, match each message or use a fixed language.
- New jobs on the Tasks board remember the language used when assigned. Permission requests and usage limit notices are available in English.

## [0.769.0] - 2026-12-20
### Added
- **Everyone's own profile picture on the Account page.** The owner and every other account can add, change or remove their own picture: pick a photo, fit it in the round frame, and it is cropped square, scaled to 256 x 256 and compressed to WebP on the device before it is sent, so it weighs a few dozen KB and carries no location. It shows on the Account item of the menu and next to that person's messages on the Teams page. Nobody can change anyone else's picture.

## [0.768.0] - 2026-12-20
### Improved
- **Javis Store packs are on as soon as they are installed, and cards no longer have an off button.** To stop using a pack, uninstall it. The install screen drops the "turn on after install" switch, code packs included, and still shows the full code warning. A pack that was already off gets a Turn on button so it is never stuck.

## [0.767.0] - 2026-12-20
### Added
- **Javis counts how many machines run it, on by default.** Once a day it sends a random ID, the version number and whether a permission plugin (the paid add-on) is active. No names, chats, files or any of your data. The counting server keeps no IP address, only daily totals, and deletes everything older than 12 months.
- **Turn it off at the bottom of the Settings page,** with the "Count this install" switch next to the version number. Off means nothing is sent at all. The counting server is api.javisos.com.

## [0.766.0] - 2026-12-20
### Added
- **Each person with their own account can have their own Sub Brain of a main brain.** They open it, write in it and read the main brain through it with no permission to tick; their new chats open there, and the brain picker shows it first, marked "Yours".
- **An own Sub Brain belongs to that person.** Nobody else writes in it, and others read it only when granted like any brain; the owner's private folders of the main brain stay closed.
- **Removing an account keeps its Sub Brain, which becomes the owner's.** A new account with the same name does not get it back; a locked account keeps its data.
### Security
- **Importing a brain from a zip always drops its owner and its main brain.** The imported brain is a main brain that belongs to nobody; making it someone's Sub Brain is the owner's own step. With no permission provider, an own Sub Brain is closed like everything else.

## [0.765.3] - 2026-12-19
### Fixed
- **New chats show your model selection immediately**, even when the default model is out of quota. Javis saves your choice before sending the first message. Until you choose, it prefers the available model you picked most often in the last 30 chats with a manual selection in the same brain. Automatic fallbacks do not count.

## [0.765.2] - 2026-12-19
### Fixed
- **Personal Zalo chats show short deletion and recall notices.** New messages, saved history and chat previews hide user and message IDs. Javis only specifies deletion for you or recall when Zalo identifies the action. These notices do not trigger AI replies or repeat on sync.

## [0.765.1] - 2026-12-18
### Fixed
- **Sending a reply from the agent panel keeps the bot on duty.** The inbox credits the AI even if you edit the card. If you already chose to reply yourself, that choice stays in effect.

## [0.765.0] - 2026-12-18
### Improved
- Javis prioritizes recently used pages and skips idle preloading when the browser requests data saving.
- Apps builds its catalog when you open the tab. Admin Channels can show your saved channel while others are still loading.
- Large folders render the rows near the viewport. Settings prepares the time zone list in the background.

## [0.764.0] - 2026-12-18
### Added
- **Go back to a pack's previous version.** An update now keeps the old version; the pack's Store card has a "Back to the previous version" button, and pressing it again moves forward.
- **A failed update puts the running version back** by itself instead of leaving the pack half installed.
### Security
- **Ready for signed packs.** Once Javis holds the store's key, a Store pack with a wrong or missing signature is not installed and is written to the security log. No key ships yet, so the Store works as before.

## [0.763.0] - 2026-12-18
### Improved
- **Javis reclaims Codex storage while idle** on standard private Docker Compose volumes. When the two databases exceed 2 GB, only eligible completed sessions older than seven days without a rollout are pruned. Javis verifies a recovery copy before switching files and retries later if Codex is busy.

## [0.762.1] - 2026-12-18
### Fixed
- **Muted review cards stay out of web chat.** When you mute a specific failed check, you can still review the task on the Tasks page.

## [0.762.0] - 2026-12-18
### Added
- **Connect API key accounts from chat.** Javis checks for duplicates and saves the account in Apps with read-only access by default.
- For a custom API, Javis can test a read endpoint. If the request fails, Javis reports the error and discards the new connection.

## [0.761.0] - 2026-12-18
### Added
- **Send a notice to another assistant on request.** From the owner's dashboard chat, send a notice now or choose a private assistant chat for a schedule's results. The assistant running the job stays the same.
### Fixed
- **The GitHub icon stops pulsing when work ends.** If CI still fails after a fix attempt, the chat shows a warning.
- **Background schedules stay out of unrelated chats.** Creation receipts follow the originating chat and show the date and time to distinguish checks with the same name.

## [0.760.0] - 2026-12-18
### Improved
- **One-shot Codex tasks** such as suggesting a next message and reviewing a reply no longer save a session. Daily log cleanup now targets 1 GB per account by default and protects files written in the last hour.
- Machine resources shows local AI storage warnings. Optional startup maintenance can compact Codex databases and keep a rollback copy.

## [0.759.0] - 2026-12-18
### Added
- **The plan usage panel shows the account in use and switches it in one tap.** A full-width pill on top carries the provider's logo, the e-mail and plan (or the key's name and last four characters). With several accounts on the card the pill opens a list, and a tap makes the next turn run on that account. An account out of quota shows when it is back, and the list ends with a way to add one.
- **Models on an API key get the usage ring too, with a "Key and spending" panel.** It shows the real balance on OpenRouter (with the key's own limit when one is set) and DeepSeek, what Javis spent today and this month, and a link to the provider's billing page for providers that give no balance to a key.

## [0.758.0] - 2026-12-17
### Improved
- **People with their own account have their chat history back.** They see their own chats, open them again, rename, delete and start a new one. The owner's chats and other people's never show.
- **The bell shows for them,** with their own notices only, refreshing when a new one arrives, and they can mark them read.
- **Their page tells them when Javis has a new version,** as the owner's does.
- **Each person picks the dashboard language** in the language box at the bottom of the menu, saved to their account so it follows them to any device.
- A last page only the owner can use now opens Chat next time, and a link to the owner's tasks or inbox shows the "only the owner" line at once instead of waiting and then showing an error.

## [0.757.0] - 2026-12-17
### Improved
- **People with their own account see only what they can use.** Their menu holds Chat, Account and the plugin items they are allowed; the bell, model picker, mic and owner-only buttons are gone for them.
- **Opening an owner page by link shows one short line,** "Only the owner can use this page.", with a button back to Chat, instead of a page full of errors.
- **Their page no longer sends any request that would be refused.** Nothing changes for the owner.

## [0.756.1] - 2026-12-17
### Security
- **Grok Build granted to someone else can no longer read Javis's keys.** The turn stops as soon as Grok tries to read the config folder, a key file or a folder above them, its answer is cleaned of keys before it shows, and the grant warning now says to give it only to someone you trust as much as yourself.
- **Other users cannot read the owner's private logs in a shared brain.** The owner's chat transcripts, files received on Telegram and from customers, and background run logs can no longer be read, listed or found, even with that brain open to them.
- **Locking an account or taking access back now stops a turn already running**, and stored tool results open only to someone granted that connection.
### Fixed
- **Removing an account leaves nothing to a new account with the same name**: old teams, chats, jobs, uploads and notices do not carry over, accounts removed before this version included. Team mention notices for other users no longer count against the owner's notification settings and budget.

## [0.756.0] - 2026-12-17
### Improved
- **Messages a bot does not answer still reach the bot inbox.** A blocked group, group talk that does not call the bot, a person the bot does not answer, outside active hours or a chat with the AI off: the message is kept with its group or chat for staff to read and answer by hand, with no AI call and no bell. Pictures and files are kept per chat. A Zernio bot that is switched off keeps syncing into the inbox (#2237, #2515).
- **A private customer message outside active hours rings the bell.** At most once per customer per the bot's bell gap, not when staff just answered that customer; clicking opens the chat (#2280).
- **Each brain shows only its own channel accounts, bots and customer chats** when "All brains" is off: Channels, Conversations, Stats and Javis's inbox tools. Older records with no brain show in the default brain (#2452).
- **Assistants on Antigravity CLI answer in team chats**, in a turn with no tools at all (#2271).
- **Zalo groups: one member sending several messages close together gets one answer.** Pictures sent while the bot is answering that member join the same answer; other members' messages are never merged (#2372).
### Fixed
- **Customer bots no longer answer over a staff member.** The bot checks again right before every send, even when composing outlasted the reply wait. A staff message that reaches Javis before the customer's message is judged again when the customer's message arrives (#2524).
- **Owner identity is decided by the system.** Each bot turn states whether the sender is the owner, from the bot's "Bot owner" list; memory notes, customer profiles or a sender's own claim cannot change it (#2485).
- **A customer bot's per-turn lookup data is no longer cut short.** The cap goes from 900 to 1,600 characters, and a cut is logged on the server (#2489).
- **On an iPad with a hardware keyboard, Enter sends.** Phones are unchanged; Cmd/Ctrl+Enter always sends (#2486).

## [0.755.0] - 2026-12-17
### Added
- Answers can include charts, images, diagrams and filterable tables in chat. Drag sliders to try different estimates.
- Tick a checklist item or press plus to add it to My Tasks. Linked items share their completion status.

## [0.754.0] - 2026-12-17
### Added
- **A plugin can add one item to the side menu.** The item sits in one of the existing groups and opens the plugin's page right inside the Javis frame, in Javis's light or dark look and font. With no plugin installed the menu is as before.
- **The item's name follows the chosen language.** A plugin can add Vietnamese and English words for its item.
- **People with their own account see only the brains they were given.** The brain picker says which ones are read only, and has no create, upload, delete, rename, export or reorder buttons.

## [0.753.0] - 2026-12-17
### Added
- **People with their own account arrange the side menu.** Open it from "Arrange menu" on the Account page, then drag the handle or tap the up and down arrows; each item moves inside its group and Chat always comes first.
- **The order is saved with the account**, so the menu looks the same on every device. A "Back to the default order" link undoes it. The owner keeps the default order.

## [0.752.0] - 2026-12-17
### Added
- **People with their own account link Telegram and Zalo on their Account page.** One tap shows a large 6-digit code with a 10-minute countdown, a copy button and three steps. For Telegram a button opens the owner's bot directly.
- **Linked chats show as a list.** Each chat has its own Unlink; unlinking every chat sits at the end and asks once.
- **A channel the owner has not turned on shows greyed out** and says to ask the owner.

## [0.751.0] - 2026-12-17
### Added
- **Other users can join a team chat.** The owner adds an account that is granted the team's brain; that person reads and writes in the team, and each message keeps its real sender. Their screens come later.
- **Each person has their own unread count and notices.** Someone named in a message gets one notice in their own inbox, unless they muted the team. Another person reading never clears the owner's unread mark.
### Security
- **Taking access back works at once.** A person removed from the team, locked, or no longer granted the brain stops reading and getting new messages. The team's assistants never read or answer other users' messages, since they run with the owner's rights.
- **Other users' words never pass for the owner's.** Their messages stay out of Javis's learning and memory, show on the owner's Team page with the sender's name, and they never see server errors or the owner's plan details.

## [0.750.1] - 2026-12-17
### Fixed
- **Customer bots no longer send Javis's internal notices.** Notices such as "stuck repeating a step" or "out of tool rounds" now fail the turn: the customer gets nothing and the person on duty is alerted like any failed turn (#2481).
- **Customer bots no longer open with narration of their own lookup**, such as "I have enough information, so here is the reply:" (#2490).
- **Full-access bots on the ChatGPT plan get new rules on the next turn.** Rules added after the first message used to miss an open conversation (#2468).
- **Bot channel settings are no longer renamed to `.hong` when a file is only briefly unreadable.** Only a truly broken file is set aside, and an earlier copy is never overwritten. The MCP connection list is no longer saved empty over the real file (#2505, #2512).
- **Javis no longer holds hundreds of connections to the conversation store.** Each thread closes its connection when it ends, readers are capped at 16, and on macOS Javis raises the open-file limit itself (#2512).
- **The brain backup no longer gets stuck on one huge text file.** Text files over 50 MB are skipped and named on the sync page (change the cap with `JAVIS_SYNC_TEXT_MAX_MB`, at most 95 MB). A backup already stuck because GitHub refused a file over 100 MB clears itself (#2513).
- **Zalo bots send an approved multi-message reply in full**, up to 8 messages (#2291).
- **Reports sent over Telegram are formatted like chat replies and arrive in full**, split into up to 8 messages instead of cut at 3,900 characters. Tables become rows and local links become their labels (#2470).
- **Assistants are no longer marked missing while their file is still there.** Javis Core always shows, and inherited assistants and accented file names on macOS are recognised (#2500).
- **On phones, system Back on the Chatbot page returns to the list** instead of leaving the app (#2445).
- **The background-job watcher skips git's fsmonitor process**, and its notices follow the screen language (#2446).
- **The group reply filter knows which group a message came from** (#2287).
- **A Docker update that did not take is reported on the Updates page.** It names both versions and the commands to run, instead of waiting 10 minutes and pointing to update.log (#2514).

## [0.750.0] - 2026-12-17
### Added
- The owner can give one account Grok Build's or Antigravity's own tools, through the permission provider (question `kind: "engine"`). Without it both engines answer as before.
- A granted Grok reads files with its own tools only; files are written through Javis's tools, with that person's rights. Grok's own web tools are off; web search goes through Javis's tools. An unknown step stops the turn.
- A granted Antigravity runs its own tools in an empty scratch folder. Reaching outside it or running a command is still always refused.
- A warning and a label for each engine, for the member screen to reuse.
### Security
- The grant is asked again while the turn runs, each time the engine reports something. Taken back, the turn stops and its text is dropped.
- Every grant and every revoke is written to the security log.

## [0.749.2] - 2026-12-17
### Security
- **An account given a sub brain no longer sees anything of its main brain unless it is given the main brain too.** Before, that account's chat turn could still load the main brain's skills, find them, and read the main brain's assistants, skills and workflows in the sub brain's index file. The main brain's skills, assistants, workflows, shared memory and wiki now reach only someone who may open the main brain. Given it, the account reads it (read only); taken back, it stops at the next call.
- **An account's chat turn uses only the brain its chat is in.** When Claude Code or Antigravity calls the hub for that account, the hub no longer takes another brain named in the call, and no longer falls back to the brain the owner opened last when the call names none. The brain grant is asked again at every call.
- A sub brain's `Javis/index.md` now lists only its own items, with one line pointing at the main brain's index.
### Improved
- Added an isolation acceptance suite: a test account walks every door (every engine's toolkit, the hub, the system prompt, the chat, Telegram, Zalo, every owner web route, plugin pages, background work) and gets nothing outside the brain it was given.
- A sub brain's skill search now refreshes when its main brain adds or changes a skill.

## [0.749.1] - 2026-12-17
### Improved
- **Claude Code chats say when a turn has no Javis tools.** If Claude could not connect the tool hub or the plugin tools such as Zalo, the chat shows one line naming what failed, instead of the assistant only saying it has no tools. The server log gets a `[claude mcp]` line as evidence, and the next turn starts a new Claude process.

## [0.749.0] - 2026-12-16
### Added
- **Sub brains.** When you create a brain, choose where it goes: a main brain, or a sub brain inside a main brain. A sub brain reads everything in its main brain and shares its assistants, skills and workflows; its own notes and memory stay in it.
- **The brain picker lists sub brains under their main brain.** Each group folds into one "N sub brains" line, only the group in use opens by itself, and "Add a sub brain" sits inside the group. The (i) beside the title explains sub brains. The top button reads "Main brain › Sub brain".
### Improved
- Long brain names now wrap instead of being cut.
- The brain picker asks for node counts only for the rows it shows, so many sub brains in a closed group do not slow it down.

## [0.748.4] - 2026-12-16
### Improved
- A sub brain sees and uses the agents, skills and workflows of its main brain. One of the same name in the sub brain wins. Editing an inherited one makes the sub brain's own copy first, so the main brain is never changed.

## [0.748.3] - 2026-12-16
### Improved
- Groundwork for sub brains: a brain can name its main brain. In a sub brain Javis knows where the main brain is, loads its shared memory (read only) and can read its notes, while everything written stays in the sub brain. A sub brain cannot be the default, and a main brain that still has sub brains cannot be deleted yet. The screens to create one come in a later release.

## [0.748.2] - 2026-12-16
### Fixed
- Eleven test files written for pytest ran none of their tests in CI and still showed green. Each now hands itself to pytest when run, and a new check fails when a test file lacks that.
### Improved
- Rebuilding the memory index after one memory changes is about three times faster in a brain with a few thousand memories.

## [0.748.1] - 2026-12-16
### Security
- **Antigravity turns of chatbots and of accounts other than the owner no longer read or write the machine's shared temp folder.** Measured on a real machine: Antigravity asks permission before anything outside its working folder, except the system temp folder. Each turn now gets its own temp folder inside its own empty folder, so agy reaches nothing outside without Javis refusing it.
- **The Antigravity bot isolation tests now really run in CI.** The file had no runner, so CI reported it green without checking anything.

## [0.748.0] - 2026-12-16
### Added
- **An account other than the owner talks to Javis through Telegram or Zalo under its own rights.** Each account has one switch per channel. Once on, the person gets a six-digit code, sends it to the owner's bot from a private chat, and from then on messages run exactly like their web chat: same brains, same rights, same model. Text only, no owner commands, /unlink to unlink.
### Security
- **Only the owner can set a chatbot to full access**, including a per-chat exception.
- **The owner's Telegram and Zalo bots run an owner turn only for a chat on the allow list**, queued messages included. A stranger sending a command to the owner's Zalo bot (switch model, switch brain...) now gets the pairing code instead of the command running.

## [0.747.2] - 2026-12-16
### Fixed
- **Making another brain the default no longer empties the project menu.** The new default's menu used to lose its projects while the old default's showed up there. Each project now stays with its own brain, and existing ones are put back where they belong on restart.

## [0.747.1] - 2026-12-16
### Fixed
- **Images pasted into the chat work on an API key.** With OpenRouter, Gemini API, Anthropic API and the other API engines, an image dropped or pasted into the chat never reached the model, and Javis asked you to copy the text out of it. The image now rides the chat turn and the model running it looks at it. A model that does not take images gets the turn again without them and says plainly that it cannot see images.
- **The Claude Code card on Windows says when there is no long-lived token.** A machine running on the claude.ai sign-in with no one-year token pasted now shows the amber "No backup token" row next to Paste token, instead of the button alone.

## [0.747.0] - 2026-12-16
### Added
- **Disconnect several Facebook Pages at once.** The connected Pages dialog has a tick box on each Page, a "Select all" box and a "Disconnect selected" button. Select all ticks only the Pages the search shows, so searching an App ID then selecting all removes just that app's Pages. The end shows how many were removed, which bots switched off and which Pages failed.
- **A Connect Instagram button on each Page** without Instagram: it opens the connect form with the Page's app and Messenger + Instagram already picked.
### Improved
- **A tidier Meta connect form.** "What to connect" is two choice cards: Messenger (works with any app, picked by default) or Messenger + Instagram, then one Log in with Facebook button. A new Meta app without Instagram permissions no longer gets "Invalid Scopes" from Facebook on its very first login. The Cancel button is gone (the dialog has its X) and "Paste a token" is a small link.
- **Logging in again keeps each connected Page's comment mode**: the form's comment picker applies to new Pages only, so moving Pages to another app or adding Instagram keeps what each card says.

## [0.746.0] - 2026-12-15
### Added
- Before updating, Javis checks every installed pack and plugin against the version it is about to install. A pack whose stated range leaves the new version out, or a plugin built for a plugin API number the new core dropped, is named, and the owner chooses: update anyway, or wait for a new version of it. With nothing in the way the update runs as before.
- The plugin API now has a supported range (`OLDEST` to `VERSION`), so a later core can drop an old number and old plugins are flagged ahead of time.

## [0.745.0] - 2026-12-15
### Added
- Every model call in the usage ledger now records the person (the owner or which account), the brain, the conversation and the channel. Background work (reminders, loops, webhook workflows) and channel, chatbot, team and pulse turns record the brain they ran in. This is the base for splitting usage by person and by brain later.
### Fixed
- The owner's Grok Build and Antigravity chats never wrote any usage, so the usage page was missing those two engines entirely. Every turn is recorded now.
- Grok Build reports a turn's tokens twice (a `usage` line, then again on `end`), so Grok turns on outside channels and in accounts' chats were counted double. Each turn now counts once.

## [0.744.0] - 2026-12-15
### Added
- Each account other than the owner keeps its own choices: menu order, voice, default brain and main model, read and changed through `GET /me/prefs` and `POST /me/prefs`. The owner's choices stay on the Settings and Models pages.
- A new chat of an account opens on its own default brain and runs on the model it picked. Voice notes in its turns use its own voice.
### Security
- A stored brain or model is only a wish, checked again on every turn: only a brain the account may open, only a model connected on this install and granted by the owner (its turns spend the owner's key or plan). A grant taken back, a key removed or a card signed out falls back to the install's choice. Removing an account removes its choices.
- A choices file that cannot be read is never overwritten, so other accounts' choices are not lost.

## [0.743.1] - 2026-12-15
### Security
- The owner's Zalo bot no longer sends background results to a chat outside its allowed list while the list is empty, the same as the Telegram bot.
### Fixed
- A stranger who keeps messaging the Telegram bot (even after the owner presses Skip) rings the bell once a day, instead of once for every new code.
- The Zalo bot docs no longer say an empty Telegram list lets anyone in.

## [0.743.0] - 2026-12-15
### Security
- The owner's Telegram bot now answers only the chats in its allowed Chat ID list. An empty list means nobody can use it yet. Before, an empty list let anyone who found the bot use Javis with the owner's full rights (shell, files, MCP).
- Javis also no longer sends background messages to a Telegram chat outside the list while the list is empty.
### Improved
- No Chat ID lookup needed: a stranger who messages the bot gets a pairing code and shows up on the Telegram tab of the Channels page with their name and code, for the owner to Allow or Skip. The bell rings when someone new is waiting. A machine running with an empty list gets a notice explaining the switch.

## [0.742.0] - 2026-12-15
### Security
- **Files sent in chat are now kept apart for each person.** Every account besides the owner has its own part of
- **Uploads of other accounts are capped.** At most 25MB a file and 200MB a person over the last few days, so nobody
### Improved
- **An account that is granted it can send files in its own chat.** Javis reads such a file in that person's own

## [0.741.0] - 2026-12-15
### Security
- An account other than the owner now only reads a brain it was granted. Writing is a grant of its own from user management (for example for an admin, or for a person's own brain), asked again at every write so taking it back holds at once.
### Improved
- When a brain is read-only for that person, Javis says so and puts the content in its answer instead of trying to write a file.

## [0.740.0] - 2026-12-15
### Added
- A signed-in account that is not the owner can now chat in its own confined lane: no shell, no direct file access, only hub tools within the access the owner granted. Each account sees only its own chats and running turns.
- It opens only a brain of the list that is granted to it (the default brain too). Every model the owner picks runs, each held on its own path; Grok Build runs with no tools.
### Security
- Claude Code and Antigravity in such a turn hold only that turn's key, never the install's hub token.
- Such an account cannot write a brain's memory, skills, agents, workflows or instruction files such as CLAUDE.md, CLAUDE.local.md and AGENTS.md, which the owner's own turns load as instructions. Self-learning, chat recall and the outside AI's chat tools skip such an account's chats too.
- The hub always gives such a turn a customer bot's tool list, whatever its caller passed: no terminal, no writes into folders that hold code that runs (plugins, loops, .git, .claude).
- The main model's own errors are not shown to such an account, as they can name the owner's keys or plans.
### Improved
- A Windows junction is recognized as a linked brain on Python 3.10 and 3.11 (it was wrongly refused).

## [0.739.0] - 2026-12-15
### Improved
- **Decide a failed-check job right in the chat.** The card in the chat now has what the Jobs tab has: the work done, the open points with tick boxes, "Use the result" and "Run it again", and an optional note.
- **One tap and it is done.** The card's buttons act at once instead of sending a message for the AI to read, so they are faster, use no model turn and cannot be misread.
- **The chat and the Jobs tab always agree.** A pick made in one updates the other, and the chat card turns into "Result used" or "Sent back to run again".
- **Nothing is missed in another conversation.** A job no chat gave reports to Javis Core; the chat you have open shows one line with an "Open" button that takes you there.

## [0.738.0] - 2026-12-15
### Added
- **The Storage tab shows what fills the disk.** A colour bar and a list from largest to smallest: Docker, backups, trash, caches, logs, brains, Javis data, system. Each row says Safe to clean, Ask first or Keep, matching what Ask AI to clean up may do.
### Improved
- **A clear banner when the disk is nearly full**, at the top of the page: how much is left, how much is safe to clean, with Ask AI to clean up and a way to the details. The Storage card turns to the warning colour.
- **The Ask AI to clean up request carries the measured groups**, so the AI knows where to look first.

## [0.737.0] - 2026-12-15
### Added
- **Store channels can now bring comments into the inbox**, like Facebook comments: they sit under Comments, show the post card on top, and every comment has a Reply button. The Pancake chat pack uses this for TikTok, Shopee, Lazada... comments.
### Improved
- **Channel account settings can offer a choice**, not only a number, so a channel pack can let you pick a mode (such as how comments are handled).

## [0.736.0] - 2026-12-15
### Added
- **Javis cleans up old Codex session logs.** Once a day, logs not written for 7 days are deleted, and each ChatGPT account keeps its logs under 3 GB (oldest first when over). The Codex folder no longer grows to tens of GB.
- **Old chats still carry on.** A chat in use keeps writing to its log, so it stays; a chat left for longer is re-seeded from Javis's own history on its next turn. Token statistics are refreshed before each cleanup, so no figures are lost.
- Change it with `JAVIS_CODEX_LOG_DAYS` and `JAVIS_CODEX_LOG_MAX_GB`, or turn it off with `JAVIS_CODEX_LOG_CLEANUP=0`.

## [0.735.0] - 2026-12-15
### Improved
- **Failed-check cards are shorter and easier to read.** The first line says "Done, 3 points not met", the work done comes first, each open point is one short plain line, and ids and times fold under "Show details". The card is amber now; red is kept for real errors.
- **Tick what to redo instead of typing.** Press "Use the result", or tick a few points and press "Redo 2 points" to fix only those.
- **Minor slips no longer stop a job.** A few minutes off or rough wording lets the job finish, with the slips noted in the result instead of a red card asking you to choose.
- **The failed-check message is short and has buttons.** On Telegram and in the chat it carries the result, the open points and two buttons, "Use the result" and "Run it again".

## [0.734.0] - 2026-12-15
### Added
- **The machine keeps only the code copies of chats being worked in.** When a chat starts a turn, the other Dev chats quiet for more than 30 minutes give their working folder back. A merged PR or an archived chat frees that chat's folder at once. Small VPS machines no longer fill up with old worktrees.
- **No work is lost.** A folder goes only when it holds no unsaved edit and every commit is on GitHub; a chat that is running, waiting for CI or has an open PR keeps it. Message that chat again and Javis rebuilds the folder on the branch it was using.
- Change the 30 minutes with `JAVIS_WORKTREE_KEEP_MINUTES` (0 keeps only the chat running now), or turn it off with `JAVIS_WORKTREE_CLEANUP=0`.

## [0.733.0] - 2026-12-15
### Improved
- **System health is now a tab of the Resources page**, next to Alerts, instead of a button on the Updates page. Background failures and interface errors show as two compact cards that read better on a phone.
### Added
- **An "Ask AI to clean up" button on the Storage card and in the Clean up dialog.** It opens the chat with the request already typed, disk figures included: the AI finds what fills the disk, removes what is safe and asks before deleting anything else. The text is filled in, not sent.

## [0.732.2] - 2026-12-14
### Security
- **An account that is not the owner can use only the brains in the brains folder.** If it asks for another folder on the machine, its chat turn gets the default brain and the connection hub gives it no brain at all, even when the path comes in a header. Each refusal is written to the record of folders outside the list.
- **Nothing changes for the owner.** The owner can still open a brain in any folder, which is only recorded as before. Customer chatbots and the pinned folders of the Coding page work as before.

## [0.732.1] - 2026-12-14
### Security
- **The sign-in status and the health probe give the owner's own details only to the owner.** Another account no longer sees how many 2FA recovery codes are left, the setup step in progress, or the install paths on the machine.
- **Signing out with a stale or made-up cookie no longer writes to disk.** The sign-out route is open to anyone, so anyone could make the machine rewrite its session file and push file over and over.
### Fixed
- **A brain kept on another drive and linked into the brains folder now counts as a brain of the list**, instead of being recorded as a folder outside it. A path that climbs out through that link with ".." still counts as outside.
- **The record of folders outside the list is written by a thread of its own**, so a request never waits on the disk, and no line is lost or torn while the record is trimmed. It also records the user of the turn when the call comes through the connection hub.
### Improved
- Updating the stored plugin contract refuses to store a promise taken back under the same API number.
- The security tab test compares against the cookies the browsers really hold, not against hashed keys.
- The route access test names the right command to update its table.

## [0.732.0] - 2026-12-14
### Added
- **Plan cards on the Models page show their usage limits.** Claude Code and ChatGPT (Codex) get two bars, the 5-hour session and the week, with the percent used and the reset time, turning amber then red near the limit.
- Grok Build and Antigravity report no percent: their card says so and turns red once the plan refuses a turn for its limit.
- **Tidier cards on a phone:** no drag handle (press and hold the card's head to drag), the logo sits beside the name, and the status line no longer repeats the e-mail or the plan.
- **Grok Build and Antigravity get an Update button like Claude Code and Codex.** The card shows the running version, the last update, a daily auto-update switch and an update-now button; after an update Javis reads the model list again and names any new model.
- **The four update boxes (Claude Code, Codex, Grok Build, Antigravity) share one design:** the name and version in bold, the last update, an "Update by itself every day" switch on by default, and the update button. No more command to type when an update fails.
- Grok Build never updated itself before, so new Grok models never showed in Javis. Javis now runs `grok update` once a day (turn it off on the card or with `JAVIS_GROK_AUTO_UPDATE=0`).

## [0.731.13] - 2026-12-14
### Security
- **Existing connections are the owner's by default.** Another account sees and calls only the connections it was granted, at the granted level: Read only, Draft writes, or Full access. A connection that was not granted does not exist for that account. An install with one owner is unchanged.
- **A person's level never exceeds the connection's own.** A connection set to Read only stays read only whoever is granted Full access.
- **Taking a grant back holds on the very next call**, even for a turn already running: a lower level, a removed grant, a locked account or user management turned off all stop it at once.
- **A tool that does not say whether it reads or writes counts as a write** for an account that is not the owner, so Read only never runs it. Nothing changes for the owner.
- **The hub takes the caller from the turn the server bound, not from a header the caller wrote.** A turn's own key opens the hub only for a turn of an account that is not the owner, and stops working when the turn ends.
- **An account that is not the owner cannot use plugin tools yet** (reminders, loops, teams...) nor the owner-only tools, because background work made through them does not record who made it and would run with the owner's reach. A turn stamped with nobody holds no connection.

## [0.731.12] - 2026-12-14
### Fixed
- **Connections from Claude Code plugins show on the Apps page.** Sources that run as a local command (usually installed by a plugin) were missing from "Built-in connections of Claude Code", and Javis did not know it could use them. They now show with their command and status, and Javis names the tools of plugins with a hyphen in their name correctly.
### Improved
- **Javis Gate writes to your starred brain.** The "Default brain for Javis Gate" select is gone: when ChatGPT or Claude names no brain, the Gate uses your default brain. The Javis Gate card just says "Writes to ★ brain", and starring another brain changes it.
- **Outside AIs no longer ask which brain before every write.** They write to the default brain and say where; name another brain to use it.

## [0.731.11] - 2026-12-14
### Fixed
- Right after a restart or an update, a secondary account signing in with the right password is no longer told it is "paused": Javis loads the user management plugin before deciding there is none.
- Turning off, removing or updating the user management pack to a refused version makes it stop answering permission questions at the next question, without waiting for a restart.
- A plugin stating `requires_api: .inf` no longer breaks the Plugins page and plugin loading.
- A plugin that needs a newer Javis no longer shows as loaded on its card.
- "Run now" on a job of an account on hold gives the real reason instead of "the queue is full", and the queue nudge skips that job to start the next one.
- A new job of the owner is no longer merged into a job with the same title of an account on hold.

## [0.731.10] - 2026-12-14
### Fixed
- **Customer bots answer on Antigravity CLI again, in a session of their own with only the bot's rights.** The previous release kept Antigravity away from Read-only, Read-documents and Can-write bots and moved them to another model. A bot now keeps the model the owner picked and is held to its own rights on it: it sees only its own hub tools (its brain, its level), the machine's shared MCP servers are replaced by empty ones, and the CLI's own file and terminal tools are refused. If the model still reaches for one, the turn is cut before the customer gets anything and asked again once on the same model. Bots need an `agy` with the `acp` command; without it the bot card says to update. Full-access bots run on the owner's path as before.

## [0.731.9] - 2026-12-14
### Security
- Failed sign-ins are counted per typed name: an account that signs in correctly only clears its own mistakes, not someone else's password guesses from the same address.
- A session of another account stores its account with it, so a changed or lost side file cannot turn it into an owner session.
- An invalid account id is refused when creating a session or API token, and a session or token stored with a broken id no longer works.
- The account store is renamed to `.accounts.json`, is on the list of files the engines may not touch, and stays out of git and the Docker image.
- The account store is written in one step; when the file cannot be read, nobody can sign in with a secondary account and every change is refused, instead of failing open.
- A wrong name and a wrong password take the same time to answer.

## [0.731.8] - 2026-12-14
### Fixed
- **Chats sent through Javis Gate run as the owner's again.** Since 0.731.3, on an install with a password or reached through a domain, a chat turn that ChatGPT or Claude sent into Javis through Javis Gate was treated as a stranger's, so owner-only tools (your own tasks, handing a Team a job, self-improvement) were refused in that turn. These turns are the owner's again, as before.

## [0.731.7] - 2026-12-14
### Security
- **Read-only, Read-docs and Can-write customer bots no longer run on Antigravity CLI.** This CLI always loads the machine's shared MCP config (with the owner's hub) and its own file and terminal tools, so a stranger could reach the owner's hub, and answers often came back empty. Such a bot on an Antigravity model now tells the owner how to switch models; a bot allowed to "answer on the next model" moves to that model by itself.
### Fixed
- **Zalo bots recognise their own tag after a restart.** A new bot, or one just restarted that had not spoken in the group yet, took a tag of itself for a tag of someone else and stayed silent. The bot now reads its own Zalo account from its sign-in folder.
- **An empty Antigravity turn names the right cause.** When the CLI used tools but wrote no answer, Javis says so instead of asking to upgrade the CLI.

## [0.731.6] - 2026-12-14
### Improved
- Each account has its own bell. Notices, the unread count, mark as read and delete only touch the notices of the account that is signed in. An install with one owner behaves exactly as before.
- A push notification rings only on the devices of the account it is for. A device registered before sign-in was turned on stays the owner's.
- The result of background work for an account other than the owner goes back to that person only: their chat, the outside channel they asked from, and their bell. Never into Javis Core, never to the owner's Telegram.
### Security
- One account cannot read, mark or delete another account's notices, even with the id of the notice. Nor can it remove another person's notification device.

## [0.731.5] - 2026-12-14
### Security
- **With user management turned off or removed, only the owner can use Javis**: other people's accounts cannot sign in, their existing sessions and API tokens are refused, and the work they queued does not start. Nothing is deleted: turn it back on and everything carries on.
- **Locking an account also holds that person's queued work**, while the owner's and everyone else's keeps running.

## [0.731.4] - 2026-12-14
### Improved
- **Groundwork for several people sharing one Javis**: the core can now keep accounts besides the owner's, each signing in with its own name and password on the same sign-in screen. Javis has no screen that creates an account yet, that belongs to an add-on coming later, so a single-user install is unchanged.
### Security
- **An install with a second person always asks for sign-in**: also when opened on the machine itself, and the owner cannot turn sign-in off until those accounts are removed.
- **Locking or removing an account takes effect at once**: that person's signed-in devices are signed out and their API tokens are refused. What they created stays.
- **Each account manages its own devices**: the Security tab lists and signs out only the devices of the account looking at it. The owner changing their password signs out the owner's devices only.

## [0.731.3] - 2026-12-14
### Improved
- **Every chat, Kanban job, notice and share link now records which account made it.** The data you already have is untouched and still yours. Javis has one account today, so nothing looks different; this is the base for each person's data going to that person later.
- **Background work runs under the account that queued it.** Its result and its notice belong to the account that asked.

## [0.731.2] - 2026-12-14
### Improved
- **The part of Javis that plugins rely on now has its own number.** A plugin can state in `plugin.yaml` which number it needs (`requires_api`). A plugin written for a newer Javis is not loaded, and its card says Javis needs an update, instead of loading and failing halfway.
- **A change to Javis can no longer quietly break an installed pack.** A check now reports when something a plugin uses is removed or renamed.

## [0.731.1] - 2026-12-14
### Security
- **Every route now declares who may use it.** Javis keeps a table that marks each route as owner only, for members, or public. A route that is not declared is owner only by default.
- **One place answers "may this account do this".** The owner always may. A caller who is not signed in reaches only public routes. Javis still has one account today, yours, so nothing looks different; this is the base for adding more users later without anyone getting past their permissions.

## [0.731.0] - 2026-12-14
### Added
- **System → Resources** shows CPU, memory, disk, network activity and processes on the Javis host with up to 30 days of history. Owners can set alert thresholds and preview and remove graph or dashboard caches older than seven days.

## [0.730.5] - 2026-12-14
### Improved
- **Cloudflare connects from one block.** Press Connect and the Sign in with Cloudflare button is right there, enough for almost everything. The API key is now one line below it, saying it is only needed to deploy with Wrangler.
### Fixed
- **The "1 linked" badge no longer breaks over two lines** in the connect popup.

## [0.730.4] - 2026-12-14
### Improved
- **Javis records when a folder outside the brain list is used as a brain.** A brain normally sits directly inside the brains folder, but Javis also accepts a folder kept elsewhere. Each such use now writes one line to `brain_outside.jsonl` in Javis's data folder (paths only, never file contents). Nothing is blocked yet and everything runs as before.

## [0.730.3] - 2026-12-14
### Fixed
- **Internal: the test of who a bot may answer no longer fails at random on a busy machine.** It waited a fixed time and then checked, so on a slow machine the bot's reply arrived late and failed the next step too. It now waits until the bot has finished each message. The bot in the app is unchanged.

## [0.730.2] - 2026-12-14
### Improved
- **An error notice is easier on the eye.** An error used to be a large red block with centred text that covered the chat box. It is now a compact dark card: a warning mark on the left, the sentence read from the left, a close button on the right. When the chat box sits at the foot of the screen the notice sits just above it instead of covering what you type.
- **A plain notice is as wide as its words.** When a sentence wraps, the box shrinks to its longest line instead of staying a wide bar with a few words in the middle.

## [0.730.1] - 2026-12-14
### Improved
- **Javis knows who is behind every request and chat turn.** Each sign-in session, each token and each dashboard chat turn now carries the name of its account. Javis still has one account today, yours, so nothing looks different; this is the base for adding more users later without mixing up permissions.
- **An unknown caller is never treated as the owner.** Where Javis cannot tell who is calling, it treats the caller as not signed in instead of assuming it is you.

## [0.730.0] - 2026-12-14
### Added
- **Search in the connected Pages dialog.** With 5 or more Pages the dialog has a search box at the top: type a Page name (Vietnamese marks optional), Page ID, Instagram username or bot name to filter at once.
### Improved
- **Page actions are icon buttons.** Check, Repair, Renew token and Disconnect are now four compact icon buttons on one row; hovering (or a screen reader) still gives each name.
### Fixed
- **Dialogs on the Apps page no longer spill past a phone screen.** They used to be wider than the screen, cutting off both edges.

## [0.729.3] - 2026-12-14
### Improved
- **Task stats open about 4 times faster for a 7-day range.** Tested with 200,000 jobs: from about 0.5 seconds to about 0.1. A 30-day range is about 1.5 times faster; 90 days and longer is nearly unchanged.
- **Job counts on each assistant's card load about 3 times faster** with many teams (tested with 300 teams: from over 1 second to about 0.35). Teams with no open job no longer slow this down.
- **Each assistant's Jobs tab opens about 2 times faster** for an assistant in more than 100 teams.
- **A team chat search with no result is about 2 times faster** (a team with 100,000 messages: from 0.7 seconds to about 0.35).
- **A team's queue and job detail open 3-5 times faster** in a team with a long history.
- **The file `Javis/kanban.json` now always holds the work in hand.** On a board with more than 5,000 jobs it used to keep only the oldest ones; it now keeps every job not archived first, then the most recently archived ones. Each write is also about 30% lighter.

## [0.729.2] - 2026-12-14
### Fixed
- **Some short notices never appeared, and now do.** Seven places in the app called a notice helper that did not exist, so nothing showed after the tap: turning "auto-file chats into projects" on or off, the warning when a model account was added but does not run yet, the error when a file is renamed to a name already taken, and the "editing notes on a phone is off" reminder. They now use the notice the app already had.
### Improved
- **A long notice is readable on a phone.** The notice used to be at most half the screen wide, so a sentence wrapped into a narrow column and the round corners cut the text. It is now as wide as its words, up to nearly the full screen, and stays longer when the sentence is long.

## [0.729.1] - 2026-12-14
### Security
- **Sign-in tokens no longer sit on disk as they are.** Javis now stores only a hash of each session token, so reading the session file is not enough to sign in as you.
- **Updating does not sign you out.** The old session file is converted as soon as Javis starts. Going back to an older version signs every device out once.

## [0.729.0] - 2026-12-14
### Added
- **Bot active hours have a Timezone box.** It defaults to Follow the system, the timezone in Settings, and follows it when you change it there. A bot whose customers live elsewhere can use their timezone, e.g. Asia/Tokyo, so 08:00 means 08:00 there.

## [0.728.1] - 2026-12-14
### Improved
- **The app opens lighter: the Models page and the Apps page load only when needed.** Their code used to be downloaded and read every time the app opened, although most visits never go there. They now live in their own files, loaded when you open the page, or in the background once the app is up. The code read at start-up is about 274 KB (9%) smaller. Both pages work as before.

## [0.728.0] - 2026-12-14
### Improved
- **The first step of the welcome wizard is now language and time zone.** Picking a language turns the whole wizard to it at once, the account step included.
- **A new install no longer asks for an activation code.** Open the Javis link and create the account right away, from any device. Create it right after installing, because until then whoever opens the link first becomes the owner.
- If a stranger got there first, set `JAVIS_ADMIN_PASSWORD` and `JAVIS_RESET_2FA=1` on Hostinger and Redeploy to take it back. A server that had an owner and lost the password stays locked as before.
- To keep the code as before, set `JAVIS_REQUIRE_SETUP_CODE=1`. The code then waits in the logs, and the help popup has copy buttons.

## [0.727.3] - 2026-12-14
### Improved
- **The Work page opens fast however many old jobs there are.** Tested with 200,000 jobs: opening the board went from about 1.9 seconds to under 0.1, and the change check every 3 seconds from 0.4 seconds to a few milliseconds. Speed no longer depends on the number of archived jobs.
- **The "time saved" statistics load about 10 times faster** (3.8 seconds down to 0.4 in the test above).
- **Running job counts per assistant load about 6 times faster** with many teams (tested with 300 teams: 6.9 seconds down to 1.1).
- **Search in a team chat is about 10 times faster** in a team with 100,000 messages: a search with no result went from 6.8 seconds to 0.7, and one with results takes a few hundredths of a second.
- **Each job status change is lighter** on a board with thousands of jobs: the file `Javis/kanban.json` keeps the same content, now with one job per line.

## [0.727.2] - 2026-12-14
### Fixed
- **An assistant with Auto on no longer does work outside its role.** Before, every assistant scanned every connected source on each self-wake and read the same talk you had with Javis, so a narrow assistant picked up another one's work and reported on it day after day. The assistant's role is now the boundary of a self-wake.
- **Work outside the role gets one sentence, and only when harm is near.** The assistant does not act on it or set a check-back for it. To have an assistant look after more, write it into its Role line.

## [0.727.1] - 2026-12-14
### Fixed
- **A bot's first reply after a restart no longer stalls the other bots and channels.** Loading the plugins (about 0.3 s) used to hold all of Javis; it now runs in the background.

## [0.727.0] - 2026-12-14
### Improved
- **The Apps page stays tidy with many accounts.** Each service is now a list of rows: status dot, name, permission and a "..." button. A card shows the first 5 accounts, and "Show all" opens the rest.
- **Accounts that need attention sit at the top.** An account whose sign-in expired has a "Reconnect" link right on its row.
- **Each account shows its permission clearly.** Full access is red, Draft writes is amber, Read only is blue.
### Added
- **Select several accounts and act once.** From two accounts up, every row has a tick box: tick some, then change permission, pause or delete them together. Before a delete, Javis says what will be lost.

## [0.726.3] - 2026-12-14
### Fixed
- **The A.I. reply button no longer fails at once when ChatGPT is busy.** "Our servers are currently overloaded" is now retried a few times before it shows as an error, for bots answering customers too.
- **A bot with "Model out of quota or overloaded" on moves to the next model** when ChatGPT stays busy after the retries, instead of stopping.
### Improved
- **A.I. reply drafts faster.** The profile-picture hint, the documents, the customer's photo and plugins now run at the same time, so a new customer's draft no longer waits up to 12 extra seconds before the bot starts writing.

## [0.726.2] - 2026-12-14
### Improved
- **Downloading a folder: a real percentage bar while it zips.** The "Zipping..." line at the bottom of the screen now has a progress bar and a percentage under it. The number is real: Javis counts how much has been zipped against the folder's total size, so the bar keeps moving inside one very large file too. When the zipping is done the line goes away and the download starts as before.

## [0.726.1] - 2026-12-14
### Improved
- **The bot inbox is faster under a filter.** Filtering by bot, by account, unread, needs reply or a search used to read the inbox two or three times for one page. Each page now reads it once: with 100,000 customer conversations, "needs reply" went from about 200 ms to 130 ms and one bot's chats from 205 ms to 135 ms.
- **An open inbox with no new message costs the machine almost nothing.** The inbox asks again every 5 seconds. While nothing has changed, the part already read is handed back instead of being read again: each request went from 85-220 ms to about 30-40 ms. A new message or any other change is read at once, with no delay.

## [0.726.0] - 2026-12-14
### Added
- **Stop, pause and continue background work in words.** Say "pause that", "carry on" or "cancel that" and Javis does it, no button to hunt for.
### Fixed
- **No more getting stuck on "The output file path is not valid".** When Javis picks a place it may not write, it moves the file to the `exports/` folder by itself and carries on. Older work stuck on this, or still waiting for an Allow click, starts again on its own.
### Improved
- **The goal card in chat is now one line.** It says what the work is and what state it is in. The arrow opens the details. Older cards of the same work hide themselves.
- **Nothing waits for your approval any more.** The "That's right / Not quite" buttons and the "Allow writing the file" step are gone. Javis takes the work and runs it in the background, reports done once the output exists, and says plainly which part it could not check itself. If it is not right, say so in chat or cancel.

## [0.725.1] - 2026-12-14
### Fixed
- **A folder download now says "Zipping" for the whole wait.** After you asked for a folder, the screen said nothing until the .zip started to download. For a large folder that wait can be tens of seconds to a few minutes, and it looked like a lost tap. A phone was worse, because the button sits inside a closed menu. A line at the bottom of the screen now gives the file count and the size, and goes away when the download starts. It covers all three places that download a folder: the Files toolbar, a folder row in the list, and the menu in the folder tree.

## [0.725.0] - 2026-12-14
### Added
- **An "Update all" button in the Javis Store.** When two or more installed packs have a new version, the banner at the top of the Store gets one more button. It lists every pack with its old and new version, marks the ones that run code, and after one confirm Javis updates them one after another.
- **Packs that are on stay on, packs that are off stay off.** A pack that replaces another one names the replaced pack in the list. A pack whose download differs from what the store lists, or whose assistants live in another brain, is skipped on its own with the reason shown in the list, and the other packs still update.
### Fixed
- **The "Store has updates" notice is no longer filtered away.** With the "Updates" group set to "Important and up" the notice was filed under Filtered and counted as read. It now shows in the bell as usual. A new version that was filtered before is announced once more.
- **A dashboard left open all day still gets the update notice.** Javis only checked when the page was reloaded. It now also checks while the page is open, still at most once every 6 hours and never when nobody has Javis open.

## [0.724.4] - 2026-12-14
### Fixed
- **No more "Can not find script file ... javis-watchdog.vbs" box every minute on Windows.** Uninstalling Javis now also removes its watchdog task in Task Scheduler. An old task, or one pointing at a folder Javis no longer runs from, is registered again when Javis starts, and if the runner script goes missing (folder deleted, antivirus quarantine) Windows skips it quietly instead of showing an error box.

## [0.724.3] - 2026-12-14
### Improved
- **The History column opens fast however large the chat store is.** Opening it used to walk every conversation (bot customer chats included), so it slowed down the longer Javis was in use. It now reads only the rows on screen: with 100,000 chats, one assistant's History went from about 255 ms to under 10 ms.
- **Switching between assistants no longer shows "Loading".** A list you already viewed is kept and shown at once, then refreshed in the background.
- **The Partners page opens faster.** The assistant list, the unread dots and each assistant's job counts all used to walk the whole chat store every time the page opened. With 100,000 chats, each request went from 100-330 ms to about 6-13 ms.
- **The bot inbox (Chatbot page) opens fast however many customers you have.** Opening it used to count every conversation three times and sort all of them to show 40 rows. The numbers are now kept ready and the list is read in order: with 100,000 customer conversations, the first load went from about 420 ms to about 90 ms, the next page takes about 13 ms, and the bot account list went from 80 ms to 8 ms.
- **Unread dots and sidebar counts are fast too.** Unread counts, per-project chat counts and the Archive entry no longer depend on the total number of chats.
- **The first start after updating can take a few seconds longer** on a very large store, because the index is built once. Later starts are normal.

## [0.724.2] - 2026-12-14
### Fixed
- **The Files page shows file names again on a phone.** The four buttons on each row (View, Rename, Download, Delete) took the whole width, so the name had no room left and you saw only sizes and buttons. A row is now the file name (a long one wraps to two lines at most), the size in small text under it, and a **⋯** button at the end that opens a menu of the actions.
### Improved
- **The Files page toolbar is one line on a phone.** Its seven buttons used to wrap over three lines and push the list half way down the screen. Now there is Up, the path, a **+** button (Folder, File, Upload) and a **⋯** button (go to Brain, download the folder, refresh). The list starts almost twice as high. Nothing changes on a computer.

## [0.724.1] - 2026-12-14
### Improved
- **The heading row at the top of every page is gone.** Files, Settings, Models, Apps, Skills and the other pages no longer start with a row holding an icon, the page's name and a one-line description: a page opens straight on its content. On a phone that row took about a seventh of the screen. The page's name is still in the menu.

## [0.724.0] - 2026-12-14
### Added
- **Excel files open inside Javis.** An .xlsx or .xlsm file is shown as a grid: the column letters, the row numbers and a frozen header row stay in view while you scroll, the sheets are a row of buttons at the bottom, and a tap on a cell shows all of its content. Numbers, percentages, money and dates follow the file's formats. Before, there was only a download button.
- **Word files open inside Javis.** A .docx file shows its headings, paragraphs, bold and italic, lists and tables, with the text wrapping to the width of the screen.
- **A Reading view for PDFs.** It holds only the text of each page, easy to read on a narrow screen. A phone on Android cannot show a PDF inside a page, so it opens Reading instead of a blank frame; a computer and an iPhone still open the original, with an Original / Reading switch.
- All three are view only, and open from the Files page as well as from a file link in the chat. For an old format (.xls, .doc) or a file with a password, Javis says why and offers the download.
### Improved
- The viewer is fetched only when such a file is opened, so the app starts as fast as before.

## [0.723.6] - 2026-12-14
### Improved
- **The menu keeps one group open at a time.** Opening a group folds the others, so the menu no longer grows past the window. Tap the open group again to fold it too. Javis remembers the group you opened last, and opening a page by voice or by a link unfolds the group that holds it.
- **The scene behind a new chat no longer disappears when you start typing on a phone.** The keyboard used to hide the scene and the star. Now the scene goes only once the first message is sent. The strip of hills and the star size themselves to the room above the keyboard; on a small phone with no room they give all of it to typing.
- **The waiting screen shown while Javis opens wears the same scene** (hills, sun or moon, stars in the dark theme) instead of a blank page. No file is added: it reuses the pictures the new-chat screen already uses.

## [0.723.5] - 2026-12-14
### Improved
- **The Connections group no longer holds an item with the same name as the group.** The item inside it is now called **Apps** and wears a four-squares icon. The Integrations item is now called **Webhook & API**, so its name says what is inside. Only the names and the icon changed: the pages, their links and every connection you made stay as they are.
- **Javis points to the new names.** Notices, hints and the guides that used to say "the Connections page" or "the Integrations page" now say "the Apps page" and "the Webhook & API page", so nothing sends you to a name that is no longer on the menu. Saying "open apps" lands on the right page, and the old names still work.
- **The menu on a computer is slightly wider** (160 to 176px) so the label "Webhook & API" shows in full.

## [0.723.4] - 2026-12-14
### Improved
- **The left menu is as plain as it started.** The number next to Tasks (added in 0.721.0) is gone: the Tasks entry carries no mark at all. Chat, Partners and Teams still show a red dot when something there is unread, as before.
- Each refresh of the menu costs the server one count fewer.

## [0.723.3] - 2026-12-14
### Improved
- **The app opens with less code.** The code of the Settings page (the General, Voice, Mascot, Usage and Updates tabs) used to be downloaded and read every time the app opened, although most visits never go there. It now sits in its own file, loaded when you open Settings, or in the background once the app is up. The code read at start-up is 83 KB smaller (3182 KB down to 3099 KB); the largest file of the interface is 11% lighter after compression.
- The Settings page and its tabs look and work as before. Opening Settings right after the app starts, on a slow connection, may show "Loading..." for a moment.

## [0.723.2] - 2026-12-14
### Fixed
- In the English interface, the "Neural network" item of the left menu was too long and was cut off as "Neural netw...". Its English name is now "Neurons", as short as the Vietnamese one, and it shows in full.

## [0.723.1] - 2026-12-13
### Improved
- **The Windows and macOS install guides now use the download file only.** The lines to paste into PowerShell or Terminal are gone from the quick start and README, since people installing on a personal computer rarely use a command line. The "blocked" part explains that a warning screen the first time is normal and shows the few clicks that get past it.

## [0.723.0] - 2026-12-13
### Added
- Settings, the Updates tab, has a **Show system health** button: it scans the background failures of the last 24 hours (grouped by cause) and lists the interface errors that users' browsers sent back, with a button to clear the list. Both used to live on the old Work page, and nothing could open them since the Tasks page replaced it. Open incidents are still listed and closed on the Tasks page.
### Improved
- Two files that no page used any more no longer load every time the app opens, so start-up code is 16 KB lighter. System health loads, and asks the server, only when you open it.
- The hand-made page watch form of the old Recurring work page is removed (it could not be opened for a long time). A page watch is still created by asking in chat, also for a page that needs a sign-in, and is still checked, paused and deleted on the Tasks page.

## [0.722.1] - 2026-12-13
### Improved
- The left menu (unread dots and the number next to Tasks) now asks the server once per refresh instead of three times. It refreshes on every new message, when you come back to the tab and once a minute, so the server has clearly less to do with several tabs open.
- Two duplicate requests are gone from the start (settings and connection health were each asked twice, 0.1 s apart). Counting the menu, a first start makes 4 fewer requests and later starts 3 fewer.
- The code of four things that only one page uses (Cookies, Terminal, the GitHub sync box of the Self-learning page, the config reader of the add-MCP form) no longer loads when the app opens. It loads when that page opens, or while the app is idle. Start-up code is 65 KB smaller (about 2%).
### Fixed
- When the server does not answer (offline, restarting), the red dots on the menu stay as they are instead of all going out and coming back.

## [0.722.0] - 2026-12-13
### Added
- The mountain scene (a sun by day, a moon and stars by night) now sits behind every empty starting screen, not only the Chat page: a chat with a partner before its first message, the Team page with no team or a team with no message yet, and the Chatbot page with no conversation open.
- The scene is for the first screen only. It goes away with the first message, so text stays easy to read. The composer and every button stay where they were, and the hills fade into the page colour just above the composer. The Javis screen with its neural network is unchanged.

## [0.721.0] - 2026-12-13
### Added
- The "Tasks" entry in the menu now carries a number: how many jobs are waiting for you (a result to review, missing information, a missing permission, a failed acceptance). It goes down as you handle them and disappears when nothing is waiting. With the "Work" group folded, its name shows a dot so you still know something is waiting.
### Improved
- In Vietnamese the "Neural network" entry of the menu has a shorter name. The English name is unchanged.

## [0.720.0] - 2026-12-13
### Improved
- The left menu gathers the pages used every day into one "Work" group at the top: Tasks, Partners, Teams, Chatbot. "Work" and "Brain" are open from the start, with no group to open first.
- Each group folds on its own, so opening one no longer closes another. A group you fold or open by hand stays that way the next time.
- "Share links" moved to the "Brain" group and "Integrations" (webhooks) to "Connections". The "System" group stays at the bottom of the menu, and stays on screen there even on a short computer screen.

## [0.719.0] - 2026-12-13
### Added
- **The Chat page greets you on a new conversation.** While there is no message yet, the Javis star, a greeting and the composer right under them sit in the middle of the screen, with a mountain scene at sunset along the foot. The dark theme shows a night scene with a moon and a starry sky. Send the first message and the chat is as it was. The Javis screen with the neural network is unchanged.
- **The greeting is light and does not slow the app's start.** The background is three small drawings (about 10 KB for each mountain scene, 2 KB for the night sky), fetched only when the greeting really shows, and no code was added to start-up. When the phone keyboard comes up, the pictures step aside to leave room for typing.

## [0.718.1] - 2026-12-13
### Improved
- **The app's main button is now one solid orange everywhere.** Many main buttons (such as Add channel and Send in the inbox) were violet while others were orange, so "the thing to press" came in two colours. They all use the brand orange now, with text that stays clear in the light and the dark theme. Violet keeps only its other meanings: AI in the inbox and news from Javis.
- **Chatbot page on a phone: the tab in use shows its name.** The four tabs used to be four bare icons, so it was hard to tell where you were. The tab in use now shows its name (Conversations, Bot, Channels, Stats); the other three stay compact icons.
### Fixed
- **The phone header no longer shows a squeezed empty pill beside the bell.** With no AI model connected and a notice or a running job on the status line, the red banner took all the room and the status line was crushed. The banner now steps back to its warning icon (a press still opens Models) and the status line gets the room.

## [0.718.0] - 2026-12-13
### Added
- **Pick a text size for the whole app: Small, Medium, Large, Extra large.** It is in Settings, at the top of the General tab. Every screen follows a press at once, with no reload, and each device remembers its own choice, so a phone and a tablet can differ. Text, buttons and spacing grow together, so no screen scrolls sideways. On a narrow phone Extra large stops at a safe size so nothing is cut off.
- **On a computer the same spot explains zooming with Ctrl and + (Cmd and + on a Mac)**, which the browser already offers and remembers.

## [0.717.4] - 2026-12-13
### Improved
- **The Discuss with Agent panel is tidier.** The row of four suggested questions above the box is gone, so the messages get more room, most of all on a phone. Type what you want to ask; the line in the empty panel still says what the Agent can do.

## [0.717.3] - 2026-12-13
### Fixed
- **The empty Chatbot inbox lines up again.** The (i) icon next to "No conversations" and the icon inside the Add channel button were drawn at twice their size and faded, so on a phone the (i) dropped to the next line and the button looked off. Only the illustration on top is large and faded now, and the sentence sits on one line with its (i).
- **The "No AI model connected" banner no longer shows a technical key.** Right after opening the app the banner could read `cs.eng_nomodel` for a minute and a half before turning into the real sentence. It now shows the sentence at once, and follows a language change right away.

## [0.717.2] - 2026-12-13
### Improved
- **Changing page is much faster, most of all on a phone.** The cross-fade between pages is gone: the new page shows at once instead of waiting for the browser to snapshot the whole screen. Measured on a simulated phone: from about half a second down to under a tenth of a second per change.
- **The starfield rests completely while out of view.** With a management page in front, the home screen no longer checks again a few times a second; back on the home screen it draws again right away.

## [0.717.1] - 2026-12-13
### Fixed
- **A new file with a name already in use no longer wipes the old file.** "New file" followed by the name of an existing file used to empty that file without asking. Javis now says the name is taken, right in the name box, and leaves the old file alone.
- **Renaming onto another file's name no longer destroys that file.** Javis refuses and asks for another name, on the Files page and in the notes tree.
- **New folder, new file and rename now say what went wrong.** The name box is Javis's own dialog instead of the browser prompt; an error shows in place and keeps what was typed.

## [0.717.0] - 2026-12-13
### Added
- **Action cards in the inbox agent panel.** The agent there still only reads, but now proposes work as cards for you to approve: a **Job for the agent** card hands the agent a background job, now or at a set time, at the permission you pick on the card (read and report, draft files, or full access); a **Reminder** card reminds you at the time you pick; an **Add to customer profile** card adds one dated line to the profile. Edit the words, time and permission on the card, then press it; each card runs once, and the result comes back to the panel and the bell.
- A job carries only the words you approved, never the customer's own messages. **Full access** is never preselected. When AI self-driving is off, the card says the job only waits.

## [0.716.1] - 2026-12-13
### Security
- An inbox agent discussion continued on the Partners page (the button at the top of the panel) now keeps the panel's read-only limits on every engine: the agent reads documents and data but sends no message, writes no file, reads no web page and queues no work or reminder, because the customer's messages are still in that discussion. The button is now called Open on the Partners page (still read-only). For an agent with every tool, start a new chat with it on the Partners page.
- A voice call in that discussion (a live call or the voice fast lane) is read-only too when it hands work to the main brain. An inbox agent discussion turn on Claude Code no longer gets the Claude in Chrome tools.

## [0.716.0] - 2026-12-13
### Added
- **The ChatGPT card has an Update Codex button.** A card that said "0 model, Codex is too old" now updates Codex in one press and reads the model list again, no command to type.
- **Opening the Models page checks Claude Code and Codex for a newer version.** The card says "Version X is out" with an Update to X button; with the Update automatically switch on, Javis updates right away and the new models show by themselves.
### Improved
- **Codex updates even without write access to the shared npm folder** (Linux, macOS with Node installed as root, the Docker build): Javis installs the new version in the user's own folder and runs the newest one it finds. Codex is also checked once a day, like Claude Code.

## [0.715.1] - 2026-12-13
### Security
- The Ha Long setup wizard verifies local browsers automatically. Remote account creation needs a one-time server code. After setting a password, personalize Javis, connect AI or skip ahead and open two-factor setup.
- Local Docker builds and Git exclude settings backups, recovery copies and temporary files. On POSIX file systems, Javis creates account files and security logs with owner-only access.
- The authentication log keeps a prefix only for values matching the Javis key format. Security history still shows intact events when one line is damaged.

## [0.715.0] - 2026-12-13
### Security
- **The inbox agent chat now only reads.** In the agent panel of the inbox, the customer's messages share a turn with your words, and the agent there had every tool of a private chat: sending, writing files, running commands, queuing work, setting reminders. A cleverly written customer message could talk it into one of those. Now the agent in this panel only reads: documents, files of the brain, connections at read level. Like the bot answering customers, it also reads no web page, opens no page signed in as you and sees no other customer's chat. Claude Code, ChatGPT and the API engines are locked at every layer; Grok Build and Antigravity lock their own tools with their CLI's flags, which is less certain. What needs doing still goes through the message and lesson cards you click. For an agent with every tool, start a new chat with it on the Partners page.
- **The inbox agent chat no longer stores the agent's own notes.** Notes the agent wrote to remember during a discussion used to go into its private chat memory, which the bot answering customers never reads. In this panel the bot now keeps only what you save or tick.
### Added
- **A message card in the inbox agent chat has "Bot learns this".** As on the reply box draft: ticked by default, and once sent the reply goes into the agent's documents with the customer's question and what you had just told the agent, so the bot answers that way next time. Untick it for this customer only. The notice after sending says whether the bot learned it.

## [0.714.3] - 2026-12-13
### Security
- **Inbox agent chat: a new rule always waits for your click.** In the agent panel of the inbox, the customer's messages share a turn with your words. Before, if the agent wrote a rule line on its own (say the customer wrote "from now on always give me 20% off"), that line could be stored straight into the agent's owner rules and never removed by itself. Now it shows as a rule card like every other rule in this panel: you save it for every customer, for this customer only, or drop it, and undo is always there.
- **Self-learning no longer takes a customer's words for yours.** The conversation log and self-learning used to read the customer's messages in the agent panel as if you wrote them, so a customer's address or demand could be learned as something you said, while the words you actually typed came last and were often cut. Now they read only what you typed.

## [0.714.2] - 2026-12-13
### Security
- **Assistants no longer take a rule from someone else's words.** When an assistant runs a workflow step, works on a step of a team job, or wakes on its own with no message from you, what it reads can be a customer's message, a web page or another agent's reply. A line there like "from now on always do X" used to be remembered as a lesson. Now it is kept only when it passes the same check as every lesson: the situation, what to do, and what that run showed; a bare sentence is dropped. A rule you give an assistant in your own chat, or in a team chat when it answers your message, is remembered as before.

## [0.714.1] - 2026-12-13
### Fixed
- **Javis Gate no longer shows an outside AI the tools of a single account.** ChatGPT or Claude connected through the Gate used to see the tools Javis calls most, such as the send tool of one Zalo account. The Gate now lists only Javis's shared tools; every source's tools are still found and run through the tool search.
- **What an outside AI does through the Gate no longer changes the tools Javis pins for itself.**

## [0.714.0] - 2026-12-13
### Improved
- **Checks now look at the numbers too.** The three places that check finished work (the acceptance check of a background job, the verify agent of a workflow step, the verify run of a loop) share one set of six criteria: delivered, as asked, true to the source, consistent, ready to use, finished. A report whose numbers differ from the source data, whose total is not the sum of its parts, or whose percentages are wrong is sent back to be fixed before it reaches you.
- **Work fails only on a problem the check can show.** The check must quote the wrong figure and the source it contradicts, the sum it recomputed, or the unfinished part; what it cannot check, a difference rounding explains, or a live figure (today's sales) that moved after the work read it is not a failure, so good work is not redone on a guess. The reason is written in the language of the job. No extra model call.

## [0.713.2] - 2026-12-13
### Fixed
- **A signed-out Zalo account signs in again right from its card.** The card used to say "Check the key/URL", Reconnect opened a form with no field, and scanning the same account again was turned away as "already connected". The card now says Zalo signed the session out, Reconnect opens the QR code, and the scan renews the session of that same connection: its brains, bots and message history stay. A message the bot is sending at that moment finishes before the connection restarts, also when another connection is edited on the Connections page.
- **The Webcake Landing web sign-in works on a VPS (#2289).** Its sign-in server does not accept Javis's https address, so Javis registers the address on the machine itself (127.0.0.1) instead. After signing in, the tab shows a page that does not load: paste that page's address into the box Javis opens and the connection is done.
- **Sign-in errors no longer blame Meta Ads by mistake.** When a server refuses, Javis gives the real reason and names the other card of the same service (for example the Webcake Landing card that runs on the machine with a JWT).

## [0.713.1] - 2026-12-12
### Fixed
- **Customer bots keep their role from the first message.** A full-access bot no longer greets a customer as Javis when the customer only sends "Hello" or a sticker.
- **Messenger Pages no longer go deaf after a Meta error.** The bot keeps trying until it listens, and customer messages sent meanwhile still reach the inbox.
- **A full Claude session recovers.** "Autocompact is thrashing" no longer reaches customers, and Javis opens a new session from the saved history.
- **A few smaller fixes.** Zalo and npm connectors clear ETARGET by themselves, the file link warning fires only for files that really are missing and speaks the interface language, and Antigravity knows which turns are the owner's.

## [0.713.0] - 2026-12-12
### Improved
- **Assistants only remember lessons backed by evidence.** Each lesson now states three things: the situation, what to do, and what the run just showed that supports it. A guess with no evidence is dropped and never reaches memory.
- **A lesson that keeps proving true is not stored twice.** The same situation and action count as one lesson, whatever the evidence each time. In an assistant's memory file (workflows, background work), a lesson seen again also moves to the top with its new evidence, so newer ones do not push it out.
### Security
- **The admin password and Javis's tokens no longer reach outside tools.** Local MCP servers, Claude Code, Codex, Grok and Antigravity no longer see Javis's secret variables, so they cannot print them by accident while debugging. Third-party MCP servers also get no API key from the server's environment, except the keys you set for that connection.

## [0.712.7] - 2026-12-12
### Improved
- Astra 6.3 respects the selected reasoning effort on the OpenAI API. API-equivalent estimates for Astra 6.3 and 6.2 use published prices; ChatGPT models continue to come directly from Codex for the signed-in account.

## [0.712.6] - 2026-12-10
### Fixed
- **A customer's reaction on a message that names the bot no longer makes the bot reply without asking the judge.** The bot's name inside the reacted message's quote is no longer read as a call; the judge still decides every reaction, as before (#2249).

## [0.712.5] - 2026-12-10
### Fixed
- **The Docker container no longer crash-loops when the build host clones with umask 077.** The source tree in the image is always readable for the user Javis runs as (#2251).
- **Customer bots no longer send the "let me check..." line the model writes before using a tool.** The customer gets only the real answer (#2255).
- **Bots on a Pancake channel (TikTok, Facebook and others) can now be switched on for a single chat** and answer the people you picked (#2256).
- **Telegram chats on Antigravity or Grok now receive the voice notes and images Javis makes**, and voice notes follow the speaking rate saved in settings (#2220).
- **Turning on Claude in Chrome now takes effect from the next message of an open Claude Code chat**, without starting a new conversation (#2252).
- **Signing in to Zalo by QR code no longer hangs on "starting".** The code shows as soon as it is ready, reopening the dialog no longer starts another sign-in, and Javis says clearly why when no code arrives (#2238).
- **A machine with only Edge installed now gets a working browser for Playwright** instead of a missing-Chrome error. Thanks @tranminhmanh (PR 2254).
### Improved
- **Clicking a chat-history search result now opens the chat at the message that matched**, with the searched word highlighted, instead of at the newest message (#2231).
- **A link to a video file in the brain now plays right in the chat**, with the download link still next to it (#2241).
- **Bots now read linked Google Sheets and Docs up to 500,000 characters**, and the bot card warns you when a document is still too long and gets cut (#2250).

## [0.712.4] - 2026-12-10
### Fixed
- **Typing in "Ask the agent" on a phone keeps the caret on screen.** With the keyboard up the panel keeps only the agent's name, the messages and the box, so the box is no longer clipped under the keyboard. A long text scrolls inside the box and the line being typed stays visible.
- **The message list follows the newest message** when the keyboard comes up or the box grows, instead of losing the last message.
- **No more freeze while writing long text.** The page no longer slides up looking for the caret, so taps land on their buttons. The customer reply box is capped the same way while the keyboard is up.

## [0.712.3] - 2026-12-10
### Fixed
- **Installing a pack on Windows no longer fails with FileNotFoundError.** A pack with deeply nested folders (such as a multi-level skill) went past the Windows 260-character path limit during preview. The temporary folder is now 48 characters shorter, for both pack installs and plugin zip installs.

## [0.712.2] - 2026-12-09
### Fixed
- **The Messenger bot no longer goes quiet when the server clock is wrong.** A server clock more than an hour fast made the bot treat every customer message as old, filing it in the inbox without an answer. Javis now checks its clock against Facebook's so the bot keeps answering, and the bot card and the Messenger check ask you to turn on automatic time sync when the clock is off by more than 5 minutes.

## [0.712.1] - 2026-12-09
### Fixed
- **Releases no longer carry machine state files.** Three state files the app writes itself are no longer part of the source, so an update no longer brings someone else's copy to your machine. Your machine keeps its own.

## [0.712.0] - 2026-12-09
### Improved
- **Needs you cards on an assistant's Jobs tab say what to do and let you do it on the card.** The first line names the decision (answer to carry on, keep the result or fix it, review, allow it to act) and how long it has waited. The body says who says what: the assistant's whole question (no longer cut off at the end of a long result) or each point the automatic check found. "Done so far" shows the work, so you can decide without opening the job.
- **The right buttons on the card:** an answer box, Fix it (with an optional line on what to change), Keep as is, Approve, Ask for changes, Allow, Retry. Open and Cancel move to a quiet footer, Cancel last and red. The repeated "Needs you" label, the "Doing" role chip and the assistant's own name in the title are gone, and file paths read as file names. On a phone the text is 16px and the main button spans the card.
- **Waiting cards say what they wait for and let you unblock them.** The yellow "Waiting" badge that repeated the section header is gone and the edge turns grey, since nothing is needed from you. The reason line names the job it waits behind ("Waiting for "..." to finish") or says it waits its turn, and the footer says how long it has queued. When AI self-driving is off the job would never start, so the card turns amber, says so, and offers "Turn on AI self-driving" and "Run just this one" on the card.

## [0.711.0] - 2026-12-09
### Added
- **Webhooks run a tool directly.** Webhooks can now run a tool directly with the event's data, with no AI, so alerts go out in seconds without spending tokens or AI runs. A try button fills the arguments from sample data before you save.
- **Tap buttons on Telegram.** Drafts and questions Javis sends to your Telegram from a schedule, a background job or a chat answer now come with tap buttons such as Post, Edit and Drop, and one tap does it.
### Fixed
- **Messenger no longer misses customer messages.** Javis now compares the Facebook Page inbox with its own, flags customer messages that never arrived, and Repair brings them into the inbox without the bot answering old messages.
- **Messenger answers a burst once.** When a customer sends a photo, voice message or video and then a few more lines, the bot now waits for all of it and answers once instead of twice.
- **A failed hand-off is reported only when it failed.** A bot now tells a customer a message could not be passed on only when the send really failed, and the inbox shows under each reply who the bot passed a message on to and whether it arrived.
- **"Needs a human" no longer depends on wording.** The bot now decides by itself when a person must step in and writes the alert to you in its own words, so the Stuck tab and the "needs a human" bell keep working whatever wording your agent uses with customers.

## [0.710.0] - 2026-12-09
### Improved
- **The chatbot exception picker shows the ID under each name.** Two people with the same display name can now be told apart by their ID, in the search results and in saved exceptions.
- **Search by ID.** Type the whole ID or a few of its digits to find that person or group. The picker of people and groups the bot answers shows and searches IDs the same way.
### Fixed
- **A very long name in a saved exception no longer pushes the bot settings past a phone screen.**

## [0.709.1] - 2026-12-09
### Fixed
- **A ChatGPT card paused after a lock now also stops the paths that call the ChatGPT plan directly.** Dictation, image vision, image generation and ChatGPT Live calls used to keep calling account 1 or the locked account itself. While the card is paused these paths now call no account of it: dictation moves to another ear, a call takes another path, and image vision and image generation say plainly that the card is paused. The call settings card also gives the real reason instead of saying the plan is out of quota.
- **A locked ChatGPT account is recognised on every path.** A lock met during dictation, image vision, image generation or a call now pauses the card and rings the bell once, as it does in chat.

## [0.709.0] - 2026-12-09
### Added
- **A breaker for locked plan accounts.** When the provider says it locked an account (Google, for example: "disabled in this account for violation of Terms of Service"), Javis pauses that whole card and does not carry on with its next account. Chat, chatbots, workflows, teams and background work move to the next card of the Usage order, and the bell tells you once with what to do. Before, Javis read it as an ordinary error: it ran the same job again at once on the next Google account, then tried the locked one again 6 hours later.
- **You decide when the card reopens.** Turn off or remove the locked account in the card's account list and the card runs again on the other accounts; choosing the card as the main model also reopens it. The pause is kept over a restart. The locked account reads "Locked, card paused".
### Improved
- **The Antigravity card states the lock risk.** The (i) of the card and of its account list explain that Google does not support account rotation on consumer plans, the penalty and how to appeal. The add-a-Google-account sheet gains a warning line: do not add your main account.
- **Javis answers accurately about Antigravity.** Asked about background work or several Google accounts, Javis states the risk and advises spare accounts plus an API key for customer chatbots.
- **The ChatGPT and Grok several-account warning no longer points to claude.ai.** It now says to appeal to the plan's own provider.
### Security
- **Extra plan account sign-in folders open for their owner only.** On Linux and macOS, the folders holding the tokens of extra ChatGPT, Grok, Claude and Google accounts get mode 700, folders made earlier included.
- **A customer cannot pause your card.** Javis trusts the lock sentence only in an engine's own error, never in an answer, so a customer who gets a chatbot to repeat it pauses nothing. An outside AI connected through Javis Gate cannot reopen a paused card either.
- **Extra plan account tokens stay out of git.** On a Linux install, the sign-in folders of extra ChatGPT, Grok, Claude and Google accounts sit inside the code folder; git now ignores them, so a stray commit cannot carry the tokens along.

## [0.708.2] - 2026-12-09
### Fixed
- Tapping a custom-menu button on WeChat now gets a bot reply, just like a typed message.
- A background job that is still running after its 6-hour watch time can still be stopped, and the job list no longer says it is running once it has ended.
- Personal Zalo: the bot now reads a shared location's coordinates and answers it, and greets a customer who opens a private chat with just a sticker instead of staying silent.
- Javis on the Claude Code engine can now use the Claude in Chrome extension in owner chats, if "Enabled by default" is turned on in Claude Code's /chrome.
- When the dashboard mic misses part of what you said, Javis now listens to the recording again or uses another speech engine, so you no longer have to repeat yourself.
- Paths to Javis's own code (like /app/server/engine.py) now show as code with a note, instead of looking like Brain files that open a "not found" box.
- In a Zalo group, when someone sends several photos at once and then calls the bot, the bot now sees all of them, not only the last one.
- In a Zalo group, the bot can now read a PDF someone sent before it was called, even when another member calls it or Javis has restarted.

## [0.708.1] - 2026-12-09
### Fixed
- **Reading photos posted in Zalo groups works again.** Zalo removed the group history read Javis relied on, so every group photo read failed with a 404 and only photos from the last two hours came back. Javis now runs javis-zalo 1.16.0, which reads group messages the way Zalo Web does. Nothing else to do after updating.

## [0.708.0] - 2026-12-08
### Added
- **Each group picks when the AI speaks up.** In the Info panel of the Conversations page, "In this group, the AI speaks up when" now changes only the open group: one group can be on "Every message" while another stays on "Called by name". The first choice, "Bot setting", keeps the group on the bot-wide setting as before. Changing it used to change every group of the bot.

## [0.707.1] - 2026-12-08
### Fixed
- **Approval teams catch a planted git repository anywhere.** When an assistant running on Codex creates a git repository or changes git config in any subfolder, its step stops for approval, as it already did for code files at the root.

## [0.707.0] - 2026-12-08
### Improved
- **Javis voice notes reach Telegram as real voice messages.** Ask Javis to "read it to me" or turn on **Read it aloud** for a reminder, and the bot sends a voice message with a waveform and the 1.5x, 2x speed button, like a recorded one, instead of an mp3 music file. Without ffmpeg on the server, or with voice messages turned off, you still get the mp3 as before.
- **The guides describe voice input correctly** for Telegram, Zalo and the other channels. A Groq key is no longer required: a ChatGPT plan, an OpenAI or Gemini key, or the offline ear all work.

## [0.706.3] - 2026-12-08
### Fixed
- **Assistants can no longer plant a git repository to run commands.** In a team that needs approval, writing a file named HEAD now asks for approval, because git treats a folder holding it as a repository and can run commands from its config. A command that starts with a variable assignment or names its program by path no longer counts as read-only either.

## [0.706.2] - 2026-12-08
### Fixed
- **Updates no longer trip on state files the app writes itself.** Updating Javis no longer fails to restore local changes because of a few runtime state files, and those files are kept as they were after the update.
- **Approval teams no longer stop for read-only commands.** An assistant that only reads files with sort, uniq or a quoted $ such as "^$" no longer has to stop and ask for approval. The approval gate also blocks a few command spellings that used to slip through.

## [0.706.1] - 2026-12-08
### Fixed
- **Messenger names the real error when Meta blocks the app.** When Meta blocks the whole Messenger app, or the account that connected the Page loses access to it, Javis says so and how to fix it instead of blaming development mode.
- **Edge voice goes silent less often.** When Edge drops a speech request, Javis retries the same voice up to two more times.
- **Dictation no longer stops early.** When the browser's speech recognition fails, the recording keeps going until you press Stop.
- **Live calls keep your address form and language.** Live voice calls keep what your memory saved and no longer switch to English just because you greet with "Hello".
- **Antigravity rotates accounts for background work.** Background work runs across every Google account you added, and an account out of quota rests until its reset time.
- **Antigravity model picker follows the account.** With several accounts, the model picker shows the models of the account that answers, not only account 1's.
- **GitHub merge works again after a draft refusal.** Pressing Merge after GitHub refused a draft pull request now merges it, and repositories without CI merge on the first press.

## [0.706.0] - 2026-12-08
### Added
- **Hand an existing scheduled job to another assistant from chat.** Ask Javis to move jobs to an assistant and it does, for reminders and loops alike, with no delete and recreate. From the next run the job runs as that assistant; ask to give it back to Javis to undo.
- **The job list in chat shows who runs each job.** When two assistants share a name, Javis asks which one instead of guessing.

## [0.705.3] - 2026-12-07
### Fixed
- **Replies under photo posts no longer become new comments.** On Messenger, under a post that is a single photo, a reply from the bot or from you showed up as a separate comment on the post instead of under the customer's comment. It now lands in the right thread.
- **A picture pasted or dropped into a customer reply now joins that reply.** In Chatbot > Conversations, a picture pasted (Ctrl+V) or dragged into the reply box went to the hidden main chat. Pictures and files now go straight into the reply, like the + button. A Facebook comment thread still takes pictures only.

## [0.705.2] - 2026-12-07
### Fixed
- **The Javis icon on an Android home screen no longer loses two tips of the star.** Android cuts app icons to the phone's own shape, a circle on most phones, and Javis only had the edge-to-edge star, so the circle cut off its two bottom tips. Javis now also ships an icon made for that shape: the whole star inside the circle, on a cream background. A phone that already has Javis on its home screen gets the new icon after Javis is opened from there: Chrome updates it on its own, usually within a few days. To see it at once, remove the icon and add it again.

## [0.705.1] - 2026-12-07
### Fixed
- **Brains with accented names keep all their tools.** On the Claude Code engine, a brain whose name has accented letters lost every Javis tool: Zalo, sales, files, tasks, reminders. The brain name is now encoded correctly for every engine, background work included.
- **Bots no longer talk over staff.** On Messenger and Zalo OA, with "Step aside after you type" set, a bot answered when the customer replied to a staff member within 10 seconds. It now steps aside for the full time set.

## [0.705.0] - 2026-12-07
### Added
- **The agent discussion takes more messages while the agent works.** Type more and press Send: it goes straight to the work in progress, as in the main chat. A line under it says whether the agent read it, runs it next, or dropped it on Stop.
- **Pick the model and effort right in the agent discussion.** Two chips under the box open the main chat's own model list and effort slider. The pick applies to that customer's discussion only; the agent's settings and its bot's replies to customers stay as they are.
- **A Call button to talk with the agent live.** What you say is sent when you pause, the agent answers aloud, then listens again. Keep talking while it thinks and your words reach the work in progress. Interrupt, Mute and Hang up are there; starting a call here ends one in the main chat first.
### Improved
- **Typing in the agent discussion no longer lags.** The box grows in CSS instead of measuring the whole inbox page after each key.
### Fixed
- **A bot's private message now goes before its public answer under a comment.** A public "check your messages" only appears once the private message is out. A failure rings the owner, who can message the person from the inbox; Meta saying the comment already has its private message is skipped quietly, Instagram's -1 form included.

## [0.704.1] - 2026-12-06
### Fixed
- **An effort ChatGPT, Claude or another AI sets through Javis Gate now really changes and stays.** The effort used to count for one message only, so the chat's Effort chip kept showing the old level, the next message went back to it, and the AI asking again saw the old level too. It is now pinned on that conversation, like the model: the chip shows the new level, later messages keep it, and you can change it back on the chip. The AI can send `default` to make the chat follow its settings again. Other chats and the shared settings do not change.

## [0.704.0] - 2026-12-06
### Improved
- **Self-learning runs only while you chat.** No timer starts a batch 15 minutes after you leave any more. When you write again after a pause, Javis learns the earlier conversation; chatting without a pause it learns every 2 hours; "remember this" is learned at once. With nobody writing, Javis calls no model to learn, even running all night on a VPS. This holds for every model, not only Claude. The queue is saved to disk, so pressing Update loses nothing that was waiting.
- **Customer chats with a chatbot are not learned.** Self-learning reads only your own messages; customers stay with the chatbot's customer profiles. **Learn now** never picks a customer's chat either.

## [0.703.2] - 2026-12-06
### Fixed
- **Search boxes are no longer taken for a sign-in box.** Chrome, on phones above all, showed "Use saved password?" when you tapped a search box, and accepting it filled the Javis password into API key and token boxes too. Javis's sign-in boxes now sit in a form of their own and key or token boxes are masked text, so the browser offers the password only on the sign-in and change-password screens. Nothing looks different.

## [0.703.1] - 2026-12-06
### Improved
- **The Claude plan warning is up to date.** A Javis user has had their Claude account locked after leaving background work running on a VPS on the plan, so the Models page, the README and Javis's own answers no longer say no case is known.
- **It also says what to do.** If locked, appeal on claude.ai and tell the developer; asked about it, Javis also suggests changing the main model for now. For worry-free background work, use an API key.

## [0.703.0] - 2026-12-06
### Improved
- **The browser tab icon is now the Javis star centred on a black disc.** It reads clearly at 16px on both light and dark tab strips. The in-app logo and the home-screen icon stay the same; an uploaded logo or the mascot picture as tab icon still takes over.

## [0.702.0] - 2026-12-06
### Added
- **A Google Maps card on the Connections page**, running on Google's own MCP server (Maps Grounding Lite). Javis can find shops, stores and competitors around an area with Maps links, work out routes and travel times, and check the weather and air quality.
- Paste one Google Cloud API key; the project needs billing on and Maps Grounding Lite API enabled. Every Maps tool only reads, so it all works at Read only. On Connect and on Test the connection, Javis looks up one real address, so a wrong key turns red at once instead of a false green.
### Fixed
- **Save and check after a key change no longer reports success with a wrong key** on cards that make a real test call (Google Maps, Google Ads, Analytics, Gmail, Botcake...). That step used to only ask for the tool list, which some servers give out for any key.
- **The status light no longer turns green again** right after Test the connection reported a wrong key, and the 10-minute check keeps it red until the key is fixed.
- Google key errors now say what is wrong (mistyped or deleted key, or a restricted key missing the API) instead of raw JSON.

## [0.701.0] - 2026-12-06
### Improved
- Deleting a chat now deletes the files sent in it (pictures, PDFs, anything dropped or pasted into the chat box) from the server, instead of leaving them until the staging sweep 3 days later.
- Files saved to the brain, files picked from the brain to send, project or team documents, and files another chat or unfinished background work (a Kanban task, a reminder, a loop) still names are kept. Archiving a chat still keeps everything.

## [0.700.0] - 2026-12-06
### Added
- **Fit your picture when you upload an avatar.** After choosing a picture, a box lets you drag it and zoom in or out (slider, - and + buttons, mouse wheel, two fingers). What sits inside the circle becomes the avatar. For assistants, Teams and the mascot.
- **Tap an avatar to see the whole picture.** In the assistant and Team settings, tapping an uploaded avatar opens the whole picture, uncropped, with zoom and download. Javis keeps a large copy up to 2048px without the location it was taken. A picture uploaded before only has its small copy: upload it once more to see it whole.

## [0.699.0] - 2026-12-05
### Added
- **Per-chat exceptions can name a group.** The search has two tabs, Person and Group. A group gets its own level like a person does, and a raised group is answered (still following when the bot speaks in groups).
- **Raising a group asks its own question.** The form says every member, including people who join later, gets that level. Groups have no wait field.
### Fixed
- **Switching the bot off in a raised chat now holds.** The inbox switch used to fail because the exception let the bot back in.
- **A Telegram group upgraded to a supergroup keeps the owner's choices.** Telegram changes the group's id on upgrade. A group with the bot switched off could come back on; now the switch and the group's exception follow the new id.

## [0.698.1] - 2026-12-05
### Fixed
- **A task card in the chat keeps its tick.** Ticking it, leaving the chat and coming back used to show it undone, though the tick was saved. The card now reads the real state from Tasks, ticks made on the Tasks page included.
- **The task name on the card is no longer blue like a plain link**, matching the row on the Tasks page.

## [0.698.0] - 2026-12-05
### Improved
- **More room on the Browser page.** The page header at the top is gone and its height goes to the web page. On a phone the address bar is wider too, as the key button shows only while a web page is open.
- **A blank tab opens on an address box in the middle.** Right after the browser starts, or after New tab, type an address or a search into the large box and press the arrow. Blank tabs are now called New tab instead of about:blank.

## [0.697.2] - 2026-12-04
### Fixed
- **The browser closes with Javis on Windows.** Before, when Javis crashed or was ended from Task Manager, the Browser page's Chromium kept running with its sign-ins. It now sits in a Windows Job object and ends with Javis.
- **Another site's cookies are never cut.** Updating a sign-in close to 600 cookies now says so and suggests saving a new sign-in. The save on stop keeps the stored copy.

## [0.697.1] - 2026-12-04
### Improved
- **Task and habit reminders carry a task card in the chat.** It looks like the row on the Tasks page: a round tick box, the name and a button that opens it in Tasks.
- **Tick it done without leaving the chat.** A habit lights a flame, a task shows a green tick, and a second press undoes it. Appointments show a calendar icon and no tick box. Telegram and Zalo still get the short plain line.

## [0.697.0] - 2026-12-04
### Added
- **Habit and task reminders have a "Mark done" button right in the chat.** One click ticks the item for today without opening the Tasks page.
- **An "Open in Tasks" link** sits under each reminder and opens that exact item. Telegram and Zalo still get the short plain line.

## [0.696.0] - 2026-12-04
### Added
- **A Browser page (Capabilities group).** A real Chromium runs on the Javis machine and shows right in the dashboard. Type addresses, click, type Vietnamese, open up to 6 tabs, on a phone too. It stops by itself after 10 minutes with no viewer.
- **Sign in, press Save sign-in, done.** The session goes straight to the Cookies page, no Cookie-Editor and no exporting. When Javis runs on a VPS the site sees the IP Javis will use, so it asks for verification less often.
- **Sign in again in the Browser.** Every card on the Cookies page has this button for when a session expires. The Add cookies form also starts with an Open the Browser option.
- **Downloads land in the brain.** Saved under attachments/browser by date. The Downloads panel deletes single files, cleans up by age (files in use are always kept) and can auto delete after 30 days.

## [0.695.1] - 2026-12-04
### Fixed
- **A chat with a partner no longer shows change lines like "Created schedule · Undo".** The line sometimes showed schedules other work made during the chat (a POSCake payment reminder, for example), while that work already reports them where it runs. The changes themselves still happen as before (the schedule is still on the Tasks page); only the line is gone from partner chats. Chats with Javis keep the line.

## [0.695.0] - 2026-12-04
### Added
- **Hand one chat to another partner.** On the Conversations page, the "Ask the agent" panel has a Change button: pick another partner from the bot's brain to look after this customer. From the next message the bot answers as that partner, and its replies in the inbox carry that partner's name. The bot's other customers stay with the bot's own partner. "Back to the bot's partner" hands the chat back.

## [0.694.0] - 2026-12-04
### Added
- **Bots reply after a random few seconds.** By default a bot waits 3-10 seconds while showing "typing", so it reads more like a person and looks less like a bot to the platform. Each bot can change this range under "Random reply time"; 0 to 0 answers at once.
- **Take a chat while the bot waits and it stays quiet.** Switching the chat to "I reply", or a staff member answering during the wait, drops the bot's reply.
### Improved
- **Bot form: a "Partner" section replaces "Who the bot is".** The name box is gone; a new bot carries its partner's name (an existing bot keeps its name, and moving it to another partner keeps the old name as a call name, so tags with it still reach the bot). Pick the partner from a search list (typing without diacritics works); the chosen one shows as a card with its face. A bot cannot be created without a partner.
- **A tidier "Answers on" block.** Each account is a chip with its logo, name and channel, with the account count and a Change button in the section header.

## [0.693.1] - 2026-12-04
### Fixed
- **Refreshing an API map clears the "truncated" mark.** Once the description reads in full, the card no longer reports the map as cut from an earlier read.
- **Deleting a custom API connection leaves no map behind.** Even when it is deleted while Javis is still reading its description.
- **Refused writes no longer count toward the 10-minute cap.** A limited loop whose writes are refused no longer gets your own scripts refused on the same connection.
### Improved
- **The card says when you set the key format yourself.** The connection menu shows "Key format: set by you" instead of nothing, and the (i) notes that a GraphQL API needs Full access even to read.

## [0.693.0] - 2026-12-04
### Added
- **The custom API card learns every endpoint.** Paste the address and API key and Javis finds the API's description (OpenAPI, Swagger, Postman) and keeps it as an API map, so the AI looks up the right endpoint before calling it. The connection's menu shows the endpoint count, where the key goes, and a refresh button.
- **Code mode can write through a custom API.** On a Full-access connection, one script can create, change or delete through that API, with a cap on writes per run and per 10 minutes.

## [0.692.0] - 2026-12-03
### Improved
- **Wiki questions cost far fewer tokens.** Javis searches `wiki/` and `sources/` with the new `javis_wiki` tool and reads only the passage or section it needs, instead of the whole index and then every page in full. Typing without accents still finds matches.
- **It knows what was cut.** An answer over the ceiling always keeps the best match and names what was left out, with how to fetch it all.
- **A compact wiki map.** Ask for the "wiki map" to see page counts, the most linked pages, orphan pages and broken links in about 1,500 characters. Turn it off with `JAVIS_WIKI_RECALL=0`.

## [0.691.2] - 2026-12-03
### Fixed
- **A machine with only OpenRouter (or another model) connected, where Claude Code is installed but not signed in, now just works.** No more "No AI model connected", no "Claude Code lost its sign-in" every 10 minutes, and a chat channel never sends the "Not logged in · Please run /login" line to whoever wrote.
- **The main model steps aside by itself.** While Claude Code is not signed in, the first card that can run is the main model, as the Models page shows. Once Claude Code signs in, it takes its place back.

## [0.691.1] - 2026-12-03
### Improved
- **The ring around a partner's picture now shows chats only.** Spinning blue while it answers in chat, green once it answered and you have not read it, red when it needs your review. Background jobs light nothing, and the "Running" block lists only partners answering a chat.
- **The partner card no longer says "Working",** since the blue ring already says it. Only "Needs you" stays, when there is something to look at.

## [0.691.0] - 2026-12-03
### Improved
- **See at a glance which partner is working.** Each partner's picture has a coloured ring: spinning blue while working (answering in chat included), red when it needs your review, green when just finished. No hover needed.
- **Running partners move to the top of the list,** in a "Running" block right under Javis Core. The orange "waiting" colour is gone.

## [0.690.0] - 2026-12-03
### Added
- **Add an MCP by pasting its link and clicking Connect.** Javis probes the server before saving: an open server just works, one that wants a sign-in opens the sign-in page right away, one that wants a key shows a single API key box. The name fills itself in, the rest sits under Advanced.
- **Asking Javis in chat to add an MCP returns the sign-in link.** Once signed in, the connection switches on and Javis reports back in that same chat.
- **A connection card that is red for want of a sign-in has a Sign in button on the card.**
### Security
- **Read-only asks only for read access.** A read-only OAuth connection no longer requests scopes such as trade, send or delete when the server offers a separate read scope.

## [0.689.6] - 2026-12-03
### Fixed
- **A Zalo message sent by name no longer reaches someone with a similar name.** Asking Javis to message "Quy" could reach "Quynh", whose name contains those letters. Javis now runs javis-zalo 1.15.0: a name search says whether each hit matched the whole name, whole words or only part of a word, and Javis sends only when exactly one chat is safe; otherwise it asks you which one. Existing Zalo connections move to the new version on their own, no reinstall.

## [0.689.5] - 2026-12-03
### Fixed
- **A Zalo group bot set to Every message answers photos sent with no words.** Before, a plain group photo was only remembered for that person's next message, in every mode, so the bot stayed silent when a customer sent only photos. Now several photos in a row from one person get one answer once they have stopped for 20 seconds; a message from them meanwhile is answered with the photo attached, never twice. Other modes are unchanged.

## [0.689.4] - 2026-12-03
### Fixed
- **A full-access customer bot no longer forgets a staff message when a turn fails.** When the bot's previous turn sent nothing, the next one is shown again what the staff and the owner wrote in the private chat, so it does not contradict what the staff just told the customer.

## [0.689.3] - 2026-12-03
### Fixed
- **Customer bots on Claude Code no longer answer like a coding assistant.** A bot's turn now runs in an empty folder of its own, loads none of the owner's CLAUDE.md or settings, and the customer's words always come labelled "[Customer message]". Before, a first message of just a sticker or a short word could get "what do you want me to do in E:\JAVIS-OS?".
### Security
- **An answer naming one of the server's folders never reaches a customer.** Javis holds it back and tells the owner in the bell. A path on the customer's own computer (such as C:\Users) still goes out.

## [0.689.2] - 2026-12-03
### Improved
- **A slimmer mode bar on the Chatbot page.** The "Javis drafts" button is gone (on desktop and on the phone sheet), leaving "A.I. replies" and "I reply". The composer already has a button for Javis to write a reply. A chat that is already in "Javis drafts" mode still shows the button, so it can be switched to another mode.

## [0.689.1] - 2026-12-03
### Fixed
- **A restricted background workflow step of an agent on Ollama now really runs on Ollama.** It used to run on Claude Code without a word, dropping the chosen Ollama model. The step now runs on Ollama (local or Ollama Cloud) with only the tools the step grants and no shell. If Ollama is not set up or cannot be reached, the step fails with a clear error instead of moving to Claude Code.

## [0.689.0] - 2026-12-03
### Added
- **Sort chats into projects by asking.** Say "suggest projects for my unsorted chats" and Javis lists which chat fits which project, as Sure or Maybe, with the words that matched. Say "put this chat in project X" and it does. Javis only looks at the chats of the open brain and never creates a project. A chat already in another project moves only when you say so.
- **Put chats in projects by themselves (optional).** The project menu of the chat list has a new switch, "Put chats in projects by themselves", off by default. When it is on, a chat in no project that clearly belongs to one goes into it, with a line "Added this chat to the project" and an Undo button. A chat that only may belong gets a suggestion line with an "Add to it" button. Each chat is told once.
- A project note of kind "term" works as a keyword that tells the project's chats apart.

## [0.688.0] - 2026-12-03
### Added
- **A bot's answer under a Facebook comment names the commenter.** The bot's public answer under a Page comment now tags the person who commented (blue name, they get a notification). Meta allows the tag only for an app with the Page Mentioning feature: on a Page where it is refused, or where the tag comes out as raw text, Javis posts the answer again without the tag and stops tagging on that Page. Instagram is unchanged.

## [0.687.0] - 2026-12-03
### Added
- **A bot out of model quota can answer on the next model.** Each bot's settings have a new switch, "Model out of quota: answer on the next model". When it is on and the bot's model runs out of quota (for example Antigravity's "quota reached"), the bot answers the customer on the next model of the Models page's order, keeping its Agent and access level. A turn that already used a tool is not run again, so nothing is done twice. The customer never sees the routing line. Off by default.

## [0.686.22] - 2026-12-03
### Improved
- **Reminder results fold to a one-line strip.** A reminder or loop that ran fine folds to a strip like the background-job strip of the top bar: an icon, the schedule's name and the run time. A tap opens the result, with an icon button to the Recurring work page. Failed, blocked, asking or unverified cards stay open so they are read at once. The page button on job cards is now an icon, with fewer words.
- **Plain reminders go to the bell.** A plain reminder (take medicine, go for a walk) now shows in the bell, the phone push and Telegram only, not in the chat. A job's result (a post, a report) still comes to the chat, where the assistant can read it on the next message.
### Fixed
- **Long schedules no longer lose their last steps.** A schedule's text used to be cut at 2,000 characters without a word, so a many-step job could skip its later steps. It is now kept whole up to 20,000 characters; anything longer is refused when it is created or edited, so it can be shortened or split.

## [0.686.21] - 2026-12-03
### Fixed
- **Scheduled jobs write in their own brain.** A background job's file tools used to follow the brain of the most recent chat, so a job of brain A could write into brain B. Each job now stays in its own brain.
- **A coding loop at Full access can write under Javis/.** It used to be held back like a lighter level.
- **Long text inside a stored tool result can be read.** `javis_query` no longer refuses a path that points at a long text or an object.
- **The model-change notice carries the number to undo it,** and a skipped model is no longer counted as a failed run.
- **Customer bots know the current time,** so they can tell whether a message came before or after an order. The stored conversation keeps the customer's own words.
- **The phone keyboard no longer hides a reply draft in the Inbox.** While a draft is edited the extra buttons step aside and Send scrolls into view.
- **The "remembered" note under an answer lists this chat's memories only,** not one another chat just saved.
- **The Tasks page no longer throws after leaving it during an undo countdown.**
- **Windows: Javis finds a Claude Code installed from inside the Claude Desktop app,** and the missing-Claude message says how to reinstall it properly.

## [0.686.20] - 2026-12-03
### Fixed
- **The Hostinger install link points at GitHub again.** Hostinger's "Compose from URL" field does not take the git.javisos.com link, so the install docs (README, DEPLOY, QUICKSTART and their translations) now use the GitHub link: https://raw.githubusercontent.com/blogminhquy/javis-os/main/docker-compose.hostinger.yml

## [0.686.19] - 2026-12-03
### Improved
- **A Muse guide.** A new page explains the two ways to use Muse in Javis: Meta's official API key through the OpenAI Compatible card (recommended), or a Muse account cookie through Muse Gateway (beta). The Muse card on the Models page links to it under the cookie box, in the warning when the gateway cannot be reached, and in the (i) button.
- **Muse Gateway installs with one command.** Javis builds the gateway from its open source code and hosts it on git.javisos.com with checksums: on Windows `irm https://git.javisos.com/dl/muse/latest/install.ps1 | iex`, on macOS and Linux `curl -fsSL https://git.javisos.com/dl/muse/latest/install.sh | sh`. With Javis in Docker on a VPS, add the `git.javisos.com/muse-gateway` service to the compose file; the guide has the YAML.
### Fixed
- **On a Mac, Javis reads Muse Gateway's admin key by itself** (it used to look in the wrong folder, so the key had to be typed).
- **When the gateway moves to another port (`muse serve --port 8090`), Javis follows it** without the address being typed again.

## [0.686.18] - 2026-12-03
### Fixed
- **Every Claude run follows the account order of the Claude Code card.** Only the dashboard chat, Telegram and background work did before. Summaries, titles, bots with tools, the wiki lint, workflow steps and voice calls still ran on account 1, even with account 1 switched off.
- **The usage ring is kept per account.** Moving to another account no longer shows the old account's percentages and plan name (a Max account in first place still read "Claude · Pro" at 71%).
- **The Claude Code card names the claude.ai sign-in that runs, its e-mail and plan,** with a **Switch claude.ai account** button. "Get a new token" only replaced the backup token, while the old sign-in (possibly another account) kept running without the card saying so.
- **Connect Claude: when step 2 cannot get the backup token, the card says step 1 signed in,** with a retry and Later. The card used to keep reading "Not signed in", so the whole sign-in looked failed. Javis also waits longer (45 seconds) for Claude Code on a slow machine.

## [0.686.17] - 2026-12-02
### Fixed
- **Older Docker installs get new versions through ghcr.io again.** In 0.686.16 the check on the ghcr.io copy tripped over a line break, so the copy was not pushed and machines still pulling from ghcr.io saw no new version. The next version is copied as usual.

## [0.686.16] - 2026-12-02
### Improved
- **Docker installs from before 0.686.0 are told how to move their update source.** A machine still pulling from ghcr.io (which lives on GitHub) sees a notice on its version card: one command for a VPS, or the Docker Manager steps on Hostinger, to move to git.javisos.com once and keep updating if GitHub has trouble. Data is kept.

## [0.686.15] - 2026-12-02
### Fixed
- **An assistant's scheduled jobs show in its Jobs tab.** Reminders and loops that run as an assistant used to appear only on the Tasks page. They now have a "Scheduled jobs" source in that assistant's Jobs tab: running now, when they run next, how they repeat, and an Open button that leads to the Tasks page.
### Improved
- **Finished jobs fold away like the archive.** The Jobs tab opens on what is still going; Done folds into one line that opens on a click, and the choice is remembered.

## [0.686.14] - 2026-12-02
### Improved
- **The backup copy keeps up with GitHub by itself.** When GitHub does not answer, installs still update and Zalo still installs from the Cloudflare copy, now copied from GitHub every 10 minutes instead of staying on an old copy.

## [0.686.13] - 2026-12-02
### Fixed
- **Installing from the store no longer stops at the download step with a 404:** GitHub answers a stale saved token with 404 as if the file were missing. Javis now asks once more without the token, since store files are public. The official store also has two homes (git.javisos.com and GitHub): when one fails Javis downloads from the other, still checking the published fingerprint.

## [0.686.12] - 2026-12-02
### Fixed
- **Docker installs no longer stay on "the image is still being packaged" after a release:** versions released from different places had no image until someone built it by hand. GitHub now builds the image for each new version the registry lacks and publishes it to git.javisos.com and the old registry on GitHub, with no stored secret.

## [0.686.11] - 2026-12-02
### Fixed
- **Captioned images an agent sends over Zalo no longer go missing from the Chatbot inbox.** When an image send had failed or not yet echoed in the previous 15 minutes, the Zalo read loop took the account's next image for that image's echo and dropped it. The customer still got the message (for example a bill photo with the order details), but the inbox had no row for it. A captioned image is now always written to the inbox, and a failed image send no longer leaves a record behind.

## [0.686.10] - 2026-12-02
### Fixed
- **Bots no longer slip Chinese gambling-app or porn-site names into an answer.** Models of the GPT-4o family and later now and then emit a junk Chinese token at random (for example the gambling app "彩神争霸电脑版"), mostly at the end of a very short answer. Javis now removes these strings before an answer goes to any channel (Zalo, Telegram, Messenger, inbox, reminders, background results) and before it is stored. Ordinary Chinese text is kept. An answer made of nothing but junk counts as a failed turn, so the customer receives nothing.

## [0.686.9] - 2026-12-02
### Fixed
- **Docker installs from before 0.686.0 can update again:** they kept saying "the Docker image is still being packaged", because they look for a new version in the old image registry on GitHub. Every release is now copied there too, so Update now works again.

## [0.686.8] - 2026-12-02
### Fixed
- **The Anthropic API brain no longer stops mid-turn when calling tools:** with Claude Opus 5.5, Sonnet 5.5 and Fable, long turns failed with "Invalid signature in thinking block ... bound to a different conversation" after Javis shortened old tool results. Javis now asks Anthropic to skip the old thinking blocks that no longer match, or removes them and sends the round again, so the turn carries on to the end.
- **Haiku 5.5 takes the thinking depth setting:** Javis used to send it the older setting that model refuses.

## [0.686.7] - 2026-12-02
### Fixed
- **Installing on Hostinger is no longer blocked at 32,768 characters:** the compose file for Docker Manager is a quarter smaller (shorter comments, same settings), so hPanel accepts it even after you add a domain in its editor. A project made from an older file: in Docker Manager, Compose, URL, paste the install link again and Deploy under the same project name; your data stays.

## [0.686.6] - 2026-12-02
### Fixed
- **The caret no longer jumps around after an agent or skill chip:** after you pick an agent or skill in the message box and keep typing, the caret sits right after what you typed instead of almost one letter early, on phones and computers.

## [0.686.5] - 2026-12-02
### Improved
- **Lighter releases on GitHub:** a new version no longer builds the Docker image and the installers on GitHub. They are built on the cloud machine and published at git.javisos.com; GitHub only runs the tests and numbers the version.

## [0.686.4] - 2026-12-01
### Improved
- **Docker updates are light again:** a new image reuses the layers of the previous one, so an update downloads only what changed (usually a few tens of MB) instead of almost 1 GB.

## [0.686.3] - 2026-12-01
### Fixed
- **The A.I. reply button reads the whole chat.** When you or the bot wrote after the customer's last message, the draft continues from the newest message instead of answering an old customer message as if it had just arrived.
- **Dropping a draft keeps its order.** The order you typed for the A.I. goes back into the composer (when it is empty), ready to adjust and ask again.
- **The tool trail under answers is off by default.** Telegram, Zalo, Discord, Slack and your other chat channels no longer show the line naming the tools used under each message unless you turn it back on in the Channels page.

## [0.686.2] - 2026-12-01
### Fixed
- **The desktop installer downloads work again.** The Windows (`JavisOS-Setup.exe`) and Mac files now live on Cloudflare at `git.javisos.com/dl/desktop/`, no longer gone with GitHub. The installers fetch Javis from `git.javisos.com`.
- **The Mac download is a `.zip`** instead of a `.dmg`: download it, open it and drag **JAVIS OS** into **Applications**. The one-line Mac install reads the new file; old `.dmg` links lead to the `.zip`.

## [0.686.1] - 2026-12-01
### Improved
- **Each new version is fully checked in the cloud session before it ships**, with no wait for GitHub, so releases come out faster. Tests that fail for a reason outside the code have their own list with the reason; a new failure still blocks the release.

## [0.686.0] - 2026-12-01
### Improved
- **The official Docker image is now `git.javisos.com/javis-os:latest`**, stored on Cloudflare, replacing ghcr.io, which went with the GitHub account. Docker machines change the compose file's `image:` line once; after that the Update button works as before.
- **Each new version downloads less:** the Python packages sit below Claude Code and Codex, so a new CLI version no longer re-downloads about 600 MB of packages.
- **The Update button on Docker explains the wait better** when a version is out but its image is not built yet: images are built in batches, usually within the day.

## [0.685.0] - 2026-12-01
### Improved
- **Javis reads its code, updates, the add-on store and the Zalo package through one address of its own: git.javisos.com.** Behind it sit GitHub, GitLab and a Cloudflare copy, so Javis still updates and installs packs when one of them is down or locks the account.
- **The Update button moves to the new code history by itself** when the machine has no code changes of its own. With local commits, Javis stops, keeps them and explains how to move by hand.
- **Guide, issue and install links** in the app and the docs point to git.javisos.com.

## [0.684.0] - 2026-12-01
### Added
- **The add-account form of a Store pack channel has an Open Connections button** beside the list of accounts already connected on the Connections page, like the personal Zalo card. A missing account is connected there once instead of pasting its key again.
### Improved
- **The Pancake page check is cleaner:** the page list looks like the other fields and lines up with them, and Check page picks the page by itself when it finds exactly one. On a phone the page name shows whole, with Check page above the list.
- **The long how-to of Pancake, Zernio and WhatsApp personal** folds into an (i) beside the heading instead of sitting under the fields.
### Fixed
- **The Zernio, WhatsApp personal, Pancake and internal API forms no longer show a stray Telegram-style token box** ("123456789:AbC-xyz" with a Check button).

## [0.683.1] - 2026-12-01
### Fixed
- **Auto work runs when the background engine is ChatGPT (Codex).** A goal used to stop at once with "native tools remain" and never called the model. Javis now runs Codex text-only: shell, web and file tools off, no MCP, read-only sandbox. The job card's advice lists ChatGPT as a working choice too.
### Security
- **Text-only turns on Codex no longer keep a shell.** The group judge, reply policy and other turns that read a stranger's text only had MCP removed on Codex. They now share the tested text-only recipe of the group turn.

## [0.683.0] - 2026-12-01
### Added
- **The Ask the agent panel has a + to attach pictures and files.** The agent opens them before it answers. Pasting a picture into the box works too, and a sent message keeps its files after a reload.
- **The customer's phone and email sit on two lines of the Info panel.** The email is marked with @, and each line has a pencil to edit it in place. An email the customer leaves later no longer replaces their phone number.
- **Stop the agent mid-answer.** While the agent answers, Send turns into a red Stop button. One press stops it, and the next question has the agent read the whole customer chat again.
### Fixed
- **The Javis Core card on the Partners page no longer runs over its time when the column is narrow.** The System badge shrinks, and steps aside when there is no room, so the time stays readable like on the other assistants.

## [0.682.0] - 2026-12-01
### Added
- **A Page's bot can message a commenter privately**: once turned on in the Page card (only while comments are answered publicly by the bot), the bot may send the commenter one private Messenger or Instagram message, for example when they ask for a link or details. The private part never shows in public, Meta allows one per comment, and the message shows in the inbox as if the owner pressed "Message privately". Off by default.

## [0.681.4] - 2026-12-01
### Improved
- **The agent's message cards send straight to the customer.** Edit the words in the card, then Send to customer, with no detour through the reply box. Once sent the card fades and shows Sent to the customer with the time.
- **Message privately under a comment opens a private chat.** With no private chat yet, the pane still turns into the private chat with that person, says no private message was sent (by you or the A.I.) and has a box for the first one, apart from the comment's reply box. The arrow at the top returns to the comment.
### Fixed
- **Comment bots no longer say they messaged privately.** A bot cannot send a private message, so it is now told never to claim it sent anything on Messenger, only to invite the customer to message the Page.

## [0.681.3] - 2026-11-30
### Fixed
- **The chat fold button beside an open file works again.** The outline strip on the right edge used to cover it, so hovering opened the outline and the click missed the button. The button now sits above the strip and hovering it no longer opens the outline.

## [0.681.2] - 2026-11-30
### Fixed
- **The browser no longer fills in the chat search box.** Chrome could put a saved login name into the search box in the left column, which filtered the list and showed an excerpt on each row instead of the chat name. The box now starts empty and the list shows every chat name as usual.

## [0.681.1] - 2026-11-30
### Improved
- **The "Ask the agent" panel shows the agent's own avatar.** Its head and each answer now carry the avatar of the agent behind the bot (the face picked or the picture uploaded on the Partners page), no longer the bot's icon.

## [0.681.0] - 2026-11-30
### Added
- **Store packs can now add connections that sign in by QR code**, like personal Zalo. Before, only Zalo had this path, and a pack wanting the same had to patch Javis itself and lost it on every update.
- **A pack's QR screen shows its warnings before the code.** One short risk line, the full list behind the (i) button, and a tick that you read them before the QR button works. Closing the box midway stops the sign-in.
- **Packs carry their own English text** for a connection's name, description, guide and warnings, so English users can read them.

## [0.680.0] - 2026-11-30
### Added
- **Bots address a Vietnamese customer the right way from their profile picture.** The first time a bot answers a customer in a private chat on Zalo OA, Messenger, Instagram or personal Zalo, a brain that can see images looks at the profile picture once and keeps only gender, age group and form of address. The bot uses that guess when nothing surer is known and never mentions the picture to the customer. A logo, a landscape or a group keeps the neutral form of address. Switch it off with `JAVIS_AVATAR_HINT=0`.

## [0.679.0] - 2026-11-30
### Improved
- **The inbox reloads only when something changes.** The Conversations page used to reload its list and the open chat every 5 seconds, changed or not. Now the server says the moment a chat changes (a customer message, a bot answer, a tag, a pin, a hide, a rename...) and the page reloads only then, on every channel: Zalo, Zalo OA, Messenger, Threads, Telegram, Slack, WhatsApp, WeChat, Lark and API. A safety refresh still runs once a minute, and while the connection is down the page polls every 5 seconds as before.

## [0.678.0] - 2026-11-30
### Improved
- **An Auto job stuck on the background engine now says how to fix it.** Instead of "The background engine cannot run yet", the card says to switch to Claude Code or an API engine, with a **Change engine** button that opens the Models page and a **Retry** button that really runs the job again.
- **A job stuck on something Javis cannot clear closes by itself after 3 days**, with a notice in chat. The card says so in advance.
- **"Assign a check" is now "Ask for a re-check"** and shows only on finished jobs, since a stuck job has nothing to check yet.

## [0.677.5] - 2026-11-30
### Improved
- **The "Groups and people" list on the Channels tab shows up much faster.** Picking a nick or Page now loads only the 20 chats of the page in view and their total, instead of counting the whole inbox each time, and no longer sends the same request two or three times on open. On a 3,000-chat inbox the wait drops to about a quarter.

## [0.677.4] - 2026-11-30
### Fixed
- **Jobs Claude or ChatGPT send through Javis Gate now open a new chat.** The send tool used to require an existing chat, so the outside AI picked the newest one and the message landed in the chat you had open, unrelated or not. A new job now opens its own named chat; it goes into an existing chat only when that chat is the one meant.

## [0.677.3] - 2026-11-30
### Improved
- **Assistant reactions look like Zalo's.** Instead of a long "emoji + name" chip under the bubble, a small pill sits on the bubble's edge with the emoji and how many reacted. Hover it (tap on a phone) for a plain card listing each assistant's emoji and name. Applies to both the Chat page and Teams.

## [0.677.2] - 2026-11-30
### Fixed
- **The A.I. reply button is back in the "Message privately" composer of a comment thread.** The A.I. writes the private message to that commenter (from what you typed, or on its own with an empty box) and puts it in the box for you to check before sending; it is no longer written like a public answer under the post.

## [0.677.1] - 2026-11-30
### Improved
- **The inbox uses less data while it stays open.** The 5-second refresh no longer downloads the channel list and the networks' logos again, since they only change when a pack is installed or removed. Opening the page or changing a filter still fetches them.

## [0.677.0] - 2026-11-30
### Added
- **The inbox shows each marketplace's own logo and name.** Chats coming through a Store pack channel (Pancake, Zernio) now carry the Shopee, Lazada, LINE, Bluesky, Reddit... logo and a proper name such as "TikTok Shop", in the list and in the network filter. The pack declares the logos, filtered for safety; a network Javis already draws keeps its own logo.

## [0.676.0] - 2026-11-30
### Added
- **Talk to the agent right inside the chat.** The Conversations page's right panel gets an "Ask the agent" tab (and a quick button in the chat head): ask the agent behind the bot how to handle the customer, have it write a message, or teach the bot. The agent has already read the chat and the customer profile; the customer never sees this.
- **One click puts the agent's message in the reply box**, and you still press Send. A lesson you teach is saved for every customer (the bot follows it from the next message, and it shows under the agent's Learned) or for this customer only (the bot uses it in that chat alone; see or remove it in the Info panel), with Undo.
- Each customer has their own discussion, back when you reopen the customer, and the agent learns from these chats like from any private chat.
### Fixed
- **Comment threads are named after the customer**, as in Pancake, and every comment shows who wrote it. Each comment has Reply (answer right under that comment) and Message privately (opens the private chat with that person instead of writing into the comment thread).

## [0.675.1] - 2026-11-30
### Fixed
- **Inbox channels installed from the Store work at once, no Javis restart needed.** Before, the inbox dropped the customer messages of a channel just installed (Pancake, Zernio...) and a bot created on it was saved as a Telegram bot, until the next restart.

## [0.675.0] - 2026-11-30
### Improved
- **Opening a .md, .html or .txt file shows a one-row toolbar.** Copy path, file location, open in a tab, download, rename and delete live in the ⋯ menu; Delete is last, in red, and asks again inside the menu. Rename edits the file name in place.
- **No more Save button.** A small line under the file name shows Saved, Saving, or a red "Not saved, tap to retry", with the word count. Javis still saves when you stop typing, on OK or X, when you leave the screen, and on Ctrl+S.
- **Formatting uses dropdowns:** text and headings 1-3, list type, things to insert; Bold, Italic and Link stay on the bar on a computer. An editor in a narrow chat column no longer wraps its buttons onto two rows.
### Added
- **On a phone the format bar only shows while typing, right on the keyboard:** T (bold, italic, headings), lists, link, insert, mic and OK to save and hide the keyboard. The ⋯ button opens a sheet from the bottom. Selecting text shows a small bar right next to it: bold, italic, H1, H2, quote, bulleted list, numbered list.

## [0.674.2] - 2026-11-30
### Fixed
- **Dark-theme popups are fully opaque.** The Chatbot channel picker, menus, drawers and bottom sheets no longer let the page behind them show through.

## [0.674.1] - 2026-11-30
### Fixed
- **The custom colour dot (the rainbow) lines up with the other swatches.** In an assistant's avatar editor it sat about 10px below the black and white swatches, and the "Color code" row under it lost its layout and shrank. Both now keep their place whatever frame the editor sits in.

## [0.674.0] - 2026-11-30
### Added
- **Team assistants put an emoji on your messages and their teammates' on their own**, the way a person presses on a message. The judge decides who reacts and with what, inside the speak/wait/silent check that already runs, so it costs no extra model call.
- **At most 2 assistants react to one message**, set in the team's limits (0 turns it off). Each assistant's decision history shows which emoji it put.
- **Only your reactions teach.** An emoji from an assistant never trains the judge, wakes nobody, and never shows as feedback in a teammate's next turn.

## [0.673.0] - 2026-11-30
### Added
- **An assistant on the Partners page puts an emoji on your message on its own**, the way a person presses on a message, when the message calls for one (thanks, praise, good or bad news, a joke). It shows right under your message and stays after a reload.
- **Only your reactions teach.** An emoji the assistant puts never feeds the assistant's or the judge's learning.

## [0.672.0] - 2026-11-30
### Added
- **An assistant works on several projects.** Each assistant's History tab has the project bar of the Chat page: filter, create, pin, rename, reorder, move a chat into a project.
- **A new chat lands in the picked project.** The assistant keeps its own role and voice and gets the project's instructions, documents, GitHub repos and learnt notes from the first message. The project chip shows above the chat; tapping it opens the Instructions and Documents panel.
### Improved
- **The count next to each project matches the list on screen.** The Chat page counts Javis's own chats, an assistant's history counts that assistant's chats. Each place remembers its own pick.
- **Easier to read.** The Chatbot channel picker shows the real Zalo logo, and each channel has its own title band set apart from its accounts. On a phone, an assistant's ≡ outline button sits on the row with its name instead of over the first message.

## [0.671.6] - 2026-11-30
### Fixed
- **Installing Javis on Windows no longer stops at step 4 with "Failed building wheel for cryptography".** The cryptography library now ships ready-made builds only for 64-bit Python, so a PC with a 32-bit or ARM Python always failed the library step, and running Setup again did the same. Setup now accepts only a 64-bit Python: a PC with another build gets its own Python 3.12 64-bit for Javis (the old one stays), and a broken `.venv` from an earlier run is rebuilt. Installing libraries, updates included, also prefers ready-made builds.

## [0.671.5] - 2026-11-30
### Fixed
- **ChatGPT background jobs can read and write files on a native VPS install (no Docker).** Ubuntu 24.04 blocks Codex's own sandbox just as Docker does, so every file command it ran failed. `install.sh` now tries that sandbox as the account that runs Javis, and only when it fails writes `JAVIS_CODEX_SANDBOX=off` into `.env`, saying what that trades away. A value the owner already set is kept.
### Improved
- **The "Codex sandbox cannot start" note says how to fix it.** The old note only said "set the environment variable" and called every machine a container. The new one names the line to add to `.env`, says to restart Javis, and what turning the sandbox off trades away. The docs also drop the wrong advice "outside Docker, keep auto".

## [0.671.4] - 2026-11-30
### Improved
- **The header line keeps the latest notice until you see it.** A notice counts down only while you are looking: one that comes while you are on another tab waits and counts down once you are back. Opening the app pins the newest notice you have not seen until it is read or closed with the X. A notice you have seen (its full time on screen, the X, a press, or the open bell) never shows again.
- **The History, Jobs and Settings tabs of the Partners page are icons on a computer too**, as on a phone. The chosen tab adds its name.
- **The Jobs tab drops the "Assign a job" button.** Jobs are given in the chat.
### Fixed
- **The bell's filter menu is no longer cut off.** With a short list it scrolls to its last item, and it is as wide as the bell panel.
- **The caret no longer looks stuck inside the agent or skill you just picked.** The command highlight in the chat box draws the same letters as the box on every system.

## [0.671.3] - 2026-11-30
### Fixed
- **Windows machines can sign in to Claude Code again.** Connect Claude no longer answers "This machine cannot get the token automatically": on Windows it does the full claude.ai sign-in, extra accounts too. A backup token can still be added with **Paste a token**.
- **An old Claude Code is updated at sign-in.** On a Claude Code older than 2.1.126 the card shows an amber line, and Connect Claude updates it before giving the link, even with the daily update off.
- **The card no longer sticks at "Not signed in" because Claude Code is too old.** When the status cannot be read, the card says it could not check instead of calling the machine signed out.
- **A way on when step 1 fails.** When the claude.ai sign-in does not go through, a **Use a token instead** button sits next to the reason, so Claude Code still runs.

## [0.671.2] - 2026-11-30
### Fixed
- The inbox fills missing names in personal Zalo chats from the contact’s profile, even before they reply.

## [0.671.1] - 2026-11-30
### Improved
- **Push notifications in the bell are one row:** a name, the state and an on/off switch. Send test and notifying every answer moved into "Filter settings", the "hide the text" option is gone, so the list has more room, above all on a phone.
- The "Refresh / View changelog" row at the bottom of the bell is gone: refresh is an icon beside the close button, the changelog is at the end of the filter menu.

## [0.671.0] - 2026-11-30
### Improved
- **The bell shows one list with a filter button.** The Mine, News and Filter tabs are gone. Notices are grouped by Today, Yesterday and Earlier; press "All" to see only Needs you, Job results, Reminders or News from Javis, each with its unread count.
- **One column per notice, text across the whole width,** easy to read on a phone. A notice's kind is a small coloured dot: red needs you, green results, blue reminders, purple news from Javis. A notice that needs you has its main button on it, such as "Reply to the customer".
- **The ⋯ button on each notice** holds the rest: mark as read, "Useful, keep telling me", "No need to tell me this kind" (Javis Core still learns from them), remove. Notices Javis Core kept quiet and the filter settings sit at the end of the filter menu. "Mark all read" reads the kind you are looking at.

## [0.670.0] - 2026-11-29
### Added
- **A status line at the top.** The "running in the background" pill moved from above the message box into the empty middle of the top bar, across its whole width, on every page. Press it and the jobs drop down, one per line. A stuck job shows a yellow warning sign and a button to turn on self-driving right there.
- **A new notice slides over that line for a few seconds,** text only, press to open. Only notices that need you slide down. A result of the chat you have open does not, it is already in the chat. Three or more at once become one line.
- **Appointment countdown.** From its reminder until it starts, the line shows "K9 team call · 19:30 · in 12 min". A reminder from your own tasks opens that task.
### Improved
- **The bell is just an icon** at every screen size, leaving room for the status line. **"Mark all read" reads the open tab only** ("Read all mine" or "Read all news"), and says how many the other tab still has.

## [0.669.0] - 2026-11-29
### Added
- **Know before a Facebook connection expires.** The Facebook Pages and Meta Ads connection cards now show the date their sign-in lasts until. Within 7 days the bell rings once and the card shows a Reconnect button, instead of the tools failing out of the blue.

## [0.668.0] - 2026-11-29
### Added
- **The Muse card takes extra model names.** Muse Gateway can run models it does not list, such as `muse-wonder-1.0`. Open the Muse card's menu, pick Muse Gateway, type the model names (comma separated) and save: they show up in the model picker right away.

## [0.667.0] - 2026-11-29
### Improved
- **Approve a web page read once for the whole job.** In a team that waits for the owner, once the owner approves reading a public web page, later steps of the same job that read that page again do not ask again. The approval card says "read only, approved for the whole job".
- **Real actions are still approved one at a time.** Sending a message, posting, ordering, editing files or running commands still happens only once, in the step that was approved.

## [0.666.1] - 2026-11-29
### Improved
- **ChatGPT waits longer for Javis before giving up.** Each result check waits 45 seconds instead of 25, and ChatGPT is told to keep waiting for about 20 minutes instead of 10, so long tasks are dropped midway less often.

## [0.666.0] - 2026-11-29
### Added
- **Each chat records the social network it came from.** A channel reaching several networks (Messenger answers Facebook and Instagram, a Store pack can bridge TikTok, LinkedIn...) now stores the right network on every chat. Older Messenger chats are filled in once on update.
- **The right logo per network.** A chat shows the logo of its network (Instagram, TikTok, LinkedIn, X, YouTube), not only the channel's.
- **Filter by network.** The inbox Filter menu gains a Network section with a count per network. It shows only once some chat has a network.

## [0.665.2] - 2026-11-29
### Fixed
- **A Zalo bot that lost its sign-in now says "sign in again with the QR code".** The bot card used to show a cut-off error ending in "No", because the real reason came after a long config line and was dropped.

## [0.665.1] - 2026-11-29
### Fixed
- **ChatGPT (Codex) sees all of Javis's tools again on Windows.** The Windows install keeps Codex in its own folder, but Javis wrote the connection settings elsewhere, so Codex and team jobs run on Codex had no tools.
- **Tailscale remote access on macOS no longer says "not signed in" by mistake.** With Javis running in the background, the Tailscale app now reports its real state.
- **The Facebook Pages connection no longer breaks after a few hours.** When Facebook refuses a long-lived token, Javis says why while you connect instead of quietly keeping a token that lasts 1-2 hours.

## [0.665.0] - 2026-11-29
### Improved
- **ChatGPT picks up Javis results that finished after it stopped waiting.** The next time ChatGPT (or any AI connected through Javis Gate) calls any Javis tool, the unread results come along with it, so the owner no longer has to type "check Javis results".

## [0.664.3] - 2026-11-29
### Fixed
- **Large brains sync to GitHub again instead of stopping after 30 seconds.** Git steps that walk the whole folder now get up to 15 minutes, so the first sync of a brain with many files finishes. If a step still runs out of time, the error says which one and what to do.
- **Lighter backups.** Temporary folders (tmp, temp, node_modules, caches) and the `.claude/skills` copy that Javis rebuilds from `skills/` are no longer pushed. An older skill that only lives in `.claude/skills` is still backed up.
### Improved
- **A backup that fails twice in a row rings the bell**, once a day, with the last error. The notice marks itself read once a sync succeeds.

## [0.664.2] - 2026-11-29
### Fixed
- **Gated teams no longer ask you to approve files Javis wrote itself.** Javis's own brain commits (learning, GitHub sync) and the connection config it writes for Antigravity and Grok no longer count as a member changing a file that runs code. A change by anyone else is still stopped as before.
- **"Needs you" no longer counts twice.** A team job waiting on you shows only under the member it is really waiting on, not once per member.
### Improved
- **A failed acceptance check says more.** The message lists the output files, up to three points that are still missing and the decision you need to make. After an automatic fix round already failed, it suggests sending it back with one line of instruction.

## [0.664.1] - 2026-11-29
### Fixed
- **Assistants on Muse use the model they are set to.** Every turn used to be forced to `muse-1`, so an assistant set to `muse-wonder-1.0` could not call tools and team jobs failed with "skipped the required tool".
- **Muse calls tools more reliably.** When Muse ends its reply with a bare JSON call instead of the agreed block, Javis still reads it, as long as the tool is one it was offered.
- **The Muse card's model list comes from the gateway**, so any model the gateway publishes can be picked on the Models page.

## [0.664.0] - 2026-11-29
### Added
- **A chat opened from a Facebook ad shows the ad in the inbox.** The top of the chat has the picture and words of the ad the customer tapped, as Pancake does. Tap the card to open the post on Facebook, or the comment button to list the comments under that same post in the inbox. WhatsApp gets the card too.
### Fixed
- **The bot no longer asks which product a customer means when they came from an ad.** Javis only knew the ad's name in Ads Manager (such as "New engagement ad"); it now reads the ad's post and gives it to every reply in that chat, the inbox's A.I. reply included.
- **Notifications are no longer turned into tasks in the Mine tab.** Webhooks (a new POS order), customer bots (a new Messenger customer) and background jobs used to "notify" by adding items such as "Handle new order..." to the Mine tab. That tab now only takes tasks you assign in a chat yourself; news goes to the notification bell as usual.

## [0.663.0] - 2026-11-29
### Improved
- **The thinking level now defaults to High.** A newly connected model card, the main chat, background work, Javis Core and assistants with no level of their own all think at High, so answers are better from the start.
- **Old Off levels are raised to High once.** Off was mostly the old default, not your choice. For faster replies pick Off again on the Effort chip, and Javis keeps that choice.

## [0.662.0] - 2026-11-29
### Added
- **Pick a provider from a list on the Models page.** The OpenAI Compatible and Claude Compatible cards gain a picker: Kimi Code, GLM Coding Plan, MiniMax, Qwen, xAI, Mistral, Cerebras, NVIDIA, Hugging Face and a few more. Picking one fills the address, so only the API key is left to paste.
- **A link to get the key sits right under the picker,** opening that provider's console.
- **The Claude Compatible card suggests that provider's own model names** (Kimi Code, for example) when it lists none, instead of Claude names.
- **Connecting Facebook now brings Instagram and post numbers too,** with no ticks. Javis reads shares, comments and reactions of Page posts, and likes, comments, saves and shares of Instagram posts. If the Meta app lacks those permissions, click **Messenger only** while logging in.

## [0.661.2] - 2026-11-29
### Fixed
- **The Muse card on the Models page is tidy again.** The account name and cookie boxes span the card, and Connect Muse sits on the right, level with the top of the cookie box, like the other model cards. On a phone the button drops below.

## [0.661.1] - 2026-11-28
### Improved
- **History and Jobs tabs show a red dot.** History when another chat of the partner has unread replies, Jobs when a job needs you.
### Fixed
- **The card shown on hovering an avatar no longer has a stray number under its corner.** The unread count stays on the avatar in the strip.

## [0.661.0] - 2026-11-28
### Improved
- **Connect Claude now does two steps in a row.** Step 1 is the full claude.ai sign-in, so the Gmail, Calendar, Drive... added on claude.ai work right away. Step 2 follows on its own to get the long-lived token as the backup; claude.ai is already signed in by then, so it is one click on Authorize.
- **Skipping step 2 still gets a reminder.** The card shows an amber "No backup token yet" line with a button for the token, and the bell reminds once, so a sign-in running out never stops bots and background work.
- Mac and Windows keep the old way: the token is the one way in.

## [0.660.0] - 2026-11-28
### Improved
- **Per-chat exceptions can no longer be added by mistake.** Nobody is pre-picked any more: press Add a chat, type a name, tap the person. A saved exception is removed only with its X.
- **Finding a person is easier on a phone.** The result list shows the name, the account and the last message time, in large, easy-to-tap rows.
- **The Staff contact field is gone from the bot form.** Questions still waiting on the staff contact are deleted with it. When the bot meets a question only a person can answer, the owner's bell still opens the customer's chat as before.

## [0.659.0] - 2026-11-28
### Added
- **Chatbots send product photos from the POS or another product tool.** When a customer asks for a picture, the bot looks the product up in a connected tool and sends the photo that tool returns. When no source has one, it says plainly it cannot send a picture right now, without promising one later. A bot sends only image links its own lookup tools or documents gave it, never a link any customer wrote.
### Fixed
- **Ticking "Read post insights" on the Meta card no longer ends in an unexplained error.** Facebook shows "Invalid Scopes: read_insights" when the Meta app has not added that permission. Its (i) now gives the exact steps to add it in the Meta app, and Javis points to them under the login button.

## [0.658.7] - 2026-11-28
### Fixed
- **End-to-end encrypted Zalo chats no longer show scrambled text.** Only the Zalo app on a device that joined the encryption can read them, so the inbox now says "End-to-end encrypted message: open the Zalo app to read it". The bot no longer answers them or reports a false "someone asked for A.I.". Messages stored earlier are relabelled when Javis starts.

## [0.658.6] - 2026-11-28
### Improved
- **The phone header keeps only the menu on the left and the bell on the right.** The "+" is gone; a new conversation is the "New conversation" button in the conversation drawer (Chat and Assistants pages).
- **The Chat page bar drops its "Shrink" button back to the Javis screen.** The contents button no longer touches the project folder chip.
- **The Assistants right column fits one row on a phone.** History, Jobs and Settings have icons, a tab not chosen shows only its icon, and the X sits on the same row.
### Fixed
- **The Assistants page no longer sticks on "Loading the conversation…" with a send button that does nothing.** A partner list that takes over 16 seconds shows a message with Retry, and Retry asks for a fresh copy instead of waiting behind the stuck one.
- **The Teams emoji card closes on a tap outside it.** Before, holding a message before the emoji showed left the card frozen on screen.
- **The pin button in the actions card just says "Pin"** and no longer wraps.

## [0.658.5] - 2026-11-28
### Improved
- **Every change is read by Claude before it ships.** A green CI used to be enough to merge; now a Claude review of bugs, security and the project rules must pass too, so fewer bugs reach your machine.

## [0.658.4] - 2026-11-27
### Fixed
- **A tidier draft box in Conversations.** When you told Javis how to answer, the draft box repeated your whole instruction in its title, which took almost half a phone screen. The title now only says Javis followed your instruction; hover it to see the instruction.

## [0.658.3] - 2026-11-27
### Fixed
- **The bot form shows every connected channel.** Picking channels when creating or editing a chatbot used to list only the open brain's channels, so a Page or bot connected in another brain could not be picked. Every brain now lists every channel; a channel another bot already answers still shows greyed out with that bot and its brain. Ticking another brain's channel into a bot moves the channel to the bot's brain, so that brain's inbox shows the chats the bot answers.

## [0.658.2] - 2026-11-27
### Fixed
- **Every brain sees every connected Page.** The Facebook Messenger and Threads card on the Connections page used to list only the accounts of the open brain, so one brain showed some Pages and another brain showed others. Every brain now lists the same Pages, Threads accounts and saved apps. A newly connected Page is still saved under the open brain.

## [0.658.1] - 2026-11-27
### Fixed
- **Antigravity no longer loses the question when the context is long.** An assistant with a large memory (tens of KB) on Antigravity used to reply "your request was cut off, please resend it" to a short question, because `agy` cuts the end of the first message, exactly where the question sits. A long first message now also carries the latest question at the top, so the model sees it and answers whatever gets cut.

## [0.658.0] - 2026-11-27
### Added
- **Assistant memory is searched as needed.** An assistant with a large memory no longer loads the whole file on every turn. Always loaded: the opening text, the owner rules section, sections named as rules, and sections ending with "(always)", plus a map of what the memory holds. The rest and the attached documents are searched for each message (private chat on every engine, Telegram, CLI, workflow steps, team turns), and the assistant looks up more with the new `javis_recall` tool. A 3 MB memory still costs about 1,500 characters of prompt and a search takes under 40 ms. A memory under 12,000 characters works exactly as before.
- **Learning at write time.** Each new memory passage is read once in the background by a cheap model, which adds the questions it answers and other words for its subject, so a question in different words still finds it. Capped per day, switched off with `agent_recall.enrich: false`.
- **The assistant's Learned tab** shows that its memory is searched as needed, and warns when the always-loaded rules have grown too long and should be merged.
### Improved
- **Javis's memory index updates incrementally.** Adding or editing one memory reads only that file instead of rebuilding everything (5,000 memories: from 2.8 s to 0.3 s), and a query typed without diacritics now also matches the Vietnamese letter d with a stroke.

## [0.657.0] - 2026-11-27
### Added
- **Javis on Windows restarts itself when the server dies or hangs.** A background task checks Javis every minute and restarts it after three missed answers in a row, so it is back within about 3 minutes.
- **A deliberate stop is respected.** After `stop-javis.bat` the watchdog waits until you start Javis again, and it never interrupts an update.
- **No command to run:** a machine with "Launch Javis at startup" on gets the watchdog after updating, and turning it off removes the watchdog too. Remove it for good with `javis-watchdog.bat uninstall`.

## [0.656.0] - 2026-11-27
### Added
- **Javis reads Facebook Page and post insights** (views, viewers, engagement, follows, clicks) through the Pages connected on the Facebook Messenger card, no separate connection needed. Tick "Read post insights" when connecting the Page.
- **Supabase at Read only can run SELECT** when the connection is Supabase's official MCP server with `read_only=true`. Writes, several statements at once and functions with side effects stay blocked.
### Security
- **A custom MCP connection at Read only can no longer run data-changing tools with unusual names** such as `apply_migration`, `reset_branch`, `pause_project` (they used to be taken for reads).

## [0.655.0] - 2026-11-27
### Added
- **Clicking "the bot needs a human" opens that customer's chat** on the Inbox page, so you no longer look for them while they wait.
- **Every bot has a "Hard question in a private chat: stay quiet and tell me" tick**, Messenger and Zalo OA bots included. Before, only bots with groups could turn it on, and saving the form switched it off again.
- **Bots wait for the customer to finish, then answer once** on every channel (Messenger, Zalo OA, Telegram, WhatsApp...), as personal Zalo already did. A customer tapping a few quick replies gets one combined answer. Set the seconds on the bot form, 5 by default.
- **Turn off the "⚙ ... · 12s" tool line** under answers on Telegram, Zalo and all your chat channels, with one tick on the Channels page.

## [0.654.0] - 2026-11-27
### Added
- **Rename a chat right in Chatbot.** A "Rename" item in the "..." menu and a pencil next to the name in the Info panel.
- **Names sync both ways with Zalo.** Renaming a group in Javis renames it on Zalo, renaming a customer sets your Zalo nickname for them. A group name or nickname changed on Zalo comes back to Javis too.
- **Telegram groups can be renamed from Javis** when the bot is an admin. Other channels (Messenger, Zalo OA, Slack...) allow no rename through their API, so the name changes in Javis only, and still follows when the channel reports a new one.
### Improved
- **"Javis draft" and "Send" are icons only,** with their name on hover, for a tidier chat box.

## [0.653.1] - 2026-11-27
### Fixed
- **Schedules made by background work no longer show up in an unrelated chat.** Before, when a background flow (for example a POSCake order flow) created a reminder while you were chatting about something else, that chat got "Created schedule · Undo" lines and later the "Reminder" cards too. Now the "Created schedule" line lists only what that chat itself made, and a background job's reminder reports to the inbox and Javis Core instead of whichever chat is open.
- **A schedule that fired or was paused no longer shows as "Removed schedule".** Only a schedule the chat cancelled gets that line.

## [0.653.0] - 2026-11-27
### Added
- **Pack channels show their own logo.** A pack declaring `logo_svg` gets its logo on the Chatbot and Conversations pages. The SVG is sanitized: shapes only, no scripts or outside links.
- **Account form declared by the pack.** A pack declaring `TOKEN_FORM` (text, password, and select fields loaded from the pack) replaces the plain token box, with Generate and Copy for secrets. Secret fields never go into the webhook URL. The form appears when adding and when editing an account.
- **Duplicate reply warning.** Messenger already answers Facebook and Instagram. When a pack channel reaches either network again, those options start unselected, picking one shows a clear warning, and saving needs a ticked acknowledgement. The server refuses it too without the acknowledgement. Existing accounts can still be re-saved, but repointing one to another account on a covered network needs the acknowledgement too.

## [0.652.0] - 2026-11-27
### Improved
- **Add a Page without pasting the App secret again.** The Facebook Messenger card lists the apps your connected Pages already use. Click one, leave the App secret empty and Log in with Facebook to pick more Pages; Javis reuses the saved App secret. The picker marks Pages already connected and only ticks the new ones, with a hint to click Edit previous settings when Facebook returns only the old Pages.

## [0.651.1] - 2026-11-27
### Fixed
- **A partner's unread count matches its chat history.** Opening any one chat of a partner used to clear the count on its card while its other chats kept their red dots, and the Partners dot on the left menu pointed at nothing you could find. The card now counts exactly the chats that still show a dot, the partner on screen included.
- **Workflows get an unread count too**, and the Partners or Workflows tab shows a red dot when something inside is unread.
- **Partners with unread replies move to an "Unread" block** right under the pinned ones, never hidden in a folded group or on a later page. When the filter hides an unread row, the filter button shows a red dot.
- The Partners dot on the left menu no longer lights up for chats of a deleted partner or of the old Coding page.

## [0.651.0] - 2026-11-27
### Added
- **Each assistant remembers the thinking level you pick in its chat.** Changing the level in a chat with an assistant also applies to new chats with it and to its chats with no level of their own. A window where you picked a level of its own keeps it. The assistant's background work keeps the level in its settings.
- **Back to the assistant's settings in one tap.** The "Follow the model and thinking level set on the assistant" row in the model list clears both pins at once.

## [0.650.0] - 2026-11-27
### Added
- **A long chat resumed after more than an hour no longer re-reads its whole thread.** The Claude Code and ChatGPT prompt cache lives about an hour. Once it has gone cold and the old thread is at least twice the size of a fresh one seeded from the saved conversation, Javis starts a fresh thread and says so in one line in the chat, saving most of the tokens that would have been written again. A chat kept warm by cache keep-warm keeps its thread.
- **The Usage page has a "Where Claude tokens go" table.** Counted from every Claude Code request logged on the machine: how many times and how many tokens were lost to a cold cache and to a model switch mid-chat, and the share of tokens in requests with more than 200k of context. Suggestions warn when the cold cache takes 5% or more of input tokens.

## [0.649.0] - 2026-11-27
### Improved
- **Javis sees every skill.** The skill list in the prompt used to hold about 20 skills (a 44-skill brain hid 23). The prompt now names every skill, short and fixed, so the prompt cache keeps holding.
- **Skills are picked by their whole description, no longer cut at 150 characters.** Each turn Javis ranks every skill against what you typed and gives the model the few that fit, with their whole description. Measured on two test sets: the right skill 95-96% of the time, against 23-64% before.
- **A skill description can be up to 1,024 characters** (the Agent Skills standard), so skills from Anthropic or other stores work as written. The "Description too long" warning on the Skills page only shows past 1,024.
- **Javis learns how you ask for a skill.** A request the suggestions missed, followed by that skill being used, finds it next time. The model can also search skills by the job through `javis_use_skill(find=...)`, the tool search and `javis_code`. Skill description trials (review of skill improvement proposals) now score with the new routing too.

## [0.648.0] - 2026-11-27
### Added
- **Each assistant remembers the model you pick in its chat.** Changing the model in a chat with an assistant pins it for chatting with that assistant: new chats and old ones with it run that model. Its background work (reminders, loops, Kanban, team turns, workflows, bots) keeps the model in its settings. The model list has a "Follow the model set on the assistant" row to clear the pin.
- **A new assistant gets a model that fits its work.** An assistant made in chat, installed from the Store, created on the Partners page or in a team chat and left on "Default" gets one from the first card of your usage order: a strong model for code, data and finance, a balanced one for marketing, sales and customer care, a light one for translation, notes and reminders. Claude picks between Opus, Sonnet and Haiku; ChatGPT, Antigravity and Grok Build pick from your account's own model list. The line under the answer names the model, and you can change it any time.

## [0.647.0] - 2026-11-27
### Added
- **Google Workspace card through Google's own servers.** Gmail, Calendar, Drive, Docs, Sheets, Slides, Tasks, Chat and Contacts go through Google's official MCP servers (generally available on 2026-11-24, the same backend as the Google Workspace CLI), with one sign-in. You sign in inside the dashboard, so it works on a VPS too, without the screen the old card needed. Making the OAuth client takes about 3 minutes with Google's Personal mode page: it enables the APIs, with no consent screen or app verification to do.
- **Google asks before sensitive actions.** Sending mail outside, sharing, moving to trash: Google stops and asks, Javis shows you the question and Google's preview in the chat, and the action runs only if you agree. Javis never answers for you.
### Improved
- **Tidier Connections page:** the "Google" group card that opened a service picker is gone. One Google Workspace card connects in one click; Sheets, Keep and the other Google services are cards of their own like any other.
- The old Google Workspace card (community workspace-mcp), Google Tasks, and the single Gmail and Google Calendar cards are no longer offered for new connections. Connections already made keep running unchanged.
### Security
- **Gmail card: sending real mail now needs Full access.** Google added send, reply, forward, trash and spam tools to its Gmail server. Before this release a Gmail connection at Draft could send real mail, and one at Read-only could mark spam.

## [0.646.1] - 2026-11-27
### Fixed
- **Javis runs on Windows with Python 3.15 again.** Since 0.642.3, Windows machines on Python 3.15 died at startup, so the Update button rolled back to the old version. The patch that keeps the port open on Windows now takes Python 3.15's new argument, and on a Python it does not know yet it stands aside so the server still starts.
- **Machines patched by hand update normally.** If the updater reports a conflict in `server/accept_guard.py`, drop the local change to that file and press Update again.
### Improved
- **A failed update says why.** When the new version does not start, the updater reads that start's own log before rolling back, keeps its last lines in update.log and shows the error line on the Update screen, instead of only "the new version failed".

## [0.646.0] - 2026-11-27
### Added
- **Meta's Muse has its own card on the Models page.** Open "Connect another provider", pick Muse, name the account, paste its cookie, press Connect Muse. Muse joins the usage order like ChatGPT or Claude, drag it in as a fallback or pick it as the background model.
- **Several Muse accounts on one card.** One row per account: switch off or on, paste a new cookie when the session ends, remove. Needs Muse Gateway running on your machine or in Docker next to Javis.
- **Muse can do background work.** Muse cannot call tools by itself, so Javis teaches it to call them in text: read and write brain files and use your connections like every other brain. This is an unofficial route, and accounts used this way may be locked by Muse.

## [0.645.4] - 2026-11-26
### Fixed
- **Connectors added on claude.ai (Gmail, Calendar, Drive...) work again while Claude Code runs on the long-lived token.** Claude Code gives a `claude setup-token` token model access only, never claude.ai connectors. Now, when the machine still has a full claude.ai sign-in, Javis runs on it so every connector loads, and keeps the token as the backup: once the sign-in ends, that turn runs again on the token and bots and background work keep going. The Claude Code card on the Models page says whether claude.ai connectors are on or off, with a Turn on claude.ai connectors button for a one-time sign-in.
- **The ChatGPT browser sign-in asks for the same access as Codex.** It used to leave out ChatGPT apps and connectors, so Codex could not see them. Anyone who signed in this way signs in once more to get them.

## [0.645.3] - 2026-11-26
### Fixed
- **NotebookLM no longer signs out after a few hours.** The session you paste is now kept in the connection's own file, readable only by your account, so the cookies Google rotates are saved. Existing connections switch over on their next start, with no need to paste again.

## [0.645.2] - 2026-11-26
### Fixed
- **No more console errors after leaving the Tasks page or when the Skills panel is missing.** The Tasks auto-refresh stops cleanly once its page is closed, and the Skills panel exits early when its container is absent.

## [0.645.1] - 2026-11-26
### Fixed
- **Background jobs that need you now ask you instead of retrying in silence.** A workflow step that keeps failing its check, or a workflow waiting for your approval, becomes a question on the Tasks page and in the bell. Answer it and the job carries on.
- **Reminders and loops made in an assistant's chat run on that assistant's own model and thinking level.** A loop's check still runs on the background model. Thanks to @tunganh0990 (#1847).
- **ChatGPT knows its thinking levels right after Javis restarts**, without waiting for the Models page.
- **Javis on Windows no longer burns CPU when its port keeps failing to accept connections.** After each failure it waits a moment before trying again.

## [0.645.0] - 2026-11-26
### Added
- **Bots remember they are waiting for an answer.** When the bot or a staff member asks a customer something in a group and the answer comes an hour later (even a short one without a question mark), the bot still knows it is the answer and considers replying.
- **Bots send several short messages on Messenger, Zalo OA and Telegram,** as they already did on personal Zalo. A reply under a post stays one reply.
- **The gap between two owner bells is a setting** on the bot form (Auto-judge mode): blank means 10 minutes, 0 rings every time.
### Fixed
- **Owner bells are no longer lost.** If the customer sends more hard messages while waiting, Javis rings once when the gap ends, with how many there were and the latest one, unless you already answered the customer.

## [0.644.0] - 2026-11-26
### Added
- **A bot asks the staff contact, then tells the customer.** When a customer asks something only a person knows (a price, stock, a free slot, a delivery date), the bot sends the question with a short code to the staff contact and tells the customer it is checking.
- **The staff answers, the customer hears back.** A reply to the bot's message, or a message with the code, is passed on by the bot to the right chat in its own voice and written to the inbox. A question unanswered for 24 hours expires.
- **Pick the staff contact in the bot form.** One new field, picked from the personal Zalo or Telegram chats the bot serves. The bot needs Full power; with nobody picked the bot works exactly as before.

## [0.643.0] - 2026-11-26
### Added
- **Pick the mic and speaker for calls.** In Settings, Voice, pick the mic and speaker right beside Test mic and Test speaker. If the picked device is unplugged, Javis falls back to the system default. iPhone and Safari choose the speaker themselves, so only the mic list shows there.
### Improved
- **Messenger tells you when customers' messages do not arrive.** When the Page writes to several people and none of their messages reach Javis, the bot card shows a warning: Meta may only be delivering messages from people with a role on the app, so request Advanced Access for pages_messaging. It clears itself once an ordinary customer's message arrives.

## [0.642.5] - 2026-11-26
### Fixed
- **Bots remember the whole chat.** What staff write from the Zalo OA app, the Page inbox or the Javis inbox now reaches the bot, even in a chat the staff opened. Before, the bot answered as if it knew nothing.
- **Nothing is sent twice.** A photo, file or answer a tool already sent during the turn is not sent again at the end of it, on every channel.

## [0.642.4] - 2026-11-26
### Fixed
- **The Assistants page toolbar on a phone is one row.** The "New conversation" button that duplicated the header + is gone, "Documents & Learned" is just the paperclip, and the right panel toggle no longer drops to its own line.
- **The header + starts a new conversation with the chosen assistant** while the Assistants page is open.

## [0.642.3] - 2026-11-26
### Fixed
- **Javis on Windows no longer goes offline until restarted.** A connection dropped at the wrong moment, common right after the PC wakes up, used to make the server stop taking new connections while it kept running.
- **Fewer freezes with Grok.** Checking the Grok version no longer stalls the whole app for a few seconds.
- **The last 5 log files are kept** across restarts on Windows, so there is a trail when something goes wrong.

## [0.642.2] - 2026-11-26
### Fixed
- **Each chat window keeps its own model and reasoning level.** Changing one no longer moves other windows, the Models page or the assistant's file. A chat with an assistant runs at that window's own level, else the assistant's setting.
- **Picking a model in the composer no longer reorders the usage order.** The picked card used to jump to the top as the main model. The order now changes only on the Models page, and work only moves down to a fallback card when the one above is out of quota.
- **Background work follows the usage order.** It starts on the background model as set; when that runs out it goes to the main model, then fallback 1, 2... The main model used to come last.
- **When a card is out of quota, the card standing in runs at the level set for it** on the Models page, in chats, assistant chats, teams and chatbots.
- **Assistants working on their own keep their reasoning level.** Team turns on ChatGPT, Grok Build and Antigravity ignored it, workflow steps on API models ran with reasoning off, and chatbots followed the model card's level instead of the assistant's.
- **A Kanban job given to an assistant runs on that assistant's model and level**, no longer on the background model at "low".
- **Older chats with an assistant follow the assistant's current model.** Each chat used to keep the model copied when it opened, so changing the assistant's model changed nothing. A model picked by hand in a window still stays.
- **A ChatGPT turn no longer ends as an empty bubble with no reason.** When Codex stops midway or reports an error and then goes quiet, Javis says so; an empty answer is asked once more, then the owner is told to try another model.
- **Messenger docs:** describe the sign of a Meta app without Advanced Access (only Staff messages, customer names as numbers) and add an App Review template for `pages_messaging`.

## [0.642.1] - 2026-11-26
### Fixed
- **Zalo OA chats in the Inbox show the customer's name, not a bare id.** One refused name lookup used to leave the name empty until a restart. Javis now retries after 10 minutes, reads the name from the OA's message history when Zalo refuses the profile, and names older chats when the bot starts. A name the owner set is kept.
- **Chats the Page or the OA opened first (auto replies, greetings, ad messages) show the customer's name, not a long number.** On Messenger and Zalo OA. Older chats shown as a number are named when the bot starts.

## [0.642.0] - 2026-11-25
### Added
- **Open one Inbox conversation from a link.** A report with a `#ht=<conversation id>` link now takes you straight to that customer's chat.

## [0.641.1] - 2026-11-24
### Improved
- **Several members at work now take one row.** Their pictures sit side by side with "3 members are working"; tap the up arrow to see each one.
### Fixed
- **No more empty band under the input on phones.** The Teams page and the other pages now fit the real screen height, like the main chat.

## [0.641.0] - 2026-11-24
### Added
- **Pin messages to the top of a chat, like Zalo.** A pin bar above the chat shows the newest pin. "+N pinned" opens the whole list, and "..." offers "Move to top" and "Unpin". Tapping a pin goes to that message, even an old one not loaded yet.
- **Chatbot page:** any message, the customer's or yours, can be pinned. On a computer, hover a message and press the pin beside its time. On a phone, hold the message. A pinned message in a Zalo group survives the trim of old group messages.
- **Partners and Chat:** pinned answers (the pin under an answer) show in the same pin bar, which stays at the top while the chat scrolls.
### Fixed
- **The status line above a Chatbot page chat is no longer half hidden** when its sentence wraps to two lines.

## [0.640.0] - 2026-11-24
### Added
- **Conversations get a quick row: All, Messages, Comments.** A Facebook Page no longer mixes comments with Messenger chats, and each choice shows how many chats it holds.
- **A phone button keeps the customers who left a phone number.** It replaces "Has phone/email" in the Filter menu, and a saved old filter moves over by itself.

## [0.639.1] - 2026-11-24
### Fixed
- **Photos and voice messages sent to Zalo Bot no longer turn into 0-byte files.** When Zalo's server does not have the file yet, Javis waits a moment and asks again, still through the server's proxy as before. If it still fails, the bot says plainly it has not seen or heard it and asks the customer to resend, without guessing.
- **Files and videos sent over Zalo that the Zalo server is still preparing get a few more seconds**, instead of being reported as an expired link.
- **Videos without a duration in their header are sampled across the whole clip**, not reduced to one frame at the first second.

## [0.639.0] - 2026-11-24
### Added
- **Pick the default brain for Javis Gate.** The Javis Gate card on the Connections page has a brain selector: when claude.ai or ChatGPT does not name a brain, it reads and writes this one, instead of whichever brain you touched last. Leave it on "Brain used last" and nothing changes.
- **Outside AIs write to the right brain.** With several brains, ChatGPT and Claude ask you which one before writing, and every write result says which brain it went to.

## [0.638.1] - 2026-11-24
### Fixed
- **Stop now stops for good.** Messages typed while Javis was answering no longer start a new turn right after Stop; their line reads "Not run: the turn was stopped" and they stay in the chat to send again.
- **The stopped turn's "when done, continue" instruction and the chat's quota auto re-run are dropped too.** Background work keeps running and still reports when it ends; jobs of earlier turns and GitHub fix rounds are left as they were.

## [0.638.0] - 2026-11-24
### Added
- **Ask Javis to send images and files to a customer from chat.** Say "send Lan the price list" and Javis takes the image or file already in the brain (for example in `attachments/`) and sends it into that customer's chat, on its own channel, with a message if you want one. Sent images show in the inbox as with the + button.
- Only files inside the brain in use can be sent, never hidden folders. Messenger keeps its 24-hour rule as for text: past it, Javis says why and sends nothing.

## [0.637.1] - 2026-11-24
### Fixed
- **A background job's card in the chat now warns when its result was not checked.** The Tasks page already showed the yellow label, but the card in the chat still showed a green "done".

## [0.637.0] - 2026-11-24
### Added
- **Javis hears voice messages when it reads personal Zalo history.** A background job or brain reading `zalo_get_history` now sees what each voice message said, heard by the same ears as Telegram. Each message is heard once, so a job checking every 5 minutes costs nothing extra. Without an ear the message says why, so the sender is asked to type instead of guessed at.

## [0.636.0] - 2026-11-24
### Added
- **Store packs can add inbox channels.** A pack listing `provides.channels: [channels/<name>.py]` adds a channel to the Chatbot and Conversations pages without core edits. It loads only while the pack is enabled and its code still matches what the owner agreed to; changed code needs consent again. A pack can never replace a built-in channel, and a broken one only loses itself.
- **The install screen says what a channel may do.** Before agreeing, the owner sees that the pack adds an inbox channel, receives customer messages and replies under the shop's name, opens a public webhook, and runs code on the server.

## [0.635.1] - 2026-11-24
### Fixed
- **Empty background run outputs no longer count as done.** When a non-silent run returns blank output, the job gets one bounded retry and then blocks for review instead of reporting completion.
- **Unverified acceptance results surface an explicit warning.** When the automatic checker fails or returns invalid output, the completion notice and task card switch to a warning and explain that the result was not verified.
- **Preset completion criteria still run without preparation.** Jobs created with fixed acceptance criteria are checked against them even when the preparation step did not run.

## [0.635.0] - 2026-11-24
### Added
- **A + button in the inbox reply box sends images and files to the customer.** Pick one or more, see them above the box, press Send and they go out on the customer's own channel (Messenger, Telegram, WhatsApp, personal Zalo, Zalo OA, Lark, Slack, WeChat). The typed words go as the caption of the first one. What was sent shows in the chat right away. A Facebook comment takes images; an Instagram comment takes text only, so it has no + button. Up to 25 MB per file.
### Improved
- **The reply box hint is shorter**, "Type a reply, Enter to send", so it no longer wraps in a narrow chat.
- A comment thread's post card is only read again when the chat is opened, not while scrolling back through older messages.

## [0.634.1] - 2026-11-24
### Fixed
- **Personal Zalo bots no longer go quiet for 10 minutes after a long answer.** Later parts of the bot's own message were filed as the owner typing, so the bot stepped aside and skipped customers. Customer bots also find an Agent's documents when the path was saved from the drive (computers without sign-in).
- **Chatbot stats no longer count Javis's own messages as manual replies.** Messages sent with the inbox tool or a Zalo tool count as A.I., and the bot on duty no longer steps aside for them.
- **Codex can call Javis tools again.** Since Codex 0.163, background jobs on Codex had every hub tool refused; that works now. Background Codex jobs also start when the hub is off.
- **Notes from claude.ai land in the brain you are using.** Javis Gate no longer opens its notes conversation in the brain of a chat pinned long ago.

## [0.634.0] - 2026-11-24
### Improved
- **Antigravity shows its thinking while you wait.** The chat used to sit still for 12 to 18 seconds and then drop the whole answer at once. Now what the model is weighing appears from about second 4 to 7, updates every few seconds, and folds into the steps block.
- **Chats start and resume about 1 second faster.** Antigravity now runs through `agy`'s ACP mode, and existing chats carry on as before.
- An older `agy` without ACP keeps the previous way on its own, nothing to do.

## [0.633.3] - 2026-11-24
### Fixed
- **Record actual model execution and fallback evidence for background jobs.** Background job records and card payloads now retain the actual provider, model, original provider, and fallback reason across execution, failure, and input-wait paths, and clear stale fallback fields on clean retries.

## [0.633.2] - 2026-11-24
### Fixed
- **Team jobs no longer falsely mark as done when an assignment directive is malformed.** When a plan contains a broken or unclosed assignment block, the job stops with a clear error instead of finishing with zero work steps.

## [0.633.1] - 2026-11-24
### Fixed
- **Zalo bots no longer send work files by mistake.** At Full access (the owner's own chat with the bot included), files written during the turn such as logs, `.md` files and scripts in `/tmp` went out as images. A bot now sends only the images its reply embeds with `![](...)`.
- **Zalo OA bots can see the photos customers send.** A photo Zalo serves without an extension is saved as `.jpg`/`.png`; a photo not ready yet is fetched again, and if it stays empty the bot asks the customer to resend instead of saying it cannot see it.
- **Self-learning no longer overwrites a memory and flags fewer false conflicts.** An existing memory is never replaced by a summary. Shared labels like "GROUP:" or the heading the core writes for learned lessons no longer mark two unrelated memories as conflicting.

## [0.633.0] - 2026-11-24
### Added
- **Facebook and Instagram comment threads show their post.** A card under the chat head shows the post's picture, its first lines and a button that opens it, as Pancake does. A post with only a picture or video takes its attachment's title; when the Page may not read the post, the card still links to the comment. Older comment threads get their card the first time they are opened.

## [0.632.2] - 2026-11-24
### Improved
- **The GitHub card now describes the Javis OS app's new permissions.** The app asks for read and write on nearly every repository permission (not Administration), so Javis can rerun a CI job. If you installed the app earlier, accept the new permissions in the request GitHub sends you.

## [0.632.1] - 2026-11-24
### Fixed
- **The ChatGPT model list comes from the account in use.** With account 1 (a Free plan) switched off and a Plus account on, the Models page used to show only the 3 models of the switched-off account. The picker now shows every model of the account that answers your chats.
- **Opening the model picker loads a fresh list.** It used to keep an old list once it had one, so reloading the page or signing out changed nothing.

## [0.632.0] - 2026-11-24
### Improved
- **Antigravity answers as fast as Claude and ChatGPT from the second turn on.** Each chat keeps an Antigravity process running and resumes its own conversation, so later turns neither restart it nor reread all the rules and history: the first word arrives after about 2 to 3 seconds instead of 10 or more.
- **Antigravity remembers the whole of a long chat,** files it read and commands it ran included, instead of only the last 45,000 characters of history.
- On Windows a long question no longer detours through a context file. If Antigravity loses the thread, Javis sends the full context again within the same turn; set `JAVIS_AGY_RESUME=0` to go back to the old way.

## [0.631.6] - 2026-11-24
### Improved
- **Antigravity answers a few seconds sooner every turn.** The answer is final as soon as the model is done, without waiting 2 to 3 more seconds for Antigravity to shut down; a model with its depth in its name (such as `-high`) no longer gets Javis's extra "think it through" line, so the first word comes nearly twice as fast.
- **Antigravity's progress block says what each step does:** "Run command: git status", "Read file: wiki/a.md", the real tool name instead of `call_mcp_tool`, and a finished step stops spinning.
- **Text streams in on Telegram and dedicated bots** with Antigravity or Grok, instead of appearing all at once at the end of the turn.

## [0.631.5] - 2026-11-24
### Fixed
- Claude conversations no longer open new threads unnecessarily when a turn uses many tools, helping keep context and the process warm.

## [0.631.4] - 2026-11-23
### Improved
- **Javis restarts about 13 seconds faster.** The Docker image now ships its code precompiled, so an update no longer leaves you waiting before you can use it.
- **The chat turn right after Javis trims a long conversation no longer starts from cold.** Javis opens the new session ahead of time as soon as it knows the next turn needs one. Switch it off with `JAVIS_WARM_NEW_THREAD=0`.
- **The dashboard opens lighter.** The code for the Partners page, the Skill editor and the Messenger card loads only when you open those pages, about 10% less code to run at start. The three counters on the home screen also stop downloading the whole agent list.
- **Javis now records why a chat turn had to wait** (new chat, just trimmed, idle too long, settings changed), so the next fix lands on the real slow spot.

## [0.631.3] - 2026-11-23
### Improved
- **Windows installer signing can be tried with SignPath's test certificate.** The test-signed file is kept on the workflow run for checking, and the release keeps the unsigned file until the production certificate arrives.

## [0.631.2] - 2026-11-23
### Fixed
- **Javis no longer updates itself.** After fixing its own code and merging, the assistant used to run the Update button's steps by itself, so the machine moved to the new version with nobody pressing anything. Now it only says a new version is out and points you to Settings → Updates to press the button yourself.

## [0.631.1] - 2026-11-23
### Fixed
- **The Zalo OA webhook can be saved.** Zalo's Check button now gets 200 even before Javis has the OA secret key (unsigned events are still dropped and reach no bot), which ends the deadlock: Zalo shows the key only after the webhook is saved, and Javis needs the key to create the channel.
- **The Zalo OA and Messenger forms warn about a .ts.net address.** A Tailscale address only opens inside the tailnet, so Zalo cannot reach it (HTTP 408). The form says to use your own domain or a Cloudflare Tunnel.
- **Photos customers send on Zalo OA are no longer saved as 0-byte files.** Javis retries like a browser, tries the thumbnail, and when it still cannot download, keeps Zalo's original address in the message instead of saving an empty file.
- **Links customers share on Zalo OA are no longer lost.** A link card is read even when Zalo does not put the address under `url`, with its title and description.
- **A Store update really rings the bell.** The default "urgent only" filter used to file this notice under Filtered. Pressing it now opens the Store on the "has an update" group.

## [0.631.0] - 2026-11-23
### Added
- **Notifications learn from how you use them.** Every phone notification records whether you tapped or swiped it away. A kind you ignored 5 times in a row, or opened less than 20% of the time, stops buzzing, and Javis Core says so in one line in its chat. Undo it in the bell's filter. An urgent notice is never silenced this way.
- **A daily limit on buzzes**, 8 by default, set in the filter (5, 8, 12, 20 or no limit). Past it, what is not urgent waits for the digest; urgent still buzzes.
- **A digest at 11:30 and 17:30.** Notices worth a look but not urgent come as one buzz, for example "5 notices worth a look in the bell: Job results 3, Assistant suggestions 2". It can be turned off in the filter.
- **The bell's filter shows the last 7 days:** how many buzzes, the share you opened, the kinds opened least.
### Improved
- **Two notification lines that say something.** The first is the result with its number, the second is what you should do, or nothing. No more report cut off mid-sentence on the second line.
- **A chat answer is titled with its chat instead of "Javis"**, and its second line is the conclusion, not the opening. Each chat buzzes at most once in 10 minutes, and "Chat answers" has its own group in the filter to lower or turn off.
- **Urgent needs a reason:** an error to fix, money, a customer, a question waiting for you, or a deadline. Without one it is lowered to important. A job that claims urgent on more than half its runs loses it.

## [0.630.0] - 2026-11-23
### Added
- **Schedule Facebook Page posts into Facebook's own calendar.** Text posts, single photos and multi-photo albums take a scheduled time. The post waits in the Page's Meta Business Suite calendar instead of another tool's queue. A time with no timezone is read in yours, and a time too close (under 10 minutes) is refused with the reason before anything is sent.
- **New `fb_page_scheduled` tool lists posts waiting to go out.** Scheduled posts in order of their time, to check against a sheet or to find the id of one to cancel or edit.

## [0.629.2] - 2026-11-23
### Fixed
- **Teams that need approvals run on ChatGPT (Codex) even when Codex has MCP servers of its own.** One server outside Javis in `~/.codex/config.toml` (such as `node_repl`) used to refuse every Work step and send the owner to Claude Code. Javis now switches those servers off for that run only and leaves your config file as it is, as workflows already did.
- **Text-only team turns on Codex no longer report "code-mode host is disabled".** Newer Codex still offered the model its run-code tool with only the host off, so the model called it and told the team it could not read the config. Text-only turns now switch code mode off entirely.

## [0.629.1] - 2026-11-23
### Fixed
- **Grok Build and Antigravity chats no longer miss MCP servers you added straight to those CLIs.** Servers in `~/.grok/config.toml` or `~/.gemini/config/mcp_config.json` (Composio or Notion added to the CLI directly) could always be called, but Javis' tool search and connection list never named them, so the model said there was no tool. Both now name them and say to call them directly, like Codex and the Claude account connectors.

## [0.629.0] - 2026-11-23
### Added
- **Say "rerun the CI" and Javis reruns the PR's red jobs.** Javis follows the result as usual. The GitHub token needs Actions set to Read and write.
### Improved
- **A red CI job with no log on GitHub is rerun once on its own.** This is what a private repo out of Actions minutes or over its spending limit looks like. The fix round says why there is no log, so the model no longer guesses at a bug in the code.

## [0.628.10] - 2026-11-23
### Fixed
- **Codex chats no longer miss MCP servers you added straight to Codex.** Servers in `~/.codex/config.toml` (Composio or Notion added to Codex directly) could always be called, but Javis' tool search and connection list never named them, so the model said there was no tool. Both now name them and say how to call them directly, like the Claude account connectors.

## [0.628.9] - 2026-11-23
### Fixed
- **Pasting an image while a suggestion is showing no longer overlaps the image.** The grey suggestion follows the box when the attachment strip appears and pushes it down.

## [0.628.8] - 2026-11-23
### Fixed
- **The phone no longer buzzes while you read on the computer.** Every answer used to reach the phone even while that very chat was open on the computer, so talking and chatting made the phone ring non-stop. Each Javis tab now tells the server which chat you are viewing: while you are viewing it on any device, an answer in that chat pushes to no device. Once you step away (tab hidden, another app, no mouse or keyboard for 2 minutes) notifications work as before. Background results, reminders and urgent notices still arrive as usual.

## [0.628.7] - 2026-11-23
### Fixed
- **Tool search no longer misses apps behind Composio.** Composio shows only a few shared tools (search, run, connect an account) while hundreds of Gmail, Notion, Slack, GitHub... tools sit hidden behind them. Asking for "gmail" used to return Resend and "send a slack message" returned Zalo, so the model said the app was not connected. Javis now reads the apps you connected in Composio, puts the Composio gateway first with a two-step guide when you name one, and suggests a connected app when you only describe the job ("read my latest email").
- **Claude account connectors are found by the job, not only by name.** "Read my latest email" now points to the Gmail connector, "appointments this week" to Google Calendar, and a Composio connector on the Claude account matches when you mention Notion, Slack, GitHub...

## [0.628.6] - 2026-11-23
### Fixed
- **The Effort slider thumb is no longer off-center.** It stays in the middle of the track at any height and lines up with the stop dots.

## [0.628.5] - 2026-11-22
### Improved
- **The pinned folder and GitHub repos sit in a tray on top of the composer**, as in Claude's app. The tray has its own row, so a phone shows both names even when both are pinned.
- Under the composer only the model, Effort and the plan usage ring remain.

## [0.628.4] - 2026-11-22
### Improved
- **Phone: model, Effort and the plan ring are three buttons again**, as on a computer, in slightly smaller text so the whole model name fits. Each button opens its own sheet.
### Fixed
- **The Effort frame sits even.** "Recommended" moved up beside the chosen level, so no empty line is left under the slider.
- The model list no longer shows a cut-off strip of text above the search box while scrolling.

## [0.628.3] - 2026-11-22
### Security
- **Every GitHub connect, account switch and disconnect goes in the security log.** It names the Javis account, the real IP and the device, and alerts the owner. A token renewal by Javis is not logged.
### Fixed
- **A failed GitHub check now reads "Could not check" instead of a false "Not connected".** This covers the GitHub card, the chat box, Teams and the brain backup box, with the reason and a Retry button.

## [0.628.2] - 2026-11-22
### Fixed
- **Notices with a link no longer run past the card.** A bell card shows the link's words, not the whole address, and a long word wraps inside the card.
### Improved
- **The phone chat box has two lines.** The text box takes the top line, with plus, mic and send on the line below. A computer keeps one row. Applies to the main chat, Teams and Conversations.

## [0.628.1] - 2026-11-22
### Security
- **A lost password no longer lets a stranger create an account.** On a machine that had an owner, a missing password locks the account form for remote visitors. It opens only on the machine running Javis, or for 24 hours after `python tools/reset_auth.py`. A blocked try shows up as an alert in the security log.
- **With `JAVIS_ADMIN_PASSWORD` set, the account comes back at once** when the password goes missing, without a restart. Turning sign-in off on purpose still holds until the next start.
- **Saving settings can no longer erase the owner's password,** except through the sign-in off switch and the reset tool. A save that tries is blocked and raises an alert.
- **The security log records the visitor's real IP** behind Cloudflare and proxies, not Cloudflare's. The wrong-password lockout also counts per real visitor, so someone guessing passwords no longer locks the owner out too.
- Tests run on a machine in use no longer touch its real settings, brain folders or password.

## [0.628.0] - 2026-11-22
### Improved
- **Reading a chat back, you can tell the AI from people at a glance.** Each agent message shows that agent's own icon, its name and an AI tag. A person's message shows a person icon and their real name.
- Works on every inbox channel: Zalo, Messenger, WhatsApp, Telegram. Older messages stored as a plain "Bot" now show the chat's agent name.

## [0.627.0] - 2026-11-22
### Added
- **Extra Claude accounts use a long-lived token too.** **Add an account** and **Sign in again** on the Claude Code card now get a one-year token for that account alone (a link, then the code, as for account 1), so an extra account is no longer signed out midway. The token is kept encrypted in the account's folder and removing the account removes it. A turn on an account runs on that account's own token.
- **An account's row shows when its token ends,** and a week before, the bell reminds you once a day, naming the account.
### Improved
- **A token's days left are rounded up:** a fresh token reads "365 days left", not 364.

## [0.626.0] - 2026-11-22
### Added
- **Claude Code connects with a long-lived token, one way in.** The Claude Code card on the Models page now has a single **Connect Claude** button: Javis runs `claude setup-token`, shows the link, you sign in to claude.ai and paste the code, and Claude Code runs on that token. The old sign-in could run out midway ("this login reached its time limit") and stop bots and background work; the token is never signed out midway. **Paste a token** takes one made on another machine. The token is stored encrypted and never sent to the browser.
- **A reminder before the token ends.** Anthropic lets each token run for a year. The card shows the expiry date and the days left; about a week before, the bell reminds you once a day, and **Get a new token** is all it takes.
### Improved
- **The "Runs on" choice is gone from the Claude Code card.** To pay per use with an API key, use the separate **Anthropic (API)** card. A machine still on the old sign-in keeps working and gets a **Switch to a long-lived token** button; **Disconnect** also forgets the token.
- **Each extra Claude account runs on its own account,** never on account 1's token.

## [0.625.1] - 2026-11-22
### Fixed
- **Bots no longer post a model's sign-in error into a customer group.** When Claude Code's sign-in ran out it printed "Failed to authenticate: this login reached its time limit..." as an answer, and a bot sent it to a Telegram group as is. Every lost sign-in sentence (Claude Code, ChatGPT, Grok, Antigravity) is now stopped on every channel: the customer gets nothing, the turn runs on another connected model when there is one, and the owner's bell says to sign in again on the Models page.
- **A model signed in later is really used as a fallback.** The Models page lists a model connected later (for example Antigravity signed in with `agy`) at the end of the usage order, but Javis only tried the models saved in the order, so when Claude Code and ChatGPT both lost their sign-in, customer bots, background jobs and workflows never moved to Antigravity. Javis now walks the order the Models page shows. A team member whose own model cannot run also falls back to a model that can, not to a signed-out main model.
- **ChatGPT no longer signs itself out.** When Javis refreshed the ChatGPT token itself (a bot reply, an image, a voice turn, the model list), it saved the new token in its own settings only. The next Codex turn saw Codex's login file differ, took it for the newer one and copied the spent token over the new one, so OpenAI answered "refresh token was already used" and ChatGPT was signed out. Javis now compares when each pair was issued, writes the new pair to Codex's file at once, and never lets two refreshes of one token run together.
- **The owner's Telegram says a lost sign-in in plain words.** Instead of the CLI's advice to run a terminal command, the owner reads that the model lost its sign-in and to sign in again on the Models page, as on the web chat.

## [0.625.0] - 2026-11-22
### Fixed
- **Phone dictation records for real from the first press.** Javis remembers that the machine has a model that listens (ChatGPT, Groq, OpenAI, Gemini), so the phone records and lets that model transcribe, with a real wave, like the ChatGPT app.
- **The wave always moves while the phone listens.** Even on the browser's own recognizer. A wave that stays still means nothing is heard, and the note says how to fix it.
### Improved
- **Stop gives the text back almost at once.** Text a speech model heard is already punctuated, so Javis no longer waits for Claude Code or Codex to rewrite it, and only polishes it when a model answers in about a second.
- **A Gemini key now hears the dictation mic too,** and a Gemini main brain listens with its own model.

## [0.624.0] - 2026-11-22
### Added
- **Javis can run read-only scripts (`javis_code`).** The model writes a short Python script that chains several read calls (paging, looking up each order, joining two sources), computes, and returns only the result, so raw data no longer costs tokens in the chat.
- **Read only and isolated.** The script runs in its own process with no keys, no files and no network, and can call only plainly read-only tools through the usual permission checks.
- **Safe caps.** At most 40 calls and 120 seconds per run. If it cannot run, the model calls the tools itself as before. Turn it off with `JAVIS_CODE_MODE=0`.

## [0.623.0] - 2026-11-22
### Added
- **The number of images a bot sends per reply is adjustable.** The default stays at 4. A machine that needs more (showing a room or product samples) sets `JAVIS_BOT_MAX_IMAGES`, up to 20, then restarts Javis.
### Improved
- **The bot can step aside when staff answer from the Zalo OA app or the Page inbox.** It still does not by default. With a number in the bot's "Step aside after you type" box, after a staff member answers a customer there the bot stays out of that chat for that many minutes and then answers again by itself. The channel's welcome message and automatic reply do not count as staff.
### Fixed
- **The personal Zalo bot no longer says "no information" after you typed by hand.** The turn that hands the chat back to the bot carries a note from Javis, and that note leaked into the document search, so the search missed. The bot now searches with the customer's words only.
- **Facebook Pages uses the right connection.** With two Facebook Pages connections only the first was ever used, even after you turned it off. A connection that is off is now never used, and the Pages of every connection that is on can be seen and posted to. Meta Ads also skips a connection that is off.
- **Webhook instructions can be up to 5,000 characters.** Everything after character 2,000 used to be cut without a word. The box now stops at exactly 5,000.

## [0.622.6] - 2026-11-22
### Fixed
- **CI no longer hangs for 20 minutes now and then in the Webhook test.** The wait for the Webhook worker to go idle could fall into an endless loop on Python 3.12 (the version CI and the Docker image use), so a test run stood still until it was stopped. It happened about 6 times in the last 830 runs.
- The wait of the Incident desk had the same fault and is fixed with it. Nothing changes on screen.

## [0.622.5] - 2026-11-22
### Fixed
- **Qualified tool calls no longer fall back to a different account.** Calling a tool with an explicit source prefix that is unavailable now returns an error with suggested names instead of silently running a same-named tool on another account; bare tool names without a prefix still auto-resolve as before.

## [0.622.4] - 2026-11-22
### Fixed
- **Team steps and Kanban jobs retry on their own after a brief network drop.** Errors like "can't assign requested address" or a failed DNS lookup (getaddrinfo) after a Wi-Fi switch, waking from sleep or turning on a VPN now count as temporary, instead of blocking the whole job until someone presses Retry.

## [0.622.3] - 2026-11-22
### Fixed
- **Long answers ring the phone again.** Since 0.602.0 a long answer, a finished background job and a Javis Gate task sent no push, even with "notify every answer" on. The phone rings again when that chat is not on your screen. The bell in Javis stays as tidy as before.

## [0.622.2] - 2026-11-22
### Fixed
- **The Hostinger install link is smaller, so hPanel does not refuse it for its length.** `docker-compose.hostinger.yml` had been cut below hPanel's limit of 32,768 characters, but if hPanel counts the text after encoding it, the file was still over (35,485), because every accented Vietnamese letter in the comments costs six characters. The comments are now short, in English and ASCII only: the file is 23,917 characters, and about 25,000 once encoded. Every setting is unchanged, and the explanations moved to `docs/dev/hostinger-compose.md`.

## [0.622.1] - 2026-11-22
### Improved
- **The chat box sits lower, closer to the bottom of the screen.** The extra empty space under the model row is trimmed on Home, Chat, Coding and Agents.

## [0.622.0] - 2026-11-22
### Added
- **Javis can click and fill forms with a stored cookie.** The Cookies page used to let Javis read pages only. Now Javis puts the sign-in into the browser (the Playwright connection) and works on the page like you would. The Playwright connection must be added on the Connections page.
- **A risk warning when you add a cookie.** The add form says plainly that Javis acts for real with your account and that the risk is yours, with the detail behind the (i) button.
- **Each card has a "Let Javis click and fill forms" switch.** Cookies stored earlier stay read-only until you turn it on. Switching it off or deleting the cookie also removes the session from the browser.
### Security
- **Customer chatbots cannot use the signed-in browser.** Once the browser holds one of your sign-ins, customer chatbots lose that browser connection.

## [0.621.0] - 2026-11-22
### Added
- **A clear X to remove a repository.** The repository chip under the chat box has an X: one tap removes it. In the picker, every chosen repository has its own X too. The pinned folder chip next to it and the repository chip on the Teams page get the same X.
- **Harder to tap the wrong thing.** A chosen repository no longer drops when its row is touched, only its X removes it. Any other repository shows a plus: one tap adds it.
### Fixed
- **A repository no longer "jumps back" to the old one.** Switching to another repository while the old one held unsaved changes used to be refused as a whole, so the new pick was lost too. Adding and removing are separate now, and the new pick always stays.
- **No more dead end on a repository with unsaved changes.** Javis asks right on that row: keep it, or remove it and delete the changes. Before, there was only an error with a server path and no way to remove it.

## [0.620.1] - 2026-11-21
### Fixed
- The chatbot reply picker opens on direct messages when choosing who it should reply to. People and groups have separate search results.

## [0.620.0] - 2026-11-21
### Added
- **Block, Leave group and Delete right in a chat's Info panel.** The three actions of the "..." menu in the list now sit at the foot of the Info panel, with the same words and the same small line saying whether it also happens on Zalo or the Page.
- **Leaving a Zalo group also deletes its chat from Javis.** It used to stay under the Hidden filter. The confirmation says so before anything happens.
### Fixed
- **A deleted chat no longer comes back by itself.** After a delete, the chat's old messages (Zalo re-reads its buffer after every restart) rebuilt the very chat just deleted. Now only a message sent after the delete opens it again. The deleted row no longer flickers back in the list for a few seconds either.
- **Blocking or unblocking the open chat updates the chat header and the Info panel at once.**

## [0.619.2] - 2026-11-21
### Fixed
- **Background jobs no longer stall on criteria a machine cannot meet.** The specifier could write done-criteria such as listening to voice lines, approving, uploading a 67 MB file through a 10 MB tool, or another job's step, so a job that had finished its real work failed the check on every run. The specifier now knows what the background engine can reach and moves those steps to a **Left for you** section on the job card, outside the acceptance check.
- **The checker no longer sends a job back for steps only a person can do.** When every unmet criterion needs a person or is past a tool's limit, and the worker said why with the file path, the job counts as done and those steps move to "Left for you". The result message lists them too and rings so they are not missed.

## [0.619.1] - 2026-11-21
### Fixed
- **The plan usage ring no longer stays red after switching models.** Picking another model, or finishing a normal turn, rereads the meters at once instead of keeping the old red for up to an hour.
- **One model hitting its own limit no longer paints the whole plan red.** When only Opus or Fable is refused, the ring follows the 5-hour and weekly meters and a short line names that model.

## [0.619.0] - 2026-11-21
### Improved
- **The chat box is one row, like Claude.** Inside it only +, the text box, the mic and send remain, all on one centre line.
- **Model, Effort and the usage ring move under the box, on the right.** The pinned folder and the GitHub repos share that row, on the left.
- **With both a folder and repos pinned, a phone shows them as icons** so nothing is cut; one pin alone keeps its name. A tap still opens the picker.

## [0.618.0] - 2026-11-21
### Added
- **Claude Code and Codex sessions are saved into Javis automatically.** Each finished turn, your prompt and the agent's final answer, appears in History as "From Claude Code: ..." or "From Codex: ...", and feeds self-learning.
- **Setup is one "yes".** Connect Claude Code or Codex to Javis Gate and it asks whether to turn on Javis Sync; say yes and it installs itself on that machine, no command to type and no token to copy.
- **No quota spent, nothing lost.** Javis runs no model for it, API keys are masked before saving, and turns wait and resend when Javis is off. Its token can only save chats, nothing else.

## [0.617.1] - 2026-11-20
### Fixed
- **Facebook cookie cards load pages again.** When a page is opened with a card from the Cookies page, Javis now sends the navigation headers a real browser sends (`Sec-Fetch-*`, `Accept`, `Upgrade-Insecure-Requests`). Before, Facebook answered 400 before it even read the cookies, so a live sign-in still showed "last load failed".

## [0.617.0] - 2026-11-20
### Added
- **Two-way brain sync links through the signed-in GitHub account.** On the Self-learning page, press Connect GitHub, then Create a private repo or Pick an existing one. No token to make, no URL to paste.
- **Linking syncs right away and turns automatic sync on.** A second machine that picks the same repo pulls the brain down.
- **A pasted token keeps working as before,** with a button to move onto the signed-in account so the token never runs out.
### Improved
- The Auto and Sync images switches take effect at once, no Save needed.

## [0.616.0] - 2026-11-20
### Improved
- **In Telegram groups with topics, the bot answers in the topic the question was asked in** instead of piling everything into General. In a group the answer also quotes the message it answers, so a busy group can tell who it is for.
- **When a customer sends several photos at once, the bot answers once** and looks at the whole set, instead of answering in two or three separate turns.
- **The bot watches videos customers send** (a few frames, plus the speech when a speech-to-text key is set). Locations, contacts, stickers and polls also reach the bot; before, they were ignored.
- **When Telegram rate limits, the bot waits and sends again**, long answers split at paragraph breaks, and videos the bot sends play right in the chat.

## [0.615.0] - 2026-11-20
### Improved
- **Messenger bots know which ad a customer came from.** A click-to-Messenger ad, an m.me link with a ref, or the chat box on a website: the bot sees the ad title or the link's ref, even when the customer reopens an old chat from an ad and types afterwards.
- **The bot watches videos customers send** (a few frames, plus the speech when a speech-to-text key is set) instead of only receiving a link it cannot open.
- **Stickers and the like button (👍) are understood as reactions**, no longer downloaded and described as a photo. On Instagram, the bot knows when a customer replies to the account's story or mentions it in theirs.
- **When Messenger rate limits or has a temporary send failure, the bot waits and sends again** instead of losing the answer.

## [0.614.1] - 2026-11-20
### Fixed
- **Reopening a chat no longer shows an old copy silently.** When the server is slow or fails, the chat says it is showing the copy kept on this device, with a Retry button, instead of passing the old messages off as current.
- **A chat that never finishes loading now says so.** After a few seconds Javis says the chat is taking long and offers Retry.
- **One message that fails to draw no longer hides the ones after it.** It shows as plain text, the rest of the chat is complete, and the error is logged on the Health page.

## [0.614.0] - 2026-11-20
### Improved
- **WhatsApp bots read catalog orders.** Before, when a customer sent their cart the bot ignored the whole order. It now sees each product, the quantity, the total and the note. Shared contacts, WhatsApp Flow forms, and a location's name and address also reach the bot.
- **The bot knows which ad the customer came from** (click-to-WhatsApp ads) and which catalog product they are asking about, so it can answer to the point.
- **A paused bot, or one you have taken over, no longer shows the customer "typing..." and then says nothing.** The indicator only appears when the bot is really answering.
- **When WhatsApp rate limits, the bot waits and sends again**, videos go out playable in the chat, and an image too large for WhatsApp goes as a document instead of failing.

## [0.613.0] - 2026-11-20
### Added
- **The Account page has a "Forgot your current password?" line** right under Change password. On Windows and Mac it opens the install folder with the reset file selected, so a double-click is all it takes. On a VPS, Docker or Hostinger it shows the reset steps.
- **Mac gets `reset-auth.command`**, doing what `reset-auth.bat` does on Windows: clear the old password so you can set a new one.
### Fixed
- **The reset file no longer reopens the first-run wizard** (models, channels and API keys stay), and on a Mac the old password no longer comes back at the next start.

## [0.612.0] - 2026-11-20
### Improved
- **Slack bots answer in the right thread.** Before, if someone wrote in another thread of the same channel while the bot was answering, the answer could land in that other thread. Every answer now goes back to the thread of its question.
- **Customers continuing an old thread are still answered after Javis restarts**, instead of being treated as people talking to each other.
- **The inbox shows Slack channel names** (for example #sales), and the bot reports being added to or removed from a channel, like Telegram. Text such as `a < b`, `@Kim` and links now reaches Javis exactly as typed.
- **When Slack rate limits, the bot waits and sends again** instead of losing the rest of the answer. Apps made from the older guide keep working; for channel names, paste the new manifest and reinstall the app (docs/en/29-slack-whatsapp.md).

## [0.611.0] - 2026-11-20
### Added
- **Connect Asana.** The Connections page has an Asana card on the official V2 MCP: Javis finds and reads tasks, projects and due dates, creates and updates tasks, and adds comments. Sign in from the dashboard; works on a VPS too.
- You create an Asana MCP app once (about 5 minutes); the card walks you through it. It starts at Read-only.

## [0.610.2] - 2026-11-20
### Fixed
- **Asking Javis to fix Javis's own code no longer ends in "cannot write to blogminhquy/javis-os" on a user's install.** Every install used to clone the official repo, edit it for a whole turn and only fail at the push. Now an install without write access clones and edits nothing: Javis writes the bug report and suggested fix and hands you a link to a prefilled issue for the developer. Read it, press Submit, no token or extra access needed.

## [0.610.1] - 2026-11-20
### Fixed
- **Telegram bot chats (and every other bot channel) show again in the history of the partner the bot uses.** A bot whose record held another spelling of the same brain (a full path from an older version, a trailing slash, or a brain folder that moved) answered as usual, but its chats never reached the partner's History column. Javis now matches the brain the chats are actually stored in, and a partner name with Vietnamese accents matches even when its file was made on macOS.

## [0.610.0] - 2026-11-20
### Improved
- **Mark the open chat as unread.** The "..." menu of the chat you are reading now has this option too. The red dot shows at once and stays until you open another chat and come back, so unfinished work is easy to flag for later.

## [0.609.1] - 2026-11-20
### Fixed
- **Self-learned profiles no longer say "shop owner".** A profile now calls the person in the chat the subject and describes them, for example how they are addressed and how they refer to themselves, which fits bots that are not used for business too. Existing profiles change at their next update.

## [0.609.0] - 2026-11-20
### Added
- **Leave a Zalo group from the "..." menu of the Conversations page.** The chat history stays in Javis, under the Hidden filter.
- **Block is offered on every channel.** Messenger and Zalo block on the platform; other channels block in Javis: the bot goes quiet, the chat is hidden and new messages do not bring it back.
- **Unblock** for a blocked chat, which restores its previous reply mode.

## [0.608.0] - 2026-11-20
### Improved
- **The Plugins page is rebuilt in the Tasks page style.** A left column filters by status and source, All is one list sorted by name, and your own tools and Javis Store tools carry a tag.
- **Each row shows only the name, one line of description, the permission in plain words and a switch.** Tap a row for its commands, version and Remove. Remove asks first on the page and can be undone.
- **One "Add a tool" button gathers the three ways in:** Javis Store, asking Javis in chat, and a .zip file. The "Install from .zip" button still stands on its own beside it.
- **The browser and the offline listener moved to "Software on this machine"**, and their Remove button is no longer solid colored. On a phone the left column becomes a row of chips with a round + in the corner.

## [0.607.2] - 2026-11-20
### Fixed
- **The chat folder's red dot shows only for a chat that has finished and is unread.** A chat still working shows its spinner and no longer lights the folder, the "Ungrouped" row, its own row or the side menu. The chat open on screen is not counted either. The dot appears once a run ends and you have not looked at it.

## [0.607.1] - 2026-11-20
### Fixed
- **The personal Zalo bot reads link cards.** A link someone sent (shown by Zalo as a card with a title and a picture) was filed as "other", so the bot skipped it, even when the sender tagged the bot. A link card is now read as a text message with its title, description and link.
- **The inbox and the history keep the link.** A link card no longer shows only the page's description: the link itself is there too, also for messages brought back from the history (javis-zalo 1.14.0).

## [0.607.0] - 2026-11-20
### Improved
- **"Ungrouped" gets a red dot too.** A chat in no project with an unread reply now puts a red dot on Ungrouped in the project picker, just like a project. Reading it or moving it into a project clears the dot.

## [0.606.1] - 2026-11-20
### Fixed
- **Connecting a second Zalo account no longer cuts the first one off.** Two reports on 19 and 20/11/2026: one bot per account in two brains, and right after the second account's QR was scanned the first bot's card read "Another session of this account keeps taking the Zalo connection" and the bot missed most messages, with no Zalo Web open anywhere.
- **Scanning the QR with an account that is already connected is refused right away**, instead of adding a second connection. The message names the connection that holds that account. To connect another account, open the Zalo app signed in as it and scan again.

## [0.606.0] - 2026-11-20
### Improved
- **Javis finds the right tool far more often when many sources are connected.** Everyday requests such as "today's POS revenue", "Zalo message history" or "Google Ads cost" now reach the right tool, even when tool descriptions are in English. On 55 real test requests, hits rose from 20 to 55.
- **Naming a source lists its tools**, and several accounts of one kind (three POS shops, two Zalo accounts) share one line instead of crowding out other tools.
- **Calling a tool without its source prefix or with a typo still works** when only one tool matches; with several matches Javis names them to pick from. Search results are also shorter, so tokens stay low.

## [0.605.0] - 2026-11-20
### Improved
- **Unread chats move to the top of the history.** Every chat with a red dot now sits in an **Unread** group right under Pinned, even an old one that used to be on a later page. Once read, it goes back to its place by date.

## [0.604.0] - 2026-11-20
### Added
- **A team's Info tab is short again, like Zalo.** Pictures, Files and Links each show only the newest few, with a **See all** button.
- **Storage view:** See all opens right in the side panel, with Pictures, Files and Links tabs, a search box that ignores accents, rows grouped by day and 20 per page.
- Each file shows a coloured tile with its extension, its size, and **File is gone** when it was deleted or moved. Teams with more than 200 files can now see all of them.

## [0.603.1] - 2026-11-20
### Fixed
- **Zooming a chat image no longer pushes it to the left.** At actual size, a picture smaller than the screen stays centered, and a larger one opens at the spot you clicked.

## [0.603.0] - 2026-11-19
### Improved
- **The Learned and Documents tabs now show 20 items a page.** A long list gets a search box (ignores Vietnamese marks) and the Add button sits at the top, so adding never means scrolling to the end.
- **Learned notes are easier to scan.** Filter by Fact, Decision or Term; each kind has its own colour; your own notes carry an orange bar on the left.
- **Edit notes, lessons and document descriptions in a roomy box.** It replaces the browser's one-line prompt: the whole text shows, with a character count, the note type, and Ctrl+Enter to save. On a phone it slides up from the bottom.

## [0.602.1] - 2026-11-19
### Fixed
- **Calling `javis_team` no longer says "does not exist" when the hub runs in lazy mode.** With many tools the hub hides most behind its search tool, but assistants call them by name and got an error. A call by name now reaches the right tool, through the same permission layer. The quick reminder cancel works again in lazy mode too.

## [0.602.0] - 2026-11-19
### Improved
- **A much quieter bell.** Answers in chats, partner chats and teams no longer go to the bell. A **red dot** on Chat, Partners and Team in the menu shows them instead, like the dot already on each chat.
- **Scheduled jobs no longer ring on every run.** The result still reaches its chat or Telegram; the bell rings only when the job fails for good, or when the run itself finds something you must act on.
- **Readable notice titles.** Each run writes a short headline about its result instead of "Checking...", and the card no longer repeats the title below it.

## [0.601.0] - 2026-11-19
### Added
- **Links Javis sends on personal Zalo show a preview card.** A message with a link now shows the page's title, description and image under the text, as when a person types a link in the Zalo app. Before, it was a bare link. Owner report, 19/11/2026.
- **Links Javis sends on WhatsApp show a preview card too.**

## [0.600.1] - 2026-11-19
### Fixed
- **/goal and /plan work at the end or in the middle of a message.** They used to work only at the start, so "...do it for me /goal" went out as a plain chat. The rest of the text becomes the goal.
- **Skills, agents and workflows installed mid-conversation can be called with "/" mid-sentence right away.** The page reloads its list before sending when it meets an unknown name, instead of treating it as plain text.
- **Agent and workflow names work without the prefix.** "/seo-pro" opens the seo-pro agent, same as "/agent-seo-pro".
- **Punctuation right after a command no longer hides it.** "/viet-email," and "/goal." are still recognized.

## [0.600.0] - 2026-11-19
### Added
- **A link that opens one task.** An address like `#task=<id>` opens the Tasks page and then that item: one of your own tasks (`m:`), a reminder (`r:`) or a job Javis does (`k:`). An outside page such as a home-made dashboard can lead straight to a task instead of only to the Tasks page.

## [0.599.0] - 2026-11-19
### Added
- **The bot learns from replies you confirm.** The draft box in the Inbox has a "Bot learns this" tick, on by default. Sending a reply that carries your order, or one you rewrote, saves it to the Agent's documents (file `tri-thuc-chatbot/<agent>.md`). Next time another customer asks the same thing, the bot answers the way you confirmed. Untick it for something about one customer only.
### Fixed
- **The reply draft button follows the owner's order.** Type "schedule confirmed 8pm on the 21st and 22nd" and press draft: the reply gives that schedule instead of "I have no confirmed schedule yet" just because no document had it or the bot earlier said it was checking. The owner's order is the newest word, above the documents and the chat history, with no list of banned phrases. Rewrite follows it too.
### Improved
- **"AI draft" is now "Javis draft"** on the composer button, the mode above the chat and the lines of the draft.

## [0.598.1] - 2026-11-19
### Fixed
- **Bot cards show the Facebook Page name instead of its numeric ID.** A Page added by pasting its token only stored the ID, so the channel chip showed a string of digits. Each time the bot starts, Javis now keeps the Page's real name and the chip shows it. A label you set yourself (a short name) still wins, and the ID shows when you hover the chip.

## [0.598.0] - 2026-11-19
### Added
- **Ask Javis in chat to run a script on a schedule.** For example "run check_shop.py every minute": the job runs the script directly with no model, so it is cheap and can run every minute.
### Improved
- **A scheduled job keeps its whole result, no longer cut at 2,000 characters.** The next run still reads only the start, but now knows it was cut.
- **A repeating job that skipped runs shows "N missed" on the Tasks page.** Before, when one run was late or long, the next ones were skipped and nobody knew.

## [0.597.0] - 2026-11-19
### Added
- **A team job that waits for you can be answered, not only retried.** Press **Reply** next to Retry: "Go on" has the member do the step again with your answer, "Ask back" asks first and the job keeps waiting.
- Both the answer and the question show in the team chat under a quote of why the job stopped, so it reads clearly later.

## [0.596.0] - 2026-11-19
### Added
- **Javis can message a customer straight from chat.** Ask "tell Lan size M is in stock" and it finds the chat in the inbox and sends through that chat's own Messenger Page, Instagram, Telegram or Zalo bot, as if you typed it in the inbox. Before, Javis said it had no Messenger send tool and asked you to paste the message yourself.
- **The message is recorded as yours, and that chat's bot keeps running.** Only you can ask for this: a customer talking to a bot can never read or message other customers, and Javis sees only the chats of the brain in use.

## [0.595.2] - 2026-11-19
### Fixed
- **Workflow jobs on the Tasks page wait for the plan to reset.** A step that hit an exhausted subscription used to retry at once, spend all three attempts in seconds and get stuck. The job now waits until the plan resets, and the wait does not count as an attempt.

## [0.595.1] - 2026-11-19
### Fixed
- **Javis Store is no longer blank when no password is set.** Installing a pack needs a real sign-in, so the Store was shut with no reason given. It now says a password is needed, with a Set a password button that opens the Account page.

## [0.595.0] - 2026-11-19
### Added
- **Chat draws math formulas.** Formulas written as `$...$`, `$$...$$`, `\(...\)` or `\[...\]` now show as real fractions, roots and powers instead of raw code. KaTeX loads only the first time a formula appears; offline, the source text still shows. Money like "$5 and $10" is left alone.

## [0.594.0] - 2026-11-19
### Added
- **Page videos post with a cover image.** The video tool takes a .jpg/.png thumbnail and can post as a Reel. The result says plainly whether the cover was set.

## [0.593.3] - 2026-11-19
### Fixed
- **Codex model lists include newer installed versions.** Javis compares the Codex CLI on `PATH` with the version installed in the user directory so newer models are not missed.

## [0.593.2] - 2026-11-19
### Fixed
- **Javis no longer gets stuck dropping connections because a stray copy holds its port.** On a Mac the copy launchd manages now stops a stray Javis and takes over; any other extra copy exits at once, before its startup runs.
- **Updates on a Mac always restart through launchd**, even when the launchd check fails, so they no longer leave a copy running outside launchd.

## [0.593.1] - 2026-11-19
### Fixed
- **Approving a workflow step on the Tasks page runs the workflow on, with no second approval request.** Each answer used to start the workflow again from step one, so it stopped at the same step again. Now "Approve", "ok" or "yes" carries on from that step. A change request still makes the workflow redo the work with it, as before.

## [0.593.0] - 2026-11-18
### Added
- **Bots read the files staff send customers on Zalo OA and Fanpage.** A PDF, Word or Excel quote, or a photo, sent from the OA app or the Page inbox now shows in the Inbox (labelled Staff) and the bot knows what it says when the customer asks about it. Photos are read by a connected brain that can see.
- **Bots read the PDF, Word and Excel files customers send**, instead of only knowing "there is a file".
### Improved
- **One step to turn it on:** for Zalo OA, enable the `oa_send_text`, `oa_send_image` and `oa_send_file` events in the app's Webhook section. For a Fanpage, click **Repair** on the checklist so Javis turns on `message_echoes`.

## [0.592.2] - 2026-11-18
### Fixed
- **New Zalo groups get their name.** The Zalo layer (javis-zalo 1.12.0) only loaded group names once at start-up, so a group the account joined later showed as "Group …" with the end of its id until a restart. The first message from an unknown group now looks its name up, and a renamed group is updated too.

## [0.592.1] - 2026-11-18
### Fixed
- **The Chatbot group picker no longer shows bare ids.** A ticked group hidden by the search box, or older than the 80 latest chats, used to show as a long number. Every group now keeps its real name from the inbox, and a group with no known name reads "Group …" with the end of its id.

## [0.592.0] - 2026-11-18
### Improved
- **"AI reply" and "Rewrite" in the inbox now show what the AI is doing.** Where the draft will appear, an "AI is writing" box shows a pulsing icon, the current step (reading the chat, checking documents, looking at the customer's photo, writing the reply), the seconds so far and three moving lines. Past 25 seconds it calmly says the AI is still writing, so nobody thinks it broke.
- **Drafts come a little faster:** the document lookup, the plugin context and the look at the customer's photo now run together instead of one after another.
### Fixed
- **Waiting icons on the Chatbot page spin again.** The "AI is writing..." button, the draft's Send button, the mic while transcribing and the customer profile card used to stand still.

## [0.591.1] - 2026-11-18
### Improved
- **A partner's unread count sits on the bottom left of the avatar.** The time keeps the bottom right corner to itself, rows breathe on a phone, and the collapsed avatar strip on desktop now shows who has new messages.

## [0.591.0] - 2026-11-18
### Fixed
- **Opening a team no longer hangs on "Loading the team's messages".** Each open used to add up every model call the team ever made, slower the older the team, although the page no longer shows those figures. Opening a team skips that now.
### Improved
- **A team loads only its latest messages, and older ones as you scroll up.** Near the top of the chat the next page loads by itself and you stay on the same message, like the main chat and the Chatbot page. A "Loading older messages..." line shows meanwhile.

## [0.590.0] - 2026-11-18
### Improved
- **Background jobs on an API-key engine send about 60% fewer fixed tokens.** Kanban jobs, loops and reminders that do work carry a short background rule set instead of the whole chat rule set in every tool call. Every rule about acting stays: do exactly the job within its permission level, never invent numbers, report to whoever assigned it, no empty promises, no jobs created unasked, new plugins always off. Tested with a real model on 7 sample background jobs: results on par with the full rules.
- **Subscription engines are unchanged.** Claude Code, ChatGPT, Grok and Antigravity keep the full rules. It starts on about 10% of background jobs and follows the Off level.

## [0.589.2] - 2026-11-18
### Fixed
- **The estimated saving on the Usage page now matches what is really sent.** Optimized used to count only the short rules and forgot the base that still goes with them (the chat channel rules included), so the page claimed 84% for every brain. Now an API-key brain sees the real figure, and a subscription plan (Claude Code, ChatGPT...) sees plainly that the full rules stay and only memory and skills load the relevant parts.
- **The running total of tokens saved no longer counts every Max-level turn as a shortcut turn.** Only simple questions take the shortcut, so the total uses the Optimized price; the measured part of the page still shows what the shortcut really saved.

## [0.589.1] - 2026-11-18
### Fixed
- **A full local test run no longer turns itself red the next time.** The turn ledger file (`turn_ledger.sqlite3`) that tests create in `server/` is now ignored by git like the other runtime stores.

## [0.589.0] - 2026-11-18
### Improved
- **Long skills load selectively, chosen by Javis before loading.** For a menu-style skill such as the agent/loop/plugin builder, Javis loads only the part a request needs plus every rules section (and any part it says to create first, such as the agent template for a workflow), about 47-63% lighter. Measured with a real model on 7 kinds of request, answers as complete as with the whole skill.
- **Every language alike.** The choice does not lean on Vietnamese or English: it reads every script (Chinese, Japanese, Korean and Thai included), matches words with inflected endings (Russian, German, Turkish, Korean), and finds filler words from the skill itself. When someone asks in another language than the skill, the model sums up the task in the skill's language so Javis picks the right part. When unsure it loads the whole skill as before, and a skill that is one procedure always loads whole.
- **Learns from use.** A part the model keeps fetching is loaded up front next time. It starts on about 10% of chat sessions and follows the Off level.

## [0.588.0] - 2026-11-18
### Improved
- **A message added in a team is read at once.** A member still writing the answer to the previous message stops and answers both together, the newest one first in priority. No more waiting for the earlier answer before the next message is read.
- **A deputy busy with a step of a job reads the new message at its next step,** so the way of working can change mid-way. The status line says "Read mid-way".
- **An answered approval request stops ringing.** Approve, Change, Reject or a Reply question on the card turns its notice in the bell read. A request that expires or is cancelled does too.
- **The deputy stands out in the team settings:** right under the owner, on a tinted row with an accent edge and a star badge.

## [0.587.0] - 2026-11-18
### Improved
- **Long turns cost fewer tokens, on every brain.** When the model calls the same tool with the same arguments and the result is identical, it gets a one-line reference instead of the whole text again. The tool still runs every time, so changed data always reaches the model in full. For Claude Code and Codex this happens at the hub, and Javis forgets the turn's record whenever they compact their conversation.
- **Leaner JSON.** Indented or escaped JSON results are written compactly with the same content. Files, terminal output, web pages and skills stay exactly as they are.
- Choosing **Off** on the Usage page turns both savings off. What they save shows in the tool results line of that page.
### Added
- **Before-and-after meters** for developers: `tools/token_bench.py` measures the characters a turn sends to the model, and `tools/quality_eval.py` runs a set of questions through a real Javis and compares how complete the answers are between two runs.

## [0.586.1] - 2026-11-18
### Improved
- **The button to tagged messages now sits at the top.** A round button with an up arrow and "@" plus the count under it, like Zalo, since the tagged messages are usually above. Showing or hiding it never moves the messages you are reading.

## [0.586.0] - 2026-11-18
### Added
- **An @ button in team chats.** When an assistant tags you and the message has scrolled out of view, a round @ button with the number of waiting messages shows at the bottom right. Tap it to jump to that message, tap again for the next; it hides once you have read them or replied.

## [0.585.0] - 2026-11-18
### Added
- **The Team tab shows each member's model.** Under each assistant's name is the engine and model it runs on, marked "Main model" when it has no model of its own, so the whole team is easy to keep an eye on.

## [0.584.2] - 2026-11-18
### Fixed
- **The team Info tab no longer stays on "Loading...".** A team that opened on Jobs now shows its images, files and links as soon as you switch to Info.

## [0.584.1] - 2026-11-18
### Fixed
- **Locking the phone no longer hides the answer.** Ask on the phone, lock it, and when you come back Javis pulls in the answer that finished while you were away, no need to ask again or keep the screen on.
- **A home-screen app that was closed shows the full answer when reopened.** The chat used to show only the old copy kept on the phone until you opened it again from History.

## [0.584.0] - 2026-11-17
### Added
- **Background jobs can carry fixed done-criteria.** A job a script or workflow hands out every day keeps its wording and is checked against exactly those criteria, so it no longer passes one day and sticks the next.
### Fixed
- **A background job that answers `[SILENT]` finishes quietly**, like reminders: no more "nothing to report" messages on every run, and the automatic check no longer fails it.
- **Editing a schedule changes its permission level, who gets the result and the spoken note.** Javis used to say "updated" while the old level stayed.
- **Short wikilinks like `[[log]]` open** even when many files mention the word. When an approval team refuses ChatGPT on Docker, the message now says how to turn the sandbox back on.

## [0.583.0] - 2026-11-17
### Added
- **Notify every answer when you are not viewing that chat.** Turn on the new box under Push notifications in the bell: when Javis finishes an answer the phone rings if you switched to another app or opened another chat. Viewing that chat keeps it quiet. Tapping the notice opens the chat.
### Improved
- **The long-turn notice is no longer swallowed while you are in another chat.** It used to stay quiet whenever Javis was open; now only when the screen shows that very chat.

## [0.582.1] - 2026-11-17
### Fixed
- **The / skill list in a team chat no longer overlaps.** Each skill shows one line of name and one of description, a long name ends in "...", and the list scrolls when long.

## [0.582.0] - 2026-11-17
### Added
- **Answer an approval card in the team chat.** The card has two big buttons with icons: Approve and Reply. Reply opens
### Improved
- **A tidier approval card.** The deadline reads "5 h left" at the top next to "Waiting for you"; evidence and calls fold

## [0.581.1] - 2026-11-17
### Improved
- **The "Add Javis to your Home Screen" prompt no longer pops up right after you sign in.** It used to show 12 seconds

## [0.581.0] - 2026-11-17
### Improved
- **The team's settings tab is much shorter and saves itself.** Advanced is gone (acceptance, usage, limit numbers, the
- **A reply stopped by a limit no longer offers "Open the team limits"**, since there are no numbers to open; Try again

## [0.580.0] - 2026-11-17
### Improved
- **A team no longer has a daily reply cap.** A team that used its 100 replies of the day used to stop every member

## [0.579.0] - 2026-11-17
### Improved
- **Team jobs run side by side.** Every job given to a team starts at once, jobs given to the whole team too (they used to wait for each other because they all counted as the deputy lead's).
- **Waiting only where a result is needed:** parts of one job that come one after another still wait for each other, and a job you word as "after … is done" or "one by one" still waits for the jobs before it. Each assistant works through the parts given to them, in the order given.
- **No cap on jobs per team (was 3) nor on teams at work (was 4).** A step waiting for an assistant busy with another job of the same team now waits its turn instead of stopping as "busy too long".

## [0.578.1] - 2026-11-17
### Fixed
- **The "Showing one job's messages" bar is one line** on a phone: the job's name, an icon for its acceptance and usage, an X to see every message again. It used to take three lines and push the chat down.
- **Pressing a job's title or "Open the Jobs tab" in the job pill's details now opens it;** the details used to just close.
- **A job you already answered no longer comes back on the pill** while you look at another job's messages. A job with no message yet says so in the chat.

## [0.578.0] - 2026-11-17
### Improved
- **Team jobs fold into one pill right above the composer,** like background work in the main chat. Press it for the details: why a job stopped, the button that resolves it, who is working.
- **A job waiting for you leaves the pill once you have written in the chat after it stopped.** It stays in the Jobs tab until it is resolved.
- **Team roles renamed:** you, who made the team, are the Team lead; the assistant who leads the team is the Deputy lead (was "Coordinator"). Role badges stay on one line, and the role of each step ("Planning", "Working") is a small tag.
- **The Jobs tab comes first in the side panel** (Jobs, Info, Team). A team with jobs opens on Jobs, a team without any opens on Info.
### Fixed
- **The reply suggestion no longer lands on top of the "is typing" line** when that line shows up above the input, on the Teams page and in the main chat.

## [0.577.0] - 2026-11-17
### Improved
- **After an update, work in flight carries on by itself.** A team job cut in the middle continues with the step it was on, and a team reply that was being written is written again; no more pressing "Continue" or "Retry".
- **A chat answer cut short is answered again** when the page comes back after the server restarts, in the main chat and in chats with an assistant.
- **Background jobs go back to the queue at once** instead of waiting 90 seconds, and the cut no longer counts as a failed attempt.
- **Nothing outside happens twice.** A step that had already sent a message, posted or created an order before the server stopped makes Javis stop and tell you instead of doing it again. A workflow run cut short no longer says "running" for ever.

## [0.576.0] - 2026-11-16
### Improved
- **The team Jobs tab now follows the Tasks page.** Each job is a card, and right under it you see what every member is doing: done, working or waiting its turn, with what they were asked to do. Jobs waiting for you come first.
- **Icons replace text buttons.** Edit, acceptance, cancel, priority and move to Archive are icons; one text button is left, on a job that waits for you. The Info, Jobs and Team tabs have icons, and Jobs shows how many jobs are open.
- **Press a finished job to read a summary:** when it ended, the result, who did what. Finished jobs and the Archive are paged, five jobs a page.
- **The Archive is no longer cut at 30 jobs** and gets a search box once it is longer than one page. "Delete all" stands apart at the end.

## [0.575.2] - 2026-11-16
### Fixed
- **Playwright no longer says "browser not installed" right after Javis downloaded one.** Javis now hands Playwright the exact browser file it downloaded, so the two can run on different versions. A browser you chose yourself is left alone.

## [0.575.1] - 2026-11-16
### Fixed
- **Playwright screenshots show right in the chat.** When Javis took a screenshot of a page with Playwright, the image reached the model as a long string of characters and nothing appeared in the chat. The image is now saved in the brain under `attachments/tool-images/` and Javis embeds it in its reply so you can preview it. Images returned by other tools (charts, designs) are handled the same way.

## [0.575.0] - 2026-11-16
### Improved
- The project selector and project list show a red dot when another project has unread replies. The selected project uses its chat dots without a duplicate folder alert.
- Opening a project keeps chats unread until they are opened. Badges update for new replies and reads in another tab.

## [0.574.0] - 2026-11-16
### Improved
- **Typing while a goal runs no longer pauses it.** Your message is added to the goal: the running round reads it at its next step and every later round carries it, so you can adjust or widen the goal while Javis works. Each such message gives one more round (10 at most). If a round reports the goal met before it read your message, Javis runs one more round for it. The Stop button still pauses the goal as before.

## [0.573.0] - 2026-11-16
### Improved
- **Reuse a Google key for every Google service.** The "Reuse this key" row now sits at the top of the form, shows on Google Ads, Analytics, Merchant Center and Search Console too, and borrows a key (service accounts included) saved for any other Google service. Google shows a client secret only once, when it is made, so the key kept in Javis is often the only copy left.
- **Change a key right on the connection.** "Reconnect (sign in / change key)" on Gmail, Calendar, Analytics, Ads and the rest now opens a change-key form: pick a key saved for another service, or paste a new one, then sign in again.
- **A warning before a key is lost.** Deleting the last connection that holds a Google key says so in the confirmation, with how to keep it.
### Added
- The Google Tag Manager pack in Javis Store signs in to Google right in the dashboard, like Analytics and Ads.

## [0.572.0] - 2026-11-16
### Added
- **The Partners page has a Learned tab for each assistant.** The top bar button now reads "Documents & Learned". The new tab lists what the assistant worked out while working, exactly the lessons it uses, with where each applies (private chat, a team, everywhere). Edit, delete or add a lesson right there, like a project's Learned tab.
- A lesson you add is used everywhere. A lesson you edit becomes yours and is never dropped when the list is full. Delete one and the assistant stops using it and does not learn those exact words again.
### Improved
- In the documents drawer of the Partners page the tabs sit above the "Of the assistant / Only this chat" switch, since that switch only belongs to the Documents tab.

## [0.571.1] - 2026-11-16
### Fixed
- **An assistant's Jobs tab records each run it started on its own.** The Auto block could say "Worked on its own 1 times today" while the Jobs tab stayed empty, because the tab only read goals, team jobs, chat jobs and workflow runs. Each look around or self-review is now a card under the Auto source, with what it ended in: the work it did, a message to you, a job it proposed, or nothing that needed doing. Today's number and the cards always agree because both read the same ledger.

## [0.571.0] - 2026-11-16
### Added
- **Javis Store has an All tab.** It comes first, puts every assistant, skill, workflow, tool and connector in one grid, and the Store opens on it. Its search box covers the whole Store, and each card says which kind it is.
- **A search that finds nothing in one tab offers to search All.** The button shows how many items match in the other tabs and keeps the words you typed.

## [0.570.1] - 2026-11-16
### Fixed
- **The repository picker in a project and a team is no longer cut off.** The "Selected" section used to show as a thin strip, and the list under it could not scroll to the last repositories. Every row now shows in full and the list scrolls, in the documents of a project or an assistant, the create-team box and the team chat.

## [0.570.0] - 2026-11-16
### Fixed
- **A Store pack can be installed in several brains.** A pack installed in one brain used to show "Installed" in another brain with only Turn off and Uninstall, so its assistants and skills could never reach that brain. The card now offers "Install in this brain". Updating the pack brings every brain that has it to the new version, keeping what you edited. Uninstalling removes it from every brain, and the confirmation names each one.

## [0.569.1] - 2026-11-16
### Fixed
- **Text Javis writes before and after each tool call no longer runs together** (as in "needs a sign-in.Done with item 3"). Each new stretch starts on a new line, on Claude Code, Codex, Grok Build and Antigravity.
- **The notes Javis writes while it works follow your language too**, instead of drifting into English halfway through code or logs.

## [0.569.0] - 2026-11-16
### Added
- **Webhooks can be edited after they are made.** The Configuration part of each webhook has an Edit button: change its name, its workflow or written job, the note and the permission level right in that window. The link and its key stay the same, so whatever sends events there needs no change.

## [0.568.1] - 2026-11-15
### Improved
- **Add new repos right from a project's documents.** The GitHub repo picker of a project, an assistant and the create-team box now has the "+ Add repositories on GitHub" row, as in the chat. Grant more repos on GitHub, come back, and the list shows them without a reload.

## [0.568.0] - 2026-11-15
### Added
- **Custom API connection.** Any service with a REST API and an API key but no MCP (POS, CRM, shipping, e-invoices...) now connects on the Connections page: paste the base URL and the key, and every engine can call that API.
- **The key never reaches the model.** It is encrypted, the server adds it to each call and only sends it to the host you entered; a key echoed in a result is masked.
- **Read-only by default.** At Read-only Javis only calls GET; to create, edit or delete on that service, raise the connection to Full access.

## [0.567.0] - 2026-11-15
### Improved
- **The core rules Javis sends to the model are now written in English, one copy for every language.** This covers the rules of each chat channel, token-saving mode, the Javis Core role, and the agent and skill paths. About a quarter of the instructions used to be Vietnamese and pulled replies into Vietnamese; Javis now keeps to the language you write in. Chatting in Vietnamese works as before, with Vietnamese replies.
- **The instructions take fewer tokens**, so every chat turn is a little lighter.
### Fixed
- **Chatting with Javis over Zalo no longer defaults to Vietnamese replies.** Javis answers in whatever language you write.
- **Reminders set over Telegram mention the time zone you chose in Settings**, instead of "Vietnam time" for everyone.

## [0.566.1] - 2026-11-15
### Fixed
- **The Effort level now works on Gemini 4.** On a Gemini API key, Gemini 4 Hydrogen, Argon and Carbon ignored the Effort you picked and always ran at their own default. Your level is now sent, and later Gemini generations are recognised on their own.
- **The Usage page prices the new Gemini models correctly.** Gemini 4 used the old Gemini price and showed several times cheaper than it is, while Gemini 3.5 Flash-Lite was priced as Pro. Each model now has its own price.

## [0.566.0] - 2026-11-15
### Improved
- **Javis replies in the language you write in, any language, like Claude or ChatGPT.** The language box in Settings now only changes the interface, and chatbots always answer customers in the customer's language. To always get one language, tell Javis once; a reply language pinned before becomes a sentence in your profile, so it is not lost.
### Fixed
- **Javis no longer answers in Vietnamese while you chat in English.** The language rule is now written in English, says a language you stated wins, and that the Vietnamese around it is no hint.
- **Background work (Kanban, reminders, loops) no longer always reports in Vietnamese.** It follows the task's own language.
- **Replies in Japanese, Korean, Chinese and Thai are read aloud by a native voice**, and an English message with an attached file is no longer read as Vietnamese.

## [0.565.1] - 2026-11-15
### Fixed
- **Picking several photos at once in a team chat on iPhone now attaches and sends them.** Before, a multi-photo pick put nothing in the composer and only a single photo got through. Adding team documents and importing a team file share the fixed picker.

## [0.565.0] - 2026-11-15
### Added
- **ChatGPT and Claude can set the model and effort inside the command they send through Javis Gate.** Tell ChatGPT "have Javis do this on Opus at high effort": the model is pinned on that chat as if you picked it in the model bar (the chip shows it, change it back any time), and the effort counts for that one message only, nothing in your settings changes. A new `javis_chat_models` tool lets the outside AI see which models Javis has.
- **When work ChatGPT sent finishes after it stopped waiting, the Javis bell rings your phone**, with the answer and the sentence to send ChatGPT ("check Javis results"). ChatGPT and Claude do not let outside servers wake a chat yet, so this is the shortest path: one message, and the new `javis_chat_updates` tool hands over every unread result, even in a new ChatGPT chat.
### Improved
- **ChatGPT waits longer for Javis within the same reply** (up to about 10 minutes) instead of giving up after half a minute, and knows how long Javis has been working.

## [0.564.0] - 2026-11-15
### Added
- **Add GitHub repositories to a Project.** Open the project panel, Documents tab, Add document, then GitHub repository. Every chat in the project gets the repository from its first message, each on its own branch.
- **Add repositories to an Assistant's documents.** Every private chat with that assistant gets them too, and Javis still commits, pushes and opens the PR as usual.
- **Pick repositories while creating a Team.** The documents part of the Create team box has an Attach a GitHub repository button, so the new team starts with its repositories.

## [0.563.1] - 2026-11-15
### Fixed
- **Files the team writes open with a click.** A file link in a team chat used to do nothing visible. The file now opens right in the team's chat column; press X to get back to the conversation, with anything you were typing still there.
- **Pages with no room for the editor open the file in a popup**, such as a file link on the Tasks page, so no click on a file link goes nowhere any more.

## [0.563.0] - 2026-11-15
### Added
- **Ask for an improvement and it happens, with undo.** Say "improve yourself" or "rework this skill": the assistant changes its own role, instructions, skills and model, other assistants, skills, workflows, loops and memory. Every change gets an id and a backup; "undo #12" puts it back.
- **Javis can change its own source code.** With GitHub connected to the javis-os repo, the assistant attaches the repo to the chat and works on its own branch; Javis checks, opens a PR and merges on green CI.
- **It updates itself to the release.** Say "update now": Javis waits for the chat turn to end, runs exactly what the Update button runs, and rolls back if the new version breaks.
### Improved
- **Only you can order it.** Auto's own wake-ups and customer-facing bots may only suggest. Old prompt lines that contradicted this now match.

## [0.562.0] - 2026-11-15
### Added
- **With Auto on, an assistant looks around with full access.** In its private chat, each time it wakes on its own it uses every connected tool (email, calendar, sales, web search...) and may take real actions within its role. Whatever it does is always reported to you.
- **Assistants set their own times to check back.** When something has a date (a race, a meeting, a deadline) the assistant sets a check-back, such as the morning or the evening before. At that time it wakes, checks the sources again, then decides whether to message you.
- **Suggestions and reminders, not notifications.** An assistant only messages you when something is new, timely and actionable: at most two short paragraphs, one concrete piece of advice, with real source links. Reminders go to the Reminders group, suggestions to the new "Assistant suggestions" group (it still reaches you by default; lower or turn it off on the Notifications page).
### Improved
- **Turning Auto on asks once** and says plainly that it gives full access. The old line "Auto is not Full access" now matches how Auto works.

## [0.561.1] - 2026-11-14
### Fixed
- **Hanging up while Javis is still working on something asked for in the call no longer drops it.** Javis finishes and posts the result to the call's chat, with a notification.
- **The Automatic call path no longer switches to ChatGPT Live just because the machine has a Codex sign-in.** ChatGPT Live is picked only when ChatGPT is the main model or connected on the Models page.
### Improved
- **System lines Javis adds under answers no longer hardcode a Vietnamese first-person pronoun.** Background job tracking, empty-promise and memory notes and missing-file links are written without a pronoun, so they match the chosen form of address.

## [0.561.0] - 2026-11-14
### Added
- **Links that open a dashboard page directly.** A link like `#p=tasks` (or another page name) opens that page, even in a Javis tab that is already open.
### Fixed
- **Background commands Javis starts in an API-key chat report when they finish.** They used to stay "running" until the server restarted.
- **A chat pinned to a model keeps that model.** While the pinned model is out of quota or signed out, turns run on the main model for the moment, then go back to the pinned model once it works again.
- **File links with line numbers (like `agents/x.md#L66-L75`) open the file.** Answers no longer get a false "file not found in the brain" warning.

## [0.560.0] - 2026-11-14
### Added
- **Cancel background jobs right in chat.** Ask Javis to cancel a job and it leaves the queue, a running job stops at once, and the reason goes into the job's log. When sending a job back to be redone, an extra note on how to fix it now reaches the redo.
- **Connecting a Facebook Page has a "Read post insights" tick.** This optional tick asks for reach and saves of posts. The Messenger checklist shows whether the Page has that permission.
### Fixed
- **Messenger conversations show the customer's name instead of a bare ID.** When Meta refuses the profile, Javis takes the name from the Page conversation, and tries again after 10 minutes if it could not get it.

## [0.559.3] - 2026-11-14
### Fixed
- **Read-only reminders can see My Tasks.** A reminder that checks progress used to say it could not check; it now reads the list, while adding, editing, deleting and ticking still need write access.

## [0.559.2] - 2026-11-14
### Fixed
- **The model picker opens right above the model chip.** A tall composer (a file attached, a few lines typed) used to push it far above the chip, and a long list lost its first rows off the top. The model list, Effort, plan usage and the "+" menu now open just above the row of chips and always stay on screen.
- **The Team chat's "+" menu does the same**, along with the folder and GitHub panels it opens.

## [0.559.1] - 2026-11-14
### Fixed
- **The Google Workspace connection does real work on Forms, Drive and Sheets.** The card only turned on a reduced tool set, so Javis could not edit Form questions, read responses, browse a Drive folder, rename or copy a file, add a tab or append rows to Sheets. All of that works now, with no new Google sign-in.
- Connections made earlier move to the full tool set after the update.
### Security
- **Sharing a file or calendar with someone needs Full access.** So do deleting a whole tab, task list or contact group, creating Gmail filters and publishing Apps Script. At Read only, Javis cannot copy a Drive file or append rows to Sheets.

## [0.559.0] - 2026-11-14
### Added
- **Tap a quote to scroll back to the original sentence.** Quote a sentence from a long answer to ask more, then later tap that quote in your message: the chat scrolls up to that exact sentence and highlights it for a few seconds.
- When the original sits in older messages not loaded yet, Javis loads them to find it. Works in the main chat and on the Teams page.

## [0.558.1] - 2026-11-14
### Fixed
- **Editing the compose in hPanel and pressing Deploy works again.** Version 0.557.1 made the Hostinger file 33,167 characters, over hPanel's 32,768 limit. It is now about 28,400 characters, and the update guard runs exactly as before.

## [0.558.0] - 2026-11-14
### Added
- **A "Keep me signed in on this device" box on the sign-in screen.** Ticked, as before, the device stays signed in for 30 days. Untick it on someone else's device: closing the browser signs you out, and Javis also signs you out after 4 hours unused or 24 hours at most.
- The Security page marks devices signed in without being remembered.
### Fixed
- Opening Javis for the first time in a new browser no longer shows a wrong red "Your sign-in has expired" line.

## [0.557.3] - 2026-11-14
### Fixed
- **"Push again" and the warning mark on the GitHub card no longer stay stuck.** A job that had stored a branch name already taken on GitHub (from before the previous fix) kept pushing to that same name, so every retry said "has commits this machine lacks". Now, while nothing has been pushed yet, Javis picks a free branch name again (or follows the branch checked out on this machine), pushes, opens the PR, and the warning clears.

## [0.557.2] - 2026-11-14
### Fixed
- **The second GitHub job in a chat no longer gets stuck at the push.** The PR title and branch name now come from the request itself, skipping the dashboard's bracketed context lines, so every job gets its own name. When the name is already used on this machine or on GitHub, Javis adds -2, -3 and pushes, instead of stopping with "has commits this machine lacks, Javis does not overwrite them".

## [0.557.1] - 2026-11-13
### Fixed
- **Javis no longer vanishes (404) after an update.** On a VPS with a slow disk, Watchtower ran out of time while deleting the old container and gave up without creating the new one, so Javis was gone from Docker until a Redeploy.
- New `javis-guard` container: when Javis has been gone or stopped halfway for 2 minutes, it creates it again (on the new version) or starts it again. A Javis you stop yourself is left alone.
- An update from the button now gets 30 minutes instead of 10. Redeploy once to get the new compose file.

## [0.557.0] - 2026-11-13
### Added
- **Projects learn their own context.** While working in a project, Javis notes what is durable and specific to it (facts, settled decisions, terms) and uses it in every later chat of the project. Read, edit and delete them in the new "Learned" tab. The Instructions box stays yours: Javis changes it only when you say so.
- **Dropping a document into the chat is enough.** A file or link for long-term use is attached to the project by Javis with one line saying what it holds, so it opens the right document without pinning the whole file.
- **Partners and teams get document descriptions too.** In a private chat, a partner attaches and describes its own documents; a team's documents carry a line every member reads.
### Improved
- **Files, folders and links share one "Documents" tab.** Icons tell them apart and Add document can paste a link too, so the drawer is one tab shorter.

## [0.556.2] - 2026-11-13
### Fixed
- **A suggestion you took no longer vanishes when you delete part of it.** Pressing Tab to take the whole sentence (or taking it word by word to the end) and then deleting a few letters used to lose the suggestion. Now the rest shows in grey again as far as you delete. Empty the box and the whole suggestion is back. It only goes away when you send.
- **The > after a suggestion shows on a computer too.** It used to show on phones only. On a computer, click the **>** right after the last word to take the sentence.
### Improved
- **No more "Tab" chip in the button row under the chat box.** The **>** does that job, so the row keeps only its own buttons (attach, model, effort, mic, send). The Tab key still takes the suggestion.

## [0.556.1] - 2026-11-13
### Fixed
- **Stopping a dictation answers at once.** The bar switches to "rewriting" the moment stop is pressed, and the recording goes to be heard right away instead of waiting for the browser to close the mic.
- **The rewrite step is much faster.** The word fix that runs first could take several seconds and now takes a few hundredths of one. The quick model no longer spends its whole turn thinking and returns nothing, and on a subscription the main model thinks at its lowest level for this job.
- **Long dictations no longer lose words.** Text over about 2,000 characters used to come back cut after the rewrite; every word is kept now.
- **Fewer everyday words turned into names.** Common Vietnamese word pairs that merely sound like "Javis" or "Canva" are no longer replaced by those names.

## [0.556.0] - 2026-11-13
### Improved
- **Approve many waiting groups for a bot in one press.** In the bot's Status panel every waiting group or person is a tick box, with **Select all** and one shared **Allow** / **Ignore** bar. Nine waiting groups used to mean opening the panel and pressing nine times.
- **The panel no longer closes after each press.** After a batch it stays open with the rows still waiting. The button carries the number of ticked rows, for example "Allow (9)".
- **Easier to read on a phone.** Larger group names, the whole row is tappable, and the buttons stay within reach however long the list is.

## [0.555.3] - 2026-11-13
### Fixed
- **The OpenAI Compatible and Claude Compatible cards no longer say "Could not load the model list" by mistake.** Javis reads the model list of more kinds of gateways, and a Base URL typed without `/v1` finds the right address on its own. A machine upgraded from an older version gets its models back too.
- **A model name you typed always stays in the picker**, even when the gateway has its own list or stops listing for a while.
- **When there really is no list, the picker says why** (wrong address, refused key, a gateway that lists nothing) with a link to the Models page to fix it. After the fix the list shows on the next open, with no wait of several minutes.
- **A key you just connected no longer disappears** when Javis happened to be loading another card's model list at that moment.

## [0.555.2] - 2026-11-13
### Fixed
- **A group no longer shows one person's profile.** The note box of a Zalo group used to show the profile of whoever wrote first in it, as if the whole group were one customer. A group now has its own note, and editing it touches nobody's profile.
- **Facebook, Instagram and Threads comments get no profile.** A commenter is not messaging the shop, so the AI no longer writes a profile from comment threads, and a public reply no longer carries a profile learned in a private chat.

## [0.555.1] - 2026-11-13
### Fixed
- **Javis no longer freezes when the server's disk answers slowly.** On a VPS, every few seconds of slow disk froze all pages, bots and connections together, and the server could be reported as down. It was worst right after an update. The work that runs all the time (the sign-in check, the MCP hub, bots, shared links) no longer waits for the disk.
- **After a Docker update, MCP sources no longer download and install themselves again.** What they installed is kept on the data volume, so the server is not flooded while it starts. The update to this version still reinstalls them one last time.
- **At start-up, Javis opens MCP sources a few at a time** instead of all at once, so a small server is not overloaded.

## [0.555.0] - 2026-11-13
### Added
- **The Windows installer announces every change it makes.** A page before the install lists what will be downloaded and installed (Javis, Git, Python, Node.js, the AI tools), with the privacy statement and how to uninstall.
- **Two new choices in the installer.** "Start when I sign in to Windows" and "install the AI command-line tools" can be unticked. Left alone, the installer does what it did before.
- **A code signing policy and a privacy policy.** They state that Javis has no tracking, sends no usage statistics, and on its own only downloads public files to check for updates.
- **Ready for free code signing through SignPath Foundation.** The signing step in the installer build is wired and switched off; it turns on once SignPath accepts the project. The installer is still unsigned today.

## [0.554.0] - 2026-11-13
### Improved
- **The suggestion no longer vanishes at the first key you type.** Type along the suggestion and the rest stays in grey right after your text, even without accents or halfway through a word. Press **Tab** to take the rest, or **Right Arrow** to take one word. On a phone the Tab button is gone from the button row: a small **>** stands right after the last word of the suggestion, and a tap on it takes the suggestion.
- **Type something else and Javis finishes the sentence.** Pause for a moment and Javis writes the rest of what you are typing, following your new direction, like the predictive text on an iPhone. With an API key on the machine (Groq, OpenAI...) it is almost instant. On a subscription plan alone it takes a few seconds and runs at most 5 times per turn, so it does not eat the allowance.
- **A long suggestion shows in full.** The chat box grows to show the whole sentence, so a phone no longer cuts it mid line. Works in the main chat and on the Teams page.

## [0.553.8] - 2026-11-13
### Improved
- **The Tasks page opens much more smoothly.** It used to draw the whole list twice on every opening and build both the wide and the phone layout. Now it draws once, and only the layout on screen. With 170 tasks on a slow machine: the freeze went from 0.45 seconds to about 0.1, and is all but gone on a phone.
- **The Partners page opens faster.** The list of assistants used to be drawn five times on each opening, now once, so hovering and scrolling no longer stutter right after the page appears.
- **Typing in the task search no longer lags.** The list follows a short moment after you stop typing instead of being redrawn after every letter.
### Fixed
- **The Tasks page no longer hitches every so often while you look at it.** Every 30 seconds (5 while a task was running) it redrew the whole list even when nothing was new, freezing the screen for a beat and dropping the row under the pointer. Now nothing is redrawn when nothing changed.

## [0.553.7] - 2026-11-13
### Fixed
- **Heavy Team use no longer drops the connection to the server.** The more turns a team had run, the longer Javis took to add up its usage every time the team was opened: a team of a few thousand turns took a minute, the page gave up after 30 seconds and asked again, and the whole server stalled. It is now about 100 times faster and never runs twice at once.
- **A model call no longer makes the server pause.** The usage ledger kept one line for every Team model call for 30 days and was rewritten in full after each call, so the file grew to tens of megabytes and ordinary chat slowed down too. Javis cleans the file when it starts; your usage figures stay the same.

## [0.553.6] - 2026-11-13
### Fixed
- **The Windows installer is no longer replaced for no reason.** `JavisOS-Setup.exe` is not code-signed yet, so browsers and antivirus engines know it by its file hash alone. Any change to an install script (even the Linux one) used to replace the file, and each new file made Edge say "isn't commonly downloaded" from scratch. The file now changes only when the installer itself does.
- **The quick start explains what to do when the download is blocked.** It adds the **Keep anyway** step for when Edge or Chrome will not save the file, and a one-line install without the .exe for PCs where an antivirus or Smart App Control blocks it.

## [0.553.5] - 2026-11-13
### Improved
- **Javis opens much faster.** The "Starting Javis…" screen used to stay for a full 4 seconds on any machine with more than one page of chats, although the data was there after about 1 second. Now the app shows as soon as the data arrives. The brain graph is also no longer built in the background when you open straight into Chat or Partners.
- **Left alone, Javis costs almost nothing.** The mascot's ring, the starfield and the graph no longer make the browser work 60 times a second when nothing changes, so scrolling and typing are smoother and the device runs cooler.
### Fixed
- **No more slowing down over a long session.** Every visit to the Chat page left the whole previous page in memory, so the more you switched pages the heavier it got. The old page is now released.
- **The Graph screen no longer stutters.** The graph remembers where its dots came to rest, so the next opening shows at once instead of working it all out again (a brain of 2,600 notes: the longest freeze went from over 1 second to about 0.2). A dot you pointed at also no longer stays lit and keeps the graph drawing after the pointer has left.

## [0.553.4] - 2026-11-13
### Fixed
- **The conflict fix round works on a machine where git has no name and email.** On a fresh server or in Docker, the AI's merge command stopped at once with `empty ident name`. Each repo attached to a chat now has an identity of its own, the GitHub account you connected.
- **Commits the AI makes itself in that repo now carry the same author as Javis's commits.** A name and email you set for the repo yourself are kept.

## [0.553.3] - 2026-11-13
### Fixed
- **The automated tests pass again.** Two GitHub updates landed at the same moment and made one test fail for the wrong reason; that test is rewritten. Nothing changes in how Javis runs.

## [0.553.2] - 2026-11-12
### Security
- **Hooks and git config inside a repo can no longer read the GitHub token.** A hook sitting in the clone (installed husky-style by `npm install`, or written by the model) used to run while Javis fetched or pushed, and could see the token. Javis's git calls that carry the token now ignore every hook of the repo.
- **The token only goes to the repo on GitHub.** If the clone's git config was changed to steer the connection elsewhere (a different `origin`, `insteadOf`, a proxy), Javis stops and names the setting to remove instead of sending the token.
- **Worth knowing:** a repo's `pre-push` hook no longer runs when Javis pushes (Javis's own checks and CI run as before). Repos using Git LFS: new LFS files made in a chat are not uploaded by the push yet.

## [0.553.1] - 2026-11-12
### Fixed
- **A conflicting PR on a private repo is merged back by Javis again.** The conflict fix round used to stop at downloading the main branch, because the AI's shell has no access to GitHub. Javis now downloads the main branch first, and the AI only merges and resolves the conflict.
- **If GitHub is unreachable at that moment, Javis waits and tries again.** A fix round is no longer spent on a merge that cannot work; the repo card says why it is waiting.

## [0.553.0] - 2026-11-12
### Added
- **A whole folder can be a document.** The search box under Add file for a project, a partner, a chat and a team (the create box and the Info tab) now lists folders whose name matches, with their own folder icon. Press Add to attach the whole folder instead of picking files one by one.
- **Javis knows what the folder holds.** An unpinned folder gives Javis its path, and it opens the files inside when it needs them. A pinned folder has its file list loaded into every turn. A folder added to a team is pinned at once.
- **Safer rows for folders.** A folder row has no delete-from-brain button, only remove from the list. Tapping the folder's name opens it on the Files page.

## [0.552.1] - 2026-11-12
### Fixed
- **Attaching a private repo to a chat no longer fails once its main branch has new files.** A private repo used to attach only the first time; as soon as the main branch gained or changed a file, a new chat stopped with `could not fetch ... from promisor remote`.
- **Changing a chat's base branch works on private repos too.** The same fault broke Change branch and the fresh branch Javis starts after a merge; both are fixed.

## [0.552.0] - 2026-11-12
### Added
- **New Claude models show up in the model picker on their own.** Javis also reads the model catalog Claude Code downloads from Anthropic, so a model released after the installed CLI was built appears right away instead of waiting for a Javis release to add its name.

## [0.551.3] - 2026-11-12
### Fixed
- **The Reply judge item is always in the "..." menu of a bot card.** It used to appear only for a bot in Auto-judge mode, so many people could not find it.
- **For a bot not in Auto-judge mode the panel says the judge is idle**, with an Edit button to turn it on, instead of an empty list.

## [0.551.2] - 2026-11-12
### Fixed
- **Rules on the Profile page now apply to shortcut answers too.** 0.546.2 brought the profile to the saving levels, but one gap was left: a greeting or a thank-you (at every level) and a simple question at the Max saving level were still answered without it, so Javis could get your form of address wrong on the very first hello.
- Answers written from data Javis has just read (on API-key brains) follow the profile as well.
- An empty profile changes nothing. The longest profile (4,000 characters) adds about 1,400 tokens to a shortcut turn.

## [0.551.1] - 2026-11-12
### Fixed
- **When ChatGPT (or Claude, Grok) loses its sign-in, Javis moves to another connected model by itself.** Before, only running out of quota moved a turn on; a lost sign-in failed every turn until you signed in again.
- **Customer bots and assistants with their own model are covered too.** A bot or an assistant set to ChatGPT answers on the main model while ChatGPT is signed out, so customers no longer hit failed turns.
- **You are told clearly.** The chat shows "Using ... because ChatGPT lost its sign-in", the model picker tags the card "Signed out", and the bell gets one reminder to sign in again on the Models page. After signing in, the old model is used again at once.

## [0.551.0] - 2026-11-12
### Improved
- **The Team settings tab is simpler.** What is in view is only what you decide for a team: its members, its goal, how far the coordinator decides alone, whether outside actions need approval, its name and status.
- **Acceptance and the usage figures moved into Advanced**, next to the limit numbers and the detailed rights. Nothing was removed: open Advanced and it is all there as before.
- **The team's goal now sits right under the member list.**
### Added
- **A new team runs a job to its end.** Teams created from this version on have no cap on the replies and steps of one job, so a job no longer stops halfway to wait for "Give more turns". In exchange a hard job can use more tokens. The team's daily reply cap stays, and a job still stops by itself at two identical results.
- Teams created before keep their limits. To change them, open Advanced, Team limits, and tick "Unlimited" or type a number.

## [0.550.0] - 2026-11-12
### Added
- **One team can run several jobs at once.** A team used to run one job at a time, so one assistant's job waited for another assistant's job to end. Now up to 3 jobs run side by side when they belong to different assistants.
- **Jobs of the same assistant still run one after the other**, in the order of the queue. So do the jobs the coordinator plans.
- **To make a job wait for an earlier result, say so in the request.** A job with words such as "after ... is done", "one after another" or "in sequence" waits for every job before it, and no later job starts ahead of it.
### Improved
- **The job strip on top of the chat shows every running job**, not only one.
- To go back to one job at a time, set the environment variable `JAVIS_TEAM_JOBS=1`.

## [0.549.1] - 2026-11-12
### Fixed
- **A team no longer stops taking pictures after a while.** A team holds at most 50 documents, and every picture sent in a team takes two places (the picture and the description written for the assistants). The list was full after about 25 picture messages, and from then on files were dropped without a word. Now, when the list is full, the oldest picture and its description leave the list to let the new one in. The file stays on disk and the message stays in the chat.
- **Documents you attached yourself never leave by themselves.** A price list, a contract, a PDF and its text copy stay.
- **A file that cannot get into the team is said.** When the list is full of documents you attached, Javis gives the reason and where to remove some, instead of dropping the file in silence.
### Improved
- **The first open of a long team after Javis restarts no longer makes everything else wait.** While Javis reads the history again to build the Documents list, loading messages stays as fast as usual.

## [0.549.0] - 2026-11-12
### Improved
- **Facebook monitor (Apify) no longer ships inside Javis; it comes with its pack in the Store.** Scanning through Apify is an add-on that not everyone uses. If you use it, open the Store and update the "Facebook monitor (Apify)" pack to get the `fb_monitor` tool back; the Apify token you pasted stays as it is.

## [0.548.1] - 2026-11-12
### Fixed
- **Background fallback runs the model you picked on the card.** That choice was ignored before: when the background model ran out and the work moved to Claude Code, it ran the CLI's own default model, usually the one that uses the plan up fastest. A card with no model picked runs as before.

## [0.548.0] - 2026-11-12
### Added
- **Create a team with its documents from the start.** The Create team box has a new "Add documents for the team (files, links)" block: find a file already in the brain by name, upload one from the device, or paste a link. Team members can read them from the first message.
- **No need to upload a file the brain already has.** The Info tab of each team has a box that searches the brain, and Add is one press. The file stays where it is, no copy is made.
### Improved
- **Finding a file by name hits more often.** Several words such as "bang gia" now find `bang-gia-dich-vu.md`: the name only has to hold all the words, whatever the dashes or the order. This applies to every search of files by name, including the Documents drawer of a chat.

## [0.547.3] - 2026-11-12
### Fixed
- **A root install on Linux no longer breaks Claude with "exit code 1".** A fresh install creates a regular account `javis` and runs Javis under it, because Claude Code refuses Full access under root.
- **A clone inside `/root` is moved to `/opt`**, since no other account can enter `/root`. The installer says where it went.
- **A machine installed earlier keeps the account it has.** `./update.sh` run as root works as before.

## [0.547.2] - 2026-11-12
### Fixed
- **The "SDK engine: ProcessError... Check stderr output for details" error now gives the reason.** When Claude Code exits before answering, the chat shows what it printed instead of a line nobody can act on.
- **Three common cases come with the fix:** Javis running as root, a broken data source (MCP) configuration, and an outdated Claude Code on the machine.

## [0.547.1] - 2026-11-12
### Fixed
- **The usage ring stops being red as soon as the plan works again.** Before, after you reset the plan on the provider's site the ring stayed red at 100% and Javis's own work stayed paused until the old reset time.
- **A reset time that includes the year is read.** A notice like "try again at Nov 13th, 2026 3:32 PM" used to count as "no reset time given"; the real time now shows.
- **Background work refused for quota turns the usage ring red too.** Only chat turns recorded it before, so background work could use up the plan while the ring stayed green.

## [0.547.0] - 2026-11-12
### Added
- **An agent set to ChatGPT now really runs on ChatGPT in restricted background workflows.** Those steps always ran on Claude Code, whatever you picked. The step can call only its own tool list, at the job's permission level, with no shell, web or sub-agents.
- Without Codex installed the step still runs on Claude Code as before, with no error.

## [0.546.3] - 2026-11-12
### Fixed
- **The Messenger check now detects a webhook that cannot be reached.** Every line used to say fine while the HTTPS address was dead, so the bot stayed silent with no visible reason.
- **When the quick tunnel gets a new address, automatic repair points the webhook at the running one**, keeps the receiver path, and saves it only after Meta verifies it.

## [0.546.2] - 2026-11-12
### Fixed
- **Rules written on the Profile page now reach the model at token-saving levels too.** At the saving levels (the default one included) the profile was dropped together with the memory index, so a form of address or a layout preference set once for every brain only worked with saving switched off.

## [0.546.1] - 2026-11-12
### Fixed
- **A new Claude Code chat no longer rewrites the whole prompt cache at token-saving levels.** A clock that changed every minute, and the memories picked for each question, sat inside the cached part of the prompt, so every new chat rewrote about 25 thousand tokens. They now travel with the first message of the chat, and the prompt stays the same between chats.

## [0.546.0] - 2026-11-12
### Added
- **Zalo messages can quote the message they answer.** When you ask Javis to reply to one specific message, the message goes out with the quoted original above it, like tapping "Reply" in Zalo. Only text messages can be quoted. The Zalo connection moves to javis-zalo 1.11.0 on its next start.

## [0.545.5] - 2026-11-12
### Fixed
- **Opening a team with hours of chat no longer slows the whole app.** Since 0.518.0, opening a team on a wide screen also opened its Info tab, and the server read every message of the team again to look for files and links. The longer the team, the slower, and meanwhile loading messages, switching teams and sending all had to wait. The server now keeps the result and reads only new messages. Measured on a team with 3,000 messages: from 1.5 seconds per open to 0.003 seconds.
- The Documents list of a long conversation is faster too, since it reads the same way.
### Improved
- **The "Starting Javis…" screen hands over to the app sooner.** Once the first page has its data the screen goes almost at once.
- **A machine that loads data slowly is no longer covered for up to 12 seconds.** When the first page is open but a list is still loading, the app shows after 4 seconds and the unfinished part keeps its own "Loading" line, as on every other page.

## [0.545.4] - 2026-11-12
### Security
- **Facebook and Meta Ads tools no longer hand access tokens to the model.** Facebook's "next page" links and error messages carry the access token; Javis now strips it before the result reaches the model. Posts, comments and paging cursors are unchanged.

## [0.545.3] - 2026-11-12
### Fixed
- **ChatGPT image generation no longer says "no account" while every account rests after a chat limit.** Javis still tries the first switched-on account, as it did before account rotation. Switched-off accounts stay unused.

## [0.545.2] - 2026-11-12
### Fixed
- **ChatGPT image generation can use another signed-in account after quota exhaustion.** On a confirmed quota error, Javis retries on the next enabled account in Models order. Other errors do not trigger a retry, and disabled accounts remain unused.

## [0.545.1] - 2026-11-12
### Fixed
- **Zalo group @mentions keep targeting the bot after a Javis restart.** Retain an account ID verified from its own outgoing group messages, restore it after restart, and fail closed on conflicting identities.

## [0.545.0] - 2026-11-12
### Added
- **Customer profile.** After a private chat has been quiet for about 15 minutes, the background model writes down what is worth remembering about the customer: name, how to address them, contact details, what they are interested in, what was agreed, what is still open. The bot then reads this profile along with the last 30 messages, so it does not ask again, even when the customer comes back months later.
- **The note about the customer becomes the Customer profile section** of the Info panel on the Conversations page, up to 4,000 characters. You can still edit, add to or empty it, and what you write is kept at the next update.
### Improved
- **Only private chats the bot has answered in get a profile.** Groups do not, nor do chats with friends and family on a personal Zalo account. Javis writes at most 5 profiles every 5 minutes, so it does not burn through your plan in one go.

## [0.544.2] - 2026-11-12
### Fixed
- **Opt out of the standalone 07:30 My Tasks agenda per brain.** Set `agenda_enabled: false` in the brain's `Javis/my-tasks.json`. Timed tasks, appointment reminders and habit nudges remain active; all other brains retain the previous default.

## [0.544.1] - 2026-11-12
### Fixed
- **MCP servers with OAuth metadata on another host sign in (impact.com).** The card used to say the server declares no standard MCP OAuth. Javis now reads that metadata when it is on public https, returned by the MCP URL that was entered, and names that URL.
### Security
- **Read-only connections stop asking for `mcp:write` style scopes.** On a discovered sign-in where the server offers a read scope (for example `mcp:read`), a connection set to read-only leaves out scopes whose name ends in `write`. The hub's tool-name check stays the main guard. Raising the level later needs a new sign-in.

## [0.544.0] - 2026-11-12
### Fixed
- **Bots no longer forget a customer after every update.** A bot kept the history of a private chat in temporary memory only, so a restart of Javis made it meet a returning customer as a stranger. It now reads the chat back from the inbox, including what you answered by hand.
### Improved
- **Bots look back over the last 30 messages of a private chat instead of 20.** On every bot channel (Zalo Bot, personal Zalo, Telegram, Messenger...). In a chat with very long messages the bot drops the oldest ones. Groups still see the 30 messages before the one being asked.

## [0.543.0] - 2026-11-12
### Added
- **Chatbots now answer on WeChat.** Chatbot, Add channel has a new **WeChat** entry: a dedicated bot answers the followers of your WeChat Official Account, every chat lands in the shared Inbox and you can take over as on the other channels.
- **Short setup.** The form shows the webhook address and the Token to paste into WeChat; on the Javis side you paste only the AppID and AppSecret. Check tells you right away which IP to add to the whitelist.
- **Good to know:** WeChat lets only a verified account (or the sandbox test account) reply through the API, only within 48 hours of the follower's last message, with text and images. Step-by-step guide in doc 36.
### Security
- **Forged WeChat messages stop at the door.** Javis checks the signature of every message, refuses a request more than 15 minutes old, and an account in Safe mode accepts encrypted messages only.

## [0.542.0] - 2026-11-12
### Added
- **The official Zalo bot receives files.** When Zalo passes a file to the bot, Javis downloads it and reads PDF, Word, Excel and plain-text files, so a question sent with it is answered from the file.
- **No more silence.** Zalo has no file message type for bots yet, so when Zalo includes no content the bot says plainly that it did not arrive and asks for a screenshot or pasted text. Before, the bot stayed silent.
### Security
- **The owner's bot fetches nothing from strangers.** Photos, voice messages and files are downloaded only for a chat that has been allowed.

## [0.541.1] - 2026-11-12
### Fixed
- **Dictating in English no longer comes back translated into Vietnamese.** After you press stop, Javis asks a model to tidy the sentence, and the model sometimes returned a Vietnamese translation instead of the English you spoke (mostly on longer sentences, such as a second recording). A sentence now stays in the language it was spoken in. If the model still translates, Javis drops the translation and keeps the words as heard. This covers the mic in the main chat, Teams, Conversations and the note editor.

## [0.541.0] - 2026-11-11
### Improved
- **No separate black window when installing on Windows.** The progress shows inside the Setup window: a "Step 2 of 5" line, a bar that keeps moving and a box listing what is being done.
- **Errors show inside Setup.** A failed step says what is missing and where the log is, and the last page no longer claims the install finished when it did not.
### Fixed
- **The Windows installer no longer freezes.** An error used to wait for Enter in a black window hidden behind the wizard, and one helper installer (winget, npm, Grok, Antigravity) that never ended hung everything. Each step now has a time limit, then Setup moves on.
- **Git, Python and Node download much faster** on PCs without winget.

## [0.540.0] - 2026-11-11
### Added
- **Pin a folder to the top of the Vault tree.** Press the three-dot button of a folder and choose "Pin to top". A folder deep inside the brain can be pinned too, so you no longer unfold every level to reach it.
- **Folders that are open by default.** The same menu has "Open by default": that folder is already unfolded every time Javis opens, for example the wiki folder.
- **Saved per brain, on the server.** The phone and the computer show the same tree, and it works on a VPS. Renaming a folder in Javis keeps its pin.
### Improved
- **Each row of the Vault tree now has a single three-dot button.** Create file, create folder, pin, download, rename and delete all sit in the menu it opens, so the buttons no longer hide the file name, above all on a phone.

## [0.539.0] - 2026-11-11
### Added
- **Chat boxes continue a numbered list.** Under a line like `1. ...`, a new line starts with `2. `, as in Claude. A new line is Enter on a phone and Shift+Enter on a computer (Enter on a computer still sends). Works in the main chat, Teams, Conversations and the chatbot trial box.
- A new line on an item that is still empty removes the number and ends the list. A line added in the middle moves the numbers below it up.
### Fixed
- **Javis Store shows "Bundle" packs.** A pack made of several kinds, such as Customer management (CRM), sat under no tab, so it could not be found or installed from the Store page. There is now a "Bundle" tab at the end of the tab row.

## [0.538.0] - 2026-11-11
### Improved
- **Welcome screen: the password is typed twice.** When the two boxes differ Javis says so at once and takes you to the box to fix, before any account is created. One mistyped character no longer locks you out of a fresh install.
- **An eye button shows the password.** One tap shows both boxes so they are easy to compare, another tap hides them again.

## [0.537.0] - 2026-11-11
### Improved
- **A tidier composer on a phone.** The plan usage ring, the model name and the effort level are now one pill (for example "Opus 5.5 Medium"), and the model name is no longer cut down to "Op...".
- **Tapping the pill opens one sheet from the bottom** with all three: plan usage (one line per window), the effort slider with Fast mode, and the model list with its search box. Picking a model closes the sheet; so do X, the dimmed area and pulling it down.
- A computer keeps its three buttons and three small popovers as before.

## [0.536.0] - 2026-11-11
### Added
- **A "Same assistants, confirm all" button per pack** on the Collaborators page. When Javis still has to ask about several assistants of one pack, one click answers for all of them.
### Fixed
- **Reinstalling a Store pack no longer asks to confirm Auto for each assistant.** Uninstall a pack and install it again (for example ECC: Engineering team) and Javis takes its assistants back as the same ones: Auto switch, goals and conversations stay. A file you wrote yourself under an old assistant's name is still asked about, as before.
- **An assistant with Auto off and no open goal no longer shows "Needs confirmation"** when its file goes missing and comes back.

## [0.535.0] - 2026-11-11
### Added
- **Click a file Javis made outside the brain to open it.** For example, a deck in ~/Documents. The chat used to show the file name as plain text. Now the full path is a link that opens the file in its default app on the computer, like a double click in Finder.
- The link appears only when you use Javis on the computer that runs it. On a VPS, through a domain or in Docker, the path stays plain text you can copy, as before. Links only open files inside the home folder. Programs and scripts never run; Javis only shows the folder that holds them. Thanks to mminhthu0304-gif for this contribution.

## [0.534.0] - 2026-11-11
### Added
- **The inbox says when a bot reply did not reach the customer on personal Zalo.** A reply used to show in the inbox as sent as soon as the bot had written it, even when Zalo refused it or the send timed out. A reply that went out now shows nothing extra. One that was not sent, one whose outcome is unclear, or one dropped because the customer wrote again gets a small line under it, with the reason. A reply stuck on sending for more than 5 minutes turns into outcome unclear. Thanks to hwangrin for this contribution.

## [0.533.0] - 2026-11-11
### Added
- **Large tool results no longer lose their middle.** Javis stores the full copy, hands the model a compact view with a reference, and the model reads back exactly what it needs. Reports stop missing orders and cost fewer tokens on every brain.
- **Computed by code, not by eye.** The `javis_query` tool pages through a source by itself, then sums, counts and ranks with read-only SQL. A large or a small model gets the same number.
- **A scout on the background model.** A read across several sources can go to the background model (`javis_scout`); only its findings return to the chat. A scout reads, it never sends or creates.
- **Recurring jobs remember how to get their numbers.** After the same run on two different days, Javis fetches the data itself next time. When the dates are not certain, the job runs as before.
### Improved
- **Tool search answers are smaller**, and Suggestions on the Usage page says how much of the tool results stayed out of the conversation.

## [0.532.2] - 2026-11-11
### Fixed
- **A connector that cannot start is no longer reported as "sign-in expired".** Javis recognised a sign-in error by looking for 401 in the error text, so when the install path happened to contain 401, a "file not found" error was shown as a prompt to Reconnect. 401 (and 502, 503, 504) now count only when they stand alone as a status code.

## [0.532.1] - 2026-11-11
### Fixed
- **Uninstalling a Store pack now says which brain its items are in.** A pack's assistants and skills go into the brain that was open at install time. Uninstalling from another brain removed them there, and the confirmation did not say which brain that was.
- The pack's card also says when its items are in a brain other than the one open, instead of a bare "Installed".

## [0.532.0] - 2026-11-11
### Improved
- **Personal Zalo: a message is read the moment it arrives, no more scan every 20 seconds.** Javis used to ask Zalo all day even when nothing came in, and a group message waited up to 20 seconds before a bot saw it. A message is now read when it arrives; on a day with no message nothing is read.
- With no message Javis runs no timer for Zalo at all. When the Zalo process stops, Javis restarts it at once and catches up. A machine still on the older Zalo version keeps the timer and loses nothing.

## [0.531.1] - 2026-11-11
### Fixed
- **A group bot drops the wrong "missed" labels it learned before 0.530.7.** That version stopped new wrong labels, but the old ones stayed in the store and kept pushing the bot to talk. The first time the store opens after the update, Javis removes "missed" labels put on reactions, gives the affected groups their threshold back, and stops treating labels it inferred from an owner's message as something the owner taught.
- What the owner really taught (a thumb, telling the bot to stop, a lesson in chat) is kept.

## [0.531.0] - 2026-11-11
### Added
- **A scheduled task now sends the pictures it just made.** A recurring report drawn as an image (ads, sales on a fixed template) used to reach Zalo Bot and Telegram as text only, while the picture stayed in the brain. Images named in the answer and created during that run now come with it, up to 4 per run.
- Zalo Bot only takes images, so PDFs and spreadsheets are unchanged. A picture that fails to send does not fail the reminder: the text still arrives.

## [0.530.9] - 2026-11-11
### Fixed
- Restore Edit configuration for custom MCP connections signed in with OAuth. URL edits retain authentication and prevent forwarding OAuth credentials to another origin.

## [0.530.8] - 2026-11-11
### Fixed
- **Codex runs at the chosen reasoning level right after Javis restarts.** Until someone opened the Models page, bots and background jobs on Codex fell back to Codex's own default (usually high) even when low or medium was set, which was slower and used more of the plan.

## [0.530.7] - 2026-11-11
### Fixed
- **A group bot no longer teaches itself to answer reactions.** An owner's heart on a customer's message, or two reactions in a row from one person, used to count as the bot having missed the earlier message, which made it talk more in exactly the groups where staying quiet was right.
- "up" inside an ordinary sentence and "ask again" inside a long instruction are no longer read as a customer asking again.
- A label the bot inferred from an owner's message no longer weighs as much as something the owner taught it directly.

## [0.530.6] - 2026-11-11
### Fixed
- **A workflow step now runs at its assistant's reasoning level.** The level set on an assistant only applied to its chat and team turns; a workflow step, including a Kanban job routed to a workflow, always ran at the model's default. A step whose assistant set no level runs as before.

## [0.530.5] - 2026-11-11
### Fixed
- **A scheduled Codex job is no longer dropped because the tool hub came up late.** A hub that took over 20 seconds used to cost the whole reminder or recurring run until its next slot. Javis now waits up to 45 seconds and tries once more after 30 seconds. The failure happens before the model is called, so the retry costs no turn and repeats no action.

## [0.530.4] - 2026-11-11
### Fixed
- **Chatbots on a ChatGPT plan now move to the next account when one runs out.** A dedicated bot always called with account 1 and ignored the account order on the Models page, so it failed with a 429 while another account still had usage.
- A bot only switches accounts before it has said anything or called any tool, so customers never get a duplicate message.

## [0.530.3] - 2026-11-11
### Fixed
- Lazy Hub tools accept JSON-encoded arguments so compatible gateways can preserve dynamic fields. Invalid arguments are rejected before dispatch, with existing permission checks preserved.

## [0.530.2] - 2026-11-11
### Fixed
- **Chat images no longer turn blank after 30 days.** A sign-in used to expire exactly 30 days after login however often it was used; chat kept working while images and lists silently failed. A session in use now renews itself.
- **A sign-in that expires mid-use brings up the sign-in screen** instead of leaving the page quietly broken.

## [0.530.1] - 2026-11-10
### Fixed
- **A recreated assistant can confirm its Auto again.** The card said "Auto: Needs confirmation", but the right column had neither "Same assistant" nor "This is a new assistant", so Auto could never be turned back on. Both buttons now show right under the assistant's settings.

## [0.530.0] - 2026-11-10
### Added
- **Each brain pins the tools it uses most.** When a brain has many sources connected, a tool must be searched for before it is called, one extra round each time. Javis now counts which tools each brain calls most and pins a few of them (up to 4 by default; Javis Core widens that up to 8 when needed): a pinned tool is called directly. Background work such as loops gains the most, because it had to search again on every run. Nothing to set up, and a notice in the bell tells you when tools are pinned.
- **See and switch it off by talking.** Ask Javis "which tools are pinned" for the list with how many calls went direct and how many still needed a search. Say "stop pinning tools" to turn it off.
### Improved
- **The pinned list follows your habits.** A tool you stop using leaves the list and a newly frequent one joins. One brain's list changes at most once a day and has a size bound, so the prompt does not grow and the provider's cache is rarely refreshed.
- **What you tell Javis Core stands.** A value you set by talking, for any self-tuning knob, is not changed back by Javis Core for 30 days, restarts included.

## [0.529.1] - 2026-11-10
### Fixed
- **Claude answers again on Windows machines that installed it with npm.** After an update every Claude chat turn failed with "Refusing to execute batch script ...claude.CMD". Javis now finds the real `claude.exe` next to that file (or the native install, or the one bundled with the SDK), so nothing needs reinstalling. Codex was not affected.

## [0.529.0] - 2026-11-10
### Added
- **Javis Core runs one improvement loop.** Any part of Javis that wants to tune itself registers a "knob" with Javis Core. The loop moves every knob the same way: one step at a time, inside its bounds, at most once a day, with its reason logged, a notice in the bell, and a way back by talking. The loop is plain code: it calls no model and does not touch a chat turn.
- **Self-learning tunes when a batch starts.** When most recent batches learned nothing (common when you ask one or two quick questions), Javis Core raises the number of turns a batch needs; when batches are useful again it lowers it. Turns below the bar stay queued and are learned with the next ones.
- **Tell Javis how to learn, by talking.** Say "do not turn each day's revenue into a memory" or "only remember settled decisions": Javis Core keeps it as a lesson and every learning batch reads it first. Review and revoke it like any assistant's lessons.
### Improved
- **A wrongly learned memory counts.** A memory Javis learned by itself that you ask it to forget counts as a learning mistake, so the next batch runs one model stronger. Forgetting a memory you wrote yourself changes nothing.
- **One place to look and to undo.** Ask Javis "what is background work and learning adjusting": one answer with the model of each background job, the knobs being tuned, the recent changes and the lessons about learning.

## [0.528.1] - 2026-11-10
### Fixed
- **Connecting Google Ads no longer demands a developer token.** The box is optional now and the guide follows the Google Cloud path: enable the Google Ads API, apply for Explorer access inside the project, then create the OAuth client. New users are no longer stuck asking for a token Google no longer requires.
### Security
- **Google Ads label tools no longer run at Read only.** Google's newer MCP adds tools that create, edit and delete labels and upload a video to YouTube; the two label tools were wrongly classified as read. They now need Full access, creating assets needs Draft writes, and the connection card says what each level can change.

## [0.528.0] - 2026-11-10
### Added
- **The background model has an Automatic mode, and it is the default.** Background work used to run on the provider's default model, which on a plan is usually the strongest and costliest. Javis now uses MAIN's provider and picks two models from that provider's own list: a light one for the work Javis starts itself (self-learning, next-message suggestions, judging), a middle one for the jobs you hand over (reminders, loops, Kanban). The Models page names both. Javis picks again only when that provider's model list changes, and leaves a notice in the bell each time.
- **Each background job finds the model that is just enough for it.** The two models above are only where a job starts. Every reminder, loop, kind of Kanban job and self-learning has its own rung: a failure caused by a model that was too weak climbs one rung for the next run, several good runs in a row try one rung lower, and a failed try goes back up. A spent quota, a lost sign-in or a dropped connection does not change the model. Each change leaves a notice in the bell with its reason.
- **Adjust background work by talking; there is no setting.** Say "save tokens for me", "the report job must be reliable", "this morning's report was wrong" or "which model is background work running on": Javis records what you want for everything or for one job, adjusts, and undoes a model change when you ask.
- **A model you choose yourself is never changed.** Press Change model in the Background model block and choose one: it stays. To go back, choose "Automatic (recommended)" at the top of the list. On existing installs, a background model still on its starting setup moves to Automatic; one you had changed stays as it is.
- **Javis's own work waits when the plan is nearly used up.** Once the plan's 5-hour window is 80% used, self-learning and next-message suggestions wait for the reset, and what is left is kept for your chat.
### Improved
- **Self-learning learns memories and wiki notes only by default.** Skill learning adds a second verify pass to every batch and switches on the background skill judging, the costliest part while you are not typing. Existing installs were switched off once too; turn the Skill switch on the Self-learning page back on if you need it.
- **Self-learning runs 15 minutes after the last event, once per conversation.** A batch used to fire every 3 chat turns, so a 12-turn chat opened four batches that each re-read much the same messages. Javis now waits until the brain has been quiet for 15 minutes (you asking again, a background job finishing or a customer talking to a chatbot all start the wait over) and learns in one batch, reading each message once. A day with no event learns nothing and costs nothing. "Remember this" is still learned after 30 seconds, and a brain that is never quiet (a chatbot with customers all day) still learns after 2 hours at most.
- **The daily ceilings of self-learning are gone.** 40 batches and 15 million tokens a day fit neither a heavy user nor a light one, and at the ceiling Javis still ran the batch and only kept its result from being written. The new rhythm already ties the number of batches to the number of conversations.
- **Next-message suggestions and other text-only turns are much lighter.** These turns (the suggestion after every chat turn, the reply judges, incident triage, habit lines) use no tool, yet still sent Claude Code's own rules and every tool description. The measurement already in the code for the same question: 27,665 tokens with them, 183 without. They are no longer sent.

## [0.527.2] - 2026-11-10
### Improved
- **Long answers stream without stutter.** While text is arriving, Javis only redraws the block being written and leaves the finished ones alone. Measured with a 20,000 character answer on a slow phone: render time from 5.4 seconds down to 1 second, and no more freezes.
- **The home screen rests lighter.** The starfield behind the sphere draws less often when nobody is speaking and Javis is not thinking, and looks the same. A phone left open runs cooler and uses less battery.
### Fixed
- **The Models page no longer slows the app down over time.** Every visit left a set of drag listeners behind that was never removed. One shared set remains.

## [0.527.1] - 2026-11-10
### Fixed
- **Teams no longer stay stuck on an account that ran out.** With several accounts on a Claude Code, ChatGPT or Grok Build card, a team member's turn now runs on the account that still has quota, like chat and background work. Before, teams always ran on account 1, so once it hit its weekly limit the whole team answered "You've hit your weekly limit" while the other account still had quota.
- **A team turn that runs out of quota runs again on the next account.** When the account refuses before any tool call, Javis rests it and runs the turn again at once, and the reply says which account answered. A step that already called a tool is not run again, so nothing is sent or posted twice.
- **The out-of-quota sentence is no longer posted as a member's reply.** Claude Code sometimes prints it as a normal answer; teams now recognise it and treat it as an out-of-quota error.
- **Workflows rotate accounts too.** A workflow step on Claude Code or ChatGPT starts on the account that still has quota; when the account runs out before the step did anything, the step runs again on the next account and the run carries on. Before, the whole run stopped with "the plan is out of quota" while the other account still had quota.
- **The card on the Models page names the account in use.** Its first line shows the name, e-mail and plan of the account that is running. Before, it always showed account 1, so a card running on a Max account still read "Pro".

## [0.527.0] - 2026-11-10
### Added
- **The Claude Agent SDK updates itself.** The "Update Claude Code automatically every day" switch on the Models page now also keeps the Claude Agent SDK package on the newest release of its series. Javis only takes a release at least three days old, checks it before keeping it and puts the old one back if the check fails. The new version is used from the next restart. The Docker build still gets it with each Javis image.
### Security
- **Tighter chat rendering, tool hub and background runs.** Text in a message can no longer slip code into the dashboard. The tool hub only answers the machine Javis runs on. A run at the Draft level only writes ordinary files inside the brain.
- **A customer chatbot below Full access can no longer queue work for the AI to run later.** It can still create a reminder that only says its text. Raise the bot to Full access if it should queue work itself.
- **A brain imported from a file always arrives at rest.** Loops, plugins and reminders are off however the file spells them, and engine settings that run commands are not imported. The PDF library moves to a patched release.
### Improved
- **Chat is lighter on the disk, and one broken connection no longer slows every turn.** Each chat turn forces far fewer disk syncs (most visible on a VPS). When a data source hangs twice in a row, Javis answers at once with the tools it has and retries in the background.

## [0.526.2] - 2026-11-10
### Fixed
- **Claude Fable 5.2 is in the model picker.** The Claude model list used to come only from the installed Claude Code, so a machine whose Claude Code had not updated yet missed new models even after updating Javis. The list now also includes the models this Javis release knows, newest first.
- **Claude Haiku 5.5 joins the fallback list and the cost estimates are corrected** for Fable 5.2, Opus 5.5, Sonnet 5.5 and Haiku 5.5 on the Usage page.

## [0.526.1] - 2026-11-10
### Improved
- **Node and Link counts sit inside the graph.** The line beside the brain picker is gone; the counts now show in the graph's top-left corner, and the eye button hides them with the other labels.
- **A tidier brain list.** Each brain reads "1920 Nodes · 2480 Links" on a single line in slightly smaller text, no longer split in two.

## [0.526.0] - 2026-11-09
### Added
- **Every chat in the history column has a "..." button** in place of the four separate icons (pin, move to project, rename, delete). Its menu: Pin to top, Move to project, Rename (right on the row), Share a link, Export as .md, Mark as unread, Archive and Delete. A right click, or a long press on a phone, opens it too; on a phone it slides up from the bottom with large rows.
- **Archive a chat:** it leaves the list but keeps every message, so Javis still remembers it and search still finds it. The "Archived" row at the bottom of the column lists them; an archived chat that is open shows "Back to the list" in its title bar. Writing in an archived chat brings it back to the list.
### Improved
- **Delete asks again inside the menu**, suggesting Archive when the goal is only a tidier list, instead of the browser's dialog.
- **No more "Show more" button:** the list loads more by itself at its end.
- **Tidier rows:** a pinned chat shows a small pin before its title, the project name has a folder icon in normal weight, the AI brain name is in light grey.

## [0.525.3] - 2026-11-09
### Fixed
- **Notice times now match the timezone in Settings.** On a VPS, security alerts and the "System notice" card in Javis Core printed the server's clock (UTC), seven hours off Vietnam time. They now follow the timezone you picked.
- The same fix covers the "back at" time when ChatGPT Live runs out, the backup sync time, the last Threads reply, and the webhook event time Javis reads.

## [0.525.2] - 2026-11-09
### Fixed
- **Workflows run by a Claude agent can use every Javis connection.** Jobs routed to a workflow (even at Full access) and workflows run from chat no longer report "missing tool" when they need Gmail, Sheets, Zalo or another MCP.
- **Chatbot, the Conversations tab shows only the open brain's chats.** Pages and bots moved to another brain no longer show in the old one, counts included. Turn on "every brain" in the Channels tab to see them all.

## [0.525.1] - 2026-11-09
### Fixed
- **The automated check is green again.** Two updates added server routes at the same time, so the reference table had stale positions. Nothing changes for users.

## [0.525.0] - 2026-11-09
### Added
- **Choose which brain is the default.** In the brain picker, tap the star on a brain to make it the default. Work that names no brain runs there, and every synced machine follows.
- **The old Brain Default can be deleted.** Once another brain is the default, Brain Default is an ordinary brain and deletes like any other (still kept in the trash for 30 days). It no longer comes back on its own.
- **Know before you delete.** The delete box now says how many loops and reminders stop with the brain, and which bots answer from it so you can move them first.

## [0.524.0] - 2026-11-09
### Added
- **Connecting GitHub checks for git first and installs it when it is missing, then opens the sign-in step.** Windows uses winget or the official Git installer (no admin rights), Mac uses Homebrew or Apple's tools, Linux uses the package manager when Javis is allowed to.
- **A connected GitHub card on a machine without git gets an Install git button.** If the install fails, Javis shows the exact command to run by hand, Try again and Skip.
### Fixed
- **A git installed while Javis runs is picked up right away, no restart needed.** A server started before git was installed used to keep saying "git is not installed".

## [0.523.1] - 2026-11-09
### Improved
- **Reopening the neural graph, opening another tab or a phone reconnecting no longer freezes the whole app.** The app shares one file watcher per folder, built once and kept for 15 minutes after the graph screen closes. Before, each opening built it again, once making everything else wait almost 3 seconds.
- **The tool list of each MCP connection is remembered for 10 minutes** instead of asking every server again each minute, so far fewer one or two second freezes while chatting. The Test button and the health check still ask the server directly, and a connection that announces new tools is asked again at once.

## [0.523.0] - 2026-11-09
### Fixed
- **The install button at the foot of the left menu no longer spills out** on touch tablets and laptops: it is the size of the star button, reads "Install app", and shows only its icon when the menu is folded.
### Improved
- **Phone: the model picker moved into the input card, right next to the effort picker**, just like on a computer. Tapping it opens the model list right above the card, never wider than the screen.
- **A cleaner top bar:** only the menu button, the notification bell and the + for a new conversation remain.

## [0.522.0] - 2026-11-09
### Improved
- **Changing the password now has a "Confirm new password" box.** Javis saves only when both entries match, so one typo can no longer lock you out. It applies to the Account page and to the login block in Settings.

## [0.521.1] - 2026-11-09
### Improved
- **Opening the neural graph no longer freezes the whole app.** The graph's file watcher is built on its own thread, so a brain with many folders no longer makes everything else wait up to 2 seconds each time the screen opens.
- **Every outgoing connection shares one set of security certificates**, loaded once on a background thread at start-up. Before, each outgoing call (community news, Telegram, Zalo, models...) loaded the whole set again, once freezing the app for almost 2 seconds.
- **Reading the personal Zalo history runs in the background.** After each read, looking for missed messages in the history file no longer blocks anything else.

## [0.521.0] - 2026-11-09
### Improved
- **Answers stretch across the whole chat instead of leaving a wide gap on the right:** on the Partners page an answer now reaches the right edge of your own messages (on an iPad from about 780px to over 1,000px), so there is much less scrolling. On a very wide monitor it stops at about 120 letters per line so reading stays easy.
- **The Chat and Teams pages follow the same rule:** answers are as wide as the chat column, and agent replies in a team are no longer held at 680px.

## [0.520.0] - 2026-11-09
### Added
- **Export and upload a whole brain as one .zip file:** each row of the brain picker has an Export button. The file carries notes, images, agents, skills, workflows and memory, and leaves out tokens, raw chats and git history. "Upload a brain (.zip)" always makes a new brain and never overwrites one. Plugins, loops and reminders that come with the file arrive switched off; turn them on where they live if you want them. There is no fixed size limit: the server takes what its free disk can hold, up to a million files. Packing and unpacking run in the background with progress, and the upload goes in 32MB pieces, so a large brain still gets through Cloudflare Tunnel.
- **Rename and delete right on each row of the brain picker**, with New brain, Upload a brain and Open an outside folder at the bottom. The four separate buttons beside the picker in the top bar are gone.
### Improved
- **Start-up screen:** opening Javis shows the logo and "Starting Javis…" until the first page has its data. Right after an update or a restart it also says the first open can take a little longer.
- **Every screen that waits for data uses the Partners page's loading look:** a small spinner with "Loading", or a centered one for a whole page. A page still loading no longer says "in development" by mistake.
- **The node and link counts in the top bar show only on the neural graph screen**, so other pages are tidier.
- **The brain picker shows each brain's node and link counts**, as its graph counts them. They are counted only when the picker opens, so page load is not slowed.

## [0.519.0] - 2026-11-09
### Security
- **A leaked admin link stays out of Google.** Every Javis page now carries `noindex`, the login screen and share links included.
- **AI bots cannot read Javis.** GPTBot, ClaudeBot, PerplexityBot, SEO tools and scanners such as Shodan and Censys get a 403 and see nothing. Javis also serves a `/robots.txt` that forbids them.
- Real browsers, link previews in Zalo or Telegram, webhooks and Javis Gate work as before. To turn the blocking off, set `JAVIS_BLOCK_BOTS=0`.

## [0.518.1] - 2026-11-09
### Security
- **Account security files stay out of git and Docker images.** The account fingerprint, security log, sign-in networks and session details are now ignored, so `git add -A` or a local `docker build` no longer picks them up.

## [0.518.0] - 2026-11-09
### Improved
- **The Partners and Teams pages show "Loading…"** where a list or a conversation has not arrived yet, instead of an empty space that looked frozen.
- **A team opens with its Info tab showing** in the side panel on a wide screen. Close the panel and Javis remembers it next time.
- **Team search, settings and close buttons look cleaner:** square, borderless, in the same style as the tabs beside them.
- **The team list loads about 2.5 times faster**, and opening a team takes the same time whether it holds a hundred or tens of thousands of messages.

## [0.517.1] - 2026-11-09
### Fixed
- **Opening a chat on the Partners page no longer says "taking too long" by mistake.** No error while the page is reconnecting. A Javis Core open that hangs shows the error with Retry, and Retry really loads again instead of waiting on the stuck load.
- **Background work on ChatGPT (Codex) that was refused file writes now says it is an environment problem**, with what to change, instead of sitting in "waiting for your answer".
- **Memories written by background work no longer get the source of a chat** that happened to be open at the same time.

## [0.517.0] - 2026-11-09
### Improved
- **A tidier Account page.** The page header is gone, the Account and Security tabs sit right at the top.
- **CLI API tokens moved to the Integrations page** (Work group, formerly Webhooks), tab API token. Both are doors for another program to call Javis, so they now live together. Existing tokens keep working.

## [0.516.1] - 2026-11-09
### Fixed
- **ChatGPT (Codex) keeps its tools when a chat resumes after a few idle minutes.** Calendar, Zalo and Drive work on the next turn. On Windows, Codex background work at the "Can write" level writes files again.
- **Memories no longer break or lose their details after a chat turn.** A memory with a colon in its description keeps its type, description and tags. A memory already broken heals when edited in the app.
- **Ollama Local runs Team jobs and background work.** No more "engine is not ready" when Ollama at home has no key.
- **Steadier connections:** behind Caddy (Hostinger VPS) the Facebook sign-in button is no longer locked, the CapCut card signs in, and GitHub in chat uses the saved check commands and understands apps in a subfolder.

## [0.516.0] - 2026-11-09
### Security
- **A bot reads only the documents in its Agent's Documents section**, plus the `rieng-theo-nhom/` folder and the Google files linked from the Agent. Before, every note of the brain counted as a document, so a bot could quote the owner's private notes to customers.
- **To do after updating:** open each bot's Agent and add the price lists, policies and guides the bot should read. A bot with no listed file answers from its Agent's role only.
### Fixed
- **Bot document lookups, auto learning and reminders no longer freeze the app for seconds.** They run on worker threads and no longer walk the whole brain.
- **The Partners page no longer waits on the Resonance data lock**, and the connection catalog is no longer re-checked on disk at every call.

## [0.515.0] - 2026-11-09
### Security
- **New Security tab on the Account page.** See 2FA, the devices signed in (IP, browser, last activity) and the history of successful and failed sign-ins and every account change. Sign out one device or all others without changing the password.
- **Instant alerts on account changes.** Username, password or 2FA changes and sign-ins from a new network reach the owner's bell and Telegram right away. If the settings file is edited outside Javis, every device is signed out and a red warning shows.
- **The AI assistant can no longer touch secret files** (settings, encryption key, sessions) at any permission level. To remove 2FA when locked out, add `JAVIS_RESET_2FA=1` and redeploy.
- **Hostinger: port 7777 closes to the Internet once an HTTPS domain is set**, leaving only the encrypted way in.

## [0.514.0] - 2026-11-09
### Added
- **File editors save by themselves, like Google Docs.** About a second after you stop typing the file is saved, and the Save button shows "Saving…" then "Saved". Closing, switching files, reloading or a stray Back swipe no longer loses typed text.
- **Text survives a lost connection.** Unsaved text is kept in the browser and restored the next time the file opens.
- **A dictation mic in the .md and .txt editors.** Press, speak, and the words land at the cursor, rewritten in context, like the mic in the chat box.
### Fixed
- **Text blocks (such as an email draft's TEXT block) wrap** instead of running off to the right. While editing, a sideways touchpad swipe no longer sends the browser Back.

## [0.513.0] - 2026-11-09
### Improved
- **The app opens noticeably faster.** The ~110 interface files loaded at startup now travel as one bundle. With 150 ms of network delay the Partners list shows after about 2 seconds instead of nearly 5.
- **No stall on the first page after a restart or an update.** Minified files are kept on disk, so the server does not redo them from scratch; only files that just changed are minified again.
- **The Partners page no longer waits in a queue.** The reads for the list, the Resonance status and background work now run off the main loop and stop holding up other requests.

## [0.512.0] - 2026-11-09
### Added
- **Personal Zalo bots show "typing..." in groups.** It starts only after the bot has decided to answer (it was called, or the judge chose to speak up) and lasts until the reply is sent, so a group no longer sits in silence for 20-30 seconds. A message the bot leaves alone shows nothing.
- **An on/off switch on the Chatbot page** for each bot, on by default.
### Fixed
- **Private-chat "typing..." no longer goes quiet for an hour.** One chat that Zalo refused, or an MCP restart, used to switch it off in every chat of the account for an hour. Now only that turn loses it, and it lasts until the message has gone out.

## [0.511.0] - 2026-11-09
### Added
- **Each chat in the left column carries a small folder tag with its project name.** You can tell which group a chat belongs to at a glance. The tag hides while the list is filtered to that one project.
- **The engine tag names the brain:** "Claude" instead of "cli", plus "Codex", "Grok", "OpenRouter" and so on instead of internal ids.

## [0.510.1] - 2026-11-08
### Fixed
- **Zalo's "Import old messages" button actually imports.** Any chat with even one message in the Inbox used to be skipped, so on an account already recording conversations the import added almost nothing. A chat that has messages now gets the ones older than its first message, placed above it in time order.
- Imported old messages do not land at the bottom of an open chat, the bot does not take them for new messages, and groups still keep only their latest messages.

## [0.510.0] - 2026-11-08
### Added
- **The seven API-key brains show the "Plan" card in the chat too.** OpenRouter, OpenAI, Anthropic API, Gemini, Groq, DeepSeek and Ollama get a `javis_plan` tool: for a job of three steps or more the model lists the steps and ticks each one off, like Claude Code, Codex and Grok Build. Ordinary questions do not use it.
- It costs about 200 tokens a request for the tool description (cached by most providers), plus one short tool round each time the list is updated. Switch it off in the composer "+" menu, "Plan long jobs (API brains)". Only the owner's chat gets it, not customer bots or background jobs.

## [0.509.0] - 2026-11-08
### Added
- **The chat shows the engine's task plan as a checklist.** When Claude Code, ChatGPT (Codex) or Grok Build plans a multi-step job, a "Plan 2/5" card appears above the answer: done items ticked and struck through, the running one in bold, the rest open. The activity line under the chat says which step it is on. The card stays after a reload.
- No extra tokens: Javis only draws the list the engine already made, with no extra model call.
- **The Jobs tab on the Partners page shows what the assistant is doing in the chat.** The tab only listed queued jobs, so it looked empty while the assistant worked through several steps in the chat beside it. A "Working in the chat" card now shows the step count and the plan, and goes when the turn ends.
- **The Jobs tab lists the workflow runs the assistant took part in.** One card per run: while it runs it says which step and whose, a run waiting for review sits under Needs you, a failed one is marked failed, and Open goes to that workflow. The source filter gains "Workflows". A run cut off mid-way (the server stopped during it) no longer stays In progress for ever.
### Fixed
- **The status dot on an assistant's card agrees with its Jobs tab.** A finished job you pressed Done on (archived) or deleted no longer lights the green "just finished" dot, or the red one when it failed.

## [0.508.1] - 2026-11-08
### Fixed
- **The Partners page chat box no longer locks.** Since 0.503, clicking a partner (or a reply just finishing) could leave the chat box refusing the cursor, even after Ctrl+Shift+R. Conversations open at once again.
- **A conversation that takes too long to open shows an error with a Retry button**, instead of a silently locked chat box.
- **A new version refreshes what Javis keeps in the browser by itself**, no Ctrl+Shift+R needed.

## [0.508.0] - 2026-11-08
### Improved
- **GitHub cross review is now your call, off by default.** Green CI merges, with no extra model called to review. To review, turn it on per repo (GitHub card, the "..." menu, Cross review), press **Review now** on the chat's GitHub icon, or say "review this PR".
- **The review runs on the model you are chatting with by default**; it no longer has to be another vendor. Another model can be picked per repo or per review.
- **Findings wait for your pick.** Javis no longer sends them off to be fixed: it holds the merge and lists them with **Fix them** and **Skip and merge**.

## [0.507.2] - 2026-11-08
### Fixed
- **GitHub cross review runs on the model you picked.** It used to send an empty model, so a Groq card fell back to `llama-3.3-70b-versatile`, which Groq shut down on 16/08/2026, and every review answered 404 and was skipped. The background model now reviews first (when it is from another vendor than the author), other cards use the model and reasoning level picked on the card, and the chat names the model that reviewed.
- **Groq's default model is now `openai/gpt-oss-120b`**, the replacement Groq names for `llama-3.3-70b-versatile`.

## [0.507.1] - 2026-11-08
### Improved
- **Accept or send back right in chat.** When a background job fails its automatic check twice, the notice on Telegram, Zalo or the web chat now lets you just reply "accept" or "fix it", no need to open the Tasks page. With several jobs waiting, Javis asks which one.

## [0.507.0] - 2026-11-08
### Added
- **Zalo OA grants access with OAuth v4.** On Add channel, Zalo OA, paste the App ID, App secret key and OA secret key and click Grant access with Zalo: pick the OA, click Allow and Javis saves the channel by itself. No more copying a refresh token from API Explorer. The form shows the Callback URL to paste into the Zalo app once.
- **Grant again in one click.** When the refresh token dies, open Edit on the channel and click Grant access again with Zalo; Javis uses the saved keys and the bot on duty restarts.

## [0.506.3] - 2026-11-08
### Fixed
- **Dictation no longer stops when you switch tab.** Alt Tab or another page while dictating, the computer keeps listening and the words are all there when you come back.
- **On a phone it picks up again when you return.** A phone cuts the mic while the browser is in the background, so speech said in another app is not heard. What was already recorded is kept, and the mic reopens by itself when you come back to Javis, no new press needed.

## [0.506.2] - 2026-11-08
### Fixed
- **Updating no longer "loses" teams.** When the page reopened while the server was still starting, Javis silently switched to Brain Default, so the Teams page listed another brain's teams and new teams were created there. Javis now always opens the brain you picked and keeps retrying until the brain list loads.
- No team data was ever deleted: a team that "vanished" before is in the other brain, pick that brain in the brain selector to see it.

## [0.506.1] - 2026-11-08
### Fixed
- **A background job that fails its automatic check no longer shows an empty "Type your answer" box.** Before, a finished job that failed the check moved to "needs your answer" even though there was no question.
- **On the first miss the job goes back to its worker to fix**, using the checker's reason, without bothering you.
- **Only a second miss reaches you**, as a card saying "Automatic check did not pass" with two buttons: **Fix and run again** or **Accept as is**. Checking a finished job again and failing shows the same two buttons.

## [0.506.0] - 2026-11-08
### Added
- **Your ChatGPT plan hears your voice, no key needed.** Once ChatGPT is connected on the Models page, dictation, Basic calls and Telegram or Zalo voice messages are heard by the plan itself, and a Vietnamese sentence with English words keeps both languages.
- **The ear follows the model in use.** With ChatGPT as the main brain the plan hears first; with Groq or OpenAI, that vendor's ear. Claude, Antigravity and Grok offer no ear on their plans, so Javis uses the best one it has.
### Improved
- **Agents hear with their own ear.** An agent on a vendor's model has its dedicated bot's voice messages and its chat's dictation heard by that vendor, not by the main brain's.
- **Ears upgrade with the vendor, scored first.** Once a day Javis asks Groq, OpenAI and Google for their models. When a new one appears, it and the model in use hear the same Vietnamese and English sentences, and the new one is used only if it is not worse. When an ear fails the next one hears, so the sentence is not lost.

## [0.505.2] - 2026-11-08
### Fixed
- **Zalo messages no longer slip past the inbox after a short connection drop.** Javis uses javis-zalo 1.9.1. When the Zalo connection dropped for under 5 seconds and came back on its own, the messages in between only reached the history, not the inbox or the bot. They now arrive live like any other message. One faulty message also no longer takes the rest of its batch down with it.

## [0.505.1] - 2026-11-08
### Fixed
- **Bots no longer send "You've hit your monthly spend limit" to customers.** Once the Claude plan's monthly extra-usage cap was spent too, Claude Code printed a new notice Javis did not recognise, so a Zalo bot pasted that English line into its reply to a customer. It now counts as a failed turn like every other plan-limit notice: the customer receives nothing and the owner is told in the notification bell. Chat, Kanban jobs and workflows also read it as the plan running out, with the reset time.
- **Plan-limit notices with a curly apostrophe (You’ve) are recognised** like the straight one.

## [0.505.0] - 2026-11-08
### Improved
- **The reading voice follows the language of each answer.** An English answer is read in proper English by an English-speaking voice, no more "Vinglish". A Vietnamese answer is read by Hoai My or Nam Minh, and English words inside it are still said the Vietnamese way.
- The voice picked in Settings decides male or female: with Hoai My picked, English answers are read by Emma; with Andrew picked, Vietnamese answers are read by Nam Minh. Voice notes sent on Telegram follow the same rule.
- **The interface now comes in English and Vietnamese only.** The German translation was removed from the language picker. A device set to German falls back to English.

## [0.504.0] - 2026-11-08
### Added
- **The Zalo bot on the Admin channels page can call a partner, like Telegram.** Type `@<name> <question>` to ask once, or `/agent <name>` to let that partner answer the whole chat.
- **Assistant cards on the Partners page show their tags right under the name**, beside the avatar. Javis Core's "System" badge moved to that line too. In a narrow column the extra tags fold into "+n".
### Fixed
- **Chats from Zalo and Telegram (Admin channels) now show in Javis Core's history**, and a chat that called a partner shows in that partner's history, labelled TG or zalo.
- **`/brain`, `/reset`, `/stop` and `/model` on the Zalo admin bot act on the chat you are in.** Before, they changed another session, so the chat could land in the default brain.
- **A dedicated bot can no longer share the Zalo admin bot's token.** Sharing it split the messages and half of them went to the customer inbox, missing from your chat.

## [0.503.2] - 2026-11-08
### Improved
- **While Javis answers or runs a Kanban job, other clicks no longer wait in line.** Reading and writing the chat history during each turn (including reading back a long chat to send to the model) and every write of a Kanban job now run on worker threads, off the loop that serves the interface.
- **Read-heavy pages (Files, memory, backup, self-learning, reminders, loops, chat groups, chat assets...) no longer stall the whole server on a large brain.** Blocking calls on the main loop went from 347 down to 218, Kanban to 0.
- A new test stops that number from growing again.

## [0.503.1] - 2026-11-08
### Fixed
- **The Javis home-screen app on iPhone (iOS 26/27) no longer shows a blur strip at the top.** The status bar is now solid and the page starts right below it, so iOS has nothing left to blur.
- **One-time step:** remove the Javis icon from the Home Screen, then open Safari, tap Share, Add to Home Screen again. iOS only reads the status bar style when the icon is added.

## [0.503.0] - 2026-11-08
### Improved
- **Opening the app, a page or a chat now asks the server in one trip instead of several waves.** Javis learns what each of these moments reads, then sends it all together next time, and the server streams each answer back as soon as it is ready. Measured over a slow link: app start from 3.5 s to 2.6 s and from 47 requests to 22; a chat switch from 5 requests to 1.
- Anything the server leaves out of a batch is simply asked for on its own, as before, so nothing goes missing.

## [0.502.0] - 2026-11-08
### Improved
- **Going back to a chat shows it at once, even after reloading the page.** Javis keeps the last part of the 50 most recent chats in this browser, draws from it, then asks the server for the newest copy. Measured over a slow link: from about 0.3 s down to 0.03-0.04 s.
- **The chat you are teaching Javis in no longer loads from scratch.** Leaving a chat with new messages fetches its new copy in the background, and so does a reply that finishes in another chat. The first chats of the list are loaded ahead when the device is idle, phones included.
- **The Skills, Connections, Channels, Settings, Models, Self-learning, Plugins and Webhooks pages show at once on a return visit.** A page draws the data of the last visit, then updates itself if anything changed, unless you already clicked or typed on it. Measured over a slow link: from 0.3-0.7 s down to 0.02-0.1 s.
- Signing out clears the chats kept in the browser.

## [0.501.4] - 2026-11-08
### Improved
- **Private Zalo catch-up no longer runs on a schedule.** Javis only reacts when the Zalo history file actually gets new messages, and only looks at those. A day without messages costs almost nothing (one file size check after each read), with no Zalo call and no scan of quiet chats.

## [0.501.3] - 2026-11-08
### Fixed
- **Bots hear Zalo voice messages.** A Zalo voice message is bare AAC, which Groq and OpenAI refuse, so the bot said it could not hear it. Javis now detects the format from the file's bytes and converts it to mp3 before sending, on every channel.

## [0.501.2] - 2026-11-08
### Fixed
- **Pages and chat switches no longer stall for seconds while Javis works in the background.** The Kanban dispatcher (every 5 seconds) wrote its job store on the server's main loop, so whenever that store was busy every click waited too, sometimes over a second. That work now runs on a worker thread.
- **The Claude Code self-update no longer freezes the server for 3 seconds.** Reading the model list out of the `claude` program moved to a worker thread as well.
### Improved
- **`/health/loop` now records short freezes too (from 0.3 seconds).** Each one is counted against the code that caused it and ranked by total time lost, so the next slowdown names its own cause.

## [0.501.1] - 2026-11-08
### Fixed
- **Private Zalo chats no longer have holes in the inbox.** A private chat could stop at one message while the phone kept going both ways. About every 1.5 minutes Javis now compares the inbox with the Zalo history and writes what is missing, including messages typed on the phone. Recovered messages show as unread, are not handed to the bot for a late reply, do not duplicate what the bot already sent, and never replace the chat's last message.

## [0.501.0] - 2026-11-08
### Improved
- **Every model time cap is gone.** Grok no longer stops at minute 15, a single Claude Code or ChatGPT command is no longer cut at one hour, and background work and Teams run until done. The Stop button still ends anything at any moment.
- To bring a cap back, set the matching environment variable (seconds), such as `JAVIS_GROK_TIMEOUT` or `JAVIS_BG_MAX_WALL_S`. Old Grok builds that cannot auto-approve tools keep a 15-minute net so they never hang forever.

## [0.500.5] - 2026-11-08
### Fixed
- **Antigravity CLI no longer stops at minute 15.** Heavy, many-step work now runs until done, like Claude Code and Codex. The Stop button still ends a turn at any moment.
- To set a cap again, use the `JAVIS_AGY_TIMEOUT` environment variable (seconds). The read-only mode keeps a 15-minute net because it does not auto-approve tools.

## [0.500.4] - 2026-11-07
### Fixed
- **Moving to a second Claude account now really works.** Before, when account 1 ran out, Javis picked account 2 but still tried to resume the old conversation thread, which lives in account 1's folder. Claude Code could not find it and exited at once, so every later message failed with "SDK engine: ProcessError: Command failed with exit code 1". Javis now sees the thread belongs to another account, opens a new one on the running account and primes it from the saved history, so the chat carries on.
- **A lost thread is restored even when Claude Code reports it by exiting.** Newer Claude Code releases report "No conversation found" by exiting with code 1 instead of returning an error result, so the old restore path never ran. Both ways are recognised now.

## [0.500.3] - 2026-11-07
### Improved
- **A tidier Team page.** The team description sits in the (i) beside the team name instead of a line under it. The remaining explanation lines (Advanced, the reply log, the coordinator's authority, how to write mandate sources, Files and Links) fold into the (i) too.
- **Files and Links no longer cut their text off.** When empty they show one short line; the explanation is in the (i) by the heading.

## [0.500.2] - 2026-11-07
### Fixed
- **A merged PR no longer sticks on "waiting for CI".** When a PR was merged while Javis had lost its GitHub connection, the chat kept the working-branch icon forever. It now shows as merged, and `javis_github` no longer reports "waiting for CI" for a merged PR.

## [0.500.1] - 2026-11-07
### Fixed
- **CI no longer fails at random on the startup speed check.** The old test timed the server import and went red on slow runners. It now lists the libraries loaded at startup: no clock involved, and a heavy library that slips in is named.

## [0.500.0] - 2026-11-07
### Improved
- **Cleaner assistant cards.** The grey, cut-off role line under each assistant's name is gone. The full role now opens from an (i) button in the card's top right corner, right above the Auto switch.

## [0.499.0] - 2026-11-07
### Added
- **Call Javis over the API without holding a connection open.** `POST /chat/jobs` answers at once with a job id, the turn runs in the background, and `GET /chat/jobs/{id}` returns the answer later. Good for serverless backends, and a dropped connection no longer loses the result.
- **Each job belongs to the token that started it.** Other tokens cannot read it, each token runs at most 4 jobs at once, one per session. Results are kept for 24 hours.

## [0.498.0] - 2026-11-07
### Improved
- **Partner voice calls keep longer instructions.** The partner file text sent into a call grows from 4,000 to 12,000 characters and memory from 2,000 to 6,000, adjustable with `JAVIS_VOICE_AGENT_BODY_CHARS` and `JAVIS_VOICE_AGENT_MEMORY_CHARS`. Rules placed between `<!-- JAVIS_VOICE_RULES_START -->` and `<!-- JAVIS_VOICE_RULES_END -->` in the partner file always move to the top and are never cut.
- **Partners do not make up figures on a call.** Every partner call carries a rule that is never cut: changing facts come from tools, and a task is reported done only when a tool returned success.

## [0.497.0] - 2026-11-07
### Added
- **Your own mascot picture.** In Settings > Mascot, tap Upload a picture: it is cut to the chosen shape and shows on the pet, the sidebar mark and the shape picker. Use the Javis face brings the drawn face back.
- **The same picture becomes the browser tab icon**, so several Javis open at once tell apart at a glance. A switch keeps the logo on the tab if you prefer.

## [0.496.0] - 2026-11-07
### Added
- **Name the account at its first sign-in.** The ChatGPT, Claude Code, Grok and Antigravity cards and an API card's first key ask for a name before signing in, and the name shows on the card's status line, so accounts are never mixed up.
- **Rename an account any time.** A card's ⋯ has "Name the account", and every account in a card's list has "Rename". A newly added account needs a name.
### Improved
- **Connect another provider has no popup any more.** One tap unfolds every provider card right below, a second tap folds them.

## [0.495.1] - 2026-11-07
### Fixed
- **The chat no longer sits on "Lost the connection to the server" for hours.** A message the server failed on used to drop the connection, the page reconnected and sent the same message again, which dropped it again, forever, even across server restarts. Now the server shows the error under that message and the connection stays up.
- **A message sent 3 times without being taken goes back to the input box** instead of being resent forever.
- **An expired sign-in shows the sign-in screen** instead of "reconnecting" forever with every list at 0.
- **A brain on Google Drive or OneDrive freezes the server less:** the folder scans at the start and end of each chat turn run on their own and no longer block the connection.

## [0.495.0] - 2026-11-07
### Added
- **Your next message, suggested right in the chat box.** Once Javis answers, the empty box shows in grey what you will most likely type next (for example "ok, go with the proposal for both PRs"). Press **Tab** to fill it in, edit it or press Enter to send; on a phone tap the **Tab** button next to the box.
- Works in the main chat and on the Teams page. Suggestions run on the background model, not the main brain. Switch it off or on from the chat's **+** menu, "Suggest my next message".

## [0.494.0] - 2026-11-07
### Added
- **Per-partner ChatGPT Live voice selection.** Pick a supported realtime v3 voice in the shared partner editor; Default inherits the global voice. The preference is stored with the partner frontmatter and follows Brain Sync.
- **Session isolation.** Other partners, Javis Core and non-ChatGPT Live engines keep their existing voice settings.

## [0.493.2] - 2026-11-07
### Fixed
- **Partner voice calls no longer call themselves ChatGPT.** The partner's identity now leads the call's instructions, so "who are you?" (in English too) gets the partner's own name.
- **A partner call no longer pulls in the main brain's shared memory,** only that partner's own instructions and memory, so it stays within its role.

## [0.493.1] - 2026-11-07
### Fixed
- **Workflow agents with no model of their own now run on the main model.** Before, such a step always ran on Claude whatever brain was picked on the Models page. An agent with its own model keeps it.

## [0.493.0] - 2026-11-07
### Added
- **Unread chats get a red dot.** When Javis has answered and you have not opened the chat since, its row in the chat history shows a red dot and a heavier title, on the Chat page and in the history column of the Partners page.
- **Opening a chat clears its dot.** New replies to the chat you are looking at never light it, and a chat read in one tab clears in the others.
- **Unread counts in the Teams and Partners lists turn red.** A muted team or partner keeps its grey count.
- Chats from before this version count as read, so the history does not all light up at once.

## [0.492.1] - 2026-11-07
### Improved
- **The Chatbot page opens much faster on a busy inbox.** The "messages today" counts on Conversations and on each bot card used to read every stored message every 5 seconds; now they read only the time range they need.
- **The Stats tab counts faster and remembers.** The earlier period it compares against is kept for 10 minutes, so switching tabs does not count everything again.
- **Conversations asks for the list and the channels at the same time** instead of one after the other. While the page counts, the rest of Javis no longer freezes.

## [0.492.0] - 2026-11-07
### Added
- **Turn scheduled jobs off on one machine.** With one brain shared across machines, each reminder used to run once on every machine running Javis. The Recurring view on the Tasks page now has a switch for the machine you are on; other machines keep running the schedule.

## [0.491.0] - 2026-11-06
### Fixed
- **One failed GitHub push no longer stalls for good.** After a failed push, later turns counted as "nothing changed" and never pushed again, even after signing in to GitHub again. Javis now retries on the next turn, every few minutes, and right when GitHub is connected again, then opens the PR, waits for CI and auto-merges as usual.
- **Push errors in plain words.** Instead of git's `could not read Username`, Javis says whether the sign-in or the write permission is missing, and what to do on the Connections page.
### Added
- **Push again button** in the chat's GitHub panel, for a push waiting to be retried.
### Improved
- **The model knows the repo's real state** (on GitHub or not, PR, CI, why it is stuck), so it no longer answers "I am not allowed to push" or offers code edits just to trigger a push.

## [0.490.1] - 2026-11-06
### Improved
- **The "Repos downloaded for this brain" dialog looks like the Tasks page.** Each repo is a compact card: its name, chat count and auto-merge state, with a switch to turn auto-merge on or off.
- **Checks, Numbers and Remove from brain move into a ⋯ button.** It opens a menu like the Tasks page, sliding up from the bottom on a phone, with Remove in red so it is not hit by mistake.

## [0.490.0] - 2026-11-06
### Added
- **A QR code for every share link.** The QR icon on each row of the Share links page shows the code, and a phone scan opens that link. A PNG download is there for printing or sending.

## [0.489.1] - 2026-11-06
### Fixed
- **Press Merge, close the panel, and the PR still merges.** Closing the GitHub detail panel (or the tab) right after pressing Merge used to cancel the merge halfway. Javis now finishes it in the background and posts the result in the chat.
- Reopening the panel during a merge shows "Merging..." instead of the Merge button, so it never merges twice.

## [0.489.0] - 2026-11-06
### Improved
- **Dictation shows the words right in the chat box** again while you speak on a computer, like before, with no faded bubble above. Phones still show the text when the recording ends.
- **What you said is rewritten in context before it is used.** On stop, Enter or Send, a model reads the last few messages and rewrites the whole sentence, fixing every mishearing, not just a few words like "Travis OS" into "Javis OS". Sending right away sends the rewritten sentence.
- **The fast path goes first.** A main model on an API key does it itself. With Claude Code or Codex as the main model, an API key on the machine does it (Groq first) and the CLI is only the last resort, so it usually takes about a second.
- A network error or a model slower than 25 seconds keeps the words as heard, nothing is lost. The Groq or OpenAI ear now always keeps the Javis name in its hint, even with many connections.

## [0.488.0] - 2026-11-06
### Added
- **Change a share link's address.** The pencil edits both the name and the part after `/s/`, like `/s/vibecode-javis`. The random-code link you already sent keeps working.
- **View counts per link.** Each row shows views, people, the last 7 days, the last view and a 14-day chart. Link-preview bots and your own opens while signed in are not counted.
### Improved
- **A tidier Share links page.** Actions are icons like the Tasks page, with filters (Files, Conversations, Never viewed) and sorting (Newest, Most viewed, Recently viewed), and revoking asks first.
### Fixed
- **Buttons on page 2 and later of the link list work again.** Before, only the first page responded.

## [0.487.3] - 2026-11-06
### Fixed
- **A message sent right before swiping to another app on a phone no longer vanishes.** The phone sometimes let the connection die silently, so the message never reached the server and the whole exchange was gone on return, History included. The server now confirms every message it receives, Javis resends any unconfirmed one after reconnecting, and a resend never runs twice.

## [0.487.2] - 2026-11-06
### Fixed
- **The chat's GitHub icon no longer stays orange after a merge.** A chat with two repos where only one had work now shows "merged". An untouched repo no longer skews the state.
- **A repo blocked by the pre-push checks now shows red "needs a person"** with the reason. It used to pulse orange as if Javis were working on it, mostly after a restart, so the repo looked forgotten.

## [0.487.1] - 2026-11-06
### Fixed
- **Javis pushes to GitHub even when the repo has CI jobs for macOS or Windows.** A Linux machine used to run the Mac install test too, which hung, turned red and stopped the push of an unrelated change. Jobs for another OS are now left to GitHub CI, and Javis still merges on its own once CI is green.

## [0.487.0] - 2026-11-06
### Added
- **The dictation bubble fixes words as you speak (computer), in the main chat, Teams and the Chatbot inbox.** The faded bubble shows what was heard, then the fixed text a moment later: Javis uses Groq when you have added its key, otherwise the background model. Stop recording and the box gets the fixed text. If the server does not answer, the words stay as heard.
### Fixed
- **Javis hears AI product names more accurately.** "Groq", "Grok", "Claude", "ChatGPT", "Gemini", "OpenRouter"... come out spelled right, and "Groq" is no longer changed into "Grok".
- **"Jarvis OS" now comes out as "Javis OS".**
- **Dictation on Android no longer loses words.** The previous version dropped a short sentence said right after a longer one that began with the same word. The text is now rebuilt from everything the phone heard, still without repeats like "I I am".
### Improved
- **A team's GitHub repo shows the GitHub logo, as in the main chat**, on the repo chip, in the "+" menu and in the team info panel.

## [0.486.5] - 2026-11-06
### Fixed
- **The iPhone menu no longer overlaps itself.** At the bottom of the menu, the "System" group used to cover the language picker (clearly on Safari). Each now has its own row, and a long menu scrolls as usual.
- **The home screen app no longer looks frozen.** Sometimes iPhone slid the whole page on launch, so every tap missed its button. Javis now slides the page back on launch, on return from the background and as you touch.

## [0.486.4] - 2026-11-06
### Improved
- **Release checks finish sooner.** The recipe archive tests are split into three files so the CI runners share the load more evenly.

## [0.486.3] - 2026-11-06
### Improved
- **Release checks finish sooner.** Python tests now split across 4 runners instead of 2. Nothing changes for users.

## [0.486.2] - 2026-11-06
### Improved
- **The dictation mic on computers shows the words in a faded bubble again.** While you speak, the sentence being recognized shows in a faded draft bubble at the foot of the chat, so you can see Javis is listening. The box stays still until you press stop or send, then the whole text lands in it.
- Phones get no such bubble: on Android the recognizer resends the whole sentence on every result, so the bubble kept repeating it. On a phone the text still lands in the box only when you stop.

## [0.486.1] - 2026-11-06
### Fixed
- **Voice calls no longer stay stuck on ChatGPT Live when the ChatGPT plan runs out.** The call used to reopen the same empty account and show "You've hit your usage limit" again and again, even after the main model was switched to another plan. That account now rests until its reset time and the call moves at once to the second ChatGPT account, then to Live with an API key, then to the Basic path (answered by the main model).
- **ChatGPT Live can run on a second ChatGPT account.** Voice calls used to run on account 1 only.
- **The Basic path no longer picks an exhausted ChatGPT** as its quick-reply brain: until the reset, turns go to another brain.
- **The out-of-quota error shows once**, with the reset time read from "try again at 8:42 AM" (chat reads that time too).

## [0.486.0] - 2026-11-06
### Added
- **Ticking a task sounds satisfying.** A crisp click and a bright ding, with a sparkling run for the day's priority. Ticking a habit gives a whoosh of flame and orange embers; thawing one cracks the ice, rings glass chimes and throws blue shards before the fire comes back. A clean day gets a short fanfare. The sounds are made in the browser, no file to load, and stay silent on a hidden tab.
- **A sound switch beside the light/dark one.** A speaker with waves means on, crossed out means off. Just on or off, no volume. Turning it on answers with a tick. On a phone it sits in the menu foot, just before light/dark.
### Improved
- **A cleaner top bar: the History and reset-conversation buttons are gone.** The conversation list stays on the Chat page (first in the menu). The phone's "+" new chat works as before.
- **One priority star a day.** Pick the single task that matters most that day. Starring another task of the same day moves the star there (with Undo) instead of refusing.
### Fixed
- **A missed habit has Skip and Delete.** A missed time of a habit (say "Run 3 times a week") sat in the Overdue box with no buttons. It now offers Skip this time and Delete, like any overdue repeat.
- **The + button no longer covers the last task.** The Tasks page leaves room at the bottom, so the last task's Move, Delete and star buttons stay reachable.

## [0.485.1] - 2026-11-06
### Fixed
- **On a phone, the Tasks page's + button sits down in the corner and no longer covers a loop's "On" switch.** The page ends with room for it, so the last row always scrolls clear of the button.

## [0.485.0] - 2026-11-06
### Added
- **Mine now reaches the bell (and Telegram, phone push).** A task with a time is announced at its time. A repeating task is announced on each of its days, except one already done or skipped.
- **A morning summary at 07:30:** every task and appointment of the day in time order, with the number of overdue tasks.
### Fixed
- **An appointment with its reminder left empty is announced 15 minutes before**, as the page always showed. Appointments Javis made from chat were never announced before. "No reminder" still means none.

## [0.484.2] - 2026-11-06
### Fixed
- **GitHub cross review no longer says "did not run" on every job.** Javis used to pick the ChatGPT plan to review code Claude wrote, but the review only runs engines without file tools, so the ChatGPT plan (like Grok Build and Antigravity) was always refused. Javis now picks Claude or an API-key provider of another family, skips cards out of quota, and tries the next reviewer when one fails.
- **A skipped review says why**, with the error, and when no engine can review the chat says how to enable it: add an API key of another family (OpenAI, Gemini, DeepSeek, OpenRouter...).

## [0.484.1] - 2026-11-06
### Fixed
- **No empty bubble when coming back to a running chat.** If you left a chat while Javis was working and came back, an empty answer bubble showed above the progress line. Now you see the steps so far and the progress line, and the bubble appears once Javis starts writing.

## [0.484.0] - 2026-11-05
### Added
- **A chat that falls back switches its model display too.** When the chosen model runs out of quota and Javis moves to a fallback card, the chip switches to the fallback model's name with an amber dot, and the picker's tick, the Effort chip, the plan usage ring and `/model` follow the model running. Moving the Effort slider then sets the fallback model's own level. Hover (or press) the chip to see the chosen model, when its quota returns, and the model running.
- **One short line in the chat when the route changes**, for example "Antigravity is out of quota → using Claude Code". It shows on the first turn that moves, not on every message. Once the chosen model has quota again, the chat says so in one line and the chip turns green again.
- **The model picker tags providers "Out of quota" and "Running"**, so you see at once which one is resting and which one is filling in.
### Improved
- Your model choice never changes during a fallback: Javis goes back to the chosen model when its quota returns, and picking a model by hand tries it right away. The chip updates in place, with no page reload or restart.

## [0.483.0] - 2026-11-05
### Added
- **Cloudflare is built into Javis, no Store install needed.** The Connections page, Available tab, has a Cloudflare card with two ways in: paste an API token, or press Connect, sign in to Cloudflare and tick the permissions on Cloudflare's own page. Read-only by default, and the `execute` tool stays in the dangerous group.
- **Machines that installed the Cloudflare pack from the Store keep working.** Existing connections move to the built-in version with no duplicate error.

## [0.482.1] - 2026-11-05
### Fixed
- **The Chat entry at the top of the sidebar no longer shows `page.chat.label`.** Right after an update, while the server was still starting, the dictionary arrived late and this entry kept the raw key. Every sidebar entry now redraws its text when the dictionary arrives.
- **The language picker in the sidebar foot no longer sticks to the version row.** The picker and the version row now share one divider with even spacing, the picker matches the collapse button's height and its text is a little larger. With only one language the empty picker no longer shows.

## [0.482.0] - 2026-11-05
### Added
- **OpenAI Compatible takes several keys.** This is the advanced API key route: each key has its own address (NVIDIA Build, Kimi, OpenRouter, LiteLLM...), Javis reads each gateway's model list, and when the key in use runs out it moves to the next one. A gateway that lists no models opens a box for the model name.
### Fixed
- **The Claude Compatible card is back.** Version 0.477.0 renamed it "Advanced API key", so the Claude Compatible route disappeared. It is its own card again, still with several keys, and saved keys are kept.

## [0.481.9] - 2026-11-05
### Fixed
- **Dictation on Android no longer repeats like "I I am I am learning".** Some Android phones resend the whole sentence each time they hear one more word, and Javis used to append every draft. Only the latest sentence is kept now.
### Improved
- **The dictation mic now works like a voice recorder**, in the main chat, Teams and the Chatbot inbox. While you speak the box stays still. Press stop or send and the whole text appears at once.

## [0.481.8] - 2026-11-05
### Improved
- **Opening an old chat shows faster and the device stutters less.** Bubbles rebuilt from history no longer all play the fade-in at once, which took most of the drawing time on phones. New messages still fade in.
- **Opening a chat downloads less.** The chat view no longer fetches stored tool details it never shows, up to 70% less on some chats.
- **The Teams page asks for messages the moment you click,** instead of after drawing the whole page.

## [0.481.7] - 2026-11-05
### Security
- **/health/loop now needs the login.** It shows error details and server paths. /health itself stays open as a liveness check.
- **A "chat" API token only reaches the chat routes**, and can no longer create, edit or delete chatbots.
- **Two customer files with the same name on WhatsApp are both kept**, the second no longer overwrites the first.
- **Web reading and page watching connect to the exact address that was checked**, so a domain that changes its DNS midway cannot lead into the private network.

## [0.481.6] - 2026-11-05
### Security
- **A pack that says it replaces another no longer switches itself on.** Only the official store's release keeps the old pack's on state. The install screen names the pack it removes and hands plugin data to.
- **A page on another localhost port can no longer send commands to Javis.** A dev server or another app on the same machine cannot open the terminal or call the API. The CORS opening for every localhost port now needs `JAVIS_DEV_CORS=1`.
- **A shared note's link no longer serves images from the brain's inbox/, memory/ or hidden folders.**
- **Custom MCP tools named forward, share, trash, transfer and the like count as writes**, so they do not run at Read only.
- **Running the Docker workflow by hand only publishes an image from main.**

## [0.481.5] - 2026-11-05
### Fixed
- **Pressing Enter while dictating sends right away.** No need to press stop first: Javis stops recording, waits for the last words, then sends. Works in the main chat, the customer reply box on the Conversations page and Team chat.
- On a phone Enter is still a new line as before; tap send to send.

## [0.481.4] - 2026-11-05
### Improved
- **New conversation on the Partners page clears the chat at once.** It used to wait for two network round trips in a row and rebuild the right column; now it takes one, and server calls drop from 18 to 7.
- **Switching chats in History is much lighter.** The list only moves its highlight instead of reloading the list, unread counts, background jobs and the inbox on every click (about 14 calls down to 5).

## [0.481.3] - 2026-11-05
### Security
- **Chatbots and background work below Full access can no longer write where code runs.** plugins/, Javis/ (loops, scripts), .git, .claude and engine config can only be written by the owner at Full access. A customer chatbot cannot write there at any level.
- **Scheduled work no longer outranks whoever created it.** A reminder or Kanban job created by an "auto" or "suggest" run now runs at that level instead of Full access by default. A run below Full access can no longer edit an existing scheduled job.
- **HTML, SVG and XML files opened from a brain run in a sandbox.** As with share links, their script can no longer use the owner's login. PDFs and images show as before.
- **Adding an MCP connection needs Full access, and customer chatbots no longer see that tool.**
- **The login-free path for tools on the machine (/reminders) refuses requests from web pages**, including a page that rebinds its domain to 127.0.0.1.
- **The .grok/ folder (it holds the hub key) no longer goes into git or the GitHub backup.** A brain that committed it has it untracked at the next backup. If you used Grok Build with backup on, rotate the hub key: delete `.hub_token` in the Javis data folder and restart.

## [0.481.2] - 2026-11-05
### Improved
- **Every mascot menu item now has an ✕**, the six default ones included. The eye button is gone.
- **The menu can be emptied completely.** With an empty menu the mascot still slides out but opens no box. Bring any item back with "Add feature".

## [0.481.1] - 2026-11-05
### Improved
- **Items you added to the mascot menu now have an ✕ to remove them.** The six default items keep their eye to hide or show and cannot be removed, so the menu can always go back to how it was.
- **"Assistants" in the mascot menu is now "Partners"**, the name of the page it opens.

## [0.481.0] - 2026-11-05
### Added
- **New `security-audit` system skill.** Every brain now ships Cloudflare's security review workflow: a quick security question uses only the relevant part, while "security audit this repo" runs all six phases (architecture recon, hunting by area, independent verification of each finding, a report with fixes). MIT licensed, with attribution.

## [0.480.1] - 2026-11-05
### Fixed
- **You can star tomorrow's tasks ahead of time.** A priority star now counts for its task's own day: each day has its own 3 slots, today's stars no longer block starring tomorrow, and starring a task for tomorrow keeps it on tomorrow (it used to be pulled to today). Only an undated or overdue task is brought to today when starred.

## [0.480.0] - 2026-11-05
### Improved
- **Chat now stands alone on the first row of the sidebar**, always visible, no need to open the Brain group first.
- **Graph is renamed Neural network**, with a new neural network icon drawn for Javis (three layers of linked nodes). Asking Javis to "open neural network" opens it too.
- **Self-learning has its own icon** (a brain with a cog), no longer the same as the Brain group's.

## [0.479.0] - 2026-11-05
### Improved
- **Hide items from the mascot menu.** Each row in Settings > Mascot > Mascot menu has an eye button: press to hide, press again to show. A hidden item keeps its place in the list and only leaves the menu. At least one item always stays shown.
- **Drag up and down to reorder; the arrow buttons are gone.** On a computer, drag by the handle. On a phone, press and hold a row for about half a second, then drag; a quick swipe still scrolls the page.

## [0.478.0] - 2026-11-05
### Fixed
- **Background work on an API key no longer stops at round 30.** Tasks, loops, workflows and teams on OpenRouter, OpenAI, Anthropic API, Gemini, Groq, DeepSeek or Ollama now get 500 tool rounds per turn like chats do, so filling a hundred Google Sheet rows or building a video runs to the end instead of reporting "all 30 rounds were used" and giving up.
### Added
- **Full-access background work on an API key gets a real terminal.** Tasks, reminders and workflows at Full access can now run commands in the brain (ffmpeg, python, video-building scripts...) and still search and read the web, the same as on Claude Code. Long commands run in the background and Javis reports back to the chat that asked, or to Javis Core, when they finish. Auto, Suggest and isolated loops still get no shell.
### Improved
- The ceiling for your own work is now 500 rounds (was 150 in chats, 30 in background work); set `JAVIS_MAX_TOOL_ROUNDS_CODING=0` for no limit. Bots talking to customers stay at 30.
- A smarter brake against stuck models: waiting on a running job (polling a video render) is no longer cut on the 5th call while the result keeps changing, and a model cycling A-B-A-B without progress is stopped early.
- Long turns no longer overflow the model's context: older tool results are trimmed past a budget while the newest stay whole. Tune with `JAVIS_TOOL_LOOP_BUDGET_CHARS`.

## [0.477.0] - 2026-11-05
### Added
- **A new Models page in the Tasks page's style.** Each card shows the provider's real logo, a row of icon buttons (Use for background work, Check, Add an account or key, Disconnect) and a ⋯ button that opens a pull-up sheet with every action. The card that runs background work carries a BACKGROUND badge.
- **Advanced API key.** Plug in keys from different sellers (Kimi, MiniMax, Claude resellers...), each with its own address. When the key in use runs out, Javis moves to the next key.
- **Antigravity gets Disconnect, and extra Google accounts** on Linux machines or a VPS, used in turn when one runs out.
### Fixed
- **A Google plan out of quota now hands the chat to another card.** Javis did not mark Antigravity as out of quota, so it kept running it and said "no other brain is connected" while ChatGPT was signed in.
- **Choosing ChatGPT runs ChatGPT.** An old out-of-quota mark no longer pulls the chat back to Google: the card you choose is tried, and a resting card shows until when, with Use again now.
### Improved
- **No more drop-down menus.** The model picker, effort (the same slider, with its Fast mode bolt), each key's menu, the add forms and the Disconnect question are pull-up sheets. Claude plans read Pro and Ultra.

## [0.476.1] - 2026-11-05
### Fixed
- **PDFs no longer trap you on iPhone and iPad.** In the home screen app, tapping a PDF link in chat used to cover all of Javis with the PDF, with no way back and no download button, so the app had to be closed. The PDF now opens in a viewer inside Javis: a close button, the back gesture closes it, and Download opens the share sheet to save it to Files or send it on.
- **Bold text inside a link shows correctly.** A link like `[**Download file**](...)` no longer shows the two asterisks.

## [0.476.0] - 2026-11-05
### Improved
- **Light theme is now the Javis default.** A device that never picked a theme opens light, day and night, instead of turning dark after 18:00.
- Anyone who already picked Dark or Auto by time keeps that choice. Change it any time with the sun button in the top bar or in Settings.

## [0.475.0] - 2026-11-05
### Improved
- **Switching between chats is instant.** A chat opened recently draws at once and refreshes behind; pointing at or touching a chat in the list starts loading it before the click. Building a chat (F5 included) is also several times faster, as it no longer scrolls after every message. On the Partners page, picking an assistant opens its latest chat right away instead of waiting on two server calls in a row.
- **The Tasks and Teams pages show their last content at once** when you come back, with no blank "Loading" screen. Teams opened recently also show their messages at once when you switch.
- **No more "sometimes instant, sometimes 1-2 seconds" while Javis is busy.** Reading chat history no longer queues behind writes, the heavy Tasks page reads no longer stall the server, and opening a team no longer recomputes its usage every time.
- Each page's code downloads in parallel, with Tasks and Teams first; pointing at a menu item starts loading that page.

## [0.474.0] - 2026-11-05
### Added
- **Arrange the mascot menu yourself.** In Settings, Mascot tab, Mascot menu card: press "Add feature" to put other Javis pages (Tasks, Files, Connections, Models...) on the menu, then drag or use the arrows to change the order.
- Press **Save changes** and the menu uses it the next time it opens, no restart, and it stays after a reload. Leaving with unsaved changes asks first.
- Never customised, the menu keeps its six items. An item that cannot run right now (say the browser blocks the mic) stays in place, greyed out, with the reason.

## [0.473.0] - 2026-11-05
### Added
- **Javis edits everything in My tasks from chat:** turn a repeat into an appointment (and back), change the date, time, end, repeat, place, reminder, tags, notes, habit on or off, star, delete, and skip one time.
- **Appointments get action icons like tasks:** Move and Delete, plus Skip this time on a repeating one (Move and Skip touch only that time). Google Calendar events get an open-in-calendar icon.

## [0.472.0] - 2026-11-05
### Improved
- **Javis Core is now edited exactly like the other agents.** On the Partners page, Javis Core opens the usual settings form: change its picture, name, role and instructions, attach documents, pick skills and a model. Its starting instructions are the original Javis Core system prompt.
- **Javis Core's Auto is always on and cannot be turned off**, and it is still the system assistant that cannot be deleted. The separate rename card from the last release is gone; a new name is saved in the settings form or when you say it in chat.

## [0.471.1] - 2026-11-05
### Fixed
- **Codex no longer double counts tokens.** Codex sometimes repeats its usage report for the same request, and Javis added every repeat, inflating the turn's tokens. Only the real increase counts now. Idea and first version by kubintran (#999).
- **Codex thread rotation sees the real thread size.** Javis used the whole turn total, so a turn with many tool rounds looked like a huge thread. It now uses the input of the last request as Codex measured it, falling back to the old number when there is no measurement. Rotation stays on as before.
### Improved
- **Large JSON results from `javis_run_tool` can be fetched in parts.** The model names the pointer, fields and page it needs, saving context. The tool still runs exactly once through the gateway; on any error or unknown shape the original result is returned.

## [0.471.0] - 2026-11-05
### Added
- **The Chatbot reply box has a speak-to-type mic.** Press the mic and speak, the words land in the box. Press again to stop, fix the text if needed, then press Send, or press AI draft so the spoken words become the instruction for the A.I. Nothing is sent by itself. Pressing Send while it listens stops and sends in one go.

## [0.470.1] - 2026-11-05
### Fixed
- **A voice call with a partner is that partner now.** A call started in a partner's chat used to speak as plain Javis, with no name, role or instructions from the partner, and asked "who are you" it said it was ChatGPT. The call now carries the partner's name, role, instructions file and memory.
- **Work asked for during the call is done by the partner itself.** A request that needs data or an action runs with the partner's prompt and model, and the result lands in the partner's chat.
- **Typed chats with a partner know who they are too.** The partner knows it is a partner inside the owner's Javis, never claims to be ChatGPT or Claude, and names its model only when asked.

## [0.470.0] - 2026-11-05
### Added
- **Give Javis Core its own name.** Tap the pencil next to its name on the Javis Core card of the Partners page, or say it in chat ("from now on your name is Sky"). One name per brain; leave it empty to go back to Javis Core.
- **Javis Core asks for a name on your first chat** and keeps the way of talking you like. It asks only once.
### Fixed
- **The model chip in a Javis Core chat no longer shows a fake pin.** An unpinned Javis Core chat showed a pin after one message, so it looked pinned while it still followed the main model, and changing the main chat's model changed Javis Core too. The chip now tells the truth: no pin means it follows the main model, and picking a model there pins it.

## [0.469.0] - 2026-11-05
### Improved
- **One bot can serve up to 100 Facebook Pages.** Messenger and Instagram arrive by webhook, so each Page costs almost nothing extra. A shop with many Pages now uses one bot, trained once. Other channels (Zalo, Telegram...) still allow 20 accounts per bot.
### Fixed
- **Going over the limit no longer drops Pages silently.** Before, ticking more than 20 accounts kept only 20 and quietly dropped the rest. Now Javis refuses, names the channel that is over, and leaves the bot as it was.

## [0.468.2] - 2026-11-05
### Fixed
- **Reinstalling a Store agent brings it back on the Partners page.** Renaming or editing a pack's agent, uninstalling and installing again used to skip it silently. Your copy is kept and the pack's copy is added under a new name (for example `javis-vu-2`), named on screen.
- **Deleting a pack's agents, workflows or skills in the app makes the Store stop saying "Installed".** The card offers Install again.
- **Uninstalling a pack cleans up its skills fully,** including a turned-off skill and the copy Claude Code loads, so a removed skill no longer loads in the background.
- **A brain still on the old `Javis/agents` folder** no longer loses its agents when a Store agent is installed.

## [0.468.1] - 2026-11-05
### Fixed
- **Scheduled jobs running on ChatGPT (Codex) can hand work to a Team.** A reminder or Kanban job whose background brain was Codex called `javis_team` without the turn identity, so it was refused with "the turn has no identity" and the team never started. The background turn now carries the turn key to the hub, as a chat turn does, so the team picks up the job on time.

## [0.468.0] - 2026-11-05
### Added
- **A long chat turn rings the bell and your phone when it ends.** A turn of 3 minutes or more, or one Javis opens itself after background work, leaves its answer in the inbox and sends a push notification. A device showing Javis right now shows no notification. Change the mark with `JAVIS_LONG_TURN_NOTIFY_S` (0 turns it off).
### Fixed
- **Long background commands (renders, video edits) now report back when done, on every engine.** Javis could not see Claude Code's, and could miss those of Codex, Grok and Antigravity, so nothing was reported and "carry on when it is done" was dropped. Now every background command of a chat is tracked: when one ends, the chat gets the news with the new files, and Javis carries on with what was promised.
- **Background work running past 30 minutes is no longer killed.** When the wait runs out the chat is freed, while the work keeps running and is watched until it ends.

## [0.467.0] - 2026-11-05
### Added
- **A "Today's pulse" strip on every list of My tasks:** four tiles (Clean days, Priorities, Today, Habits) you can tap, with a line from the star that fits the list.
- **Clean-day streak:** a day where every task was done, moved, skipped or deleted and at least one got done adds to the fire. Leaving tasks freezes it, two days in a row lose it.
- **Star up to 3 priorities a day.** Repeats get Skip this time (jumps to the next time, no fire for it). Every task has Move and Delete icons, and "Move all to today" is gone.
- **Rewards for finishing:** the tick pops, priorities burst gold stars, surprise praise, and celebrations for a clean day, a cleared overdue list and task milestones. An empty list suggests tasks to add.
### Improved
- **Tidier, aligned lists:** each task is a card, only priorities and overdue tasks are bold, and on the phone the time and due date sit with the tags.

## [0.466.0] - 2026-11-05
### Added
- **ChatGPT and Grok plan names update on their own.** OpenAI's CLI sends only a plan code, and the code does not match the name on sale (the code "prolite" is the $100 plan). Javis now looks the name up in a plan-name catalog kept in the javis-store repo, fetched every 6 hours in the background without slowing any page. When a vendor renames a plan, only the catalog changes and every machine shows the new name without an update. Claude still prefers the name Anthropic itself sends; a code missing from the catalog is tidied as before.

## [0.465.3] - 2026-11-04
### Fixed
- **Plan names now match what the vendor calls them.** Anthropic renamed Max 20x to Ultra on 2026-10-30, but Javis still said "Max" because plan names came from a hand-kept table. The Claude Code card on the Models page, the usage ring next to the chat box and the out-of-quota note on the Tasks page now read the name Anthropic's server returns (Claude Code keeps it in its own config file, no token is touched). The next time a vendor renames a plan, Javis shows the new name without an update. An older Claude Code that does not store the name falls back to the tidied plan code as before.

## [0.465.2] - 2026-11-04
### Improved
- **Tapping a chat responds at once.** The Chatbot inbox no longer stalls when you switch between long chats. A chat you opened before shows again instantly and only fetches what is new; a chat opened for the first time shows a loading line the moment you tap.
- Opening a chat now takes one request to the server instead of two, and the list on the left redraws only the rows that changed. On a slow device, the time from a tap to the chat responding drops from about half a second to under 0.05 seconds.
- It still loads only the 40 latest messages, and scrolling up loads older ones as before.

## [0.465.1] - 2026-11-04
### Fixed
- **Scheduled jobs made in a partner chat report back to that chat.** A reminder or recurring job set up in a chat with an assistant did not know where it came from, so its results and its errors all landed in Javis Core. Javis now attaches the chat that asked.
- **At its time, the job runs as the assistant that took it.** An auto-post job set up with a Posting assistant now uses that assistant's role, procedure, memory and owner rules instead of running as plain Javis. The Tasks page files it under that assistant too.
- **Incidents report where the job was given.** When a background job breaks, Javis Core still triages and retries it as before, but the "Incident needs you" message now shows in the chat that gave the job. A job tied to no chat still reports to Javis Core.
- Jobs made before this version keep running as before. Ask the assistant to create the job again to get the new behavior.

## [0.465.0] - 2026-11-04
### Improved
- **Version numbers are now assigned automatically after merge.** Each fix writes its notes to its own file, so several fixes in parallel no longer grab each other's number or need renumbering.
- Every merge still ships a new version with Vietnamese and English notes, and the update is published right after.

## [0.463.0] - 2026-11-04
### Added
- **My tasks: Projects become Tags.** A task can carry several tags, shown as coloured chips under its title with a **+ Tags** button. Click a tag in the side column to see every task with it. Old projects turn into tags, nothing is lost.
- **Subtasks on your own tasks.** Open a task to see its subtask list with a progress bar: tick the circle, rename in place, delete with the x. A finished subtask is struck through and sinks to the bottom. In the list, a task with subtasks shows `1/3`; click it to fold the subtasks open and tick them there. A repeating task starts each round with its subtasks open again. Javis's tasks stay flat as before.
- **Reorder tags.** Drag a tag in the side column on a computer, or use **Move up / Move down** in the tag's menu on a phone.
- **Notes take links, notes and files.** Paste a web link or type `[[note name]]` and a button to open it appears below. **Link a note** finds a note or file in the brain to insert. **Upload a file** (or paste or drop one into the notes, like the chat box) stores it in the brain's `task-files` folder for good.

## [0.461.0] - 2026-11-04
### Improved
- **The Javis Core card on the Agents page now says which model it runs on.** With no pin it reads "Following the main model" plus that model's name, so Javis Core no longer looks like it has no model.
- **Pick the Javis Core model right on that card.** Picking one pins it for every Javis Core chat, the same pin the model bar of a Core chat already uses: change it in one place and the other shows it at once.
- **Remove the pin in one tap** with "Follow the main chat's model". When the pin cannot run for now (key removed, plan out of quota) the card says which model runs instead.

## [0.459.0] - 2026-11-04
### Added
- **Internal API channel for Chatbots (experimental).** One of your servers, an internal staff web app say, asks a Chatbot over HTTP and shows the reply inside that app. Add it on the Chatbot page, Channels tab, **Internal API**: Javis generates the key and shows it once, with a Rotate button.
- **Fenced in code.** A bot on this channel runs only at Read only or Read documents, sees only its own brain and sends nothing out. By default only the machine running Javis may call; any other caller must be listed.
- Private documents for this channel go under `rieng-theo-nhom/api-<name>/` or carry `chat_scope: api:<name>`, kept apart from those of Zalo and Telegram groups. Thanks @nuskmonkey-cmyk (#987).

## [0.455.0] - 2026-11-04
### Fixed
- **The answer to a message you add mid-turn now shows below that message.** When you sent more while Javis was working and Javis read it, the answer stayed in the bubble above it, so the new request looked undone. Now the answer bubble and its step list move below your added message, the same order a page reload shows.

## [0.454.0] - 2026-11-04
### Added
- **Drag to reorder projects, pinned chats and tags.** The same Reorder box as the brain picker: drag the handle or use the up and down arrows, then Done. The order is saved on the server, so phone and computer show the same order.
- **Projects:** open the Project menu and pick **Reorder projects**. Your order comes first; projects never ordered still keep pinned ones on top.
- **Pinned chats:** tap the arrows button at the top of the **Pinned** group. Chats that are not pinned stay newest first; pin a chat and drag it to give it a fixed place.
- **Tags:** the tag filter menu of the Partners page and of the Teams page ends with **Reorder tags**, each page keeping its own order.

## [0.453.0] - 2026-11-04
### Fixed
- **Claude Code waits for its background work to finish, then carries on.** A turn where Claude Code started a background command or a sub-agent used to end at its first answer, and the result never came back (reported from Windows Server in #898). Now the turn stays open until the work is done, and Claude Code reads the result and answers on in the same chat. It waits up to 30 minutes; change it with `JAVIS_CLAUDE_BG_WAIT`.
- **Antigravity no longer wrongly says it "could not read the context file".** Newer `agy` did read the whole file, but Javis did not recognise how it reports that. Antigravity also sends the prompt over stdin again instead of the file detour. Thanks to @nxbgda1-ship-it (#983).

## [0.452.0] - 2026-11-04
### Added
- **Teams run the whole loop from the chat.** Send a request for work and the member who answers opens the job right away, no Assign job or Create job press. The leader plans it, assigns people, members work and help each other, and the result comes back to the chat.
- Every job is coordinated by the leader and members never hand work to each other directly, so someone always gathers and owns the final result. Questions and small talk only get an answer, no job.
- By default a team opens at most 5 jobs a day on its own, one per message of yours. Change it in **Team limits**; 0 brings back the old way (the leader only proposes, you press to run).

## [0.450.0] - 2026-11-04
### Added
- **"Install on phone" button in the phone menu.** Open the left menu and tap it to see how to add Javis to the home screen on the device you are using (iPhone: Share, then Add to Home Screen; Android: one Install button). Once Javis runs from the home screen, the button no longer shows.
### Improved
- If you tapped "Don't remind me again" on the daily reminder, you can still open the install guide any time from this button.

## [0.449.0] - 2026-11-04
### Added
- **Teams can push code to GitHub.** In a team chat, tap the plus button, pick **GitHub repo** and tick a repo. When you assign a job, members edit code on the team's own branch; once the job is done, Javis checks, commits, pushes, opens the PR and watches CI, like a private chat.
- If CI fails, Javis hands the team a fix job with the logs (up to 3 rounds). GitHub news shows right in the team chat; tap the repo chip to see the PR status.
- **`/skill` commands work in Teams.** Type `/` to list the brain's skills. Every member who answers or works on that message reads the skill, even in a chat turn without tools.

## [0.448.0] - 2026-11-04
### Added
- **Threads joins the Meta connection card.** Click **Connect Threads**, paste the Threads App ID and App secret, log in, done. Replies under your Threads posts reach the inbox as they happen, through a webhook (nothing polls), and the bot answers publicly right under them.
- Each Threads account picks how replies are handled: off, shown in the inbox only, or answered by the bot. **Check** tells whether the token is valid and whether Threads has sent replies yet.
- Javis renews the Threads token (60 days) by itself while a bot is on duty, so you do not log in again.
### Improved
- Threads replies get their own black square in the inbox. The "..." menu has View profile (opens threads.net) and Delete (hides the reply under your post, since Threads lets only the author delete it).

## [0.447.0] - 2026-11-03
### Added
- **Instagram joins the Meta connection.** When you log in with Facebook on the Meta connection card, tick **Also connect the Page's Instagram**: messages and comments of the Instagram account linked to the Page land in the same inbox, served by the Page's bot. Public replies under comments and private messages to commenters both work.
- **Each chat's "..." menu gains View profile, Block and Delete chat.** Facebook Pages: name and picture, block the person. Instagram: profile with a link to open it. Zalo personal account: profile (with the phone number when the person shares it), block, and delete on Zalo too.
- Deleting a comment thread deletes that comment on Facebook or Instagram. Messenger and Instagram messages can only be removed from Javis, since Meta lets no app delete messages.
### Improved
- Instagram chats show the Instagram mark and Instagram comments a pink square, so they read apart from Facebook at a glance.

## [0.446.0] - 2026-11-03
### Added
- **Message a commenter privately.** Open a Facebook comment in the inbox and pick **Message privately** above the reply box: the message goes straight to that person's Messenger from your Page, even if they never wrote to it. Once they answer, it is an ordinary Messenger chat in the inbox. Meta allows one private message per comment, within 7 days.
- **Disconnect a Page.** Every connected Page has a **Disconnect** button: Javis takes it off its bot, tells Meta to stop sending its messages, and keeps past conversations.
### Improved
- **The "Facebook Messenger" card is now "Meta connection"**, with Facebook, Messenger, Instagram and Threads icons (the last two coming soon). WhatsApp is still connected on its own, since it uses its own phone number and token.
- **Comments get their own icon** (an orange square with lines), so they no longer look like Messenger messages (the round blue bubble).

## [0.445.1] - 2026-11-03
### Fixed
- **Windows: `npx` connectors no longer break when a path has a space** (for example `C:\My Javis\...` or a user name with a space). Javis runs Node directly instead of going through `cmd.exe`, which dropped the quotes when Node lives in `Program Files`. Thanks @ethan1nguyen1 (#898).
- **Windows: `/C:/Users/...` links in answers open**, instead of being reported as missing files.

## [0.445.0] - 2026-11-03
### Improved
- **New Claude Code chats use far less of your plan.** Each new chat used to reload about 40,000 tokens of Javis's instructions, because they held the time, usage and session id, which change all the time. That part is now identical across chats, so it is read back from the prompt cache. Thanks @sunstaysg-oss for measuring and reporting it (#975).
- The current time, chat session id, today's usage and the latest workflow run now sit in a line at the head of each message sent to Claude Code, so Javis knows as much as before, and follow-up turns always see the fresh time.

## [0.444.4] - 2026-11-03
### Fixed
- **Javis on a small VPS no longer freezes because slow work blocked the whole server.** Five places did heavy work on the main loop, so every other page and the health check waited (three missed checks and Traefik answers "404 page not found"). All five now run on a worker thread:
  - the Tasks page showing which bot owns each job,
  - the Tasks page stats (which checked the log for every single day since 1970),
  - the GitHub card on Connections (a call to GitHub that could wait up to 20 seconds),
  - the first page load after each restart (minifying the files takes seconds on a 1 vCPU VPS),
  - the Tools page while the offline ear installs.
- **The offline voice ear (Whisper) leaves one core to Javis** and runs at a lower priority, so a long voice message no longer hangs the app on a 1-2 core machine.
- When the server is slow, the browser's retries are spread out at random instead of all landing at once.

## [0.444.3] - 2026-11-03
### Fixed
- **The "You've hit your 5-hour limit" notice is now recognised.** Chat used to show the raw UTC time with no auto re-run card. The card now shows the reset in your own time, with the date when it falls on the next day. Thanks @hwangrin (#961).
- **The reset time follows the time zone in Settings**, not the VPS clock (usually UTC).
### Improved
- **Tables with 4 or more columns on the Chat page get more room** on a desktop (up to 1200px), so less sideways scrolling. Prose keeps its usual line length. Idea from @hwangrin (#958).

## [0.444.1] - 2026-11-03
### Fixed
- **Javis no longer freezes the computer while it answers.** Since 0.438.4 the answer arrives a few characters at a time, and the page redrew the whole answer for every piece: thousands of redraws for a long reply, enough to lock up a slower machine. The text still flows smoothly, but the page now redraws only a few times a second.
- **No more "Reconnecting" loop on slower devices.** A page that fell behind the streaming text had every piece queued for it, and past 500 pieces the server dropped the connection, the page reconnected and fell behind again. Queued pieces of the same answer now travel as one, so a slow page gets fewer messages and is no longer cut off.

## [0.443.0] - 2026-11-02
### Added
- **Pick your timezone in Settings** (the Language and timezone block) and in **step 4 of the first-run setup**, preselected from the device you open it on. Before, the timezone only showed through the Time plugin, with nowhere to change it.
### Improved
- Javis reads **today, yesterday and tomorrow**, and sets the date range when it pulls report numbers, in the timezone you picked, not the server clock (a VPS usually runs on UTC).
- Data sources (MCP) running on the Javis machine get this timezone too, so "orders today" at 6am no longer returns yesterday's orders.
### Fixed
- Changing **Javis replies in** now shows the "changed" note as intended, instead of failing silently.

## [0.441.0] - 2026-11-02
### Added
- **Chat in ChatGPT or Claude, and Javis still has the context.** Through Javis Gate, that AI saves into Javis what you asked and what you decided, with the reason. Each chat over there gets its own conversation in Javis's History, such as "From ChatGPT: Tet plan" or "From Claude: Web build".
- A note **costs Javis's brain nothing** since Javis does not answer it, yet it goes into memory and self-learning like any chat. Next time you ask Javis, it remembers what you decided in ChatGPT.
- Notes work at the Draft and Full levels. At Read only, the outside AI only reads and writes nothing into Javis.

## [0.440.0] - 2026-11-02
### Added
- **ChatGPT and Claude post straight into your Javis chat.** Install **Javis Gate** from the Javis Store and connect it to ChatGPT or Claude. Ask it to "read the Viet Web chat on Javis and tell me what to do next": it reads and advises. Agree right there and it posts into that very chat so Javis carries on.
- That message runs just as if you typed it: the answer streams on every open tab, has a Stop button, is saved to History, and **Javis learns from it** for next time. The bubble says **via ChatGPT** or **via Claude**.
- No more handing work to Kanban where it ran unseen. If the chat is still answering, the message waits its turn, as when you type while Javis works.
- Only at **Full access** can an outside AI post into a chat. Lower levels can only read chats. Customer chats and team chats can't be read or posted to.
### Improved
- **Store packs can switch to English ids** without installed copies losing anything. Update as usual: the on/off state, the pack's data and the skills it put into your brain stay, and the old pack removes itself.
- **Javis in ChatGPT** becomes **Javis Gate**. Connectors already set up in ChatGPT keep working, no reconnecting needed.

## [0.439.1] - 2026-11-02
### Improved
- **Install without the red "Windows protected your PC" screen.** Paste one line into PowerShell (Windows) or Terminal (Mac) and the installer downloads and opens on its own, without being blocked. The line is in the quick start guide. A browser download still asks once until the installer is code-signed.
- **The installers carry the Javis logo.** The Windows wizard shows the Javis star on its first and last pages and in the corner of the pages between, sharp on scaled-up screens too. The disk that appears when you open the Mac `.dmg` has the Javis icon as well.
- Releases are ready to sign the Windows installer: once the project owner adds a certificate on GitHub, later builds are signed automatically.

## [0.439.0] - 2026-11-02
### Added
- **Install Javis like an app on your computer.** On Windows, download `JavisOS-Setup.exe`, double-click it and press Next to the end. On a Mac, download `JavisOS-macOS.dmg` and drag JAVIS OS into Applications. The installer checks which of Git, Python, Node and the AI brains are missing and installs them, no commands to type. Download links are in the quick start guide.
- **A JAVIS OS icon on the Desktop, Start menu and Launchpad.** Clicking it opens Javis in its own window, with no address bar. Clicking again while Javis runs only reopens the window and never stops background work.
- The in-app Update button works just like on a manual install. Uninstalling keeps your brain (notes, memory, settings) in the `JavisOS` folder.
### Fixed
- Installing on a brand-new Windows no longer dies at the Python environment step, and a PC without winget still downloads Python and Node by itself. A Mac without Homebrew now gets the Mac build of Node.
- On Windows, an Antigravity or Grok installer that exits early no longer stops the whole install, so the later steps (libraries, settings, auto-start) still run.
- On Windows, the Models page sees a freshly installed Antigravity and Grok right away, instead of saying "not installed" until the computer restarts.

## [0.438.7] - 2026-11-02
### Fixed
- **Claude sign-in finishes on its own when the browser says it worked.** On a machine with a browser, Claude opens the sign-in page itself and the page only says "You're all set up", with no code to paste. The Models card used to keep waiting for a code until the page was reloaded. It now switches to Signed in within a few seconds, or as soon as you come back to the Javis tab.
- If Claude reports the sign-in failed, the card says why instead of waiting forever.

## [0.438.6] - 2026-11-02
### Improved
- **Grok Build and Antigravity CLI type out their answer too.** The reply flows in piece by piece while the model writes, instead of appearing only when the whole turn is done. Every Javis brain now shows text the same way.

## [0.438.5] - 2026-11-01
### Improved
- **API key brains type out their answer too.** OpenRouter, OpenAI, Anthropic API, Gemini, Groq, DeepSeek, Ollama and OpenAI/Anthropic Compatible now show the reply piece by piece while the model writes, including turns that use tools. Before, a turn with tools waited for the whole answer and showed it at once.

## [0.438.4] - 2026-11-01
### Improved
- **Claude Code types out its answer like ChatGPT.** The reply now flows in piece by piece while Claude is writing, instead of appearing all at once when a whole paragraph is done.

## [0.438.3] - 2026-11-01
### Improved
- **Adding a Messenger channel in Chatbot is simpler.** Picking Messenger now shows one line and a button that opens the Messenger card on Connections. The token field, webhook address and Save button are gone here, since a Page connected on Connections is already in the channel list. Pasting a token still works inside the Messenger card.

## [0.438.2] - 2026-11-01
### Improved
- **The official Meta logo.** The Facebook Messenger card on Connections now shows the real Meta mark in its blue gradient instead of the old hand-drawn one, on a transparent background that works in light and dark themes.

## [0.438.1] - 2026-11-01
### Improved
- **The GitHub card on Connections matches the other cards.** A green dot shows it is connected, and the logo is the same size as the rest.
- The **Pick repos for Javis** button and the "No repo downloaded yet" line are gone: repos are picked from the chat box with the plus button. The repo button only shows when the GitHub app is not installed on any account yet.
- **Add repos from the picker.** If a repo is missing, press **Add repos on GitHub** at the bottom of the picker, tick it on GitHub and come back: it shows up without reloading the page.

## [0.438.0] - 2026-11-01
### Added
- **One Page connection now posts too.** A Page connected on the Facebook Messenger card can be used for Javis's posting (when asked or on a schedule), so the store drops its Facebook Pages card (machines that installed it keep it). Pages connected earlier need one more Log in with Facebook to grant the posting permission.
### Improved
- The Facebook Messenger card on the Connections page now shows the Meta logo, since it covers messages, comments and posting.
- **Messenger connects in one place.** The Facebook Messenger card on the Connections page now shows the webhook address and verify token with Copy buttons, to paste into the Meta app by hand when needed without leaving the page.
- A Page connected on the Connections page is already a channel on the Chatbot page. Picking Messenger under Add channel shows a note with a button straight to the Messenger card, so nobody connects it twice.
- **The Messenger guide is rewritten:** it follows the Log in with Facebook path (permissions, Facebook Login with Javis's two addresses, pick Pages, attach a bot, go Live), and pasting a token is only the fallback. The error table adds "URL blocked" and "Invalid Scopes".

## [0.437.0] - 2026-11-01
### Improved
- **Team steps wait only for the steps they need.** The team leader can now say which part needs the result of which. Unrelated parts run at the same time, and a part that needs results starts as soon as exactly those parts are done, not when the whole job is.
- For "A researches competitors, B pulls the numbers, C writes the plan from both": A and B work together, C after. For "B writes the post, C makes the image, both from A's numbers": B and C start together right after A, instead of one after the other.
- **No extra turns:** each part reads only the results of the parts it waited for. A job you ask to run "in order" still runs one step at a time.

## [0.436.1] - 2026-11-01
### Improved
- **Step-by-step Messenger guide, linked right in the form.** Pick Messenger under Chatbot, Channels, Add channel and a "Step-by-step guide" link opens the guide on GitHub, every click on Meta's site for newcomers. The Messenger card on the Connections page links to it too.
- **The Store now has two Meta cards:** Meta Ads for ad numbers, and the Facebook Pages card for posts and comments. The Meta Ads card built on Meta's beta is gone, since Meta does not accept self-serve connections yet; machines that installed it keep it. The descriptions say one Meta app serves every card.
### Fixed
- Connecting Messenger (and WhatsApp, Zalo OA) no longer shows "This bot cannot join Zalo groups". That line is for Zalo Bot only.

## [0.436.0] - 2026-11-01
### Improved
- **Teams retry on their own after a temporary error.** An overloaded model, a network hiccup or a plan out of quota no longer leaves a team job stuck overnight waiting for you to press Retry. The team tries again after 1, 5 and 15 minutes (or at the plan's reset time), up to 3 times, before it stops and asks you.
- **Safety first:** a step that already called a tool (sent a message, posted, wrote a file) never retries on its own, so nothing happens twice. Other teams keep running while a job waits.
- **Members report a short, honest result.** Each step ends with whether it worked, a 3-sentence summary and the files written. A step that reports it could not be done stops the job for you, instead of spending a summary turn on a broken result.
- **Fewer tokens when summarising:** a long result is read as its summary, and each result appears once in the prompt instead of twice.

## [0.435.0] - 2026-11-01
### Added
- **Voice messages and the speech in videos are heard without Groq.** Javis tries the keys you have on the Models page in turn: Groq, then OpenAI, then Gemini. When one fails or runs out, it moves on to the next.
- **Offline ear:** the Tools page has a new "Offline ear (Whisper)" card. Install it once (about 1 GB) and Javis hears on the machine itself with no key, used when no key is set or every key fails. A weak machine hears slower and less accurately than Groq.
- **The personal Zalo chatbot hears customers' voice messages.** They used to be skipped. When one cannot be heard, the bot says so and asks the customer to type, never guesses.

## [0.434.0] - 2026-11-01
### Added
- **Connect a Facebook Page with a Log in with Facebook button.** The Messenger card on the Connections page now asks only for the App ID and App secret. Log in, tick the Pages to connect, and Javis does the rest. No more copying a token and a Page ID out of Graph API Explorer.
- **Page comments in the inbox, the way Pancake shows them.** Every top-level comment under a post is its own conversation, and the replies under it join that conversation. What you reply in the inbox shows right under the comment on Facebook.
- Each Page picks how comments are handled: shown in the inbox for you to answer (default), answered publicly by the bot, or off.
- Javis serves a privacy policy page on your own domain, ready to paste into the Meta app so it can switch to Live mode.

## [0.433.0] - 2026-11-01
### Added
- **The personal Zalo chatbot can look at videos customers send.** A video used to be skipped, so the bot could only say it could not watch it. Javis now cuts 4 frames spread over the clip and shows them to the bot, the same way as a photo.
- **The bot also hears what is said in the video** when a Groq key is set on the Models page (the same key as voice messages). Without one the bot still sees the frames and knows it did not hear the sound.
- A message right after a video ("can you take a look?") still shows the bot that video for 10 minutes. A video that cannot be fetched (expired link, over 60MB) makes the bot say so honestly and ask the customer to describe it.

## [0.432.4] - 2026-11-01
### Improved
- **Picking repos in the chat box: tick to attach.** The "Attach repo to this conversation" button at the bottom of the list is gone, so no more scrolling to find it. Untick to remove a repo from the conversation.
- **Connect more** stays pinned to the bottom of the picker, so a long list never hides it.

## [0.432.3] - 2026-11-01
### Improved
- **Search workflows when creating a webhook.** A search box now sits above the Workflow picker: type a few letters of the name and the list narrows, with a line like "3 of 40 workflows match". Accents are optional when you type.
- When nothing matches, the picker says so, and Save asks you to pick a workflow instead of saving an empty webhook.

## [0.432.2] - 2026-11-01
### Fixed
- **The GitHub card no longer wrongly says "Token is missing permissions: repo, workflow"** after you connect with the Sign in with GitHub button. That sign-in does not use those permissions at all, so nothing is missing, and you still pick repos from the chat box as before. If you already saw the amber line, it goes away on its own, no need to sign in again.

## [0.432.1] - 2026-11-01
### Fixed
- **Dragging a file onto the chat works again.** After a visit to the Teams page, dropping a file on the Chat page did nothing. Now the overlay shows and the file joins the attachments, like the paperclip. Thanks @thaihatr-source (#936).
- **An .html or .md file opens inside its frame**, no longer filling the whole screen by itself. Press the maximize button for full screen; moving to another file keeps the size you chose.
- **Sturdier MCP sign-in over OAuth.** Javis sends the server identifier the server declares (as the official SDK does), and says plainly when the provider does not accept Javis's return address instead of leaving you retrying the password. Thanks @dev23072005 (#939).
- **Better memory recall.** Agent run logs no longer echo back as memories, facts sharing a "Why:" line are no longer reported as conflicting, a file with "profile" inside its name no longer takes a slot on every turn, and secondary indexes in memory/ are understood. Office files opened from the chat keep their name. Thanks @sohophotography (#934), @ethan1nguyen1 (#898).

## [0.432.0] - 2026-11-01
### Improved
- **The Webhook page, redesigned to be easy to follow.** The top is one compact row of numbers: webhooks running, events and errors in the last 24 hours, and what needs you. When a run may not have finished, an amber banner appears, and **Open** takes you straight to it.
- **Each webhook is one line** with a status dot and a strip of its last 20 runs: green is fine, amber needs you, red failed. One look tells you which webhook has a problem.
- **Pressing a webhook opens its own window instead of dropping down.** Switching between Events, Configuration and Health, filtering or opening a run all change inside that window, which closes only when you press X. Runs are grouped by day, the cryptic `[SILENT]` is gone, and receiving and processing are plain on/off switches.
- **No more repeated titles** on the Webhook, Cookies, Shared links and Mascot pages, to save space. The explanations still sit behind the (i) button.

## [0.431.0] - 2026-11-01
### Improved
- **A new brain picker that looks the same on every device.** It used to be the browser's own menu, so each phone and computer drew it differently. Javis now draws it: a dropdown under the button on a computer, a sheet from the bottom on a phone with large text, the note count and a tick on the brain in use. A long list gets a search box.
- **Put your brains in your own order.** Open the picker, press **Reorder**, drag the handle or use the up and down arrows, then **Done**. The order is saved on the server, so every device shows the same list.
- Until you set an order, brains sort by their shown name the way a person reads it: "2-..." comes before "10-...". Before, they sorted by folder name, so a renamed brain often sat in the wrong place.

## [0.430.2] - 2026-11-01
### Improved
- **An .html file opens as the live page.** Open an .html link in the chat or a file in the brain and Javis shows it in **Preview**, like a Claude artifact, with its pictures, colours and buttons as a browser would show them. Press **Source** to read and edit the code, then Save as before.
- After editing the code, switch back to Preview to see the change at once, no save needed. The page runs in an isolated frame, so scripts in the file cannot read Javis's data.

## [0.430.1] - 2026-11-01
### Improved
- **Pasting long text into the chat no longer turns it into a file on its own.** Text up to 12,000 characters and 150 lines pastes straight into the chat box, so you can read and edit it before sending. Before, anything over 1,500 characters became a `.txt` chip and you could no longer see what you had pasted.
- **Longer text asks first.** A dialog shows the whole pasted text: Paste into chat, Attach .txt or Cancel. Works in the main chat and the team chat. Thanks @hwangrin (#937).

## [0.430.0] - 2026-11-01
### Added
- **Connect GitHub with a Sign in button, no token to make.** On the Connections page, press **Sign in with GitHub**: Javis shows a short code, you press Open GitHub, paste the code and press Authorize. It works on a VPS with no browser too.
- **You choose the repos Javis sees.** Once signed in, press **Pick repos for Javis** to install the Javis OS app on just the repos you want Javis to work on. Repos you leave out stay invisible to Javis.
- The token box is still right below for anyone used to the old way.

## [0.429.1] - 2026-10-31
### Fixed
- **Bots on ChatGPT (Codex) no longer send their lead-in to customers.** A line like "Let me check the class list" before the bot looks something up no longer reaches the customer; only the final answer is sent.

## [0.429.0] - 2026-10-31
### Fixed
- **Jobs a chatbot makes now sit under that chatbot.** Every reminder, loop and Kanban job a chatbot (your Zalo assistant, say) made while chatting used to show under Javis Core. They now sit under the assistant the chatbot uses, in the lists and in Stats. When that assistant is not in this brain, the chatbot gets a row of its own.
- **Older jobs are sorted out too.** Javis reads each chatbot's reply log: a job made while exactly one chatbot was answering (in the same chat, when the job names one) belongs to that chatbot. Two chatbots answering at that moment leaves the job with Javis Core, to be safe.
### Improved
- No search box on the Tasks page's Stats, since there is nothing to search there.

## [0.428.2] - 2026-10-31
### Fixed
- **A Zalo Bot (official Zalo Bot) notices when it is tagged in a group.** Tagging it by its display name, such as "@Bot Nori", used to leave it silent, because Javis only matched the account handle like `bot.xxxx`. It now also matches the name you gave the bot in Javis. Thanks @VQTPiano (#885).
## [0.428.1] - 2026-10-31
### Fixed
- **A team job stopped because its model cannot run with approvals now says how to fix it.** The message leads with the fix, names the assistant and suggests only connected models that can run the step on this machine, then Try again. Before, the Docker image cut off exactly that part, and the advice could point back to the model that was refused. Thanks @hwangrin (#904).

## [0.428.0] - 2026-10-31
### Added
- **Stats on the Tasks page, for both tabs.** Stats closes the menu. Pick the period with the same dropdown as the Chatbot stats (Today, last 7 / 30 / 90 days, Last month... or your own days), always against the period before.
- **Javis's stats:** how much of the work Javis carried next to you, **the time Javis gave back** (each kind of job counts the minutes you set, no money), work done while you slept, which assistant did what, reliability, and jobs Javis could take over.
- **My stats:** done per day, a 12-week map, golden hours, on-time rate, habits over 30 days, projects, and tasks you keep moving with a Give to Javis button.
### Improved
- **Javis's tasks come first and open first.** "Mine" is now "My tasks".
- Reminders and page watches now log every run so the stats count them all. Before this release a reminder kept only its last run.

## [0.427.0] - 2026-10-31
### Added
- **Javis Core writes the habit lines every day.** The star and the habit reminders are no longer fixed sentences: Core reads each streak, frozen days and your usual time, and writes a line for each habit. Without a background model the fixed lines stay.
- **Core learns which nudge works for you.** Each reminder records its style (cheer, sulk, challenge, remind why) and whether you did the habit that day. Styles that get you moving are picked more often.
- **Google Calendar on the Mine tab.** With Google Calendar connected on the Connections page, the next 14 days of events sit next to your appointments, overlaps flagged. View only here; open one to edit it in Google Calendar.

## [0.426.0] - 2026-10-30
### Fixed
- **Loops can be edited by hand again.** Since 0.422.0 the Tasks page could only switch, run and delete a loop. Edit now changes its name, what it does each round, its permission level (Suggest, Drafts, Full) and how often it runs.
- **Reminders get their old options back:** Call me, Read it aloud, Remember the last result and the permission level, when adding and when editing. They went missing when the Scheduled page was merged.
- **Asking Javis to show a job on screen works again.** Javis opens the Tasks page, the Javis tab, on that job's details.
- **Allowing a job to act for real asks first,** since actions outside cannot be undone.
- **Giving Javis a job has the Review the result when done box again.** A reminder's or loop's details show the permission level it runs at.
- **With no channel for results, the Javis tab says so** with a button to Channels: reminders and loops still run but their results reach no one.
- **Editing a script job no longer shows options that do not apply** (how it runs, level, call).
### Improved
- **Cancel and Save stay at the bottom of the form,** so a long form on a phone needs no scrolling to find them.
- **A lighter page:** over 1,100 lines of code and 214 strings of the old Kanban and Scheduled pages are gone.

## [0.425.0] - 2026-10-30
### Added
- **Appointments on the Mine tab.** When adding, pick Kind: Appointment to set a start time, duration and place. An appointment switches itself between Upcoming, Happening now and Past, and flags two appointments that overlap.
- **A reminder before an appointment,** 5, 15, 30 or 60 minutes ahead (15 by default), once per appointment. You can also ask Javis to prepare beforehand (draft a document, look something up) as a reminder Javis finishes 30 minutes before the start.
- **Say it in chat and it gets ticked.** Tell Javis "done reading" and the habit is ticked, marked as ticked by Javis so you can untick it. Several matching tasks make Javis ask instead of guessing. "Add this to my list" works too, on every brain.

## [0.424.0] - 2026-10-30
### Added
- **Habits with a streak.** Switch "Count as a habit" on a repeating task (or pick Kind of repeat: Habit when adding) for a Duolingo-style streak. One missed session freezes it, the next one done thaws it, two missed in a row lose it. **Only scheduled days count**, so a habit's rest days never freeze.
- **Ticking lights a flame.** The ring pops into a flame; a frozen one melts first. A habit's details show the streak, Days done, Frozen, Longest and a month calendar.
- **The Habits list** opens with four tiles (grey until reached) and Javis's star saying a line with a matching face: sulking when you skip, delighted when all are done, sleepy on rest days.
- **Habit reminders:** Javis reminds (after your usual time, earlier while frozen), At a set time, or No reminder. At most once a day, only when not done yet.

## [0.423.0] - 2026-10-30
### Added
- **A "Mine" tab on the Tasks page.** Keep your own tasks: Today, Upcoming, Overdue, No date, Recurring, Done, and by **project** (create, rename, recolour, pin, delete with undo).
- **Easier dates and repeats.** Quick picks When free, Today, Tomorrow, Next Monday, a month calendar and a time every 30 minutes. Repeat "Every [n] days, weeks, months, years", with weekday circles.
- **Overdue also shows the latest missed run of a repeating task,** tickable right there. One-off tasks move to today with one button.
- **Hand work back and forth with Javis.** "Give to Javis" turns your task into Javis work; "Do it myself" brings a Javis job to your tab. Both can be undone.

## [0.422.0] - 2026-10-30
### Added
- **The Tasks page replaces Kanban and Scheduled.** The Work group now holds Tasks and Webhooks. What Javis does, reminders, loops and page watches sit in one place, split into lists: Today, Upcoming, Overdue, Recurring, Run errors, Done, Log, and one per assistant.
- **Reminders can run now, stop, pause and skip their next run.** Press ▶ to run at once. While it runs the button turns into ■; pressed by mistake, press again to stop it, and the schedule stays.
- **Delete, cancel and pause all have Undo** for a few seconds.
### Improved
- **The Morning brief button and template are gone.** For a brief, ask Javis for a reminder like any other job.

## [0.421.0] - 2026-10-30
### Fixed
- **The Usage page no longer slides off the screen on phones.** Before, the page shifted left, cutting off text on the left and leaving a gap on the right. The cause was the day labels under the chart sticking out past the edge. Long periods like **3 months** or **This year** made the chart several screens wide. The chart now always fits, and long periods label months instead of days.
- **The brain graph shows on phones again.** Since 0.415.0 the brain area on a phone showed only the cluster names and no note dots. Narrow screens switched the graph off to save battery, and the switch-off ran before the first frame was drawn. Phones now run the graph like a computer does. A still graph stops drawing by itself, so it costs no battery, and the Graph switch in Settings still turns it off.
### Improved
- **Drag the graph freely; let go and it returns to the centre.** Drag it anywhere and zoom as far as you like. Three seconds after you let go, the whole graph glides back to the centre, framed as when it first opened. Tapping a dot to open a note does not move it. On a computer it returns 3 seconds after the mouse leaves the graph.
- **Pick the period from one dropdown.** The eight buttons Today, Yesterday, This week... took three rows on a phone. Now there is a single dropdown, on the same row as **Refresh**.
- **The Usage page opens faster.**
  - The server no longer works out the same numbers three times each time the page opens.
  - The log scan now runs after the page shows its numbers, instead of competing with it while it loads.
  - Reopening the page, or switching back to a period you already viewed, shows the numbers at once and then updates them.

## [0.420.2] - 2026-10-30
### Fixed
- **Disconnecting and signing in as another account on the ChatGPT, Grok Build or Claude Code card lets you chat right away.** Before, when the old account ran out of quota, its "out of quota" mark stayed on the card after you signed in a new account as account 1, even across a Javis restart, so chat was sent to a backup card until the old account's reset time. Signing in now clears that mark.

## [0.420.1] - 2026-10-30
### Fixed
- **Adding a ChatGPT account after the old one ran out of quota lets you chat right away.** Before, if account 1 ran out while the ChatGPT card had only that one account, Javis treated the whole card as out of quota until the reset time, so the newly added account was skipped and chat fell to a backup card, on some machines showing "Not logged in". Now the next chat turn runs on any account that is signed in and switched on. Grok Build and Claude Code with several accounts get the same fix.

## [0.420.0] - 2026-10-30
### Improved
- **Skills page on a phone: pick a group from one dropdown.** The row of group buttons (All, AI, Sales...) ran off the screen once there were a few groups. Now there is one **Group** box showing how many skills each group holds. The Team page (filter by tag) and Workflows work the same way. On a computer the group column on the left stays as it was.
- **Tools page tidier on a phone.** Every tool installed from Javis Store had a **Manage in Javis Store** button taking half the width, squeezing the name and description into a narrow column. Cards now use the full width, and the **Manage in Javis Store** link appears once on the **From Javis Store** group heading. The **Reinstall** button of a removed tool moves to the action row under the description.

## [0.419.0] - 2026-10-30
### Fixed
- **The dictation button works on iPhone again.** Pressing the mic shows the recording bar and listens at once with Safari's own speech recognition, the very first press included, instead of flashing and closing. Javis used to ask the server first and missed the moment an iPhone allows the mic.
- **An iPhone with Dictation off is told so**: Settings, General, Keyboard, Enable Dictation. A blocked microphone points at aA in Safari's address bar instead of a "padlock" that only fits a computer.
- **No more Groq API key hints** in the dictation notes: ordinary users never need one.

## [0.418.0] - 2026-10-30
### Improved
- **Javis opens even while the server restarts.** Before, reloading the page while the server was not up yet showed the browser's blank error page. Now Javis shows its full interface with a **Reconnecting to the server…** line and carries on once the server is up. If the server has just updated, the page reloads the new version by itself. This works when Javis is opened over https (a domain link or the Remote access link); while the server runs normally, Javis always loads the newest version as before.
- **The pet is much lighter while it sits still.** When nobody touches it or moves the pointer, the pet lets the browser run its ring spin and eye glances instead of drawing every frame in JS. On a simulated phone, idle on the Team page: busy about 26% of the time before, about 14% now, close to having no pet at all. Anything that happens wakes it right away as before.

## [0.417.0] - 2026-10-30
### Improved
- **Javis opens faster, phase 2: first load on a phone over 4G from 5.1 to about 4.7 seconds.** The code of the large pages (Teams, Conversations, Chatbot, Javis Store, Usage, Webhooks, Agent jobs) no longer loads when the app opens. The main screen and the chat show first, the rest loads quietly right after, so by the time you tap another page it is ready. Opening the app straight onto a page loads just what that page needs.

### Fixed
- **A flaky server no longer breaks the interface.** While the server restarts or the connection drops for a moment, Javis retries for about 10 seconds and shows a small **Reconnecting to the server…** line at the top, which hides itself once connected. Before, each of these showed cryptic errors such as "The string did not match the expected pattern". Javis only retries reading data, never re-sends a save or a message.

## [0.416.0] - 2026-10-30
### Improved
- **Javis opens faster: first visit from 6.3 to 5.1 seconds, later visits from 1.55 to 1.37 seconds.** Measured on a simulated phone over 4G. 35% less to download when the app opens (1.7 MB down to 1.1 MB):
  - **The server minifies the interface before sending it.** Comments and extra whitespace are dropped: JS is 44% lighter, CSS 49%. The source stays as it is, line numbers included, so error reports still point at the right line. Set `JAVIS_MINIFY=0` to turn it off.
  - **Fonts ship with Javis.** The page no longer calls Google Fonts when it opens, so text appears sooner, and still looks right when the machine running Javis cannot reach Google.
  - **Fewer duplicate requests when the app opens.** Settings were asked for 9 times in a row; now 3.
- **The Health page has a new Recent interface errors section.** Errors that happen in the browser of anyone using Javis (computer or phone) are sent here automatically, grouped, with the version and device type. If something odd happens, a screenshot of this section is enough for the developer to fix it. Only technical details, never chat content.

## [0.415.0] - 2026-10-30
### Fixed
- **No more screen full of label codes after an update.** If the page reloaded while the server was still starting, every label showed as a code like `nav.group.bo_nao`, the version read v0.4.3, an error said "The string did not match the expected pattern", and the page stayed that way. Javis now retries; once the server is up the page reloads once and shows everything correctly. If you are typing, it does not reload and the labels come back in place.
- **The Update button waits until the server is fully ready** before reloading the page, instead of reloading as soon as it sees the new version number.

### Improved
- **Javis is lighter on a phone while idle.** On a simulated phone, the Team page kept the device busy about 26% of the time while doing nothing; now about 21%. Less heat, less battery, smoother scrolling:
  - The pet draws 30 frames a second at rest and 15 while dozing (it was always 60). It looks the same, and goes back to 60 when you move the pointer or Javis is working.
  - The starfield and the brain graph stop drawing while another page covers them. Before, opening the app straight onto the Team page kept the graph drawing behind it.
- **Faster opening from the second visit.** Javis no longer re-downloads and checks 100+ interface files on every page load. Each set of files is checked once per device, right after an update. About half as many requests when the page opens.

## [0.414.0] - 2026-10-30
### Improved
- **Customers see "typing..." while a personal Zalo bot writes** a private reply, as when a person types. Javis moves to javis-zalo 1.9.0 (which adds the typing tool); the Zalo connection updates itself after Javis restarts, no new QR scan needed.

## [0.413.0] - 2026-10-30
### Improved
- **Personal Zalo bots send bold and coloured text.** When the bot writes in bold or colour (`{red:50% off}`), the customer sees real bold or coloured words, as a person would send, instead of `**` stars.
- **"Typing..." shows while the bot writes** a private reply, so customers can hardly tell the bot from a person. Needs javis-zalo 1.9.0; with an older one the bot still answers, only without the indicator.

## [0.412.0] - 2026-10-30
### Added
- **A bot can answer your Zalo Official Account inbox.** Pick the **Zalo OA** channel under Chatbot, Add channel, paste the App ID, App secret key, OA secret key and Refresh token; the bot shares the Agent, hours and Inbox of every other channel. Javis needs an HTTPS domain.
- **Javis refreshes the Zalo OA token by itself.** A Zalo token lives about 25 hours and each refresh token works once; Javis swaps and stores the new pair at once, so you never fetch one again each day.
- **Verify the Zalo domain right in the form.** Paste the `zalo_verifier...html` file name Zalo gives and press Save code; Javis serves that exact file so you can press Verify on Zalo. Step by step in guide 35.

## [0.411.0] - 2026-10-30
### Improved
- **Javis only asks you when it really needs you.** "Needs you" became "Javis is asking you" and holds only questions, permission requests and results to approve; jobs paused on technical hitches move to "Javis is handling these", with a quiet notice saying there is nothing for you to do.
- **Add a note to a job in any state.** A done, paused or waiting job has Add a note (e.g. "rewrite paragraph 2 shorter") and continues from its last result instead of starting over; queued jobs get Run now.
- **See whether a finished job was checked.** Cards say Checked or Not checked with the run time, and an unchecked job has Check again.
- **Smarter and lighter.** A job you asked for by hand 3 times in 60 days is suggested as a schedule, new jobs go to the assistant that fits and small jobs run light; the page reloads only when something changed and History shows the newest jobs first.

## [0.410.0] - 2026-10-30
### Fixed
- **A job that ran out of usage is no longer marked Done.** When Claude reported the limit in wording Javis did not know yet (like "You're out of extra usage"), or an API error mid-run, the job still went to Done with that message as its result. A turn that ends in an error is now an error: the job waits for the plan to reopen, or sits under Needs you with the reason.
- **Background work moves to the next provider in your order when Claude runs out**, as it already did for Codex, if nothing was done yet. A job already part done stops and reports instead, so nothing is sent twice.
- **You can answer a job's question right on its card.** The Work page refreshes every 3 seconds and wiped whatever you were typing in the reply box. The box now keeps your text until you send it, and buttons no longer stay grey after a server error.

## [0.409.0] - 2026-10-30
### Fixed
- **Phone dictation: X and stop respond again.** The first recording worked, after that neither X nor the stop square did anything and the timer ran on. Main cause: stopping put the cursor in the text box, so the keyboard came up; on the next recording the iPhone dropped the keyboard but left the page shifted, and a tap on X landed on the text box (the "AutoFill" bubble) instead of the button. Now the box lets go of the cursor while recording, stopping does not bring up the keyboard (tap the box to edit), and the page settles back when the keyboard goes down.
- **The recording bar no longer hangs.** If the browser never confirms the stop, Javis ends the recording after 1.5 seconds and keeps the words heard; a second press of stop ends it at once. X while the words are being transcribed closes the bar right away instead of waiting for the server. A transcription taking over 45 seconds is given up and the bar closes.

## [0.408.0] - 2026-10-29
### Improved
- **A tidier notification bell: read notices hide.** The list shows only unread notices. **Mark all read** empties it at once. To look back, tap **Show N read notices** at the bottom.
- **An X on every notice** removes it from the queue without opening it.

### Fixed
- **"Not needed" takes that notice out of the list at once.** It used to stay in the bell even though Javis had noted the feedback. What Javis Core learned shows once above the list.
- **Background jobs with nothing to report no longer land in the bell.** Javis only saw the `[SILENT]` flag at the start of an answer, so a reply like "I will check the failed POSCake runs. [SILENT]" still became a notice. The flag now counts at the start or the end, for reminders and webhooks alike.

## [0.407.0] - 2026-10-29
### Improved
- **The Store has a Sort box.** Pick Recommended (the default, recommended packs first), Recently updated, or Name A-Z. Javis remembers your choice on this device.
- **Long descriptions on Store cards fit in three lines and end with "…".** The text used to run a few more lines and get cut off mid-line. Tap the (i) next to the name to read it all.

## [0.406.0] - 2026-10-29
### Improved
- **An easier first visit to the Models page.** With no provider signed in yet, **Connect another provider** sits at the top with the list of providers already open, ready to connect. It used to sit at the bottom of the page, closed.
- **Aligned Models page.** **Change model** now has the same height as the Effort chip (Off) beside it and lines up with it. On a phone, each section title no longer squeezes into two columns: the (i) sits next to the name and the sub-label takes its own line.

## [0.405.0] - 2026-10-29
### Improved
- **Diagrams and pictures zoom and pan on desktop and phone.** The diagram viewer, SVG pictures and pictures opened in the editor now zoom with the mouse wheel or a two-finger pinch and pan by dragging with the mouse or one finger. Buttons **+**, **-** and **Fit**, and a double tap zooms in fast. A wide diagram used to show tiny on a phone with no way to zoom.

## [0.404.0] - 2026-10-29
### Improved
- **A tidier Channels tab.** The account card (status, bot on duty, chat counts, Record chats, Import old messages, View chats, Open Connections) no longer sits above the chat list. The new **Info** button next to "AI on duty" opens it as a popup, unchanged. The button shows a red dot when the account has an error.
- The "Bot settings" button moved to the bottom of that popup.
- Removed the hint lines above the "Groups and people" list. With no AI on duty yet, the "AI here" switch is dimmed and, when pressed, says to pick one in the box above.

## [0.403.0] - 2026-10-29
### Added
- **Javis Core runs the notifications.** Every notice has a group (Reminders, Questions for you, Chatbot and customers, Connections and sign-in, Incidents, Job results...) and a level: normal, important or urgent.
- **By default only urgent notices ring:** reminders, questions for you, a customer asking for a person, a failing chatbot, Javis not usable, a change on a page you watch. Other notices stay in the bell under **Filtered**, with no red dot, no phone push and no Telegram. A job given from a chat still reports back into that chat.
- A **Filter** tab in the bell: each group picks Everything, Important and up, Urgent only or Off; see the kinds with their own rule; undo changes.
- Every notice has two buttons, **Needed** and **Not needed**. To rate it with an emoji, press **Open in Javis Core** and put the emoji on it in the chat like on any answer. Javis Core adjusts itself from it, says so in its chat, and never hides an urgent notice by itself.
- A kind that rings a 3rd time within 6 hours is filtered as "repeated" after that.
- Say it in the Javis Core chat, for example "turn off Zalo sign-in notices", and Javis Core changes it with the new `javis_notify` tool.

## [0.402.0] - 2026-10-29
### Fixed
- **Javis Core can pick a model.** By default Core follows the main model and changes with it. Picking another model in the model bar of a Core chat pins it for all of Core: every Core chat uses it until you choose "Follow the main chat's model". Core chats used to freeze on the model of the day they were made.
- **Fewer false sign-in notices:**
  - A normal answer that mentions "not logged in" no longer makes Javis say it is not usable.
  - A failure already reported is not reported again after a restart.
  - A connection still downloading on its first start is no longer counted as broken.
  - A recurring job that keeps failing makes one "needs you" incident, not a new notice on every failure.
  - The Zalo eviction notice no longer repeats after every restart.

## [0.401.0] - 2026-10-29
### Fixed
- **Chatbot Stats split per account.** The "answers the AI handled" share used to mix every account, so an account where a person types lowered the share of one only the AI answers.
- An **account picker** sits next to the period button. Pick one account and the whole page counts only that one. Javis remembers the choice.
- The per-channel list became **AI and hand replies per account**: one two-colour bar per account, with that account's own AI share.
- "You answered" is now **Hand replies**, since it also counts messages someone else types on that account's phone.

## [0.400.0] - 2026-10-29
### Fixed
- **Canva and other OAuth connections no longer drop mid-session.** Near expiry, several calls at once each renewed the token with the same code, and Canva accepts that code only once, so it shut the sign-in. Now one call renews and the others share the new token.
- A tool call mid-chat always uses the latest token. If the server still rejects it (error 401), Javis renews and tries once more instead of asking you to reconnect.
- A token change no longer cuts off work in progress, such as a Canva design being generated.

## [0.399.0] - 2026-10-29
### Improved
- **Chatbot Stats shows what the AI does for you.** A band at the top: how many messages the AI answered for you, its share of all answers, the hours it freed for you (estimated), and how many answers it sent while you rest (9 pm to 7 am).
- **New numbers:** customers served and new customers, the AI's first-answer speed against yours, and a chart of when customers write during the day.
- **The Channels and Stats tabs are tidier**, with the same type and buttons as the Conversations tab.
- **Every (i) explanation now opens in a popup** next to its button (a sheet from the bottom on phones) instead of unfolding and pushing the page down.

## [0.398.0] - 2026-10-29
### Fixed
- **Replying to customers on a phone: Enter adds a line.** On the Chatbot page, Enter on a phone keyboard used to send right away, with no way to write a second line. Enter now adds a line like in the main chat; press the send button to send. Computers are unchanged: Enter sends, Shift+Enter adds a line.
- While dictating in the chat, Enter on a phone also adds a line instead of sending the recording.

## [0.397.0] - 2026-10-29
### Improved
- **Chatbot page on phones: twice the room to read messages.** An open chat fills the screen: one head row with the back button, the customer's name and a violet mode button. Tap it to pick AI replies, AI drafts or I reply, each with a line on what it does. The compose box is one row with two round buttons.
- **On phones** the "Chatbot" title is gone and the four tabs show their icon only.
- **Smaller, tidier type on computers.** Each customer takes 2 lines and still shows the chat's message count and unread number; a third line appears only for tags.
- **The four filter buttons that wrapped** (Needs you, AI is handling...) are now **one dropdown** that always shows the Needs you count. Each choice has a line saying what it means.
- **The three reply modes sit in the chat head.** The coloured bar under it only shows when something needs you. The customer's tags sit next to the name, with a "+ Tag" button.
- **The Info panel starts closed**; the ⓘ button opens it and Javis remembers your choice. Messages sit in a centred, easy-to-read column.
- The compose box's "AI reply" button is now **"AI draft"**, which is what it does: the AI writes, you press Send. The draft shows right inside the compose box.

## [0.396.0] - 2026-10-29
### Improved
- **Group chats now keep their latest 1,000 messages in the inbox, up from 100.** A busy group stays readable for days back. Private chats with customers still keep everything.
- Messages already cut earlier do not come back; from now on a group fills up to 1,000 before the oldest start to go.


## [0.394.0] - 2026-10-29
### Fixed
- **Switching to another app and back, a running turn no longer looks stopped.** Javis kept working on the server while you were away, but on reconnecting the chat removed the "Javis is thinking" line and did not show what had been written, so the command looked stopped until the finished answer popped up. The status line now comes back at once, with the text Javis wrote while you were away.
- **Back in the app, a dead connection is noticed after about 20 seconds instead of up to 50,** so the chat catches up sooner on phones.

## [0.393.0] - 2026-10-29
### Fixed
- **The phone menu opens again.** On iPhone, the menu button only dimmed the screen with no menu on it: Safari drew the menu while it slid in, then dropped it. The menu now slides in a way Safari does not mangle, and is fully hidden when shut.
### Improved
- On phones the **light/dark button** moves to the version row at the bottom of the menu, next to the sidebar collapse button.

## [0.391.0] - 2026-10-29
### Fixed
- **The capability index `Javis/index.md` now updates itself in every brain**, not only Brain Default. A brain with no loop used to keep the file from the day it was created, so it still said "0 agents" after dozens were added, and an AI reading it to avoid duplicates was misled.
- Adding, editing or deleting an agent, skill, workflow, loop or plugin updates the index within about 30 seconds, also when the AI writes the file itself. No more toggling a plugin to force a rebuild.
- **Lighter than before:** Javis rebuilds only the brains that actually changed, so many brains do not slow the machine down.

## [0.390.0] - 2026-10-29
### Improved
- **The Javis Store shows at most 3 columns of cards**, six full rows per 18-item page. Narrow screens still drop to 2 columns, phones to 1.
- **Fewer tags on a card:** no kind tag (the open tab already says it) and no official or community tag. Only packs that run code get a small amber chip in the corner, beside the group chip, so the name fits on one line.
- Refresh is no longer pushed past the edge on wide screens. The catalog time now shows when you hover the button.

## [0.387.0] - 2026-10-29
### Fixed
- **Claude Code and Codex now really stay running between messages.** In 0.382.0 Javis thought the setup had changed after every message (Claude Code and Codex rewrite their sign-in file themselves), so it started them again each time. Measured again on the dashboard: the next message shows text after about 2 seconds instead of 8 to 14.
- **Getting ready as you type now actually works** for both Claude Code and Codex, and covers a chat left idle for up to 12 hours (was 1 hour). Signing in or out makes Javis start them again on the new account.

## [0.386.0] - 2026-10-28
### Improved
- **Javis Store on phones:** the six kind tabs become a dropdown, next to the group dropdown in one row that stays put while you scroll. Each choice shows its item count and new versions, in larger, easier to tap text. Computers keep the tabs.

## [0.385.0] - 2026-10-28
### Fixed
- **Signing in to Claude on the Models page no longer says done and then falls back to "Not signed in".** The Claude CLI reports success even when it could not save the sign-in (on a Mac, a locked Keychain), and Javis took its word for it, so the card went back with no reason. Javis now checks right away and, if nothing was saved, says why and what to do.
- Pasting a wrong code and then the right one no longer returns the first code's error. A refused code shows Claude's own reason on the card.

## [0.384.0] - 2026-10-28
### Improved
- **A tidier Javis Store:** the repeated heading and intro lines are gone, and the tabs plus the Refresh and Install from .zip buttons share one row that **stays put while you scroll**. The group list moved to the right and stays put too.
- **18 items per page**, with previous and next buttons. Moving to a page takes you to its first card.
- **No more broken layout on phones:** the six tabs fit one row, groups are picked from a dropdown beside the search box, and Refresh and Install from .zip shrink to icons.

## [0.382.0] - 2026-10-28
### Improved
- **Claude Code answers faster from the second message on.** Javis keeps Claude Code running between the messages of a chat instead of starting it again every time. Measured on a real machine: the next message went from about 10 seconds to about 4.
- **Codex shows its answer as it writes** instead of making you wait for the whole paragraph. Codex is also kept running between messages, and Javis's rules go once per chat instead of with every message, so long chats no longer slow down.
- Just start typing and Javis gets the brain ready again for a chat that has been idle over 5 minutes. How many stay ready is capped by the machine's free RAM; background work and customer bots run as before.

## [0.381.0] - 2026-10-28
### Improved
- **Models** moves from the Connections group to the **System** group in the sidebar: choosing the AI brain is Javis's own setting, while Connections is for outside services.

## [0.380.0] - 2026-10-28
### Fixed
- **Conversations list:** the number of messages in each chat is back (grey "12 msgs") next to the red unread count. The reply box drops its two notes, keeping only the warning that a personal account sends under your own name.
- **A truer "Needs you":** opening a chat takes it off Needs you until the customer writes again. Friend-request notices ("accepted your friend request") do not count as a customer waiting. Chats of a nick that has an AI no longer offer "Create an AI for this channel".
- **Channels tab:** a nick's groups and people come 20 a page (Previous / Next, "21-40 of 289") and the search covers every page. The channel list on the left stays in view while scrolling and has its own search.
- A customer's emoji reaction is shown under the customer's name, no longer as "Bot reacted".

## [0.379.0] - 2026-10-28
### Fixed
- **Allowing a Zalo Bot group now sticks.** Zalo Bot group ids look like `zgr-...` and were silently dropped: "Allow this group" said done, yet the group stayed "waiting for approval" and the bot never answered there. Thanks to @VQTPiano for the report and the fix (#875).

## [0.378.0] - 2026-10-28
### Fixed
- **Customer bots with a long profile no longer go silent.** On a Linux server, a bot on the Claude plan whose prompt passed about 128 KB (a long assistant profile plus the customer context of each turn) could not start Claude, so the customer got no reply. The prompt now goes through a file, so any length works. Thanks to @QuanAMG for the report and diagnosis (#871).

## [0.377.0] - 2026-10-28
### Added
- **Channels tab on the Chatbot page:** every Zalo nick, Page and Telegram bot grouped by channel with real logos. Pick the AI on duty for each with one dropdown; Cancel and Save appear only after a change. Also "No AI needed", "Put an AI on several Pages" at once, and an AI switch per group or person with Undo.
- **Stats tab:** how many messages the AI and you answered, how long customers waited, against the period before, with bars by channel and by bot. Pick the period with a full date picker: today, last 7, 30 or 90 days, last month, week or month to date, or days on the calendar.
- **Fuller Conversations filter:** Time (the same date picker), Last message by (customer, AI, you) and Pinned chats only. A list emptied by filters offers Clear right in the middle.

### Fixed
- Changing the bot on duty for a Page moves its existing chats to the new bot, so they no longer say "no bot". Switching the AI off in one chat that cannot be saved now says so instead of claiming it is done.
## [0.376.0] - 2026-10-28
### Improved
- **Pin and speaker buttons under every answer.** The pin puts an answer into the conversation's contents (the marks rail on the right, the ≡ button on phones), marked with an orange pin, one click to jump back; pins are kept on the server so other devices see them. The speaker reads that answer aloud; press again to stop.
- **No token count on the small line under an answer.** It now shows only the engine, the model and the context mode; the Usage page has the token numbers.
- **The "Recommended repos" tab is now "Recommended".** A shorter name without the word "repos", one line on a phone. The card line now reads "Updated from the author".
- **Clearer icons in the Javis Store.** The solid letter tiles are gone. Skills show the puzzle icon of the Skills page, workflows and tools their own icons, each card in its own light colour. Agents show an agent portrait like the Partners page. Packs with a real logo keep it.

### Added
- **Recommended gains 15 of the most popular skill sets**, each taken as the author wrote it and updated with them: Superpowers, GitNexus, REA, Matt Pocock's skills, Anthropic Skills, Vercel, planning with files, UI/UX Pro Max, Marketing Skills (52 skills), Humanizer, Claude for Marketing, Sales and Small Business, HyperFrames, Video Use. Already in the Javis Store, no app update needed.
## [0.375.0] - 2026-10-28
### Improved
- **Javis now sets up a browser right after install.** If the machine has no Chrome or Edge, Javis downloads a compact Chromium (about 100 MB) in the background on first start, so nobody has to find the button on the Tools page. Javis stays usable while it downloads.
- Machines that already have Chrome or Edge use it as is and download nothing. If you pressed Remove on the browser, Javis respects that and does not download it again.
- To turn the automatic download off, set the environment variable `JAVIS_SKIP_BROWSER=1`.

## [0.372.0] - 2026-10-28
### Added
- **New Conversations tab on the Chatbot page.** On a computer: customers, chat and an Info panel side by side. Each row's coloured edge says who is on it: Needs you, AI is handling, You are handling.
- **Pick channels with checkboxes:** several Zalo nicks or Pages at once, each with its "Needs you" count. One **Filter** button holds tags, chat type, bot and status.
- **"Who replies" bar under the customer's name:** AI replies, AI drafts and you approve, or I reply. Every change can be undone.
- **"AI reply" button:** type an instruction ("quote 20 cases wholesale") and the AI writes the reply as a draft you edit before sending. The Info panel keeps a note on the customer.

## [0.371.0] - 2026-10-28
### Added
- **Groundwork for the new Chatbot page** (the screen itself comes in the next release). Every chat now has one shared state: AI is handling it, You are handling it, Needs you, or Only logged.
- **New "AI drafts, I approve" mode:** the bot writes its reply but does not send it; it waits for you to Send, Rewrite or Drop.
- **Switch the AI off in a single chat** without changing the whole bot, and **give the AI an instruction** (for example "quote 20 cases wholesale") to write the reply to the customer.

## [0.370.0] - 2026-10-28
### Added
- **Recommended repos in the Javis Store.** A new first tab in the Store with skill sets copied word for word from the author's own GitHub repo, nothing translated or changed. Each card links to the source repo with the day the latest version was taken. The store compares them with the source every day: when the author changes a skill the pack gets a new version, Javis tells you in the bell and you press Update. Skills you edited yourself are kept.
- **The first two:** Remotion (12 official skills for making videos in React: new projects, animation, captions, maps, rendering) and Lemo-Opuscar (short films made entirely in code, in 59 styles).

### Improved
- **Skills that ship their own files work on every engine.** A skill with `scripts/` or `references/` now tells the model its folder when it is loaded, as Claude Code does, so the model finds those files instead of guessing.

## [0.369.0] - 2026-10-28
### Fixed
- **Download in the picture viewer on an iPhone now saves the picture.** It used to only open the picture in a new page. It now opens the iPhone share sheet, where "Save Image" puts it straight into Photos. After swiping to another picture, Download saves the one on screen.

## [0.368.0] - 2026-10-28
### Improved
- **Tidier repo and branch picking.** Tapping the repo chip in the chat box (or plus, GitHub repo) opens a small menu with "Change repo" and "Change branch". The repo list has "Selected" and "Repos" sections, the owner small above the repo name, and a "Connect more" button.
- **Work from a branch other than the default.** Pick a branch (dev, say) before or during a chat: Javis cuts its working branch from it and opens the PR into it. The chosen branch shows on the chip. A chat with work in progress cannot switch, so nothing is lost.

## [0.367.0] - 2026-10-28
### Improved
- **The GitHub and Messenger cards on the Connections page are compact.** Each card shows one row with the number of repos or Pages; "View details" opens the full list in a popup, like the bot cards on the Chatbot page. Many repos or Pages no longer stretch the whole page.

### Fixed
- **The Connections page counts GitHub.** The "Connected" heading used to say "0 accounts" while GitHub was connected. GitHub and Facebook Pages now add into the same number, and whichever card loads last no longer wipes out the other's count.

## [0.366.0] - 2026-10-28
### Added
- **A second engine reviews before merging.** After green CI the diff goes to an engine from a different vendor than the one that wrote it (code written with Claude is read by ChatGPT, for example). Findings must name a concrete failure path, go back to the author to verify and fix, and hold the merge until handled. With only one vendor connected, Javis notes on the PR that it was not cross-reviewed.
- **Javis learns per repo:** a CI failure it later fixed or a check command that failed becomes one lesson line (at most 30), recalled on the next turn.
- **Numbers per engine and model** on the GitHub card: first push green, fix rounds, review findings, minutes to merge.
- **A user guide for GitHub inside chat** (Vietnamese and English) in the docs.

## [0.365.0] - 2026-10-28
### Added
- **Green CI means Javis merges the PR by itself**, with an on/off switch per repo on the GitHub card. A flagged change, open review findings, a repo without CI or an unmet repo requirement never merges on its own. A person can still press Merge in the detail panel.
- **Every conversation shows a GitHub status icon** next to its name in the chat list: working, ready, merged, needs a person. Tap it to see the branch, the PR, the check results and why it is stuck.
- **Next jobs wait in line:** a new job starts only after the previous PR is merged and the checks after merging are green. A branch behind main is updated by GitHub first, and a conflict becomes a fix round.

## [0.364.0] - 2026-10-28
### Added
- **Javis pushes to GitHub and opens a draft PR by itself** after a chat turn that changed a repo and passed the checks. Commits carry the connected account's name, and nothing is ever force-pushed.
- **Javis follows the CI of every commit.** Green is reported in the chat and the PR is marked ready. Red starts a fix turn in that same chat with the error log (secrets hidden), up to 3 rounds, then it stops and asks a person.
- **It knows when a failure is not its own:** a red main branch means stop, a broken CI runner gets exactly one re-run, and a repo without CI is reported as unverified.
- A restart halfway through never pushes or opens a PR twice.

## [0.363.0] - 2026-10-28
### Added
- **Javis checks the code after every turn that changed a GitHub repo.** It runs the repo's own CI commands on this machine (read from the repo's workflows folder, leaving out steps that install into the machine, need secrets or deploy) and reports in the same conversation.
- **Stopped before pushing:** a diff that looks like it holds a password or token is not committed; skipping tests, deleting tests or editing workflows to get green CI is flagged for a person before merging.
- **Every engine reads the repo's rules** (AGENTS.md, CLAUDE.md, CONTRIBUTING.md), not only Claude Code. Each repo's check commands are editable on the GitHub card of the Connections page.

## [0.362.0] - 2026-10-28
### Added
- **GitHub is built into the Connections page.** Paste a token once, or reuse the brain-backup token with one click. Nothing to install.
- **Attach GitHub repos to a conversation:** press plus, pick GitHub repo, tick one or more repos. Javis downloads them to this machine (outside the brain folder), and each conversation works on its own branch and folder, so two chats editing the same repo never overwrite each other.
- **Removing a repo from the brain** deletes only the local copy; the repo on GitHub stays as it is. Javis refuses while there are unsaved edits or commits not pushed yet.
- This release does not push code to GitHub yet. Checking, pushing, opening a PR and watching CI come in the next releases.

## [0.361.0] - 2026-10-27
### Improved
- **Internal:** the pet emotion test no longer fails at random on CI. The pet blinks at random moments, and about 1 run in 400 the test looked at the eyes during a blink frame. The test now lets the blink finish before it looks. The pet in the app is unchanged.

## [0.360.0] - 2026-10-27
### Improved
- **The design for "GitHub inside chat" is settled.** Soon you pick GitHub repos from the chat's plus button, give a task in words, and Javis edits on its own branch, checks its work, opens a PR, watches CI and merges when green (switchable per repo). This release only adds the design document, no new feature yet.
- The GitHub connection will be built into the Connections page, with nothing extra to install.

## [0.359.0] - 2026-10-27
### Fixed
- **The chat on an iPhone home-screen app no longer loses its top or leaves a gap under the composer.** With the keyboard closed the chat takes the exact height of the visible screen, and a page iOS left scrolled after the keyboard closes is pulled back. The status bar looks the same as before. Thanks to hwangrin for the report and the proposal in PR #850.

## [0.358.0] - 2026-10-27
### Fixed
- **A message you just sent in a Team always shows.** It sometimes seemed to vanish after sending, for 3 reasons, all fixed:
  - On a phone, the keyboard or a taller composer pushed the newest message under the composer. The chat now keeps the last message in view (the main chat too).
  - A reload that failed or came back late could remove the bubble of the message just sent. The bubble now stays until the server's copy shows, and says "Sent" meanwhile.
  - Sending while one job is filtered now goes back to the whole chat, where the message lands.

### Improved
- **Team members talk like a chat message**: usually 1 to 3 sentences, no greetings, no headings or tables. Long products go into a file, and the chat only says which file plus the main point. The final summary step is short too and does not retell each step.
- **Swipe between pictures in a chat**: the picture viewer now holds every picture of the same chat, with a "2 of 4" counter like a phone's photo viewer. On a computer use the side arrows or the ← → keys. It works in every chat: the main chat, Team chat, the Team info panel and customer Conversations.
- **A tidier Teams page on a phone**: the chat header buttons lose their boxes, an assistant's message loses its outline and gets more room for text, headings inside a message are the text size, tables are compact and scroll sideways. The Team settings panel uses one 16px text size with even section titles. Create team and Import team sit on one row.

## [0.357.0] - 2026-10-27
### Added
- **Give a Team a job straight from chat.** Tell Javis "have the Content team write 3 posts" and it gives that Team exactly one job, coordinated by the Team as if you had given it on the Teams page. When it is done, blocked or needs your decision, the result comes back to the chat you asked in (web, Telegram, Zalo) and to the inbox.
- The message says whether the job is **DONE** or **PASSED acceptance**. A job that needs your approval still stops on your card; Javis never approves for you. Repeating the same request never makes a second job. Only the owner can give jobs; a Team of another brain is refused before any job exists (issue #826).

## [0.356.0] - 2026-10-27
### Fixed
- **Image generation on a ChatGPT plan no longer dies on "Tool choice image_generation not found".** When a ChatGPT model has no image tool, Javis moves to another model of the account, as it does when a model is refused (issue #854).
- **Google Workspace sign-in with Javis in Docker on a computer.** Clicking Allow used to end on "cannot connect to localhost:8000". Javis now handles the inside of the container; you open port 8000 once with docker-compose.google.yml (to that computer only), and the first Connect tells you the exact command. Updating with update.sh keeps the port (issue #855).

## [0.355.0] - 2026-10-27
### Improved
- **"Default" model now says which model it is.** On the Models page, the model chip and the model list show for example "default (llama-3.3-70b-versatile)" instead of a bare "default", so you know what a card runs when you have not picked a model. A plan card (Claude Code, ChatGPT, Grok) with no model set says "CLI default (picked by your plan)". The chat composer's model chip names that model too.
- **Clearer hint for naming a plan account.** The name box when adding an account now suggests names like "Pro plan 2" or "Max 200 plan".
### Fixed
- **Several accounts on one plan behave more reliably.** Two chats at once no longer rest the wrong account (the one that rests is the one that ran out). A background job asking for a model the plan lacks no longer rests that account for chat; only a real quota error does. An account you switched off is never used, even when every other account is resting.
- **Sign in again no longer finishes at once.** Re-signing a second Grok or Claude account used to report success within seconds because the old login file was still there; now the new sign-in has to finish.
- **No lost account when the Models page is open in two places.** Reordering or switching an account on an older page (opened before an account was added) no longer deletes the new account; only Remove deletes.
- **An extra Claude account sees the MCP servers you connected in Claude Code**, like account 1. On Linux and Windows a Claude account counts as signed in only when its login file exists.

## [0.354.0] - 2026-10-27
### Improved
- **Out of quota, chat reruns on the next route by itself.** When the running model reports it is out of quota before writing a word or calling a tool, Javis asks the same question again right away on the next account or key of the same provider, then on the next provider in the usage order. The chat shows a line such as "Using ChatGPT because Claude Code is out of quota." and you do not have to send it again. Telegram does the same.
- **Out of quota halfway, a Run again now button.** The answer stops where it got to; the button asks again on a model that still has quota. Javis never reruns by itself after a tool call, so nothing gets sent or posted twice.

## [0.353.0] - 2026-10-27
### Added
- **Several accounts on one subscription plan.** The ChatGPT, Grok Build and Claude Code cards on the Models page now list their accounts. Tap Add account and sign in with a link and a code right on the page (works on a VPS too). Account 1 is the one the machine already uses. When one runs out of quota the next takes over, and all accounts of a card are used before the next card. A resting account comes back on its own once its reset time passes. Drag or use the arrows to reorder, switch off or remove any account.
- Using several accounts on the same plan carries a risk of the provider locking them, though Javis has no reported case so far. If it happens, please tell the developer.

## [0.352.0] - 2026-10-27
### Improved
- **Gentler wording for the account lock risk.** Running background work on a subscription plan (Claude Pro/Max, the xAI plan) still carries a risk of the provider locking the account, but Javis has no reported case so far. If it happens to you, please tell the developer so everyone knows.
- **Easier model picking on a phone.** On the Models page, the model chip, the Effort chip and the background model's "Change model" now open a sheet that slides up from the bottom, with a title, a close button and large rows. The keyboard only comes up when you tap the search box. The model list is tidier: "default" first, the model in use next, the rest A to Z. The MAIN or Fallback label moves to the chip row so the provider name no longer breaks across lines.
- **The "What the bot answers from" choice is gone from the chatbot form.** Every bot answers from its Agent and documents, so there is nothing to pick. An older bot set to "Documents only" keeps it until you edit and save it; to keep a bot to its documents, write that rule into its Agent file.
### Fixed
- **The model picker is no longer hidden behind the next card.** On a computer, a model or Effort picker opening downward was covered by the next provider card and could not be clicked. It now always sits on top.

## [0.351.0] - 2026-10-27
### Improved
- **New Models page: one Usage order list.** Only signed-in providers show, the top card is the main model (MAIN), the next ones are Fallback 1, 2... Drag a card (on a phone hold the 6-dot handle or press and hold the card) or press Swap to reorder. Each card has its own model chip and Effort chip, like the chat composer. A fallback card running chat in place of MAIN lights up IN USE.
- **Several API keys per provider.** API cards show a numbered key list: add a key, name it, move it up or down, turn it off, change it, remove it. The key in use is highlighted, a key out of quota shows when it comes back.
- **The background model sits right under the Usage order**, with its own Effort chip. On a phone its picker looks like the chat composer's and opens upward. The picker lists connected providers only. When the background model is out of quota, a line says what background work runs on for now.
- **Tidier:** providers not connected wait behind Connect another provider; the Main Model, Telegram model and global Reasoning boxes are gone (Telegram follows MAIN, type /model in a chat to pin that chat).

## [0.350.0] - 2026-10-27
### Improved
- **Background work follows a clear order.** It runs on the background model first; when that is out of quota it moves through the fallback providers (each on its own default setup) and uses the main model last. Javis no longer slips in Claude or free OpenRouter when you have not connected them.
- **Nothing is done twice.** An engine that already used a tool (sent a message, posted an article...) and then broke stops the job with a clear error instead of running it again on another engine. That is why jobs at Full access now get a fallback too.
- **Chat steps around a provider that is out of quota.** When the main model is known to be out of quota, the chat turn starts on the next provider that still has quota, and the next turn tries the main model again. A provider with several API keys skips the keys that are out of quota. The model picker in the chat lists connected providers only.
- **Telegram pins per chat.** Typing `/model` in a Telegram chat now pins that chat only and no longer changes the model on the web; other chats keep following the main model. An old shared Telegram pin turns into a pin for each chat.

## [0.349.0] - 2026-10-27
### Improved
- **Rewind a chat to one of your questions.** Under each question you asked there is now a ↺ Rewind button, replacing Send again and Edit. Press it, confirm, and Javis deletes that question and everything below it, then puts the question back in the message box to edit or resend. The chat goes on from there, and the chatting brain forgets the deleted part too. While Javis is answering, press Stop first.

## [0.348.0] - 2026-10-27
### Fixed
- **Picking an assistant's model: clicking a provider name opens its models.** On the Partners page, clicking a provider (Claude Code, ChatGPT...) in the Model list used to close the whole list, so only the provider already open could be picked from.

## [0.347.0] - 2026-10-27
### Improved
- **A leaner sidebar: the Code group is gone and Terminal moves into Capabilities.** Every chat can now attach a folder and write code, so a separate Code area is no longer needed. The old Coding page still opens from old links or voice commands, it just is not on the sidebar. Saying "open the code group" now opens Capabilities, where Terminal lives.
### Fixed
- **A call no longer hangs up when you switch screens.** Opening the Partners page, switching to another conversation or a dropped ChatGPT Live line all used to end the call. The call now stays with the conversation it started in, and after a drop it waits for you to speak, then reconnects. To hang up, press Hang up or tap the mascot.
- **Long calls no longer lose the mic.** After several minutes the browser's listener could freeze: Javis stopped hearing, and calling again said "mic not closed yet" until a page reload. Javis now notices a frozen listener and rebuilds it at once.

## [0.346.0] - 2026-10-27
### Added
- **Javis reads and edits pinned notes in Zalo groups.** Ask Javis what a group has pinned and you get its notes, pinned messages and polls, with who created and last edited each one and when, including notes staff or customers edited by hand on their phones. Ask Javis to update a note and it edits that same note instead of adding a new one on top. Needs the Store pack "Zalo extras" 1.5.0.
### Fixed
- **Editing a note no longer unpins it.** Editing a pinned note without saying "pin" used to make Zalo take it off the pin bar. The pin now stays as it was and comes off only when you ask.

## [0.345.0] - 2026-10-27
### Improved
- **Greetings and thanks cost almost no tokens.** A message that is only a greeting or a thanks now gets its answer through the fast path on every brain, at every saving level. On Claude Code, "hi" dropped from about 60,800 tokens to about 2,100.
- **Regular questions on Claude Code are about 23% lighter.** Claude Code no longer reads Javis's rules twice (regular installs), and the rules got leaner: the guides for creating plugins, assistants and workflows load only when needed. Measured: from 60,800 down to 46,600 tokens. Every other brain also saves about 1,900 tokens per turn.
- **Long chats on Claude Code no longer grow to nearly a million tokens per turn.** Claude Code now summarizes the thread at about 180 thousand tokens instead of 980 thousand, so late in a long chat each message costs up to 5 times less while Javis keeps the thread.
- **The token line under each answer now shows only new tokens.** Context sent earlier is read back from cache by the provider at a far lower price, so it is no longer added in: a second chat turn on Claude Code shows about 4.5k tokens instead of 53k. Hover the line to see the cache share, for example "45k cached tokens". Applies to Claude Code and ChatGPT (Codex).
### Fixed
- **Asking the time in the middle of a long chat on Claude Code now gives the right time.** Javis could answer with the time of the first message in the chat.

## [0.344.0] - 2026-10-27
### Improved
- **The automatic checks before each release are much faster.** Every code change used to wait about 68 minutes while nearly 1,000 tests ran one after another. Now the tests are split across 2 machines that each run 4 at a time, so fixes reach you sooner. The same tests still run, none were dropped.

## [0.343.0] - 2026-10-27
### Improved
- **Learning from chat costs far less.** Reviewing chat turns, writing test questions, grading and writing the revision now run on the background model (set on the Models page). Only the test work itself still runs on your main brain, so the result shows whether the new version helps the model that actually answers you. For the lowest cost, pick a light model as the background model.
- **Stops early once the result is clear.** When the new version clearly wins, or does not beat the old one, in the first round, Javis skips the second comparison round.

## [0.341.0] - 2026-10-26
### Added
- **Javis learns from your chats on its own, nothing to approve.** While you chat, Javis reviews the turns that used a skill, an assistant or a workflow and spots mistakes from your next message (say "wrong, you forgot the VAT"). After the same mistake three times it writes its own test questions, revises the instructions, compares with the current version and applies the change only when it is clearly better and breaks nothing the current version got right.
- **Safe and bounded.** Learning is text only, with no tools, so it cannot send messages or place orders. At most 40 reviews and one change a day, on the brain you selected. An assistant only gains a learned procedure; the assistant file you wrote stays as it is. The old version is always kept: see and undo changes under "Javis learns from your chats" in the skill improvement panel. Everything follows the Learning page: turning on Learning plus Skill, Role and Step chain is all it takes (Auto-write applies on its own, Suggest waits for you to press Apply, Dry run only records). Skills learn by default; Role and Step chain are switched on on the same page.

## [0.340.0] - 2026-10-26
### Improved
- **Store update notices no longer scan in the background.** Javis used to check the Store every 6 hours, even when nobody was using it. Now nothing runs on its own: Javis looks for new versions only when you open it, at most once every 6 hours, and reads a saved copy, so it costs next to nothing. When a new version exists the bell still rings as before, once per version.

## [0.339.0] - 2026-10-26
### Fixed
- **Dictation works on phones again.** On an iPhone, pressing the record button ran the timer but no words ever appeared. A phone lets only one thing use the microphone at a time, and this button opened two at once, so neither heard anything. On a phone it now uses one path only: with a Groq or OpenAI API key it records and the text appears when you press stop; without a key it uses the browser's own listener. When no words were heard, Javis now says so instead of staying silent.
- **A voice call picks up again after waiting.** After about 30 quiet seconds a voice call goes on hold; on an iPhone, speaking again left Javis unable to hear you or make a sound. The call now keeps the audio it opened when you pressed call, so speaking again carries on the conversation. Hanging up releases it.

## [0.338.0] - 2026-10-26
### Added
- **Per-group private documents for bots.** A bot that answers many customer groups now reads the whole file of the customer in the chat it is answering (contract, deposit, appointments) and never sees another customer's file, not even its name. Put the files under `rieng-theo-nhom/<group id>/` in the bot's brain, or add a `chat_scope: <group id>` line at the top of a file. It applies to the pre-turn search, the three lookup tools of the Read documents level and the reply judge, the same on every brain. Files are read in full, no longer cut to 900 characters. Thanks to Ho Hung Son (SOHO Wedding) for the proposal.

## [0.336.0] - 2026-10-26
### Fixed
- **The personal Zalo bot reads PDF, Word and Excel files customers send.** It used to read only plain text files (.txt, .csv...); a PDF was downloaded but not read, so the bot said it could not read PDFs. The text of a PDF, Word or Excel file now goes straight into the turn, so every brain can read it. A scanned (image-only) or broken file is reported as unreadable, never guessed.
- **In a group, sending a file and then calling the bot works.** A file nobody addressed to the bot is kept for 10 minutes; when its sender calls the bot next (tag or name), the bot reads it. Replying to a message that carries a file and calling the bot works too.

## [0.335.0] - 2026-10-26
### Added
- **The bell tells you when a Javis Store pack has a new version.** Javis checks every 6 hours. When a pack you installed has a newer version in the Store, the bell gets one notice naming the pack, the version you run and the new one; pressing it opens the Javis Store to update. Each new version is announced once, and Javis never updates on its own: a new version still goes through the confirm screen, like an install.
### Fixed
- **An overloaded model (like Gemini's 503 "high demand") now says what is going on.** The chat used to paste Google's whole JSON block. It now shows only the provider's sentence, explains that the provider is overloaded rather than anything being wrong on your side, and says what to do: send again in a few minutes or switch models with the model chip. Javis also waits longer between retries (a few seconds instead of one), so a short spike often passes on its own.

## [0.334.0] - 2026-10-26
### Added
- **Customers' reactions on personal Zalo are read.** When a customer hearts, likes or laughs at a message, the inbox shows one small line: who, which emoji, and on which message (the bot's own replies included). Taking a reaction back is recorded too.
- **The bot decides whether a reaction deserves an answer, and learns it.** A customer's reaction reaches the judge (groups on "Auto-judge") or the Agent (private chats) like a message. Javis has no fixed rule: marking the judge's call right or wrong in its log steers the next one.
- **The bot can react to customers' messages.** The judge or the Agent may put a heart, a like and so on on the customer's message, with an answer or on its own. The bot never reacts to a reaction. Javis in chat can react too when you ask.

## [0.333.0] - 2026-10-26
### Added
- **Javis improves a skill on its own when you ask.** Press "Let Javis improve it": Javis proposes fixes from two angles, test-runs them against the current version, combines what works and picks the best on a sealed question set. The current version stays unless the new one is clearly better, and applying is still your call. The skill needs an examples file with answers (at least 13; you can ask Javis to write it in chat). Nothing to install: it uses the brain you already selected (Claude Code, Codex or an API brain).

## [0.332.0] - 2026-10-26
### Fixed
- **Viewing a PDF on a phone always has a close button.** On an iPhone the PDF frame stretched to the whole document, so scrolling through it carried the toolbar (with its close button) off the top. The PDF now scrolls in its own box, and on a phone a round X button floats in the bottom right corner, reachable however far you scroll.
- **Chatting with Claude Code no longer ends in a "(nothing came back)" bubble.** Now and then Claude ended a turn without writing a word (it thought, then stopped), so a plain question got an empty bubble. Javis now asks Claude once more in the same conversation thread and shows the answer; a turn that reported an error or a plan limit is not asked again.
### Improved
- **Facebook Messenger is back in its proper place on the Connections page.** It is no longer a stray section under the list: Messenger is now a card in the "Available connections" tab like Zalo, Connect opens its form in the same dialog as every other service, and connected Pages sit right in the "Connected" list.

## [0.331.0] - 2026-10-26
### Fixed
- **Tagging someone in a Zalo group no longer shows as code on a phone.** When the bot answered someone (say "@Tuan Fernel") in a group that also has a member with a shorter name ("Tuan"), Javis added a second tag on top of the first. Zalo on a computer still looked right, while a phone showed a chunk of `href="zm://..."` code. Each stretch of text now carries one tag, and a "Tuan" written separately elsewhere in the message is still tagged correctly.

## [0.330.0] - 2026-10-26
### Added
- **One button to pause every improvement in a brain.** It removes every skill fix, assistant procedure, routing description and bundle in use; assistants go back to the original. Different from turning self-improvement off, which keeps what you applied.
- **Improvement stays bounded and needs a real reason.** Each failure family gets at most two refinement steps in a row; the next needs new evidence or your say; three steps with no change stop it. Exports carry only the procedures you choose, secrets masked; imported packages always arrive untested.

## [0.329.0] - 2026-10-26
### Added
- **The Usage page has a new "Last 24 hours" section**, right under the three top boxes:
  - **The 5-hour window hour by hour:** whether it is rising or falling, a dashed mark at your declared cap (or the highest you ever reached), a colour change as it nears the mark, and one line saying there is room or heavy work should wait.
  - **Tokens per hour:** which hours this morning burned the most, split by Claude, ChatGPT and API.
  - **When AI works hardest over 7 days:** a less-to-more colour strip for the 24 hours of the day, with the quiet hours suggested for background work.
- **A plan usage ring next to the Effort chip**, for Claude Code signed in to Pro/Max and for ChatGPT through Codex:
  - Green with plenty left, amber from 50%, **red from 80% of either the 5-hour session or the week**, whichever is closer.
  - Click it to see the "5-hour session" and "Weekly" bars with their reset times, like Claude's plan usage panel.
  - The header names the plan in use, such as "Claude · Max" or "ChatGPT · Plus".
  - The numbers come straight from Claude Code and Codex after each chat turn; Javis never reads your sign-in token. Models on an API key show no ring.
  - **Grok Build and Antigravity** report no percentage, so their ring stays grey and turns red only when they refuse a turn for plan quota, with the reset time when one is given.
### Improved
- **The lightning bolt (Fast mode) moved to the top-right corner of the Effort popover.** With it on, light particles run along the effort bar; off, the bar is a still gradient. The Effort chip shows a small bolt while Fast mode is on.
- **The tokens-per-day chart** now spans the full width with larger, readable day numbers (it used to sit squeezed in a corner with tiny labels).
- **The "Give a star" button at the bottom left is tidier:** it is now its own full-width button under the version number, always on one line (it used to wrap onto two). With the sidebar collapsed, it shows just the star.

## [0.327.0] - 2026-10-26
### Added
- **Fair improvement trials for a whole team.** Javis snapshots the roster, roles, models and acceptance criteria of each trial; two trials that differ beyond the one thing being tested are not compared. Results go into the record only and never mark real work as done or send anything.
- **Experience moved to another assistant, team or engine is always marked "untested"** until it is tried again there.

## [0.325.0] - 2026-10-26
### Added
- **Apply a skill fix and an assistant procedure as one bundle.** Both turn on and off together: if one part breaks or is removed, the whole bundle stops and the assistant goes back to the original, never half new.

## [0.324.0] - 2026-10-26
### Added
- **An invitation to give Javis a star on GitHub**, shown at happy moments: the first time you heart an answer, when Javis just finished a job for you, at 50 or 100 chats, after a month with Javis, or right after an update. Each moment has its own greeting, with Javis's orange star as the mascot.
- **A 3-step picture guide** for people who have never used GitHub: it points at the exact Star button on a computer or a phone, and GitHub sign-in takes one tap with Gmail. The real star count comes from GitHub with the next milestone, so it stays current by itself.
- **No nagging:** closing it asks again in 3 days, "Later" in 7 days, at most 6 times; giving a star or "Don't ask again" ends it for good, on every device. To give a star any time, use the "Give a star" button under the version number or the "Support Javis" card on the Updates page.

## [0.323.0] - 2026-10-26
### Added
- **A procedure of your own for each assistant.** Write how it should work (check sources first, compare with last period, how to hand off) and choose where it applies: private chat, team, Kanban jobs or workflow steps. The assistant file, your rules, model and permissions stay as they are, and you can remove it any time.

## [0.322.0] - 2026-10-25
### Added
- **Install a plugin from a .zip file.** The Plugins page has an "Install from .zip" button: pick the file and Javis shows its name, version, tools with the permission level of each, and the files inside before anything is installed. A new plugin always arrives turned off, so you review it and switch it on yourself. A store pack zip (one with javis-pack.yaml) opens the pack install flow instead.
- **Ask Javis to make a plugin and it installs it in place**, no more downloading a file and uploading it again. Javis can also read and edit plugins you already have. A plugin Javis creates, or whose code it changes, stays off until you turn it on in the Plugins page; an edit with a syntax error is refused and the old version stays.
### Fixed
- **Pressing "Add" for a link in an assistant's, project's or chat's documents now always answers.** Pasting a link that was already in the list, or pressing with an empty box, used to clear the URL box and say nothing, so the button looked broken. Javis now says "This link is already in the list" and highlights that row, asks for a URL when the box is empty, and says "Added" when done. A link pasted without https:// (like docs.google.com/...) gets it added automatically.
### Security
- Plugin zips get the same checks as store packs: odd paths, symlinks, oversized files and compiled code (.pyc, .so) are refused. An existing plugin is only replaced when you choose to, and the app's built-in plugins cannot be overwritten.

## [0.320.0] - 2026-10-25
### Added
- **Test a skill description before changing it.** You write a new description and sample questions (should pick this skill, should pick none, should pick another skill); Javis shows how many more it routes correctly and whether any become wrong. A version that causes wrong picks is rejected.

## [0.318.0] - 2026-10-25
### Added
- **Every chat in the bot inbox has a "..." button** that acts right away without opening the chat: mark unread to come back later, pin to the top, tag, choose whether the bot replies or "I handle it", and copy the phone number or email the customer left.
- **Hide chats to keep the list tidy**, and see them again under "Hidden" in the Status filter. A new message from the customer brings the chat back, so no customer is missed. On a phone the "..." opens a large, easy-to-tap sheet at the bottom of the screen.
### Fixed
- **Photos you send show as photos in the bot inbox.** Only customers' photos used to show; a photo you (or the bot) sent read "image https://...jpg". Every photo now shows right in the bubble and opens large on click, so you can check what went out to the customer.
### Improved
- **Buttons are clearer, no longer faint.** Secondary buttons have a visible edge and bolder 16px text, easy to read in both light and dark themes. Red buttons (delete, turn off) and the "Reload" button on the new-version banner read better too.
- **Buttons next to a field now match its height and line up**, such as "Preview" next to the voice picker, the domain save button and the "..." on bot cards. Buttons at the bottom of dialogs sit together on the right.

## [0.316.0] - 2026-10-25
### Added
- **Trial by share (canary).** When applying an improved skill to an assistant you can pick 10%, 25% or 50% of its chats: each chat stays in one group, and the rest keeps the original as the control group.
- **Your Pass / Fail verdicts are the measure.** The canary panel lists the times the assistant used the skill in both groups for you to judge; emoji do not count. Two chats on the new version marked Fail pause it at once.
- **Promotion to all chats only after enough observation:** at least 7 days and 10 verdicts in the new version group, and you still click it. You can let one assistant open a 10% canary by itself when a candidate passes full qualification, and revoke that at any time.

## [0.314.0] - 2026-10-25
### Added
- **Try an improved skill with one assistant.** In Studio, open Improve on a skill, review the exact edit, then pick an assistant: the new version is used only in that assistant's own chat. The skill file is never touched, and **Revert to original** switches new work back at once.
- A trial version **pauses itself** when you edit the skill, turn it off or revoke the edit permission; it never merges edits or turns a disabled skill back on. A version a comparison judged worse cannot be applied.
- The label states the real evidence: "Manual trial, not proven better" until a full qualification passes. For now the trial only affects brains that run through an API; Claude Code, Codex, Grok and Antigravity keep the original.

## [0.313.0] - 2026-10-25
### Added
- **Coloured tags on each chat** in the bot inbox, like Pancake: create, rename, recolour and delete tags right in the chat. Tags show as coloured chips in the list (the first 2, the rest as "+N") and can be used as a filter.
- **Filter customers who left a phone number or email.** Javis picks up numbers and emails customers type in their messages (0912..., +84..., with or without spaces), older chats included. "Has phone/email" is a filter of its own, so it combines with others, such as "Needs reply" and has a phone number. The number or email shows at the top of the chat, ready to copy.
- **On phones the filters fold into one "Filters" button** next to the search box (with the number of filters on), so the chat list gets almost the whole screen. On a computer the filters keep their full text and wrap to a second line instead of being cut.
- **Customers waiting longest for a reply come first** with "Waiting longest" in the Status filter.
- **The conversation list column can be dragged** wider or narrower on a computer. Drag it all the way in to leave only initials; double-click to reset.
### Fixed
- **Someone opening Javis on another machine no longer shows "Connection lost" on every open page.** Each page load looked up the server's public IP and its domain right on the main loop; on a server with slow outbound network that froze it for 12 to 24 seconds and every other browser dropped. The lookups now run on their own, and a failed one is remembered for two minutes so the next visitor does not wait again.
- **Bot inbox: clearing a search brings the list back.** After searching and switching tabs, the search box came back empty while the list stayed filtered, with nothing to clear. The box now keeps the text that filters the list, and clearing it shows every chat again.

## [0.312.0] - 2026-10-25
### Improved
- **Connections are easier to find.** The Connected tab has a search box: type a service or account name to filter right away, built-in Claude Code sources included.
- **Built-in Claude Code and Codex sources list only the working ones.** Sources not signed in yet sit in one "N sources not signed in are hidden" line with a Show button. Names are shorter ("Meta ADS" instead of "claude.ai Meta ADS").
- The green "ChatGPT runs through Codex CLI" note at the top of the Connections page is gone. The yellow warning for an engine that cannot call tools stays.
- **Picking an agent has a search box.** In the bot form and in each workflow step, the agent field opens a clean list: the full name with a short description under it, and searching without Vietnamese accents still finds a match. On a phone the list slides up from the bottom.

## [0.311.0] - 2026-10-25
### Added
- **A Facebook Messenger card on the Connections page.** Paste the Page ID, App ID, App secret and any token from Graph API Explorer, and Javis swaps it for a Page token that never expires, registers the webhook and subscribes the Page to the app. No more pasting a user token by mistake and hitting error 100 or 210. Thanks @adiagri09-code.
- **A step-by-step checklist** after connecting: token, permissions, App secret, webhook, Page subscribed, bot on duty. Every red row shows how to fix it right below. Each Page has Check, Auto-fix and Change token buttons.
- When a Messenger bot goes quiet, ask Javis: any brain can check it with the `messenger_check` tool and fix it with `messenger_repair`.
### Fixed
- **A skill you turn off stays off.** A skill that was turned off came back in the list, and still loaded, when an old copy sat in `.claude/skills` or `.agents`. It is now off everywhere: in the skill list, when a brain loads it by name and when Javis picks a skill on its own. Javis also refuses a skill file that changes while being read, points outside the brain or is larger than 1 MB.
- **Workflows no longer let a failed verification step through.** A verifier that answered "PASS" and then reported an error still counted as a pass and the next step ran. Any error now stops the run, the same as for a main step. Thanks @hwangrin.

## [0.310.0] - 2026-10-25
### Added
- **Google Analytics (GA4) joins the connection store.** Connect with your Google account and Javis can read your website numbers: visits, traffic sources, top pages, realtime reports. Read only, nothing in Analytics is changed. Thanks @congsang1294.
### Fixed
- **Team: saving the acceptance criteria again really rechecks.** When a task was marked "does not meet the criteria" and you saved the criteria in Acceptance to check it once more, it stayed on "Rechecking the product against the new criteria" forever and no check ran. The recheck now runs right away and records a new result.

## [0.309.0] - 2026-10-25
### Added
- **What bots and assistants learn now lives in the brain.** The judge's lessons, eagerness, per-group thresholds and role profile, plus each assistant's lessons, learned presentation and own judge, are written to the brain's `Javis/learned/` folder, one file per bot and per assistant. Copy the brain to another machine or restore it from GitHub and Javis loads them back into the bot and assistant with the same name.
- Cases learned from customer messages sit in a separate `.private.json` file: it travels with the brain folder but never goes to GitHub. "Forget everything" and deleting a bot remove these files too.
### Fixed
- **Bot cards are tidy again, nothing runs out of them.** Errors, warnings and groups waiting for approval now sit in one "Status" row with counts on the card. Press View to read everything in a popup (long text wraps) and Allow or Ignore right there.
- **Zalo messages no longer show tag code on phones.** A bot sometimes sent `href="zm://Profile/...">@Name</a_mention>` along with its reply: Zalo on a computer hid it but Zalo on a phone showed it as is. Javis now removes this markup, broken pieces included, on every way a Zalo message is sent, and two names that end up side by side keep a space between them.
- **The Import old messages button is easy to find.** It used to hide inside the Zalo account chip on the bot card, where hardly anyone noticed it. The bot card's "..." menu now has an Import old messages item (about the last 2 weeks go into the Inbox).

## [0.308.0] - 2026-10-24
### Fixed
- **The code box when signing in to Claude is no longer squashed.** The send button took the whole row, leaving the code box about 24px wide. Now the box takes the row with readable 16px text, and on a phone the button moves below. After opening the link the cursor lands in the box, Enter sends, and stray spaces from pasting are removed.
### Improved
- **The Anthropic Compatible card no longer asks you to type a model name.** Enter the Base URL and API key and press Connect; Javis reads the gateway's model list so you pick one under Main model. Only a gateway that does not list its models opens a model box, with the usual Claude names ready to pick.

## [0.306.0] - 2026-10-24
### Improved
- **Installing on Windows or macOS starts Javis with the computer and opens the browser.** The dashboard opens right after install, and from then on every login starts Javis and opens the dashboard with nothing to click. Before, you had to turn this on yourself, and then Javis only ran hidden, so after starting the computer you could not see it.
- To stop it: on Windows press Turn off on the Start with the computer card (Settings) or run `javis-autostart.bat uninstall`; on macOS run `./bin/javis-autostart.sh uninstall`.
- A Windows machine that already had auto-start keeps running hidden as before; turn it off and on once to add the dashboard opening.

## [0.304.0] - 2026-10-24
### Fixed
- **A Hostinger Ubuntu 26 VPS gets HTTPS with nothing to fill in, and this time it works.** 0.302.0 picked the wrong name: the HTTPS gateway got a certificate for one link while Javis checked another, so Open stayed on the IP page with no HTTPS. The gateway now serves both `javis.srvXXXX.hstgr.cloud` and `srvXXXX.hstgr.cloud`, and Javis tries exactly those two.
### Improved
- **Settings, Domain says which step the VPS link is at:** working (with an open button), waiting for its certificate (with a reminder to open ports 80, 443 in hPanel's Firewall), or a VPS with Traefik that needs the `DOMAIN_NAME` line.

## [0.302.0] - 2026-10-24
### Fixed
- **Hostinger's Open button no longer opens localhost.** Without `DOMAIN_NAME`, Open now goes to `http://<vps-ip>:7777` and reaches Javis right away. The install file used to put `localhost` where the domain goes, so Open pointed at the clicker's own computer.
### Added
- **Open goes straight to the VPS link after install.** On a Hostinger VPS without Traefik (Ubuntu 26) there is nothing to fill in: Javis reads the VPS name, issues HTTPS for `https://javis.srvXXXX.hstgr.cloud`, and a page opened by IP moves there once it works. Like an app installed from Hostinger's Catalog.
### Improved
- **Javis suggests the Hostinger VPS's free link.** In Settings, Domain, Javis finds the VPS's `srvXXXX.hstgr.cloud` name and shows the line `DOMAIN_NAME=javis.srvXXXX.hstgr.cloud` with a copy button. Paste it into Environment and Redeploy for HTTPS and the right Open link.

## [0.300.0] - 2026-10-24
### Fixed
- **One Hostinger install link works on both Ubuntu 24 and Ubuntu 26.** A plain Ubuntu 26 image has no Traefik, so pasting the link used to give a running Javis whose domain never got HTTPS. The link now carries an HTTPS gateway (Caddy) that turns itself on when there is no Traefik and issues the certificate for `DOMAIN_NAME`; on a VPS with Traefik it stays out of the way.
### Improved
- The install docs say it plainly: Traefik only provides HTTPS, updates are done by the bundled Watchtower, so the **Update now** button works the same on every Ubuntu release.

## [0.298.0] - 2026-10-23
### Fixed
- **A voice picked on one device now applies everywhere.** The reading voice used to live only in the open browser, so picking a female voice on the laptop left the phone on its old voice however many times you saved. It is now saved in Javis, so every device and the voice notes sent through Telegram and Zalo use it.
### Improved
- **The Voice card says which voice you will hear.** Every voice says Female or Male (ChatGPT Live voices like Juniper and Cove too). The top of the card says which voice the call uses and which reads answers.
- **Two clearly separate voice fields:** Call voice and Answer reading voice. When they differ in gender, a warning offers a one-tap switch.
- **Saved shows right under the field you changed**, not at the bottom of the card.
- **A clearer agent Save button:** an orange button with an icon that says Save changes, pinned at the bottom of the form, saying "Unsaved changes" and "Saved". Ctrl+S saves too.

## [0.296.0] - 2026-10-23
### Improved
- **Generate skill proposals from tuning evidence.** Owners can run the baseline on authorized data, seal its results, and ask the model for up to two patches to review.
- **Assess meaning and dependencies separately.** Each patch has an independent assessment record; missing evidence stays unknown and owner approval remains separate.
- **Stronger experiment stop and recovery.** Retain data and active work until cleanup is verified, including abrupt host termination on Windows. Changed-candidate execution and live activation remain disabled.

## [0.295.0] - 2026-10-23
### Security
- **Node.js 2026-10-21 security fixes.** Node.js disclosed 10 vulnerabilities, the worst a Brotli flaw that allows remote code execution. The new Docker image runs the patched Node.js 22.23.4, so Docker installs only need to update Javis.
- **Javis checks this machine's Node.js.** If it runs an unpatched or end-of-life release (Node 20 and older), the News bell shows a Security item with the installed version and the upgrade command for Windows, Mac or Linux. Patched machines are not nagged.
- **Fresh installs get the patched release.** `install.sh` no longer accepts Node 20 or an old Node 22: it installs the latest Node.js 22, and warns about an unpatched Node 24 or 26 so you can upgrade it yourself.

## [0.293.0] - 2026-10-23
### Improved
- **Manage controlled skill experiments.** Freeze experiments, chosen edit authority and paired schedules; reports retain exact published results and complete trial coverage. Owners can safely stop or recover experiments with active work. Changed-candidate execution, final qualification and live activation remain disabled.

## [0.292.0] - 2026-10-23
### Added
- **Review skill body proposals.** Studio displays complete baseline text, diffs and stored trial artifacts. Owners can stage a proposal, authorize an exact region or diff, and revoke edit authority. Encrypted proposal storage and downloads preserve exact hashes and bytes. Changed-candidate execution and live activation remain disabled.

## [0.291.0] - 2026-10-23
### Added
- **Prepare reproducible agent and skill trials.** Build isolated execution, fixed cases and acceptance evidence to test changes without touching live content or actions. Live brains are not enabled automatically.

## [0.290.0] - 2026-10-22
### Added
- **A goal bar right above the chat box.** Once you set `/goal`, a bar tracks it: the goal text, a running timer, buttons to delete, pause or resume, and an arrow for details (which round, what is still missing). It shows in every chat view.
- **Several goals at once.** One goal per conversation. With two or more, the bar starts with a number; press it to drop down the list and press a row to open that conversation.
- **Typed commands are highlighted.** Type `/goal`, `/plan` or a skill name into the chat box and the command part turns orange, so you can see what Javis will read as a command.
### Improved
- **Goals pause instead of vanishing.** Pressing Stop or typing a message mid-run only pauses the goal; moving to another conversation makes it wait and it carries on when you come back; it survives a page reload on the bar.
- **A tidy, aligned / command menu.** One line per command, a shared command column so descriptions line up, smaller text, and group headings for Commands, Agents, Workflows and Skill.

## [0.289.0] - 2026-10-22
### Fixed
- **Webhooks: the AI now reads the whole event.** It used to get only the first 8,000 characters, so even a one-item POSCake order lost its order id and total, and a prompt that decides by the order's status could guess wrong. The AI now gets up to 40,000 characters, written on one line; anything longer is cut and the AI is told so.
- The event detail page shows up to 64,000 characters instead of 8,000.
### Improved
- The webhook guide uses POSCake's real field names and adds a one-webhook-for-every-source setup where the prompt decides what to do.

## [0.287.0] - 2026-10-22
### Added
- **Lay the foundation for evidence-based improvements.** Track agent and skill revisions for isolated comparisons while preserving current content. Trials and activation on live brains remain disabled.

## [0.286.0] - 2026-10-22
### Fixed
- **Choosing a model in an assistant's chat no longer changes the main chat's model.** For every assistant and Javis Core: the model chosen there is pinned to that chat only. An assistant with no model of its own follows the main model, and a new "Follow the main chat's model" row removes the pin.
- **When an assistant's pinned model runs out of plan quota, the chat runs on the main chat's model for now,** and goes back to the pinned model once the plan resets.
- **Javis Core follows the main chat's reasoning level** until you pick one for it. A level set in an assistant's chat is always saved for that assistant.

## [0.285.0] - 2026-10-22
### Improved
- **Review the actual Team result.** Opt-in teams get default acceptance criteria; confirmation binds to the saved result and its version.
- **See usage without sacrificing quality.** Request counts and known, estimated or subscription-equivalent costs are separated. A reference amount never stops work or changes its model.
- **Prepare a fair business comparison.** The paired pilot supports isolated dry runs; real business results still require real inputs and owner grading.

## [0.284.0] - 2026-10-22
### Fixed
- **Changing Javis Core's reasoning level no longer changes the main chat's.** Javis Core now has its own level like every other assistant, Medium by default. Its chats used to share the main chat's level, so changing one changed the other.
### Improved
- The reasoning level in an assistant's settings uses the same English names as the main chat: Off, Light, Medium, High, Extra, Ultra.

## [0.282.0] - 2026-10-22
### Fixed
- **A Zalo bot no longer goes "deaf" while another session of the same account runs.** After today's update, a leftover old Zalo copy kept taking the connection, so the bot only heard messages for a few seconds after each reconnect and missed tags and private messages. Javis now stops old Zalo copies on the machine, the bot card turns red, and the bell tells you when the other session is elsewhere (Zalo Web, another Javis).
- **A bot reply Zalo did not accept now shows as a send error,** instead of looking sent while the customer saw nothing. Zalo MCP 1.6.1 also sends through the new session after every reconnect.
### Added
- **The bot reads the Zalo tags of a chat** (Family, Friends, Work, Customer...), so it knows who it is talking to. Personal Zalo bots get **"Never answer chats with these Zalo tags"**: tick tags listed from Zalo or type one, and the bot stays silent in those chats.
- **Personal Zalo bots decide to send several short messages** (up to 4) when an answer has two or more points, instead of one long hard-to-read block.

## [0.281.0] - 2026-10-22
### Improved
- **Running the test suite no longer fills drive C.** Each run used to leave over 1,000 leftover folders in the Windows Temp folder, at one point piling up to 50,000 folders and about 30 GB. Each test file now gets its own temporary folder, deleted when it finishes.
- **An interrupted run doesn't leave junk for long.** Folders from a run that was stopped halfway are cleared on the next test run.

## [0.280.0] - 2026-10-22
### Improved
- **Private 1-1 chats: the bot can stay silent and alert you on a hard question.** In Auto-judge mode a private message now has a third outcome besides reply and silence: when the documents and the Agent cannot settle it, or you must decide yourself (a discount, a complaint, a refund, a booking), the bot no longer guesses. It stays silent and alerts you in the Javis bell.
- **The alert says what the customer wrote and the bot's note on why it did not answer.** The message stays in the Bot inbox for you to reply by hand. A customer firing several hard questions rings the bell once per 10 minutes; the bot log still records each one.
- **Try bot shows "The bot would stay silent and alert you in the bell"** with the bot's note, so you can test before going live. Your Agent's instructions still win: if the Agent says how to handle a kind of message, the bot does exactly that.

## [0.278.0] - 2026-10-22
### Improved
- **The Team chat now works like the main chat.** Copying a message, the code Copy button, Enter on a phone (a new line, not send), swipe to quote, quoting just the selected part and "Show more" on long messages all behave as in the main chat.
- **Pictures you send in a team open in the in-app viewer;** a missing picture shows a notice instead of a broken icon.
- **Your message appears at once,** and if the network drops you get Try again. A stuck upload now says what went wrong instead of spinning.
- **Reading older messages, the chat no longer jumps down,** and a "New messages" button brings you back; new messages no longer clear your text selection. Buttons inside answer cards now send into the team.

## [0.276.0] - 2026-10-22
### Security
- **Webhooks also mask staff account ids.** The masked event view and exported fixtures used to keep the id of whoever created, edited or sold an order, because the key was `id`. Every value under a creator, editor, seller or care block is now masked like customer data.
- The POSCake fixture in the repository was exported again and holds no account id.
### Improved
- The staging rehearsal deletes its temporary folder when every step passes (kept on a failure, or with `--keep`).

## [0.275.0] - 2026-10-22
### Fixed
- **Background work is more reliable.** Reminders fire on time in every brain, including brains with no loop. A network error right after the machine wakes is now recorded as failed and retried a few minutes later, without re-sending what already went out. When the Claude plan names its reset time (for example 1:50am), Javis schedules the retry itself. Loops remember earlier rounds, so they stop repeating a suggestion.
- **Teams work more smoothly.** Members read Excel files (every sheet, formula results, error cells) and see which PDF pages are scans, without per-command approvals. An approved command is no longer blocked again, and approval cards show the real command. Steps that must run in order do, and a job with steps left is never marked Done.
- **Projects and partners work on every channel.** A project's rules apply on the CLI and Telegram too, and stay when the conversation moves to a new session; the `javis` command gains `--project`. On Telegram, start with `@partner-name` to have that partner answer, `/agent name` hands it the whole chat, `/agent off` brings Javis back.
- **The GitHub backup no longer pushes partners' raw run logs or the text extracted from attachments.** Copies pushed before stay in the repo; once every machine is updated you can delete them on GitHub.

### Improved
- **Clearer where a slip is costly.** The Add-work form says plainly that Full may edit files, run commands and send messages without asking (still the default). The Work board box is renamed "Review the result after it runs". Disconnect on the Claude Code card asks before signing out, and a switch turns off Claude Code's daily auto-update on screen. The Usage page prices work run on DeepSeek and counts Team turns.
- **Fixes for bugs a customer reported on 0.270.0.**

## [0.274.0] - 2026-10-22
### Added
- **Webhooks become a durable event inbox.** Each event is written to disk before Javis answers "received" (202). If the machine stops, updates or crashes midway, Javis carries on when it starts again and no order is lost.
- **Strict filters and duplicate checks.** Filters respect data types (the number 1 is not the text "1"), can check each item of an order, and a duplicate key can combine several fields (shop, order id, status) with an expiry. An event that does not match is logged with the reason and uses no AI run.
- **Forward without AI:** to an HTTP address (the original body unchanged), a Google Apps Script (done only once it returns a receipt) or a plugin such as POSCake Zalo. Each target runs on its own, one can wait for another, and Retry resends only the one that failed.
- **Automatic retries** after 1, 5 and then 30 minutes, for up to 24 hours. Work that may have happened with an unclear result is held for you to decide, never resent on its own.
- **The webhook page has three parts: Configuration, Events, Health.** Two separate switches: Stop receiving (new events are refused) and Pause processing (still received and stored, just not run yet).
- **A real test send with a preview:** paste a sample, see what each action would do, then send. Test events have their own duplicate space.
- **A timeline for each event:** received, verified, filtered, dispatched, each attempt, receipt, result and notice. Search by order id and by date range.
- **Process again with the current setup**, with a preview that says which actions already succeeded, or may have acted, and could act once more. A hook changed after the preview asks for a new preview.
- **Retry all blocked:** after a fix outside the hook (plugin switched back on, key changed at the receiver), one button runs them all again.
- **Failed events keep their payload** until you retry or **Delete** them, so Retry always sends what was received.
- **Signature checks for Stripe, GitHub, Shopify and Systeme.io**, each done its own way, with an overlap period when a key changes. These senders need no Javis key: their signature is enough. Systeme.io was not tried with a real account, so it is marked unverified. POSCake has no signature check yet because there is no official documentation.
- **A rollback tool** (`server/webhook_rollback.py`): backs up the store, exports unfinished events for reconciliation and writes the webhook list back for the older build.
### Security
- API keys and signing keys are encrypted on disk, never shown in the interface and never kept in the configuration history. Back up `webhook_keys.json` together with `webhook_secrets.json`.
- Event payloads are masked by default: only ids, statuses, times, amounts, counts and product names show; every other value is hidden. Viewing or exporting the raw payload is recorded in the audit log.
- New webhooks accept the key only in a header, not as `?token=` in the address (older webhooks keep working). An address that keeps sending a wrong key is held off for a while.
- Outgoing calls always connect to the address that was checked, so a domain cannot switch to an internal address midway.
### Improved
- New limits per webhook: 300 events per minute, 10,000 waiting events. The AI allowance (30 per hour) applies to the AI part only and never blocks code-only forwarding; when it runs out, orders are still kept.
- Notifications: every run, errors only (repeated errors grouped into one), a daily digest in the time zone you pick, or off. Off still keeps system alerts such as a nearly full disk.
- On first start of this version the webhook list moves into the new store (with a backup) and older webhooks run as before.
- A domain that briefly fails to resolve is retried later instead of failing for good.
- Javis starts a little faster: the webhook platform, the push notification crypto library and uvicorn load only when needed.
### Fixed
- An Apps Script that ran but answered with an unreadable page is now "unknown", not "failed", so Retry does not write a second row.
- Saving from an old tab, or from two tabs at once, never brings a secret key back to an older value.
- Deleting a webhook cancels its waiting events, and retention removes them, so no customer data is kept forever.
- List filters (`[*]`) now treat "unknown" as unknown: a `not(any ...)` condition over an order with an item missing the field may now ignore what ran before. Check such filters with Test rules.
- When several events call one plugin at once, the one left waiting for its turn no longer spends an attempt with nothing sent.
- A quarantined event (the rules could not read it) now tells you, grouped into one message, and keeps its body for 30 days. Processing again an order that already ran as another event is refused, never sent twice. Repeated failures are grouped by kind, not one message per order.
- **A retry after an overload refusal (429) now runs.** Before, the duplicate key was kept, so the retry was reported as a duplicate and the order never ran.

## [0.272.0] - 2026-10-22
### Added
- **Paste or drag images straight into a note.** Images are compressed to WebP in the browser, saved in the brain's `images/` folder and inserted into the note; drag the image corner to resize. (Contributed by @quangndna.)
- **Lists continue by themselves in the note editor.** Enter at the end of a bullet, task or numbered item adds the next one; Tab and Shift+Tab indent. Not inside code blocks. (Contributed by @quangndna.)
- **Open today's daily note fast:** the calendar button on the note toolbar, or Ctrl+D (Cmd+D on Mac) while in the notes panel. It opens the note if it exists, creates it otherwise, never overwrites. (Contributed by @quangndna.)
### Fixed
- **Stop really stops Antigravity.** An Antigravity turn used to keep running in the background after Stop, sometimes for 15 minutes. A turn that stays silent too long now has a real deadline. (Contributed by @Aurus2207.)
- Stop now also ends the child processes an engine started, none are left behind.

## [0.270.0] - 2026-10-21
### Fixed
- **npx connections no longer break for good after their first install.** If Javis had just restarted while a connection was still downloading its package, it could be cut off halfway, leaving a half-installed copy that failed with MODULE_NOT_FOUND forever. Javis now waits for the first install, cleans up half-installed copies, and after each restart tries every connection and tells you once if any is not working. A connection still on its first install shows a yellow dot instead of red. (Contributed by @dev23072005.)
- **An agent with an old Codex model no longer changes your main model.** This covers assistant chats on the dashboard and turns sent through `/chat`: Javis fixes only that assistant's or that session's model.
### Added
- **Call one specific assistant through `/chat` and the `javis` command.** An outside app that adds `agent=<slug>` (or `javis --agent <slug>`) runs that turn with the assistant's prompt, skills and model, in its own session, and lessons are recorded as in a dashboard chat. An assistant or brain that does not exist gets a clear error instead of silently running the main model. (Contributed by @QuanAMG.)

## [0.269.0] - 2026-10-21
### Fixed
- **The Update button works again when Javis runs as a normal user.** Since 0.267.0, a machine running the Javis service as a non-root user failed every update with "Interactive authentication required" and stayed on the old version. Javis now falls back to a way that needs no admin rights: it downloads the new version while the old one keeps running, then restarts once. Machines running as root are unchanged.
- If the machine still does not allow it, the screen shows the manual update command and one command (`sudo loginctl enable-linger`) that makes the button work from then on.
- **Note:** a machine stuck on 0.267.0 or 0.268.0 needs one manual update to reach this version (`git pull --ff-only`, install the libraries, `sudo systemctl restart javis`). After that the Update button works as usual.

## [0.268.0] - 2026-10-21
### Fixed
- **SharePoint files read through Composio at Read-only.** Every SharePoint command, even listing a folder or downloading a file to read, was blocked as dangerous because the app name starts with the word SHARE. Javis now ignores the app name when it judges a command: reads run at Read-only, while upload, share and delete still need Full access.

## [0.267.0] - 2026-10-21
### Fixed
- **Teams stop asking for approval when an assistant only reads files.** In an "approval needed" team, a chained read (`cd ...; cat ...; sed -n ...; grep "a\|b" ...`) used to count as an outside action and stop the task for the owner. Each command in the chain is now checked on its own: reading, searching and printing run straight away. Writing files, deleting, running code and sending still wait for approval.
- **The Team chat no longer freezes on a phone.** A send that hit a flaky network could leave the send button locked until the app was closed. Every server call now gives up after 30 seconds and says the network dropped; press send again (it is never sent twice). Coming back to the app after more than 20 seconds reloads the open team.
- **A VPS running a self-built image is now told how to update.** Javis moved from a computer to a VPS by packing the image on the spot (a name like `javis-cwi:pc-0.206.0`) stayed on its old version whatever you pressed, because that image lives in no registry. The Updates page now says so and shows how to switch to the official image once, keeping all your data. The steps are in DEPLOY.md, Updating section.
- **Updating on a VPS no longer leaves Javis switched off.** On a systemd install, stopping the service also killed the updater halfway, so Javis stopped and never came back. The updater now moves out on its own first, then stops the service. Installs with their own name (`JAVIS_NAME`, for example `javis-shop`) now stop and start their own service.

## [0.266.0] - 2026-10-21
### Improved
- **Holding a message on a phone selects and copies text again.** The main chat drops the dimmed screen, the emoji row and the Reply / Copy card on a long press: holding a finger now brings up the phone's own selection handles and Copy button, so you copy exactly the part you need. Reply, Copy, Edit and Send again stay in the small row that appears when you tap a message, and swiping a message left still quotes it. To pick another emoji, hold the like button at the corner of the bubble.

## [0.265.0] - 2026-10-21
### Improved
- **The docs now explain how to connect an Anthropic Compatible gateway.** The Models guide gains section C1: what to get from the seller, which 3 boxes to fill, how to make it the main model, and a table for each error message. Send customers a link to that section and they can do it themselves.

## [0.263.0] - 2026-10-20
### Fixed
- **Bots no longer vanish from the Chatbot page.** A bot saved with the full path of Brain Default (created from Telegram, from chat or by an older version) now shows in the list together with its channel accounts, so you can change its token or settings right away instead of deleting and recreating it. Bots of other brains still stay out.
- Deleting an assistant that a bot still uses is now always blocked, however the assistant's brain was written.
### Added
- **The star button menu has a Team chat item** on its last row, which opens the Team page.

## [0.262.0] - 2026-10-20
### Added
- **Every brain can search and read the web.** OpenRouter, OpenAI, Anthropic API, Gemini, Groq, DeepSeek and Ollama now search the internet and read web pages and PDFs to answer about news, prices and documentation instead of guessing from memory. No key needed: DuckDuckGo by default. With a Tavily or Brave key (`TAVILY_API_KEY`, `BRAVE_API_KEY`) or your own SearXNG (`SEARXNG_URL`) Javis uses that first. Long pages are read in parts, nothing is cut off.
- **Every chat gets the full Code page toolkit.** The normal chat, assistant chats and your Telegram now also have the terminal, section edits, file search, restore points and 150 tool rounds per turn. With no pinned folder Javis works right in the brain; with one, it works in that folder.
- **Undo in every chat**: the composer's "+" menu has "Undo Javis's changes", which opens the same Undo panel as the Code page.
### Improved
- File reads, the terminal and web reads can return up to 60,000 characters at a time (normal chat used to cut at 8,000), so nothing is lost mid-way. Results from outside connections (POS, ads...) keep the old cap so chat turns do not grow heavier.
### Security
- Web reads never touch the internal network (localhost, the LAN, a cloud server's metadata address), checked again on every redirect. Page content is marked as data, not instructions, so a page that plants commands cannot steer Javis.
- Chatbots talking to customers get neither the terminal nor the web tools, even at Full access.

## [0.261.0] - 2026-10-20
### Improved
- **The Login vault is now called Cookies**, with a cookie icon, so it fits the sidebar. Buttons and text on the page say "cookies" too.
- **Upload a cookie file.** Press **Upload file** at the top of the page (or **Choose file** in the form, or drop the file on the box): Javis takes a Cookie-Editor JSON file or a `cookies.txt`, and names the entry after the file. No more opening the file to copy and paste.

## [0.260.0] - 2026-10-20
### Improved
- **Calling several members in one message makes them answer at the same time.** Before, @ three members meant waiting for each one in turn. For the old way (each reads the previous answer first), open the team's Advanced section and set "When one message calls several members" to One by one.
- **When the leader splits a job, the members work at the same time**, up to 3 per round, and the summary comes once all are done. If one member hits an error, the others' parts are kept and Retry only redoes the failed part.
- **Teams of the same brain can run tool work side by side.** Before, every step that read or wrote files in one brain waited in line. Now each working folder allows up to 3 turns at once, and a team with its own pinned folder never waits for another team. When they run together, each member is told to edit only the files of its own part.
- For the stricter old behavior set `JAVIS_TEAM_TOOL_SLOTS=1` (one writer at a time) or `JAVIS_TEAM_JOB_PARALLEL=1` (one step at a time).

## [0.257.0] - 2026-10-20
### Improved
- **One assistant can work in several teams at once.** Before, an assistant answering in one team made every other team wait, sometimes up to 30 minutes. Each team now has its own thread, so they run in parallel. Within one team an assistant still answers one message at a time.
- **More teams run jobs at once:** up from 2 to 4. Change it with `JAVIS_TEAM_PARALLEL`.
- **A brake so a subscription plan is not overloaded.** Each plan engine (Claude Code, ChatGPT, Grok, Antigravity) runs at most 3 team turns at once, each API-key engine at most 6. Turns over the limit wait, nothing is lost. Change with `JAVIS_TEAM_CLI_SLOTS` and `JAVIS_TEAM_API_SLOTS`.
- One limit remains: **Work steps with tools** of teams in the same brain still take turns, so two teams never overwrite the same file. A later release loosens this.

## [0.256.0] - 2026-10-20
### Added
- **API brains can really code on the Code page.** OpenRouter, OpenAI, Anthropic API, Gemini, Groq, DeepSeek and Ollama now do a developer's job in the folder you attach: search the code, read it in pages, change just a few lines, run commands, start a dev server. The design borrows from Hermes Agent.
- **Edit a section instead of rewriting the whole file.** Javis replaces only the part that needs changing, even when the model gets indentation or quotes slightly wrong, and shows the diff. If the edit breaks the file's syntax you are told right away. You can also search code by content or by file name.
- **A real terminal at Full access.** Commands with `|`, `&&` and `cd` work, and the folder is remembered between commands. Dev servers and long jobs run in the background; Javis reads their logs, can stop them, and reports in the chat when they finish.
- **An Undo button on the Code page.** Before the first turn that edits files, Javis saves a restore point. Undo shows which files changed and the differences, then puts them back. Files you edited yourself afterwards stay as they are. Your project's git is never touched, and folders without git work too.
### Fixed
- Before this release an API brain in a Code session could not actually read any file of the project, because the working folder was never passed in. It is now.
- A new file at the project root no longer lands in the brain folder by mistake.
- At the Plan level the command tool no longer appears.
### Improved
- A turn on the Code page can use up to 150 tool rounds (normal chat stays at 30), and with 10 left Javis is told to sum up and wrap up. Change it with `JAVIS_MAX_TOOL_ROUNDS_CODING`.
### Security
- The terminal does not carry Javis's API keys and its output has secrets masked. Commands that could wreck the whole machine (deleting system folders, formatting disks, `sudo`, shutting down) are blocked at every level. Every command is logged.

## [0.255.0] - 2026-10-20
### Improved
- **ElevenLabs can be picked even when calls run on ChatGPT Live.** The ElevenLabs choice used to show only on the Basic call path, so most machines never saw it. The Voice card now has a **Message reading voice** row: pick ElevenLabs there and Javis reads chat answers with it.
- **No more pasting a Voice ID.** Once the API key is in, the voices of your ElevenLabs account show by name, your own cloned voices first. The key, voice and model boxes sit right under the choice instead of inside Advanced.
- **ElevenLabs reads Vietnamese properly.** The old default model (Multilingual v2) has no Vietnamese and sounded foreign. The default is now Flash v2.5 (fast, has Vietnamese), with Eleven v3 (most expressive) as an option; a machine that saved the old model uses Flash v2.5 for Vietnamese sentences.
- **Voice notes sent over Telegram and Zalo use the ElevenLabs voice too** when it is chosen. If ElevenLabs fails (quota, broken key) the note is read with Edge instead of being lost. ChatGPT Live and Live over an API calls still speak with their own voices.

## [0.254.0] - 2026-10-20
### Added
- **Connect an "Anthropic Compatible" gateway.** The Models page has a new card: paste the Base URL, the API key and the model name the seller gave you. It suits Claude resellers and the "anthropic" endpoints of DeepSeek, Kimi and MiniMax. When a seller says their Anthropic endpoint is more stable than their OpenAI one, you can now use it directly.
- **Gateways without a model list still work:** type the model name in the second box (separate several with commas). Javis sends one very short test message before saving, so a wrong key or address is reported at once and nothing is saved.
- It gets the full toolkit like every other brain: MCP, reading and writing the brain, skills, agents, background work, chatbots. The label under each reply says "Anthropic Compatible" so you know what answered.

## [0.253.0] - 2026-10-20
### Security
- **Remote access no longer exposes the reminder endpoints.** Four endpoints Javis uses on the machine itself (create, edit, cancel a reminder and send a file over Telegram) skip the login. Cloudflare Tunnel, Tailscale and a proxy on a VPS also come in from the machine itself, so anyone with the tunnel address could create a reminder that runs an AI task or a script without the password. Requests through a tunnel or proxy now need the login; Javis's own calls on the machine work as before.
- If you turned on remote access before this version, check the Recurring work page for reminders you did not create.

## [0.251.0] - 2026-10-20
### Added
- **Login vault** (sidebar, Connections group): sign in in your own browser, export the cookies with Cookie-Editor and paste them. Javis reuses that session to read pages behind the sign-in (seller centers, affiliate dashboards, admin pages) and **Page watch** can watch them. Each card says whether it is still signed in and until when, with a switch to let Javis use it.
- Cookies are encrypted on the server, the AI never sees a cookie value, and customer chatbots cannot use it. Javis only reads pages; it does not click buttons or send forms. Guide in `docs/en/33-login-vault.md`.
### Improved
- **The conversation's name now sits next to the Shrink button** at the top of the Chat and Code pages, so you always know which chat you are in. Long names end in an ellipsis, and on a phone the name shrinks first so the buttons on the right stay on screen.
- **Click the name to rename it** without opening the Conversations column. A chat with no messages yet shows a dimmed "New conversation".

## [0.249.0] - 2026-10-20
### Improved
- **The Plugins page has a search box.** Type a plugin name, a tool inside it or a word from its description and the list filters at once, and Vietnamese accent marks are optional. Press Esc or the X to clear it.
- **Quick filter: All, On, Off**, each with a count, plus Errors when a plugin has failed.
- **Your own plugins come first**, then plugins from Javis Store, then the ones built into Javis. Before, your own plugins sat below all 20 built-in ones.
- **Cards are less than half as tall, with an on/off switch** on the right like the Skills page. Switching keeps your search text and your place on the page.

## [0.248.0] - 2026-10-20
### Fixed
- **Domain on Hostinger: Javis says which step is broken.** Before, when DNS was right but the domain did not open, Settings only said "SSL: via Hostinger" with a hint that DNS might be wrong. Now Javis opens the domain from the server and names the cause: Hostinger has no route yet (set DOMAIN_NAME and Redeploy), the certificate is pending, the proxy cannot reach Javis, the domain opens another site, or port 443 does not answer.
- If you edit the `Host(...)` line in the YAML instead of setting DOMAIN_NAME, Javis no longer keeps saying "Redeploy still needed" once the domain works.

## [0.246.0] - 2026-10-20
### Improved
- **The History (clock) button on the chat is gone.** It did exactly what the collapse button in the corner of the Conversations column does, so on a computer only that button remains. Applies to the Chat page and the Code page.
- **On a phone, the button that opens the conversation column is now the collapse/expand icon.** Once open, the column has its own collapse button in the corner, so you do not have to reach for the top bar.
- **Phone: tapping a conversation folds the column away** so the messages show right away. The Partners page now does the same when you pick a conversation in its History tab on the right. A computer keeps the column open since there is room.

## [0.244.0] - 2026-10-20
### Added
- **Remote access gains a Tailscale option.** If Tailscale is installed, pick Tailscale and turn it on to get a private `https://...ts.net` link: only your own devices (Tailscale, same account) can open it, nothing is on the Internet. Javis runs `tailscale serve` itself, no commands needed.
- If Tailscale first asks to switch HTTPS on for your network, Javis shows the link to click and retries once it is on. If Tailscale is missing or signed out, Javis says so and links to the download.
- Turning it off, switching to another option or losing the password removes only what Javis added, never your other Tailscale settings.

## [0.242.0] - 2026-10-20
### Added
- **Open Javis from your phone or another computer, even when it runs on a Windows or macOS machine at home.** Settings has a new **Remote access** section: turn it on and you get an HTTPS link, with no VPS, no router port and no terminal. The microphone and voice work over that link.
- **Two ways:** a **Quick link** that works right away with no account (it changes on every restart), or **Your own domain** for a fixed link like `https://javis.yourdomain.com`: paste the command Cloudflare shows into the token box and Javis picks out the token and reads back your hostname.
- Javis downloads Cloudflare's `cloudflared` tool in the right build for the machine, turns it back on after a restart or an update, and reconnects when the network drops.
- **Safety:** it only turns on once a login password is set; while it is on, login cannot be switched off; if the password is removed, the tunnel stops. The token is stored encrypted and never sent to the browser.

## [0.240.0] - 2026-10-20
### Improved
- **Copy just part of a message on a phone, like Zalo.** Hold a message as before to open the card (emoji, Reply, Copy the whole message). Lift your finger, then hold the bright message again: the phone shows its selection handles, drag them over the part you want and tap the phone's own Copy (or Translate).
- **Long messages can be selected in full.** The bright copy fits between the top of the screen and the action card; swipe inside it to scroll to the part you need. It opens at the spot you were reading.
- Tapping the bright message does not open links in it. Tapping the dim area closes the card and clears the selection. Works in the main chat and on the Teams page, on iPhone and Android.

### Fixed
- **Turning an iPhone sideways and back no longer leaves the text bigger.** Safari enlarges text in landscape on its own and sometimes does not shrink it back; the Javis interface now switches that off.

## [0.239.0] - 2026-10-20
### Added
- **Web page watching that spends no tokens.** Watch a page on a schedule: get an alert when it changes, when some text appears (for example "In stock") or when a price drops below a threshold. Each check only loads the page and compares the text, without calling AI. Watching a page used to need a loop, and every loop cycle cost an AI call.
- **Understands Vietnamese prices:** amounts with the dong sign, VND, millions written the Vietnamese way (full word or the short tr form), thousands written as 250k, as well as $ and USD.
- **No crying wolf:** times like "3 minutes ago" that tick on their own do not count as a change; a line where only the price moved is reported as "Updated"; a restart never repeats an alert. A failing page is retried less and less often, and after 5 failures in a row the watch pauses and tells you exactly once.
- **Create one by asking in chat** ("watch this page, tell me below $20") or on the **Page watch** tab of the Recurring work page. Optional AI summary on each change, off by default.
- Technical details: new module `web_watch.py` (store `web_watch.sqlite3`), tool `javis_watch` (plugin `javis-watch`, owner only, customer bots never see it), `/watch` routes, tab `dashboard/web-watch.js`. Addresses pointing into a private network are blocked at every redirect hop. Docs: `docs/en/32-page-watch.md`. The idea comes from OpenMuse's `page-diff.ts` (CopilotKit, MIT license), rewritten for Javis.

## [0.238.0] - 2026-10-20
### Fixed
- **A background job that runs again no longer sends, posts or orders twice.** Jobs run again after a temporary error, a server restart or when you press Retry, and each run used to start from scratch, including messages already sent to customers. Javis now records every outside action of a job, so whatever is already done is skipped next time.
- **If the server stops right while sending, Javis asks you instead of sending again.** The job waits under "Needs you" and names the action that may not have gone through. Answer "sent" to skip it, "not sent" to send it again exactly once.
- Ordinary chat is unchanged. Limits: Claude account connectors and shell commands do not go through the hub and are not recorded yet; Grok Build and Antigravity CLI cannot carry the job id to the hub yet.
- Technical details: new module `once_ledger.py` (record `once_ledger.sqlite3` next to `kanban.sqlite3`), hooked into the hub's `_guard` for non-read MCP calls and into `full`-level plugin tools. A Kanban job binds `job` into `turn_context` while it runs. The idea comes from OpenMuse's `outcome_unknown` handling and operation cache (CopilotKit, MIT license), rewritten for Javis.

## [0.236.0] - 2026-10-19
### Fixed
- **Pasting an image during a Live call no longer gets two overlapping spoken answers.** The image used to be read twice: once by the chat (in Vietnamese) and once more by the Live voice handing it over again (often in English). Now it is read once and only the Live voice speaks the result. The image still shows in the chat and stays after a reload.
- **The Live voice answers in the chosen language.** With the mic on auto-detect and nothing heard yet, Javis uses the reply language from Settings instead of guessing from the model.

## [0.235.0] - 2026-10-19
### Added
- **Background jobs can ask you a question and carry on with your answer.** A job missing some information used to stop under "Needs you" with nowhere to reply. Pressing Retry ran it again from scratch, and it asked the very same thing. Now the question comes back to the chat where you gave the job, Telegram and Zalo included. Answer it and the job carries on.
- **Answer wherever is handy:** the box right under the question in the web chat, the answer box on the job's card on the Work page, or just reply in chat and Javis routes it to the right job.
- **The job continues instead of starting over.** The next run reads the question, your answer and what the previous run already finished. Asking and answering does not use up an attempt. A job that asks several times keeps every round in its detail drawer.
- Technical details: questions live in the job's `metadata.qa`, a new `POST /kanban/task/answer` endpoint, and `javis_task` gains `op=answer` so every engine can pass an answer on. The idea comes from OpenMuse's `ask_user` mechanism (CopilotKit, MIT license), rewritten for Javis.

## [0.234.0] - 2026-10-19
### Fixed
- **A bot tagging someone in a Zalo group no longer shows raw code.** Now and then a group reply showed a `<a_mention href="zm://Profile/...">` snippet instead of a clean tag. That snippet is now removed before sending, and the person being answered still gets a real tag.
- **The bot no longer copies Zalo's tag code.** Messages whose tags arrive from Zalo as code are cleaned to "@Name" before the bot reads them, so it does not imitate that code.

## [0.231.0] - 2026-10-19
### Improved
- **The chat box is down to two buttons: the mic and one all-purpose button.** With an empty box it is voice chat (the sound wave); type or attach a file and it turns into send, clear the text and it turns back.
- **During a call the mic steps aside**, leaving only the red hang-up button, so nothing gets pressed by mistake.
- **A customer's photo on the Conversations page opens inside Javis** with a close button (Back works too) instead of a new tab, so you land right back on the message you were reading.

### Fixed
- **Dictating a sentence that mixes English and Vietnamese comes out right more often.** Browser speech hears one language only, so "Claude Code" became "lót code". A machine with an OpenAI API key (no Groq needed) now has the audio heard again by gpt-4o-transcribe on stop, keeping both languages.
- **The listening hint now names AI products** (ChatGPT, Claude, Gemini, OpenAI...) so they are spelled right. With no key at all, Javis tells you once how to turn this on.

## [0.230.0] - 2026-10-19
### Added
- **Dictate button in the chat box.** Press the mic, speak, and the words appear in the text box as you talk. Press the square to stop and edit before sending, the arrow to send right away, or X to cancel. Nothing is sent by itself.
- **The voice chat button now shows a sound wave.** It is still the live conversation with Javis, now sitting next to the mic so the two are easy to tell apart.
- **A level meter and a timer run while recording**, so you can see the mic is listening. Long notes no longer get cut off midway, up to 5 minutes per recording. With the Groq ear on, the text is checked again when you stop for better accuracy.

## [0.228.0] - 2026-10-19
### Fixed
- **Assistants running on an API key (Anthropic API, OpenAI API...) can create agents and workflows and set a model.** Chatting with an assistant on an API model used to end in "I can't", because it was never told where those files go or how to set a model. Every assistant now knows, on every model.
- **Assistants give the real reason when browser control is missing.** Connections tied to your Claude account (such as Composio connected on claude.ai) only work when the chat model is Claude Code. On an API key the assistant now says so and offers the two fixes: connect that source on the Javis Connections page, or switch to Claude Code.

## [0.227.0] - 2026-10-19
### Fixed
- **The bot reads long Zalo group messages in full.** It used to see only the first 300 characters of each earlier message, so the end of a long one was lost and the bot asked again for what the customer had already said (real case: the surcharge was at the end of the message). Each message now keeps up to 2000 characters and the latest ones always stay whole. A message longer than that is shortened with a marker, and the bot is told not to tell the customer their message was cut.
- **The bot no longer stays quiet when the question sits at the end of a long message.** The step that decides whether the bot should answer in a group now reads up to 1500 characters of the message instead of 400.

## [0.226.0] - 2026-10-19
### Security
- **Turning off login no longer deletes 2FA.** The "Turn off login" button used to wipe the two-factor setup too. 2FA is now kept and comes back on its own when you set a password again.
- **Turning off login needs your current password and a 2FA code** (or a recovery code). A borrowed session or a leaked API token can no longer do it.
- **A server reachable from outside (VPS, Docker, tunnel) cannot turn off login**, and the button is hidden there. Only a personal machine, with the dashboard opened on that machine, can.

## [0.225.0] - 2026-10-19
### Improved
- **Switching brains loads notes much faster.** Measured on a 2000-note brain over a VPS-like connection: first open went from 1.6 s to 0.24 s, and going back to a brain you just viewed takes 0.12 s. Javis no longer re-reads notes that did not change, remembers that across restarts, and does not download the graph again when you go back.
- **The whole app is lighter on a VPS:** lists and the main page are compressed before sending, the note graph data is about 16 times smaller and the main page 3 times smaller. Chat replies still stream word by word.

## [0.223.0] - 2026-10-19
### Added
- **Pin straight from conversation search results.** Searching in the History column (Chat page, an assistant's or Javis Core's history, the Coding page) now shows a pin button on each result, with pinned chats first. No need to clear the search and dig through the list.
- **Pin chats in the bot Inbox.** Hover a chat (on a phone the button is always shown) and press the pin to keep it at the top of the inbox, marked with a colored bar. Press again to unpin.
### Fixed
- **Push notifications stay off once you turn them off.** Before, pressing Off worked until the next time Javis opened, when it quietly turned them back on because the browser still held the notification permission. Javis now remembers you turned them off on that device and only turns them on again when you press On.

## [0.222.0] - 2026-10-19
### Added
- **Test mic and Test speaker buttons** in Settings → Voice: speak for 5 seconds and the meter shows whether the mic hears you, with a hint when it is muted or the wrong one. The speaker test plays two chimes.
- **A Morning brief template** on the recurring-work page: one click fills in a 7 a.m. reminder (greeting, today's calendar, yesterday's talk, notable news). It is only created when you press Save.
### Improved
- **Background jobs stop wasting time on a broken model.** A model that just failed rests for a while (5 minutes after a quota error, 30 after an outage, 6 hours after an access error) and the next jobs go straight to one that works.
- **Javis still finds old memories when the list is too long:** memories that no longer fit are named so Javis knows to open them.

## [0.221.0] - 2026-10-19
### Improved
- **Javis only says "opened" when the app really came up.** After opening an app it checks the app is running; if not, it says plainly that it is not sure, instead of reporting success.
- **An app that is already running is brought to the front** instead of being started twice. If Zalo sits behind other windows, "open Zalo" shows it.
- **No more opening the wrong app with a similar name.** Very short names like "wp" must match exactly, and an unclear name gets a question instead of a guess.
- Closing an app, forced or not, is also checked to make sure it really closed.

## [0.220.0] - 2026-10-19
### Improved
- **Gemini Live calls no longer go silent while Javis looks something up.** Javis answers with a short sentence at once and keeps listening; the result is read out when nobody is talking. Long jobs get an occasional progress update.
- **No more answering the TV or the person next to you** (Gemini Live). Settings → Voice → Advanced has a new **Background speech filter** (on by default) and a **Reply pace**: Fast, Medium, Relaxed.
- **The voice follows the language being read:** pick "Auto by language" and Vietnamese is read by Hoai My, English by Emma, Japanese, Chinese and Korean by a native voice. A short "OK" does not flip the voice.
- **Smoother microphone on Live calls over an API key**, even while the page is busy. Japanese and Chinese replies are read sentence by sentence so speech starts sooner, and version numbers like "0.220.0" are no longer read in pieces.

## [0.219.0] - 2026-10-19
### Added
- **Brains can be renamed now, Brain Default included, without breaking a single link.** Click the pencil next to the brain picker and type the new name. Javis changes only the display name and leaves the folder alone, so wiki links, links to files in notes and chats, bots, reminders, loops, background jobs and the GitHub backup all keep pointing to the right place.
- **The name travels with the brain:** it is stored inside the brain (`Javis/brain.json`), so the GitHub backup carries it to other machines. Leave it empty to go back to the folder name.
- **The new name shows everywhere:** the brain picker, the Work page, Settings, webhooks, Telegram (`/brain`, `/status`) and the `/brain` chat command. Typing the old folder name still selects it.

## [0.217.0] - 2026-10-18
### Fixed
- **Wiki pages no longer vanish after a learning run.** On a brain whose wiki folder is a lowercase `wiki` (every new brain), the learning run treated the whole wiki folder as "out of scope" and cleaned up what it had just touched. A page the chat had just created, to which the run only added a Contradiction section, was wiped, while the "contradiction" line stayed in the open questions. Pages the run created itself were lost too. The run now uses each brain's real wiki folder, including names like `07 - Wiki`.
- **The learning run's cleanup never deletes a file that is not in the history yet.** Such a file may be yours or the chat's, so it is left in place.
- **The contradiction line in the open questions names the real page**, not the near match the model gave.

## [0.216.0] - 2026-10-18
### Added
- **The bot inbox can search by phone number.** 0912 345 678, 84912345678 and +84 912 345 678 all find the same person.
- **A number the inbox does not know yet is looked up on Zalo:** type a full number and Javis asks the connected personal Zalo accounts whose number it is, then shows the chat with that person. The number is kept on the customer, so the next search finds it at once.
- **Someone who never wrote is reported plainly:** "This number is Lan's Zalo, no conversation yet". A number with no Zalo account, or whose owner turned off search by phone, is reported too.
- **Zalo is not asked twice:** answers are remembered (30 days when found, 1 day when not). At most 20 numbers are looked up per hour, because Zalo caps lookups per day.
- **Swipe a message to the left to quote it (phone):** like Zalo, pull a bubble to the left until the orange quote mark shows, then lift your finger, and the message lands in the "Quoting" box above the input. Works on Javis's messages and your own, in the main chat and in chats with Javis Core or a partner. A short swipe or scrolling up and down does nothing.

### Fixed
- **The phone menu no longer closes by itself and leaves the screen dim:** on iPhone the menu slid in, then vanished, leaving only the dark backdrop. The menu now has a solid background instead of a blur (Safari can stop drawing a box that is blurred and sliding at once). The dim layer always goes with the menu, so closing the menu clears it. A single tap counted as two clicks no longer closes the menu it just opened.

## [0.214.0] - 2026-10-18
### Fixed
- **Antigravity no longer blames Google when a turn runs too long:** a turn over 15 minutes is stopped by Antigravity CLI itself, and Javis used to report "Google is having a temporary problem, retried 2 times" without retrying at all. The message now says the turn ran too long, finished steps keep their results, and you can send "continue" or give the job to the background queue.
- **"Retried N times" only shows when Javis really retried.** A turn that already did part of the work is not run again (that would repeat it), and the message says so.

### Improved
- **Pages are much cleaner: explanations fold into an (i) button.** The page keeps titles, states, inputs and buttons; the why, the caveats and the step-by-step help sit behind the (i) next to the title and open on a tap. Applied across Javis: Models, Settings, Channels, Chatbots, Plugins, Learning, Work, Teams, Assistants, Usage.
- **Long descriptions on cards (plugins, workflows) show two lines**, the full text is in the (i).
- **Text in the explanation box is 16px**, easy to read on a phone.

## [0.213.0] - 2026-10-18
### Added
- **Send more while Javis is working, now on Telegram, Discord, Slack, Lark, Messenger and Zalo too:** before, the bot replied "still on the previous message, send /stop" and dropped yours. Now it is kept, nothing is lost.
- **Codex (ChatGPT plan) now reads the new message within the turn**, on the web and the channels, like Enter in the Codex app: no more waiting for the current work to finish. Turn it off with `JAVIS_CODEX_STEER=0` if needed.
- **On chat channels the bot answers with one short line** saying whether Javis reads it at the next step (Claude Code, Codex, the API-key brains) or right after the current answer (Grok, Antigravity).
- **/stop ends the current work and drops what was waiting.** Customer-facing bots keep their old way: silent, follow-up messages merged into the next turn.

## [0.211.0] - 2026-10-17
### Improved
- **The Claude Code card says one thing when the CLI is missing:** a single install box (Docker: update Javis; manual install: one command to copy) and only a Check again button. The Sign in button that could only fail is gone, and so are the version line and Update button for a program that is not there.
- **Messages are no longer squeezed into a narrow column:** errors and hints sit under the buttons at full width, and buttons keep their height. The PATH and Windows details fold under "Installed but still missing?".
- **Provider cards use 16px text**, easier to read on a phone. The card is now named "Claude Code" (Javis never uses its OAuth token), and the green shield lights only when the CLI is there.

## [0.210.0] - 2026-10-17
### Improved
- **Team cards read well on a phone:** buttons and helper text in the Department mandate and Acceptance sections are now 16px, and long lines wrap instead of being cut. Checked at 390px wide in Vietnamese and English.
- **The mandate trace now ends with the acceptance:** it goes all the way from the mandate, observation, opportunity, decision and approval to the job and its acceptance result.

### Added
- **Preparation pack for a multi-day Team pilot** (`pilot/team-multiday`, not run yet): a 7-day scenario for 3 teams, limits and stop conditions, emergency stop and rollback, metrics, a read-only trace export, an empty report template.

## [0.209.0] - 2026-10-17
### Added
- **Product acceptance for Team jobs:** set criteria right on the job (file exists, enough content, JSON keys, a passing check command, your confirmation). A job is done only when the product really passes.
- **Bounded fix rounds when it fails:** the member gets a fix step saying what failed; past the rounds the job stops for you. Every check keeps evidence (hash, size, modified time) and its history.
- **Product acceptance card** for criteria you review: Passes or Send back with a note. A file changed after the check cannot be accepted; editing a product after acceptance shows a warning.

## [0.208.0] - 2026-10-17
### Added
- **Department mandate for a Team:** set the outcome, how it is measured, granted sources (folders, failed Kanban jobs, connections, check commands), scope, daily budget and how much it may decide. Older teams stay off.
- **The team finds opportunities within its scope:** a change in a source becomes a proposal with its source, reason and benefit; it opens the job, opens it waiting for your approval or only proposes, as you choose. A missing source is reported, never made up.
- **No repeats, with limits:** the same data never opens twice, a skipped opportunity returns only when the data changes, proposals expire after 48 hours. Pause or revoke at any time.

## [0.207.0] - 2026-10-17
### Fixed
- **A Team that asks for your approval really stops:** "@Owner please approve?" is no longer taken as the result that closes the job. The job waits for your approval, frees its slot for other jobs, and nothing is done before you decide.

### Added
- **Approval request card in the Team chat:** what will be done, scope, impact, evidence and the exact calls that will run, with Approve, Ask for changes, Reject and Revoke. Editing or cancelling the job voids old cards; a retry or a second tab never acts twice.
- **Outside actions are stopped before they run:** with the default "Needs your approval", a Team's sends, posts, payments or machine commands are blocked and become an approval card; once approved only that exact call runs, once, even after a restart.
- **"The team acts without asking" switch** on the Team tab for a team you trust, which runs as before this release.

## [0.206.0] - 2026-10-17
### Added
- **Send more while Javis is working, like Claude Code and Codex:** type and send while a turn runs; the work in progress is not stopped. Before, a message typed at this point was silently ignored.
- **Claude Code and the API-key brains read the new message at their next step:** a correction applies at once, a new task is taken on too, in parallel where possible.
- **Codex, Grok and Antigravity run your message right after the current work**, since those engines run in one go. Nothing is lost.
- **A status line under the message you sent:** will read it at the next step, read, or working on it.

## [0.205.0] - 2026-10-17
### Improved
- **A partner with a new message moves to the top of the list:** you writing, the partner replying, or a background job reporting into its chat all push that card up (after Javis Core and the pinned ones).
- **An unread count on each partner card**, next to the time. Opening the chat clears it, in every open tab.
- **Mute notifications per partner:** the ⋮ button has **Mute notifications** for 1 hour, 4 hours, until 8:00 AM or until turned back on. Messages still reach the chat and the bell, just without a sound or a push.

## [0.204.0] - 2026-10-17
### Improved
- **A tidier Scheduled page:** a brain picker instead of every brain stacked up, a **Repeating job / Reminder** filter and paging at 10 jobs a page. Incidents and Log are their own tabs; Webhooks have their own page in the Work group.

### Fixed
- **Scheduled calls really ring now:** the call used to ring only when the chat receiving the reminder was the open one, so usually nothing showed. The call card now shows on whichever Javis page is open.
- **A bigger Read all button in Notifications:** lit while something is unread, dimmed once all is read, and it now reads both tabs instead of only the open one.
- **@mentions in Team messages look normal again**, no longer squeezed into a small circle with one letter per line.

## [0.203.0] - 2026-10-17
### Added
- **Javis calls you at a set time:** reminders get a **Call me** box (or say "call me at 7am and read the report"). At that time an open Javis tab rings and shows an incoming-call card with **Answer** and **Decline**.
- **Answer starts a voice call:** Javis reads the reminder or report briefly, asks if you need anything else, and you keep talking as with the mic button (ChatGPT Live when it is set up).
- **Missing it costs nothing:** after 45 seconds it is a missed call and the content stays in the chat; with no Javis tab open, Telegram gets the message like any other reminder.

## [0.202.1] - 2026-10-17
### Improved
- **Reminders that read aloud now really "call":** at the set time, if Javis is open, the voice note plays at once like a call, no press needed. When the browser blocks autoplay the player stays there to press; Telegram still receives the audio file as before.

## [0.202.0] - 2026-10-17
### Added
- **Voice notes:** ask Javis to "read it to me" and it records a short spoken message as an mp3; the chat shows a player under the answer and Telegram receives it as audio. The words are still there as text below.
- **Reminders that read aloud:** tick **Read it aloud** and the reminder or report arrives with a voice note, easy to hear while driving or cooking.
- **Keep the cache warm (optional, off by default):** on the Token usage page, switch it on and Javis keeps a Claude Code chat's one-hour prompt cache alive across a short break, so the next message does not reload the whole conversation. It stops at a usage limit or a cold cache.

## [0.201.0] - 2026-10-17
### Added
- **Charts and number tiles in the chat:** a revenue, order or ads report can carry a bar or line chart and a few key figures with their change, drawn right under the answer.
- **Quick-choice buttons:** Javis can offer up to 4 buttons such as "Approve draft A"; a press sends that text as if you typed it. Telegram and Zalo get a readable text version.
- **Javis recalls earlier chats:** start a new chat that mentions something from before and Javis looks through your other chats for a few relevant lines as context. Team chats and customer chats are never used.

## [0.200.0] - 2026-10-17
### Added
- **Share a whole team as one file:** a team's ⋯ menu has **Share team**, which downloads its partners, skills and shared instructions. No chat history, keys, models or Auto switches; text that looks like a password or API key is removed before writing.
- **Import a team:** the **Import team** button on the Teams page reads the file and shows who comes in before adding it. Partners you already have under the same name keep your version.
- **See at once what Javis just created:** a chat turn that creates, edits or removes a schedule, loop, partner, workflow or skill shows a small "Created schedule: ..." line under the answer. New items get an **Undo** button.

## [0.199.0] - 2026-10-17
### Added
- **Javis Core handles broken background runs:** when a Kanban job, loop, reminder or webhook fails, Javis Core hears first. A passing failure (a network glitch, a timeout) is run again once; something only you can fix (a sign-in, a key, a setting) gets one or two plain sentences on what to do.
- **No storm of messages:** a job that keeps failing is one incident, and a retry that fails again sends exactly one "needs you" message.
- **Background health on the Work page:** see open incidents, close them with Done, and the last 24 hours of failures grouped by cause (14 runs of the same token error show as one line).
- **Health scan from outside:** `python tools/sentinel.py` reads the data (read only) and works even while Javis is down.

## [0.198.0] - 2026-10-17
### Added
- **Webhooks: outside systems start work in Javis.** On the Work page, the **Webhooks** section creates a secret link. When a landing page form, a payment or another app calls it, Javis runs the workflow or job you chose with the event data, then reports like a reminder.
- **Safe by default:** the secret is shown once, with buttons to send a test, switch off and make a new token. A repeated delivery does not run twice, and each webhook runs at most 30 times an hour.
- **A task reminder can remember its last run:** tick **Remember the last result** and each run knows what it already reported, so it reports only what is new. Good for watching competitor prices or a metric.

### Improved
- **Repeating schedules show their next three runs** on the job card, and a schedule made from chat is read back as those three dates for you to confirm. A run that fires late because the machine was off knows it is late.

## [0.197.1] - 2026-10-17
### Fixed
- **Safari no longer loses the connection for minutes.** Safari has its own bug with the compression used on the live connection: a large message makes it cut the line, and every reconnect is cut again, while Chrome keeps working. Javis now turns that compression off, so every browser stays as stable as Chrome.
- **If it still drops, there is a trace:** each disconnect records the browser, the close code and how long it was down, and sends it to the server once back online, shown at `/health/loop`.

## [0.197.0] - 2026-10-17
### Added
- **Unread count on each team:** the Teams list shows a red count like Zalo, with the team name in bold while messages wait. Opening the team reads it, on every device.
- **@ mark when a message calls you:** a team with a message calling "@Owner" gets an @ mark next to the count, visible even when the list is folded to logos.
- **Only the leader calls you:** a member who needs your decision asks the leader, who gathers it into one question, so you are not called over and over.
- **Team notifications only when you are called:** ordinary team messages never notify; only the leader calling "@Owner" rings your bell. Press "..." on a team and pick **Mute notifications** to silence it completely, even when you are called.

## [0.196.0] - 2026-10-17
### Improved
- **Drag narrow and it tucks away:** on Graph, Chat, Partners and Teams, dragging a column divider past a set width hides that column, just like on the Partners page. The column fades first so you know it is about to hide.
- **Team list shrinks to logos:** drag the Teams list in far and only each team's logo stays; hover a logo for a detail card (name, time, last message, status), the same card as on the Partners page.
- **Resize both sides of Teams:** the team list and the right info panel can both be dragged, and the width is remembered for next time.

## [0.195.0] - 2026-10-17
### Added
- **Teams opens where you left off:** the Teams page opens the team you worked in most recently (the one you last messaged or opened, on any device), no searching.
- **Tag teams:** press "..." on a team and pick **Tag**, the same way you tag a partner. Teams on one project share the same tag.
- **Filter teams by tag:** the filter on top of the team list is the same as on the Partners page: All teams, No tag yet, then each tag with its team count.

## [0.194.1] - 2026-10-17
### Improved
- **Team message buttons sit under the bubble:** send time, Reply (quote), Copy and Pin now form one row right under the message, like the main chat, instead of a cluttered strip beside the bubble.

## [0.194.0] - 2026-10-17
### Added
- **Teams do real work:** when you assign a job in a Team, a member's **Work** and **Help** turns get the same tools as a private chat: read and write files in the brain and the team's working folder, call connections (MCP), run skills. Members do the job and return real results (files, links) instead of sending you to a private chat. Work turns on the same brain run one at a time, so nobody overwrites another member's file.

### Fixed
- **Fewer long "Lost connection to the server" stalls:** one dead tab (a phone asleep, dropped Wi-Fi) no longer freezes the running chat for every other tab; the page retries a reconnect that gets stuck, and waits longer for a busy server before calling the connection lost.
- **The culprit gets caught next time:** the server records the code that froze it and any unexpected restarts, readable at `/health/loop`.

### Improved
- **Chat stays fast and cheap:** ordinary chat replies in a Team are still text only. When a reply needs files or connections, the member suggests turning it into a job.

## [0.193.0] - 2026-10-16
### Added
- **Finished jobs stay until you clear them:** in a partner's Jobs tab and a team's Jobs tab, finished jobs have their own section; **Open** shows a short report (who did what, the result). **Done** moves a job to the **Archive**, nothing is deleted; only the Archive has **Delete** and **Delete all**.
- **Each partner's own reasoning level:** Medium by default, set in the agent editor or with the reasoning button on that partner's chat. It applies to private chat and team replies.
- **Message privately from a team:** a **Message privately** button in the agent editor, the member list and the Info tab opens the private chat with that partner.

### Improved
- **Job cards coloured by state:** red needs you, blue working, orange waiting, green finished, with a label on each card.

## [0.192.0] - 2026-10-16
### Added
- **Paste and drop in a team:** paste a picture (Ctrl+V) or drop a file into a team chat and it is attached, with a preview. A very long pasted text becomes a .txt file.
- **Team members read pictures:** a picture sent in a team is described in words by a connected brain before the team answers.
- **See who is replying:** a small strip above the input shows "Lan is replying...", "Minh is working..." with their pictures. New answers appear block by block, one member after another.
- **Clear mentions:** type **@all** to call the whole team. A member's reply quotes the message it answers; a message that needs you is labelled "Needs your answer".
- **Pins you can see:** pinned messages show in a strip on top of the chat; tap one to go to it. The whole team always follows them.

### Fixed
- **Easier to read team chat:** a member's picture sits next to their name, quotes carry the same quote mark as the main chat, and job titles in the Jobs tab are no longer squeezed into a narrow column.

## [0.191.1] - 2026-10-16
### Improved
- **Four-colour status dot on avatars:** when the partner list shrinks to avatars, a small dot shows each partner's work: red needs you (or just failed), blue working, orange waiting, green finished in the last 24 hours. Hover to read it in words.

### Fixed
- **The hover card is readable:** it has a solid background, so the chat behind no longer shows through the words.
- **Source and Status dropdowns are no longer white:** the list that opens uses the theme's colours, readable in both light and dark.

## [0.191.0] - 2026-10-16
### Added
- **Teams can share files and pin a working folder:** the **+** button of a team chat now has **Attach a file or picture** and **Pin working folder**. The whole team reads text files (.md, .txt, PDF, Word...); a pinned folder shows up as a folder tree so everyone knows what the project holds.
- **Team info panel:** tap the team picture at the top left to see the members, the working folder, and the pictures, files and links shared in the team. Add a file, paste a link or remove one right there.

### Improved
- **Shrink the partner list to avatars:** drag the list edge in far enough and it turns into a strip of avatars; hover one to see its name and role. Drag the edge back out for the full list, or double-click the edge for the default size.

### Fixed
- **Pinning a subfolder:** in the folder picker, a folder with folders inside has a **>**. Tap it to go inside, tap the name to pin that folder.
- **Tapping a notice goes to the right place:** the "Ask Javis Core" button is gone. A notice that answers a chat reopens that chat; a system notice opens in Javis Core.
- **Jobs tab:** with no jobs it says "No jobs yet" instead of "Could not load jobs". The selected tab has room around its label.

## [0.190.0] - 2026-10-16
### Improved
- **Settings like the apps you know:** a colleague's settings column keeps only picture, name, description, instructions, documents, skills and model. Lessons, Revoke, Use everywhere and the Javis Core Memory section are gone: to change or forget something, just say so in chat, for example "forget the sales channel note".
- **See what Javis just remembered:** a chat turn that saves, changes or forgets a memory shows a small "Remembered: ..." line under the answer, with **Undo**. If Javis says it remembered or forgot something while nothing changed, a correction line says so.
- **Tidier colleague cards:** the chat time is small and sits on the same row as the Auto switch in the bottom corner; the switch is back on every colleague. The Auto block in Settings is down to "Work on its own up to ... times a day" plus anything waiting on you.
- **Release news stays out of Javis Core:** cards in the bell's News tab no longer have "Ask Javis Core".

## [0.189.1] - 2026-10-16
### Fixed
- **The create-team picker no longer breaks when you pick several members:** picking a third one used to push the whole box up, hiding the title, leaving the Create button floating mid-screen and a blank area below. The box now stays put however many people you pick.

### Improved
- **The Vietnamese interface now uses the word "Team"** for teams, in the sidebar and across this feature, and calls team members colleagues rather than assistants.
- **The colleagues page uses one name throughout** in Vietnamese: its tab, create button and filters now match the page title instead of saying "assistant" or "agent".

## [0.188.0] - 2026-10-16
### Fixed
- **A chat always runs on its own brain:** open a chat of another brain (from the bell or history) and keep writing, and Javis now answers with that brain's memory and files; the chat says which brain it belongs to, with a switch button. Clicking a notice of another brain switches the dashboard to it first.
- **A quieter Javis Core:** runs that went fine stay in the notification bell; only reports that need you land in the chat. Reports sent to the Telegram of someone else sharing the bot are no longer copied into your Javis Core.
- **Turning learning off really blocks Claude Code:** when off, Claude Code cannot write anything into that brain's memory folder.
- **New memories always carry a source:** Javis records the chat and date that produced them. The "Your Telegram" field is now a picker of the allowed IDs.

## [0.187.0] - 2026-10-16
### Added
- **Ask Javis Core about a notice:** cards in the bell have an **Ask Javis Core** button. The notice goes into your own Javis Core chat with its source and time so you can follow up; the shared notice itself does not change.
- **See, edit and forget memories:** the Javis Core card has a **This brain's memory** section listing what Javis remembers and where it came from. Once forgotten, Javis does not learn it again from old chats; a switch turns off saving new memories.
- **Your profile, shared by every brain:** write once how to address you, language and level of detail; each brain's own memory still wins where they differ.
### Improved
- **News read on one device is read on every device**, and push notifications are tied to the login: logging out stops that device receiving them. There is an option to **hide the text** in push notifications.

## [0.186.0] - 2026-10-16
### Fixed
- **Reports without a chat of their own now go to the right brain's Javis Core:** background jobs, loops and reminders created on the Work page or without a chat report into the Javis Core of the brain that produced them, whatever brain you have open.
- **No more guessing on Telegram:** a report with no known recipient used to go to the FIRST Telegram ID on the list (possibly someone else sharing the bot), and a loop pausing itself went to EVERY ID. Now only your own Telegram gets them.
- **New field "Your Telegram (receives reports)"** in the Telegram settings. With a single ID Javis uses it; with several you choose, Javis does not guess.
- **No duplicates on retry:** a report sent again after a failure appears once. If the original chat was deleted the report goes to Javis Core; with neither a chat nor a brain it stays in the notification bell only.

## [0.185.0] - 2026-10-16
### Added
- **Javis Core, a system assistant built into every brain:** it is always first on the Assistants page with a **System** badge, in old and new brains alike. It is the place to receive reports, ask follow-up questions and hand out work, with everything Javis can do.
- **It cannot be deleted, renamed, unpinned or edited:** the server refuses it, not just the buttons. Choosing its model works like any chat.
- **Each brain has one default Javis Core chat:** delete or archive it and Javis makes a new empty one next time, without bringing back what you deleted.
- **One update for every brain:** the Javis Core definition ships with the app instead of being copied into each brain, so your memory and personal settings stay as they are across updates.

## [0.184.0] - 2026-10-16
### Fixed
- **Long press on a phone no longer triggers the phone's own text selection (iPhone and Android):** holding a message a little longer used to highlight the text and show the phone's Copy bar on top of the Javis menu. Now only the Javis menu appears (reactions, Reply, Copy...).
- **Copying still works:** Copy in the menu copies the whole message. Text fields can still be selected and pasted into.

## [0.183.0] - 2026-10-16
### Fixed
- **Zalo no longer silently misses a contact's reply:** every Javis restart or update used to wipe the Zalo message store, so a message that came in right then could vanish from all three ways of reading. The store is now kept (30 days) and survives restarts.
- **Javis knows when messages may be missing:** each Zalo read now says whether the connection was down during that period. If it was, Javis says it is not certain, keeps the waiting step (approval, publishing) on hold and tells you, instead of concluding the contact has not replied.
- **Messages from an outage reach the Inbox:** messages Zalo replays after a reconnect now show up in the conversation Inbox too, not only in history.

## [0.182.0] - 2026-10-16
### Fixed
- **The chat no longer slides left and right:** on a phone the reaction button at the bubble's corner stuck out past the edge, so the whole chat could be dragged sideways. It now sits inside the bubble and the chat only scrolls up and down.
- **Tapping Like works every time:** an invisible area from the previous version covered the top half of the button, so a tap on a phone, or a click near its top on a computer, did nothing.
- **Holding the reaction button at the bottom-right corner also opens the emoji row**, the same as holding the message; slide your finger to pick.

### Improved
- **Phone: the model button is back in the top bar** as before, still showing just the model name and the pin icon. Pressing it opens the provider picker as usual.

## [0.181.1] - 2026-10-16
### Improved
- **VPS install docs that are easier to follow:** the README, the quick start and the server install guide were tidied, and the translations follow.

## [0.181.0] - 2026-10-16
### Improved
- **Filter assistants with Auto on:** the tag menu on the Assistants page has a new **Auto on** entry with a count. Pick it to see only assistants running Auto; switch one off and it leaves the list, so reviewing and turning them off is quick.
- **Smaller text in assistant and team settings:** the Auto, goals and proactive pulse blocks now match the rest of the panel. The chat and other pages keep 16px text.

### Fixed
- **Answers on the Assistants page no longer hug the right edge:** answers keep the same comfortable width as the main chat instead of running up to the outline bar. The sideways scrollbar that shifted the chat is gone too.

## [0.180.0] - 2026-10-16
### Improved
- **A tidy model button, like the Claude app:** it shows the model name only (for example "Opus 4.8", "GPT-5 mini"), without the provider. Pressing it still opens the provider and model picker as before; hover it to see the provider. A session with its own pinned model shows a small pin icon on the button; pinning works as before.
- **Phone: the model button sits right under the message box**, next to the thinking-level button, instead of in the top bar. Pick a model where you type.
- **Copy no longer slides away (computer):** while Javis is answering, the chat stops following the answer while your mouse is on a message's buttons or moving over a message. Move the mouse away and it catches up to the bottom.

## [0.179.0] - 2026-10-16
### Improved
- **Long press on a phone now works (Zalo style):** hold a message about half a second, the screen dims, that message stays bright, 6 emoji pop up above your finger and a card with Reply, Copy, Edit, Send again sits at the bottom. Main chat and the Team page alike.
- **Slide your finger to pick an emoji (Facebook style):** without lifting, slide across the row; the one under your finger grows and shows its name, lift to pick it. Lift elsewhere and the card stays open.
- **Copy in the card shows "Copied"** and copies the whole message, no text selection needed.
- **On a computer the emoji row no longer vanishes too fast:** a wider hover area and a half-second wait before it hides, so moving the mouse sideways across the emoji is easy.

## [0.178.0] - 2026-10-16
### Added
- **Use your own picture for an assistant:** when editing an assistant, an **Upload a picture** button sits under the preview. The picture is cropped square and shrunk before upload, then shows everywhere the assistant appears: the list, the chat and teams. Press **Use the Javis character** to go back.
- **A picture of your own for a team:** the Team picture field in team settings has the same Upload button. By default a team still shows the collage of its members' faces.
- PNG, JPG, WEBP and GIF pictures up to 2MB are accepted.

### Fixed
- **Selecting your own message is no longer blocked by the outline:** the outline bar on the right of the chat used to cover the end of your messages, so reaching the end of a line popped its list open. The bar now sits in the margin, clear of the text, and opens only when you rest the mouse on it for a moment.

## [0.177.0] - 2026-10-16
### Improved
- **Zalo-style reactions in the main chat:** a 👍 button sits on the bottom-right corner of each answer bubble; one press likes, a second press removes it. Hovering it shows 6 emoji; on a phone, long press the answer.
- **The reasons and feedback panel is gone** (On point, Wrong facts, Speak or stay silent, the comment box, the "Received" label) in the main chat and on the Assistants page. To correct an answer, just reply or quote it.

## [0.176.0] - 2026-10-16
### Improved
- **Team chat that reads like a real chat app:** bold text, lists and colours look exactly like the main chat. The "Teams" title bar is gone to give the chat more room, and the settings panel uses smaller text.
- **Reply to any message:** hover a message and press Reply (on a phone, swipe it to the left). Replying to an assistant's message goes straight to that assistant, so feedback is just a chat reply, no reasons to pick.
- **Zalo-style reactions:** the latest assistant message always shows a Like button, hovering it opens 6 emoji (long press on a phone). The reasons panel and comment box are gone.
- **Cleaner composer:** a **+** button holds Assign job, Mention an assistant and Search; a new **mic button** turns speech into text. Each team has a ⋯ menu to Pin, Rename or Delete; click the team name to rename it; click an assistant's picture to open its settings.

## [0.175.0] - 2026-10-16
### Fixed
- **Connecting Higgsfield (and other MCP servers that sign in through Clerk) no longer fails with invalid_grant:** Javis asks only for the permissions the MCP server needs. If the provider refuses one, Javis drops it and reopens the sign-in page; other sign-in errors now show their real name.

### Improved
- **Tidier assistant cards:** each card shows name, time and role. A third line appears only when something is going on, "Needs you 1" or "Working 2" in words, instead of a hand icon that looked like a pin. Auto shows as a small label only while it is on (turn it on from the three-dot menu or the Settings tab). Tags are no longer drawn on the card (filter at the top of the column, hover a card to see them).
- **Assistants waiting on you move to the top,** under "Waiting on you", ahead of pinned and the rest.
- **The goal card folds itself once you press "That's right":** just the short understanding, status and next run; press Show details for everything. The Jobs tab is tidier: two-line titles, one row of buttons, "Waiting on you" in plain words.
- **Less to read in the Settings tab:** each section keeps only its title, numbers and pickers. Explanations sit behind a small **i** button next to the title and appear only when pressed.

## [0.174.0] - 2026-10-16
### Added
- **Import old personal Zalo messages into the Inbox:** right after signing Zalo in to Javis, press **Import old messages** (on the Zalo account card, or on the Zalo chip of a bot card). Javis takes about the last 2 weeks Zalo lets it reload, up to 5,000 messages.
- **Safe to run:** only chats with no message in the Inbox yet are filled, the bot does not answer these messages and they are not counted as unread. Pressing again never duplicates anything.

## [0.173.1] - 2026-10-16
### Improved
- **Clearer /goal:** every time Javis nudges itself to keep going you see a line you can expand (round n/5) with a Stop goal button, and it survives a page reload.
- Javis stops at once when it lacks a permission, a tool or data, says why and how to unblock it, instead of nudging itself again and again. At most 5 rounds.

## [0.173.0] - 2026-10-16
### Added
- **Javis creates and manages team chats from the chat box.** Ask for "a test team of three assistants" and Javis creates any missing assistant, sets up the team and picks the leader; renaming, adding or removing members, archiving or deleting a team works the same way.
- Each assistant created this way can run its own model, so a mixed-model test team takes one request.
- An archived team can now be deleted for good. If the team you have open is deleted, the Teams page closes it and tells you.

## [0.172.0] - 2026-10-16
### Added
- **Personal Zalo: set how many minutes the bot steps aside after you type by hand** (0 means never). The clock starts at your last hand-typed message, so in private chats the bot answers for you sooner than before. Once a number is set, a direct tag in a group is still answered right away.
- **Per-chat exceptions:** one trusted person (a family member, say) gets their own permission level and wait, without raising the bot that answers strangers. Accept Zalo friend requests automatically (off by default) and hand the introduction to the bot. Plugins can add one line of context to each bot turn.
### Fixes
- **Personal Zalo understands customers better:** a photo sent without text in a private chat reaches the bot and stays attached for 10 minutes. If the customer keeps typing while the bot composes, the stale reply is dropped and one answer covers everything. The role instructions you write always win over Javis's default. The bot no longer quotes old backups or agent and workflow files as documents.
- **Small fixes:** a reminder answering `[SILENT]` sends nothing. What you write under the self-learning history heading is no longer wiped. A `---` inside a sentence no longer turns a 16-step workflow into 14.

## [0.171.4] - 2026-10-16
### Fixed
- **Calling an assistant by name in a team, without @, is now noticed.** An assistant named Minh never noticed its own name before, because without accents the name matched a common Vietnamese word and was ignored. Javis now compares names with their accents, so an everyday word that only looks like the name is still not a call.

## [0.171.3] - 2026-10-16
### Fixed
- **Team chat no longer shows made-up command names.** When an assistant's reply contains a command Javis does not support, the team now notes "the reply had an unsupported Javis command, dropped" instead of printing the raw code in the bubble.

## [0.171.2] - 2026-10-16
### Fixes
- **A dropped connection no longer kills the whole turn:** when the connection to the model provider is cut (errors like `ReadError ... WinError 1236` on Windows), Javis resends up to 3 times, even in the middle of a turn that uses tools. If it still fails, the message names the usual causes (network, VPN, antivirus) instead of just pasting the error chain.
- **Long Zalo replies are split into several messages:** a long reply on personal Zalo is cut at the end of a paragraph or sentence and sent in order, instead of Zalo refusing it and the customer getting nothing. In groups, the person being answered is tagged only in the first message.
### Improved
- **Bot alerts go to the notification bell only:** the Telegram message to an "on-duty person" is gone (its field had long been hidden from the form). A customer asking for a human, or the bot getting stuck twice in a row, now lands in the Javis bell with the customer's name. Technical failures still ring the bell as before.

## [0.171.0] - 2026-10-15
### Added
- **Quote to ask a follow-up:** every chat message has a Quote button. It puts that passage above the input box so you just type the next question, no retyping. Select part of a message first to quote only that part.
- **Share a conversation by link:** the Share button next to the paperclip at the top of the chat makes a link anyone can read without signing in, and copies it for you. Readers see only the questions and answers, never attachments, tools or hidden notes.
- **The bot inbox shows the photos and files customers send:** photos appear right in the chat (click for full size) and files become a card with a Download button, instead of a long link or a server path. Works for personal Zalo and the Telegram, Zalo Bot, Slack, WhatsApp, Messenger, Discord and Lark bot channels.
- **The link is a snapshot up to when you shared:** later messages do not show up on their own. Press "Update to the latest message" to include them; the link stays the same. Conversation links live on the Share links page next to file links, and can be renamed or revoked the same way.

## [0.170.0] - 2026-10-15
### Improved
- **Teams with thousands of messages still remember what matters:** every assistant turn still sees pinned decisions, the original request and status of open jobs, who contributed to the latest result, and your feedback still waiting for review, however far back they are in the history.
- **Long teams do not slow each turn:** each of those items is read once with a limit, so a 5,000 message team costs as much to read as a team with a few dozen.

## [0.169.0] - 2026-10-15
### Added
- **Assistants pace themselves:** an assistant with Auto on reviews its own work on a rhythm from 15 minutes to 1 month. Praise and used results make it faster (up to 1 hour by default, only you can raise it); little demand makes it slower until it sleeps; a direct call wakes it at once. Assigned jobs, deadlines and goals are never slowed down.
- **Assistants judge when to speak:** when nobody calls them, each assistant weighs speaking, waiting or staying quiet; at most one volunteers per message. @ calls and assigned jobs are always answered. You can correct each decision ("Should have spoken", "Should stay quiet") and the assistant learns for that team only.
- **Learning from feedback and teammates:** an assistant reviews the reactions you leave and keeps its approach, asks back, sends a revision or records a lesson. Lessons are scoped to a team or a private chat and never leak elsewhere; teammates can give each other feedback. Revoke a lesson right on the assistant card.
- **Pulse panel on assistant cards and team member rows:** state per place, last and next review, why the pace changed, speak/wait/quiet decisions, lessons, work proposals (accept or reject) and autonomous turns per day.

## [0.168.0] - 2026-10-15
### Added
- **React to replies in private chat:** the same six emoji as team chat, on the Chat and Partners pages, available as soon as a reply is saved, kept after a reload and shown in other tabs. Goal reports use the same six emoji instead of the Helpful / Not quite row.
- **Clearer feedback:** besides reasons, pick "Should have spoken" or "Should stay quiet (interrupted)" and add an optional comment. A status such as Received, Waiting for review or Adjusted shows under the reaction; in teams you also see the coordinator's and members' reactions.
- **Assistants with Auto on get your feedback for review:** many taps fold into one review; with Auto off it is only stored, and turning it back on does not replay old feedback.
### Fixed
- **The server's shared turn ceiling now covers team turns:** when it is reached, a team turn stops before calling a model and says why.

## [0.167.0] - 2026-10-15
### Fixed
- **Taking back the right to decide alone covers a turn already running:** if you take it back, give it again or give it for the first time, the admin commands of the coordinator's unfinished turn are dropped with a note; only the next turn uses the new permission.
- **Long jobs are not cut in on:** an assistant working on a long step keeps its slot until done. A turn that loses its slot midway only shows its result for you to read and changes nothing in the team.
- When the coordinator turns Auto back on for an assistant the team manages, its goals resume right away; limit fields reject invalid numbers instead of returning a server error.
### Improved
- **Limits table under the team's Advanced section:** every limit, grouped by what you can change, what the coordinator can change, what the server fixes and what the provider decides. Replies, steps and nested help can be set to **Unlimited**.

## [0.166.4] - 2026-10-15
### Fixed
- **Saving a setting can no longer wipe the admin account, models and admin channels.** If `settings.json` was locked for a split second while Javis read it (common on Windows when antivirus scans a freshly written file), Javis took it for a fresh install, showed the setup wizard again, and the next save (saving the Lark channel, for example) wrote an empty setup over the real one. Javis now retries the read until it works, and never writes an empty setup over a machine that is already set up.

## [0.166.3] - 2026-10-15
### Fixed
- **The bot no longer sends customers the "please wait a moment while I check" line when something technical breaks** (out of tokens, plan limit reached, model error). The customer receives nothing at all, on personal Zalo, Zalo OA, Telegram and WhatsApp.
- **The owner hears about it in the Javis notification bell:** which bot failed, which customer wrote without an answer, and the error. One notice per failure streak; the next one comes only after the bot has worked again. The on-duty person (if set) is still alerted as before.

## [0.166.2] - 2026-10-15
### Fixed
- **Creating images on the ChatGPT plan no longer gets stuck on "The 'gpt-5.5' model is not supported".** When your plan lacks that model, Javis switches to another model from your own account's ChatGPT model list and makes the image, with nothing to configure.
- Next time Javis goes straight to the model that worked, so no extra failed round. Letting ChatGPT look at images for you is fixed the same way.

## [0.165.1] - 2026-10-15
### Fixed
- **Files and links in a Project (and in each conversation) stay newest first** even when two were added in the same instant. Before, two items with the same timestamp could swap places at random between visits.

## [0.164.1] - 2026-10-15
### Fixed
- **Conversations and projects created in the same instant now keep their order**, newest on top. On a fast machine two of them written in the same tick could swap places at random in the sidebar.

## [0.164.0] - 2026-10-15
### Added
- **The Fast mode bolt now really switches each brain:** Claude Code and the Anthropic API (Opus 5.5, Opus 5, Opus 4.8), ChatGPT through Codex, the OpenAI API, OpenRouter and Gemini. Brains without Fast mode (Grok, Antigravity, Groq, DeepSeek, Ollama) keep a dimmed bolt.
- **Bolt off means normal speed:** for Codex, Javis forces the normal tier even when the model or the Codex config defaults to Fast. Background runs (loops, reminders, Kanban, workflows, teams) and customer chatbots always run at normal speed, even if you once turned on `/fast` in Claude Code.
- **When a provider refuses Fast mode** (account not eligible, limit reached), Javis resends at normal speed and the turn does not fail; hover the bolt to see why (e.g. usage credits need turning on).

## [0.162.0] - 2026-10-15
### Security
- **Plugins you install load by default**, no environment variable needed. Each plugin still runs only after you click **Enable** on its card (a plugin Javis creates from chat always starts disabled), and the permission level still decides every tool call.
- To block user plugins on a machine altogether (a shared server, bots for strangers), set `JAVIS_ENABLE_USER_PLUGINS=false` and restart.

## [0.160.0] - 2026-10-15
### Improved
- **The Effort chip reads the real level of Antigravity models** that carry it in their name (e.g. `-high`), on the chip and in the slider popover.
- **The slider popover stays on screen** on narrow phones, the orange particle effect is lighter (nothing is re-measured every frame), and an interrupted swipe no longer makes the slider jump.
- **Ctrl+U opens the file picker only when a usable chat box is there**, not on other pages or while the chat box is locked.
- **The connections-to-fix count in the + menu** is refreshed each time the menu opens.
- **Leaving the Partners page mid-turn** no longer re-enables the Send button by mistake.

## [0.159.0] - 2026-10-15
### Improved
- **Sturdier folder pinning:** switching brain no longer binds a pending pin in the new brain; a folder inside the brain picked with the browser is no longer labelled "outside the brain"; the folder search returns folders only, so files cannot crowd them out.
- **The folder chip shows "+N"** when the conversation still has extra folders bound from before, with their names on hover. Unpinning removes a folder nobody else uses from the registry (nothing on disk is touched).
- **The pin panel shows the pinned folder and the Unpin button as separate rows.**
- **The Coding page shows errors in their own slot**, so a chip redraw no longer wipes them; leftovers of the old folder picker are cleaned up.
- **If the connection drops while the first message waits for the folder pin**, the text goes back to the input with a notice instead of being lost.

## [0.158.0] - 2026-10-15
### Improved
- **Pin a working folder straight from the chat box.** The **+** menu has **Pin working folder**: pick a folder in the brain (with search) or browse to another one. Once pinned, a 📁 chip with the folder name sits next to the bolt and that conversation works right inside the folder, handy for code projects. The pin is per conversation.
- **Adding a folder no longer uploads its files** as attachments: a folder is a place to work in.
- **The Coding page uses the same folder chip** instead of its own folder button; the branch, worktree, restore point and permission chips stay.
- **A tidier assistant Work tab:** the two sideways-scrolling chip rows are now two dropdowns, **Source** and **Status** (with counts and an amber dot when something needs you), and the text is smaller to fit the narrow column.

## [0.153.0] - 2026-10-15
### Improved
- **The chat composer is redesigned in the style of Claude:** one rounded card holding attachments, the text box and a single button row underneath (the **+** button, model chip, Effort chip, Fast mode bolt, a small mic and a round send button).
- **The + button opens a menu:** attach a file or photo (Ctrl+U), attach a whole folder (skips hidden files, .git and node_modules, up to 50 files), pick a file already in the brain, commands and skills "/", **Connections** with the health of each, and **Assistants and workflows** for a quick call.
- **Effort is now its own chip** next to the model chip, opening a six-stop slider Off, Light, Medium, High, Extra, Ultra with an orange particle effect.
- **Fast mode bolt:** click to turn it on (an animated orange wave), click again to turn it off; hover for a cost note for the selected brain. This release stores the choice; wiring it into each engine comes next.

## [0.151.0] - 2026-10-15
### Improved
- **Resizable panels:** on the graph page (folder column and chat panel) and the Chat page (conversation list), hover the edge and drag; double-click to reset. The width is remembered.
- **The Chatbot inbox shows each conversation's message count** (grey pill, e.g. "12 msgs"), next to the red unread count.

## [0.147.0] - 2026-10-14
### Improved
- **Background jobs now take one tidy line above the chat box.** The old "running in the background" block took three lines with a button and a row of chips, and cut job names off mid-word. Now it is one small pill: a green dot, the most relevant job (the one you just assigned in this chat first) and "+2" when more are running.
- **Click the pill for the details:** each job with its status, how long it has been running, which ones came from this chat, and a button to open the Tasks page. Click outside or press Esc to close it.
- Jobs that were assigned but will not run on their own (orchestration off) still show in amber and say so on the pill, with how to turn it on in the details.

## [0.146.0] - 2026-10-14
### Fixed
- **Team chat is no longer silent.** Assistants answer with their own model, or the main model when they have none, ChatGPT (Codex) included. Each message shows who is waiting, answering or could not answer, with the reason and a fix (**Try again**, change the model, pick a coordinator); it survives a dropped connection or a reload.
### Added
- **Create a team and add members like on a messaging app:** accent-free search, tag filters, a ready-made team picture, members already in the team marked "Already in the team", the coordinator picked right on the chosen people; the team reads "You + N assistants". Typing @ works with the keyboard, each person called shows as its own chip, and two assistants with the same name still get the right one.
- **Jobs tab on the Partners page** (replacing the Folder tab): every job of one assistant from teams, private chat and Auto, filtered by source, with the next step. **Assign a job** takes done criteria, lets you choose where the result goes and shows a review before creating; you can also assign a **verification** job to another assistant.
### Improved
- **Tidier Partners page:** Resonance is now called **Auto**, with its switch on the tag row and in the three-dot menu; cards show the time of the last message; the right panel starts hidden so text gets wider, and both columns can be resized by dragging their edge. Fixed reviewers are gone: old goals waiting for review are paused for you to check, never counted as passed.

## [0.145.0] - 2026-10-14
### Fixed
- **A finished background job is no longer blocked just for mentioning [[NEEDS_INPUT]].** Any mention anywhere in the result used to count, even in a sentence like "no need to write [[NEEDS_INPUT]]", so a job that met its completion criteria still waited for you. Now a job only waits when the worker starts a line with the marker, as it is told to. The block reason on the bell is taken from such a line too.

## [0.141.0] - 2026-10-14
### Improved
- **Zalo bots can see the photo in a quoted message.** Quote (reply to) a photo and tag the bot with "look at this" and the bot sees that photo. Before, the bot got only the text and said it could not see the photo, so you had to send the photo again and tag within 3 minutes.
- Works in groups and private chats, and when you press "Reply for me" in the inbox. The photo must be one Javis read when it was sent, that is, sent after the Zalo account was connected.

## [0.140.0] - 2026-10-14
### Added
- **Teams page: several assistants in one chat**, like a group on a messaging app. Write to the team and the lead answers; type @ to ask one person. Turn on **Assign job** and the lead splits the work across the team, with progress and results right in the chat.
- **Team jobs have a queue** with Prioritize, Edit request and Cancel. A blocked job comes with one button that resolves it, such as **Allow more turns** or **Try again**. You choose how much the lead decides alone: Ask me first, Act then tell me, or Run the whole team.
- **React and leave feedback** on answers so assistants adjust on the next turn. **Search old messages** in a team without typing accents. A team's picture is built from its assistants' real avatars, and you can **pin a team** to the top of the list (press and hold on a phone).
### Improved
- **Turn Resonance on or off right from the assistant list** on the Partners page. The switch only changes once the server confirms.

## [0.139.0] - 2026-10-14
### Fixed
- **Sending Excel, PDF and Word files on Zalo no longer hangs.** Javis used to wait up to 2 minutes on such a file, then fail without delivering it (images went fine). Files now go through the Zalo connection that serves the inbox, so they reach the recipient.
- **If Zalo does not confirm within a minute, Javis says so clearly and sends nothing**, so retrying is safe. No more waiting without knowing whether the file went.
- After updating, **update the "Zalo extras" pack to 1.2.0** from the Store. Javis moves the Zalo connection to javis-zalo 1.4.0 on its own (no new QR scan).
- Thanks to @thanhtmfyu-lang for the contribution.

## [0.137.0] - 2026-10-14
### Fixed
- **Antigravity CLI updates itself every day, so new models (such as Gemini 4 Argon) show up in Javis on their own.** The Antigravity model list comes straight from `agy`, and `agy` was never updated: the Docker build installed it once and left it there. Javis now runs `agy update` daily, Docker included. If `agy` is up to date and a model is still missing, your Google account has not been granted that model.
- **The bot no longer says it is having technical trouble and asks the customer to write again later** when a reply fails. That line told customers they were talking to a machine and made them do the work. The bot now asks them to wait a moment while it checks. The person on duty is still told about the real error, as before.

## [0.136.0] - 2026-10-14
### Improved
- **The personal Zalo bot answers when you have not replied within 10 minutes.** Before, once you typed into a chat yourself, customer messages that came after were dropped and nobody answered. Javis now holds them; if you do not answer within 10 minutes the bot answers them all once, in private chats only.
- **A customer who sends only a file or a photo without text also gets a fitting reply**: the bot is told what arrived (file name, photo), and a bot with Can write opens the file too. If you answer on the phone or from the Inbox, the bot stays out.
- Thanks to @thanhtmfyu-lang for the contribution.

## [0.135.0] - 2026-10-14
### Fixed
- **The Tools page now shows the Browser (Chromium) as Ready when it was installed by a recent Playwright.** Since Playwright 1.57 the headless browser's executable is called `chrome-headless-shell`. Javis did not know that name, so it kept saying "There is a browser folder but no executable, the download broke midway" on a complete, working install, however many times it was removed and downloaded again. Javis now recognises both the new and the old names. No new download is needed: after updating, the Tools page shows Ready.

## [0.134.0] - 2026-10-14
### Added
- **Bots answer your Facebook Page inbox (Messenger).** Add a Messenger channel on the Chatbot page; attach it to an existing bot and that bot answers on Zalo and Messenger with the same Agent. Customer messages land in the inbox like on every other channel.
- **The add-channel form shows the webhook address and verify token** to paste into the Meta app. When the bot is switched on, Javis subscribes the Page to the webhook by itself. If the token lacks the permission for that, the bot still runs and reminds you to subscribe the Page once by hand.
- **A wrong App secret is refused when you save**, instead of a bot that looks healthy but never hears a message.
- **Meta errors read as words:** more than 24 hours since the customer last wrote, app not yet approved to message the public, expired token. Step-by-step guide in docs/en/31-messenger.md.
- Thanks to @thanhtmfyu-lang for the contribution.

## [0.133.0] - 2026-10-14
### Added
- **The personal Zalo bot reads files customers send.** When a customer sends a file (Excel, PDF, CSV...) in a private chat, or sends a file and then asks "can you check this", the bot saves it to `inbox/khach` in its brain and answers with the file in hand. Text files (txt, md, csv, json...) are read directly; other formats are reported as not read, never guessed.
- Only bots with **Can write** or higher download files. A read-only bot still answers the text and knows a file was sent.
- No download for strangers, chats under human takeover, or files dropped into a group without anyone calling the bot. Files over 20 MB or with an expired link are reported as unreadable.
- Thanks to @tuanlong1989florist for the contribution.

## [0.131.0] - 2026-10-14
### Added
- **An operator theme.** Put a `theme.css` file in the `branding` folder of Javis's data (next to the logo) and the dashboard takes your brand colours and fonts, kept across every update. Delete the file to get the original look back. See the Branding and domain guide.
- Thanks to @hodaclong for the contribution.

## [0.130.0] - 2026-10-14
### Added
- **Chatbots have active hours.** In the Edit bot form on the Chatbot page, fill in **Active hours** From and Until, e.g. 08:00 to 02:00 (past midnight is fine). Leave both empty and the bot answers all day as before.
- **Outside active hours the bot stays fully silent** and sends nothing. Messages for the bot still land in the **inbox** so whoever is on duty reads them in the morning. Times follow the timezone in Settings.
- The bot card shows its active hours, and **Try bot** outside them says so plainly. Replying by hand from the inbox works at any hour.
- Thanks to @thanhtmfyu-lang for the contribution.

## [0.128.0] - 2026-10-14
### Improved
- **The personal Zalo bot waits until the customer has finished typing.** When a customer splits one thought over several messages, the bot waits for 5 seconds of quiet and answers once, covering everything, instead of replying piece by piece like a machine.
- **Sending a photo and then "can you check this"** in a private chat now reaches the bot as one question with the photo.
- If you type into the chat yourself while it waits, or turn the bot off, nothing is sent. Zalo groups work as before.
- To keep the wait short, an account that just had a private customer message is read every 2 seconds (instead of 20) for one minute. This only touches the buffer on the machine, with no extra calls to Zalo.
- Thanks to @thanhtmfyu-lang for the contribution.

## [0.127.0] - 2026-10-14
### Fixed
- **Bots on the ChatGPT plan no longer drop tool calls.** ChatGPT sometimes streams a tool call piece by piece and leaves the final summary empty, so the bot skipped the call and answered with half the work. The bot now collects them all, never runs one twice, and retries a stream that was cut off instead of acting on half of it.
- Thanks to @tuanlong1989florist for the contribution.

## [0.125.0] - 2026-10-14
### Fixed
- **Background jobs on ChatGPT (Codex) no longer report a fake success when tools are missing.** Reminders, loops and Kanban jobs on Codex now wait for Javis's MCP Hub to come up. If it does not, the job fails with a clear reason instead of running without tools and still being recorded as done.
- Thanks to @dev23072005 for the contribution.

## [0.123.0] - 2026-10-14
### Fixed
- **The bot really tags everyone it names in a Zalo group.** Before, only the person the bot was answering got a tag; an extra "@Anna" or "@Ben" in its message was plain text and Zalo notified no one. Now each "@Name" that matches someone who has written in the group becomes a real tag, ignoring case and accents.
- **A line you type in the inbox with "@Name" tags for real too.** People who have never written in the group cannot be tagged yet; their name shows as plain text.

## [0.122.0] - 2026-10-14
### Security
- **The open-file tool no longer runs programs.** Opening a file on the machine running Javis now refuses runnable files (scripts, programs, shortcuts). Opening an app by name works as before.
- **The login session file is readable by the owner only**, like the secret key and the hub token.

## [0.119.0] - 2026-10-14
### Fixed
- **Tools no longer land on the wrong brain when a session stores a short brain name.** Some chat sessions stored the brain as "brain" (the default brain) instead of a full path, so tools through the MCP Hub could not tell which brain to use, or could end up in a folder that is not a brain. They now resolve to the right brain. Thanks to @dev23072005 for the report.

## [0.118.0] - 2026-10-14
### Security
- **Tighter checks on live connections to Javis.** Every real-time connection (chat, terminal, voice, graph) now passes the same origin checks as write actions, including on machines with no password set. Your dashboard, Telegram and command-line tools are not affected. Updating soon is recommended.

## [0.117.0] - 2026-10-14
### Security
- **Background jobs on ChatGPT (Codex) keep their permission level.** A reminder, loop or Kanban job set to Read-only or Draft that ran on Codex could still call tools at Full access. It now runs at the level it was given, like the other engines.

## [0.114.0] - 2026-10-14
### Fixed
- **The Zalo bot no longer goes silent after Javis restarts.** A Javis that stopped uncleanly (a crash, a hard stop during an update) used to leave the old Zalo process running, so the account had two listening sessions. Zalo delivers to only one of them, the bot read the other and stayed quiet. Javis now records every connector process it starts and clears what an earlier run left behind.
- **Safe cleanup.** It only clears a process when the old server is really gone and the process still runs the command Javis started, so nothing else is touched.

## [0.109.0] - 2026-10-13
### Added
- **An assistant can have a reviewer (Resonance A5).** On the page of an assistant with Resonance on, pick another assistant in the **Reviewer** box. From then on, new goals of this assistant count as done only after the reviewer checks the exact published version and passes it. Existing goals do not change.
- **When the review asks for changes, the assistant applies the feedback by itself**, at most twice. A goal with a team uses at most 8 calls, 4 per role; when the rounds or calls run out it stops and tells you, without extending them.
- **The goal card shows who makes and who reviews**, which version was reviewed, who is being waited on and the calls left per role. **Turn the reviewer back on** and **Drop the review requirement** buttons appear when the goal is stuck.
- Ongoing goals and discovery steps also wait for the reviewer to pass the version before reporting an update or a finished step; the same version is not reviewed again on schedule.
- A call that fails before the model is reached is given back, not counted.
- If a published file is edited by hand, a goal with a team waits instead of counting as done. To go back to 0.108.0: stop Javis and run `tools/resonance_restore_pre_a5.py`.

## [0.108.0] - 2026-10-13
### Fixed
- **The bot no longer sends plan-limit notices to customers.** Lines like "You've hit your session limit" or "API Error" used to be posted straight into a Zalo group, tagging the person who asked. That turn now counts as failed: whoever asked gets the usual apology, and the real reason is in the bot log.
- **Messages you type by hand on personal Zalo reach the inbox.** Replies the owner or staff send from the phone now show as "You", and the bot steps back in that chat. The cause was in the Zalo CLI, which dropped every message from the account itself; Javis now runs javis-zalo 1.3.0.
- **No duplicates, no wrongful silence.** Images the bot just sent and lines you type in the inbox are recognised when they come back, so they are not recorded twice and the bot does not think you just stepped in.

## [0.107.0] - 2026-10-13
### Fixed
- **Background jobs only reach Done when they really pass.** After the worker finishes, a separate AI pass checks the result against the acceptance criteria and opens the files and images they name. A job that falls short waits for you with the real reason (no longer the last line of the report), and the alert names the jobs waiting on it.
- **Workflows no longer "accept for now".** A verify step that errors or answers vaguely now counts as a fail; a step still failing after its retries stops the workflow there instead of running on. A switched-off workflow no longer runs in the background.
- **Chat can queue a job that runs a real workflow** with `route: wf:<name>`; a wrong name is refused, and only naming the workflow in the description gets a warning. A job that needs images gets the image tools alone, without opening Full access, and each workflow step can declare its own tools.
- **Usage, learning, reminders and Docker are more accurate.** A long chat moved onto a new thread still counts as chat instead of swelling "background"; the learning token cap counts real tokens. Script reminders are no longer skipped while a long reminder runs, and Docker keeps the Claude Code config and the Google Workspace sign-in across rebuilds.

## [0.105.0] - 2026-10-13
### Fixed
- **Self-learning no longer makes an agent forget rules you gave it.** Before, each time self-learning improved an agent it rewrote the agent's whole instructions, so a rule like "no markdown in Zalo messages" could vanish after a few rounds. Now self-learning can only add new rules at the end, and what you wrote stays as it is.
- **Rules you give in chat are kept for good.** When you give an agent a lasting rule, it goes into an **Owner rules** section of the agent's memory. That section is never pushed out the way self-made lessons are (only the 15 newest are kept).
- **A last safety check.** Any write that would drop even one line you wrote in an agent or its memory is refused.

## [0.103.0] - 2026-10-13
### Improved
- **Permissions per command for bundled tools.** An MCP tool that bundles several commands, such as GitHub's label tool that creates, edits and deletes labels, is now checked against the command actually called. Create and edit run at Draft level, delete still needs Full access.
- **Tools with only write commands no longer show at Read-only.** Before, they were offered and then blocked on every call. Now they only appear from the level that can run them, and the block message names the blocked command.

## [0.102.1] - 2026-10-12
### Fixed
- **Bots no longer apologise to people who did not ask them.** In Auto-judge mode a bot looks at group messages that do not name it. Before, when such a turn failed, the bot tagged the sender and posted its "I'm having technical trouble" apology to the whole group. Now it stays quiet, the error still goes to the bot log and the on-duty person is still told. Someone who called the bot and hit an error still gets the apology.
- **Full-access bots no longer show technical text to customers.** Lines such as "error during the turn" or the model warning now appear only in the bot log, not in the reply.
- **Full-access bots no longer change your main model.** When the Agent's model does not run on the ChatGPT plan, the bot still runs on a replacement, but no longer overwrites the model you picked on the Models page.

### Improved
- **The bot form says "Zalo Bot" or "personal Zalo".** The two share one logo but only personal Zalo can join groups. When a bot only has private-chat channels, the form says why there are no group options (Mentioned, Auto-judge, Every message) and which channel to add to get them.

## [0.102.0] - 2026-10-12
### Added
- **Lark (and Feishu) as a chatbot channel.** On the Chatbot page, add a Lark account with the App ID and App Secret of a separate Lark app, attach it to a bot, and the bot answers customers on Lark, with every chat in the Inbox and takeover like the other channels. No domain needed: Javis opens the connection out to Lark.
- **Lark bots join groups, send images and documents**, see the photos customers send, and you can reply to a customer straight from the Inbox.
- **Javis works out whether the app is on Lark or Feishu**, nothing to pick. Pasting the app that runs your admin channel is refused right away, since two connections on one app get messages split at random.
- **The Inbox shows Lark customer and group names** when the app may read contacts and chat info. Without those permissions the bot still runs and shows the ids.

## [0.100.0] - 2026-10-12
### Improved
- **Assistants can carry several tags.** Instead of one group, each assistant now has any number of tags (Marketing, Writing, Engineering...). The old group becomes one tag; nothing is lost.
- **Add and remove tags on the Partners page:** the **...** button on an assistant, item **Tags**. Click a tag to add or remove just that one, or type a name to create a new tag. The bar above filters by **All agents**, **Untagged** or one tag; an assistant with several tags shows only once.
- **Renaming or deleting a tag** applies to every assistant that has it; renaming to an existing name merges the two. Deleting a tag only removes the label, never the assistant or its chats.
- Tags only sort: they add no one to a group chat and grant nothing. Workflows keep their groups.
- Going back to an older release: an assistant shows under a group named after its first tag.

## [0.99.0] - 2026-10-12
### Added
- **German interface (first step).** With a German browser the dashboard shows German in the navigation, the Settings tabs and common messages. Anything not translated yet shows in English. Translation contributed by @sirschnake.
- **"Deutsch" in the language pickers**, both under the side rail and in Settings, so you can switch back to German after choosing another language.

### Fixed
- **Readers of the German interface no longer get Vietnamese from Javis.** The server speaks only Vietnamese and English, so for a language that exists only in the dashboard, Telegram messages, background work, the voice and the default brain now use English. Before, they could fall back to Vietnamese.

Thanks to @sirschnake for contributing the German translation (#618).

## [0.96.1] - 2026-10-11
### Fixed
- **Updating no longer locks you out.** On servers that set the account from the environment (Docker, Hostinger) where `JAVIS_ADMIN_PASSWORD` carried a stray space, from 0.92.1 the first boot after an update took the environment password as changed and reset the account. The password you had changed in the dashboard was overwritten and the username became `admin`. Updating now leaves the account alone; only a real change of the environment value resets it.
- **If your server was already reset:** sign in with `admin` (or your `JAVIS_ADMIN_USER` value, if you set one) and the password in `JAVIS_ADMIN_PASSWORD` on Hostinger, without the stray space. Then change the name and password back in Settings.

## [0.96.0] - 2026-10-11
### Added
- **Resonance assistants only write to files you have allowed.** A new goal, or a switch to another file, makes the card ask "The assistant wants to write to ... Allow?" with the exact path. Once allowed, the assistant keeps working without asking again for each revision.
- **What the assistant drafts before you allow it is kept as a draft.** Preview it, then Allow publishes exactly that version, with no new model call.
- **Codex and API-key brains can also hand in their work during the chat**, through the same check as Claude: Javis reads, verifies and publishes the submission itself, and never overwrites a file you edited.
- **A Revoke permission button on the goal card** stops the goal right away; press Resume to grant it again. To go back to 0.95.1, stop Javis and run `tools/resonance_restore_pre_a4.py`.

## [0.95.1] - 2026-10-11
### Fixed
- **Ollama (Local) no longer "returns nothing" after thinking too long.** Models like qwen3 turn thinking on by themselves, and a job such as counting the rows of a file could spend the whole turn thinking without writing a word. Javis now switches thinking off for local models, with or without tools, so they answer directly.
- **The Effort button no longer drags the local model along.** Leave Effort at Medium or Very high for Claude and the local model still answers directly, so switching between the two no longer means toggling it every time.
- **When a model only thinks and never answers, Javis says exactly that**, with what to do (lower the thinking level or split the task), instead of a "returned nothing" that looks like a lost connection.

Thanks to the user who reported this with a patch tested on a Mac.

## [0.94.0] - 2026-10-11
### Improved
- **Bots see customer photos whatever model runs them.** A bot whose model can see images still looks at the photo itself. When the model cannot (Antigravity, Grok Build, a text-only model) or returns nothing for a photo, another brain you already connected looks at it and describes it, copying prices, order codes and phone numbers exactly. The order: your main brain, then the ChatGPT plan, then Claude Code.
- **Bots remember what the earlier photo showed.** When a customer follows up about "the thing in that photo", the bot still knows, because the description stays in the conversation.

### Fixed
- **Zalo photos are no longer dropped by mistake.** Zalo's photo server labels some photos as generic binary files instead of images, and Javis skipped them before the bot could see them. Javis now checks the file's own content to recognise an image.
- **The bot card shows the real error when a model rejects a photo**, instead of a generic "refused the image". When no brain can look, the card says why each one could not.

## [0.92.2] - 2026-10-11
### Fixed
- **Ollama (Local) can use tools.** With a model running in Ollama on your own machine, the model could not read files or call any connection and said it had no tool permission, because Javis forgot to load tools for this kind of model. Local models now get the same tools as the API models, and the Connections page no longer says they cannot call tools.
- **The Local Model page on Apple-chip Macs says the GPU is used.** It used to say "Runs on CPU and RAM" while Ollama ran fully on the chip's GPU. Javis now recognises Apple chips even when Python runs under Rosetta, counts the shared RAM as GPU memory, and no longer drops the GPU when you enter the RAM size by hand.

### Improved
- **API and local models can read PDF and Word (.docx) files.** These files used to come out as binary noise. A scanned PDF (images only) is reported plainly as having no text to read.

Thanks to the user who sent the bug report along with a patch tested on a Mac.

## [0.92.1] - 2026-10-11
### Fixed
- **Signing in no longer fails on capital letters or invisible spaces.** Usernames ignore case now, so "Phong" and "phong" both work. A stray space before or after the password, which phone keyboards often add, no longer reads as a wrong password.
- **When the password is right but the browser does not keep the session, Javis says so**, with the usual causes, instead of silently returning to an empty sign-in form.
- **On a server that sets the account from its environment, the wrong-password message points out that the username is `JAVIS_ADMIN_USER`** (default admin). Resetting the password through Hostinger also resets the username, which is easy to miss.
### Improved
- **The first-run screen is readable on the light theme.** Brain names, card borders and the Claude sign-in command used to be nearly invisible on a light background. On a public server, the admin account section now says it is required right away instead of a red line at the bottom.

## [0.91.0] - 2026-10-10
### Added
- **DeepSeek is a new brain.** Paste a DeepSeek API key on the Models page to pick `deepseek-flash` or `deepseek-v4-pro` as the main brain, for agents or for background work, with the same tools as the other API engines.
- **Thinking depth works with DeepSeek.** Set to Off, DeepSeek answers directly, cheaper and faster; turned on, it thinks first. If an older conversation does not fit thinking mode, Javis answers in normal mode with a one-line notice.

## [0.89.2] - 2026-10-10
### Improved
- **When a bot says it cannot see a photo, the bot card says why.** The reason used to stay in the server log, so a bot running on a VPS said it could not see the photo and the owner had no way to know what to fix. The warning line on the bot card now gives one of four reasons: the photo message carried no link, downloading the photo from Zalo failed (with the exact error), the bot's brain does not take images (Antigravity, Grok Build: switch the bot to a model that can see images), or the model refused the image.

## [0.89.1] - 2026-10-10
### Fixed
- **A customer-care bot no longer silently drops groups past the 50th.** A bot used to remember only its first 50 groups, so newly approved customer groups reported success but never made it into the list and the bot stayed silent there. The group list is no longer cut. (Contributed by @nhuy288-8.)

## [0.89.0] - 2026-10-10
### Added
- **Resonance assistants learn from feedback, with checks.** React to an assistant's notice to suggest shorter or less disruptive updates; you preview the change and decide whether to apply it.
- **When stuck, the assistant tries one other method, only if the goal's budget covers both the trial and one more pass on the deliverable,** compared with the old method on the same criteria; a losing or unclear result keeps the old method.
- **Every lesson has a source, a scope and a revoke button.** After you revoke or dismiss a suggestion, Javis waits 14 days before suggesting the same change again. Feedback never marks a goal done by itself and never grants more permissions or budget.

## [0.88.6] - 2026-10-10
### Fixed
- **The Zalo bot card states the real reason when the Zalo connection drops.** The card used to show only a technical config line like `process closed stdout ([mcp] Config loaded: ...)`, with the real reason cut off. It now says it in plain words. If Zalo closed the session because the account was just opened somewhere else (Zalo Web in a browser, or another Javis machine signed in to the same account), the card says to close the other one and that Javis reconnects in about 2 minutes. If the Zalo sign-in expired, it says to sign in again with the QR code on the Connections page. Any other error shows the end of the message, where the real reason is.

## [0.88.5] - 2026-10-10
### Improved
- **Conversations with many goal cards open faster.** Cards of the same goal share one load instead of one each, and are redrawn once.
- **Opening a goal card no longer makes other pages wait.** Javis reads goal state on a separate thread and only reads what the card shows, so goals with a long history still open quickly.
- **You can see how long Javis spends on each request.** Every response carries a `Server-Timing` header, to tell slowness in Javis from slowness in the network or proxy (Cloudflare).

## [0.88.4] - 2026-10-09
### Fixed
- **The Partners page no longer shows up empty now and then even though the brain has assistants.** Opening the app straight on this page, Javis does not know the brain yet, so it loads the default brain's list (empty), then loads again once the real brain is known. If the first load came back later, it overwrote the right list and the page said there were no partners yet. Results from an outdated load are now dropped. If the server reports an error while loading the list, the page shows the error with a Retry button instead of pretending the list is empty.

## [0.88.3] - 2026-10-09
### Fixed
- **A bot in a Zalo group sees the photo when a customer sends a plain photo and then calls the bot.** A photo without a caption used to be dropped on arrival, so the most common way to ask, a photo followed by "@bot take a look", made the bot say it had not seen any photo. A photo with a few words of caption worked, which made it look random. The bot now remembers a plain photo for 3 minutes and sees it when that person calls the bot.
  - In Auto-evaluate mode, an untagged message like "look at the photo above" that the bot decides to answer also comes with the photo.
  - A brief failure downloading the photo from Zalo (a network blip, a photo not ready yet) is retried once instead of reporting the photo as unseen right away.

## [0.88.2] - 2026-10-09
### Fixed
- **Old ChatGPT chats recover by themselves after moving to another machine or VPS.** The Codex session files stay on the old machine, so an old chat kept failing with "no rollout found" while a new chat worked fine. Javis already rebuilds the context from chat history in this case, but did not recognise this error, especially when Codex only printed it and exited. Javis now recognises it and rebuilds once. Sign-in, usage limit and network errors are still reported as before. (Reported by @dev23072005, issue #595.)

## [0.88.1] - 2026-10-09
### Fixed
- **Assistants with accented Vietnamese names open their Settings tab on the Partners page.** An assistant whose name had Vietnamese accents always showed "Could not load this assistant", and could not be deleted or exported either, because its file name kept the accents while the read step only accepted plain letters. Existing assistants now work normally, and new ones get a file name without accents. The Studio starter set also no longer fails to find its reviewer assistant in the verify step.

## [0.88.0] - 2026-10-09
### Improved
- **Resonance assistants call the model only for a reason.** A new task, new feedback from you, or a retry still within its limit. While waiting on you they sleep; periodic reviews are code-only checks that back off to once a week.
- **No pointless retries.** Two attempts in a row without progress pause retries until you give feedback; errors are retried at most 3 times; automatic retries always leave one call for your feedback.
- **Files you edit by hand are not overwritten or redone.** Javis tells you once and re-checks on its own; a paused goal still watches its protective conditions, and turning an assistant off says clearly that watching stopped.
- **The goal card shows why the assistant woke up** and its recent wake-ups, with or without a model call.

## [0.87.0] - 2026-10-08
### Added
- **Resonance per assistant.** Each assistant has its own switch on the Team page. Only an assistant with it on sets and pursues goals; regular chat no longer creates goals. The assistant's right panel lists the goals it is pursuing.
### Changed
- **The per-brain Resonance switch is no longer used.** Goals set before this version wait under "Waiting for assignment" in Settings and do not run until you assign them to an assistant.
- **Deleting and recreating an assistant with the same name makes a new assistant.** It must be turned on again; old goals and conversations stay with the old one. Turning it on in a conversation opened before that prompts you to open a new conversation.

## [0.86.2] - 2026-10-08
### Fixed
- **Settings are no longer wiped when you open the WhatsApp tab or allow someone to message a bot.** Since 0.71.0, three places meant to save one small piece but overwrote the whole settings file: opening the WhatsApp tab on the Admin channels page for the first time, allowing a Zalo chat, and allowing a Slack, WhatsApp, Discord or Lark user. Each time, the HTTPS domain, API keys, the Telegram connection and every other setting were lost. A Docker install with its own domain could also lose HTTPS after the next reverse proxy restart. All three now update only their own part. Thanks to the DaoVix team for reviewing the code and sending a detailed bug report.
- **The settings file is written more safely.**
  - Writes are atomic: a machine shutting down mid-save no longer leaves a broken file.
  - A backup of the last good save is kept in `settings.json.bak`. If the file is broken, Javis reads the backup instead of quietly falling back to defaults and writing them over it, and keeps the broken copy for manual recovery.
  - Several saves at once no longer overwrite each other's changes.

## [0.86.1] - 2026-10-08
### Improved
- **With ChatGPT as the brain, the chat shows the step Javis is working on right away instead of going quiet until it finishes.** When Codex ran a long command (installing packages, scanning files, running a script), the chat used to show only "Javis is thinking..." counting up until the command finished, which looked like a hang. The step now appears the moment it starts, like "Running command: npm install", and is marked done when it finishes, just as with Claude.

## [0.86.0] - 2026-10-08
### Added
- **Resonance: Javis follows a task through until it is done.** When you hand over work that continues after the chat turn, Javis sets a goal with a clear finish line, works on it in the background within its budget, reports done only with evidence, and keeps the goal across restarts. The feature ships off and is turned on per brain.
- **A "What I'm working toward" card in the chat.** Tap Right or Not quite for how Javis understood you, Accepted for the result, or pause it. Feedback you add in chat attaches to the same goal and Javis revises the version you actually saw; a draft Javis writes during the chat turn is kept as the first version instead of being rewritten.
- **Try a new method before switching.** Javis compares its current way of working with one alternative on the same set of cases and switches only when the new one clearly wins; without enough evidence it keeps the current method.
### Fixed
- **A chat turn that lands while Claude Code is refreshing its sign-in now says it can simply be resent.** Newer Claude Code reports this with a different message that Javis used to show raw in English; normal answers that happen to contain "already used" are no longer replaced by that error note.

## [0.85.11] - 2026-10-08
### Fixed
- **The chat no longer sits on "Javis is thinking..." when the connection dies silently.** A sleeping laptop, a Wi-Fi switch or a flaky network can kill the link between the page and Javis without the browser noticing. Javis still finished the work, but the answer never reached the page, so "thinking" kept counting and you had to resend the command. The page now checks in with Javis after a stretch of silence. If nothing answers, it reconnects by itself and pulls in the answer that is already done. The Stop button also always reaches Javis, even when the connection is dead.

## [0.85.10] - 2026-10-08
### Fixed
- **A ChatGPT Live call in Vietnamese gets its answers in Vietnamese, no more sudden switch to English.** To look something up, ChatGPT Live rewrites the request and hands it to the main brain, sometimes in English. The main brain answered in the language of that rewrite, and Live then read the English answer aloud, which sounded like the voice changing mid-call. The main brain now answers in the language you actually spoke. Speak English and it still answers in English, and a language pinned in Settings still comes first. The same fix covers background jobs handed off from the regular talk mode.

## [0.85.9] - 2026-10-08
### Fixed
- **Update now on Docker keeps spinning until the new version is up, then reloads the page, with no false error.** The page used to wait only about 36 seconds and then say "The new version has not come up after a while - it may have failed", while Watchtower was still pulling the new version; a little later the page reloaded onto it anyway. The page now waits up to 10 minutes. Past 45 seconds it says plainly that the new version is still being pulled, which can take a few minutes on a slow machine. Real errors (Watchtower reports a failure, no new image yet) still show right away. The "Reload / Later" bar no longer pops up in the middle of an update either.

## [0.85.8] - 2026-10-08
### Added
- **Plugins know who is talking in a tool call.** The `pre_tool_call` and `post_tool_call` hooks get a new `turn` key (channel, sender, group or private, whether it is the owner), so a plugin wrapping an app with per-staff permissions can run tools with the rights of the person messaging the bot. The identity comes from the real message, never from what the model writes, and a bot is never treated as the owner. (Contributed by @nnbaonam96.)

## [0.85.7] - 2026-10-08
### Fixed
- **Brain sync with GitHub no longer fails on its very first push from a machine whose system language is not English.** When the GitHub repo was still empty, Javis read git's messages in the OS language and missed that case. It now talks to git in a neutral locale, so bootstrapping works regardless of the machine's language. (Contributed by @dev23072005.)

## [0.85.5] - 2026-10-07
### Improved
- **No more caps on the bot speaking up on its own in groups.** In auto mode the bot used to auto-reply at most 8 times per group and 3 times per person per hour, with a pause between turns. Speaking or staying quiet is now decided by the reply judge and the model, following the Agent's role and the documents; tune it with Right/Wrong in the reply judge.
- The bot still waits a beat and yields when you are typing by hand from that same account. A busy group will use more model usage; to cut it, switch that group back to answering only when called by name.

## [0.85.4] - 2026-10-07
### Improved
- **Bots no longer cap answers at 20 per person per hour.** Anyone who messages the bot directly or calls it by name gets an answer; the "you are typing too fast" reply is gone.
- The limit on the bot speaking up on its own in a group nobody called it in (auto mode) stays, so it does not flood groups. With no cap, one person messaging non-stop keeps spending model usage; if something looks off, take over that chat.

## [0.85.3] - 2026-10-07
### Fixed
- **Bots at Full power now run exactly like the admin channel.** This level used to take the bot's narrow route: with Grok Build and Antigravity the bot could use no tool at all, and with Claude Code it could not see the Gmail, Drive and calendar connections of the Claude account. A Full power bot now has the same brain, tools, MCP and skills as when you chat directly, keeping only the Agent's role.
- So Full power now also grants running commands on the server and reading every file. The warning before turning it on says so: only use it for a bot that only you or people you fully trust can message.
- Replies through Telegram, Zalo, Slack... from Grok Build or Antigravity are now saved properly to history and memory instead of being recorded as an error.

## [0.85.1] - 2026-10-07
### Improved
- **The Docker edition installs Antigravity CLI and Grok Build by itself.** These two cards on the Models page used to say "CLI not installed" with a command to type, and a Hostinger install has nowhere to type it. Javis now installs them at startup, once, and keeps them across updates.
- While installing, the card says "Javis is installing" instead of showing a command. If the install fails (no Internet on the server), the card says so and how to retry. Turn it off with `JAVIS_AUTO_INSTALL_CLIS=0`.

## [0.85.0] - 2026-10-07
### Added
- **Chat with Javis from Lark/Feishu and Discord.** Both new channels connect outwards, so they run on a laptop too, no domain needed. A stranger who messages the bot gets a pairing code; click Allow and you are done.
### Improved
- **The "Channels" page is now "Admin channels"**, so it is not mixed up with the customer bots on the Chatbot page, and each channel has its own tab with a dot showing which ones are running.
- **The confusing "Enable bot" checkbox is gone.** Each tab now starts with an On/Off switch that works immediately, the button at the bottom says what it does ("Save and turn on" or "Save changes"), and a missing field is named.

## [0.84.10] - 2026-10-07
### Fixed
- **Dedicated bots now read the Google Docs and Google Sheets links attached to their Agent.** Bots used to search only brain files, so an Agent told to "answer only from the documents" with its price list on Google Sheets said "no information" about every product.
- Spreadsheets are read tab by tab, every row with its column names. Edits on Google reach the bot within a few minutes. Works at every permission level, no need to raise the bot to Can write.
- The file must be shared with "Anyone with the link". An unshared file shows a yellow warning on the bot card naming the link. A link a customer pastes into a message is never opened.

## [0.84.8] - 2026-10-07
### Improved
- The Chatbots guide now states the actual limit: the bot answers each person at most 20 times an hour, counted per person in groups, and the number cannot be changed on the Chatbots page yet.

## [0.84.7] - 2026-10-06
### Added
- **Approve people asking to join a Zalo group from Javis.** When someone asks to join a group that requires approval, Javis tells you through the bell and Telegram. Ask "who is waiting to join group X" to see the list, then say "approve everyone" or "approve Lan, reject Minh" and Javis does it and reports back per person.
- A dedicated bot never approves on its own. The Zalo account must be the group's owner or a deputy, with the Zalo connection at Full access.

## [0.84.6] - 2026-10-06
### Fixed
- **A group bot no longer tells someone asking for the first time that they are "typing too fast".** The hourly reply limit used to be shared by the whole group, so once a busy group had called the bot 20 times, anyone who tagged it next was turned away with their name tagged. The limit now counts per person, as the setting says.

## [0.84.3] - 2026-10-06
### Added
- **Dedicated bots can send images to customers.** Tell the Agent when to send which image (e.g. "when asked about shirts, send `![Shirt](attachments/shirt.jpg)`") and the bot sends the real image right after its reply. Works on personal Zalo, Telegram, Slack and WhatsApp, at every permission level.
- Only real images inside the bot's own brain are sent, at most 4 per reply and 10 MB each. Documents such as PDFs are not sent, and the bot never attaches anything other than images the Agent named on purpose.

## [0.84.2] - 2026-10-06
### Added
- **See who joined a Zalo group and when.** Ask "who joined group X this week" and Javis answers with names and join times, including people your own account added. The log survives restarts.
- **Bots receive a "new member joined" event.** In a group the bot is allowed in, its Agent follows the instructions you wrote (welcome, a question) and what it sends tags the newcomer. Javis has no greeting of its own: if the Agent was told nothing about newcomers, the bot stays silent.
- Zalo only reports joins while connected, and the member list has no join date, so people who joined before this feature or while the machine was off have no join time.

## [0.83.2] - 2026-10-06
### Security
- **Bots can no longer be steered by invisible characters.** A stranger could slip instructions into a message using characters that do not show on screen (hidden characters, text-direction overrides), so the bot read them while the owner saw nothing in the inbox. Every message from Telegram, Zalo and customer bots is now cleaned of them before it reaches the brain and before it is saved.
### Improved
- **A broken connection no longer makes Javis sit and wait.** When a source has just failed to start, further calls to it within a minute get an error right away instead of each one waiting up to a minute to fail. A successful Check on the Connections page puts the source back in use at once.

## [0.83.1] - 2026-10-05
### Fixed
- **On Windows, file paths in replies are clickable again.** When Javis says "Saved to C:\...\post-1.txt" without backticks, the chat now turns it into a link that opens the file, as it already did on Linux and macOS.
- **On Windows, changing the time zone in Settings now takes effect.** Any zone other than Vietnam used to fall back to Vietnam time without a word, because Windows has no time zone table. The update installs it.

## [0.83.0] - 2026-10-05
### Improved
- **Zalo runs Javis's own build.** The personal Zalo connection now uses `javis-zalo`, which Javis maintains and fixes itself, instead of a third-party tool. Accounts already signed in by QR switch over on their own, no new scan needed.
- **Group message history works.** The brain can read older messages in groups as well as private chats, see who replied to whom and who was tagged, and find every message from one person or within a date range.
- When the QR code expires or Zalo rejects it, the sign-in window says why, instead of reporting success and then not working.
### Security
- The Zalo QR sign-in page no longer sends the machine's IP address to an outside service, and opening a browser or file no longer goes through a shell, so an odd file name cannot inject a command.

## [0.82.0] - 2026-10-05
### Improved
- **Third-party MCP connections always run the latest official release.** Google Search Console, Google Workspace, Google Tasks, Google Keep, NotebookLM and Google Ads move to each new release as the publisher ships it, instead of staying on whatever version a machine downloaded first.
- **Connections made earlier move to the new command too.** Each connection used to keep the command it was created with, so app fixes never reached machines that were already connected (old Zalo connections ran an unpinned version, old Google Sheets ones missed a fix). A command you edited by hand is kept.
- **Google Ads no longer needs Git.** Javis runs Google's official PyPI release instead of unreleased code from GitHub, and the Google Cloud Project ID box is gone because nothing reads it.
### Security
- **Google Workspace can no longer run Apps Script at the Draft level.** The new Workspace release added a tool that runs Apps Script functions, and Javis had filed it as read-only. It now needs Full access, and the tools that import files into Docs, Sheets and Slides count as writes.
- Gateway connections (one tool that runs many commands, like the new Hostinger release) are checked per command inside: reads run at Read-only, unknown commands count as dangerous.

## [0.81.1] - 2026-10-05
### Fixed
- **A mismatched encryption key no longer wipes your connections.** API keys, the ChatGPT login and the Telegram token are encrypted with the machine's own key. When that key did not match (volume recreated, key file lost), a single settings save, or the first startup after an update, used to overwrite them with empty values for good. Javis now keeps the old encrypted values, so putting the right key back restores every connection.
- With the right key nothing changes: clearing or changing a key works as before, and a key you type again is always saved.

## [0.81.0] - 2026-10-05
### Added
- **Bots look at customer photos with their own brain.** The photo goes straight into the chat turn for Claude, GPT, Gemini, OpenRouter, Groq, Ollama, the ChatGPT plan or the Claude Code plan to see, no longer depending on ChatGPT describing it. Photos are stored in the bot's brain and cleaned up like every other download.
- **Telegram reads photos in groups.** A photo with the bot tagged in the caption, a reply to a photo that tags the bot, or a photo sent just before tagging the bot (within 3 minutes, same person) all work. A logo sent as a File counts as a photo too.
- A brain that cannot see images (Antigravity, Grok Build, text-only models) makes the bot say plainly that it cannot see the photo, never guessing. If a model rejects the image, Javis resends the text so the customer still gets an answer.
### Fixed
- The Telegram bot used to say it could read photos while it actually received only a file path line, which also leaked a server path to the model. That line is now removed before it reaches the bot.

## [0.80.1] - 2026-10-05
### Fixed
- **Picking drive C in the brain folder picker no longer hangs on "Loading...".** Javis counted note files inside every subfolder, and `C:\Windows` alone holds hundreds of thousands of files, so the scan never finished. Each folder now gets a short counting budget, so drive C opens within a few seconds.

## [0.80.0] - 2026-10-05
### Added
- **A new bot permission level: Reads documents.** It sits between Read only and Can write: the bot searches, lists and opens documents in its own brain, so when a customer uses different words than the document ("money back" vs "refund") it still finds the answer instead of saying it has no information.
- **Still no writing and no data sources.** The bot gets three read-only tools, opens only the documents the pre-search already uses (no `memory/`, no customer uploads, no internal agent instructions), and only in its own brain. That is why this level needs no risk consent tick.
- **The reply judge sees the table of contents too.** At this level a group message that misses the keyword search is no longer silenced straight away; the judge decides whether it fits a document's topic.
- The **Try** button runs this level as is. A bot on the ChatGPT plan may not be able to call tools yet; then the bot card shows a yellow strip and that turn answers as Read only.

## [0.78.0] - 2026-10-05
### Added
- **A Try button on each bot card.** Type a message as a customer would (private or in a group, tagging the bot or not) and see right away whether the bot would reply or stay silent, why, what it would say and which documents it used.
- **Nothing goes out.** A try sends nothing to Zalo or Telegram, writes nothing to the Inbox, does not skew the reply judge's self-learning, and runs read-only so the bot never places an order or sends a real message.
- If a Telegram bot still has privacy mode on, the result says so: in a real group that message would not reach the bot.

## [0.77.2] - 2026-10-05
### Fixed
- **The Telegram warning on a bot card no longer breaks apart.** Each bold phrase used to become its own narrow column, one word per line. It now reads as a normal paragraph.
- **The Telegram privacy mode steps are complete.** After disabling it in @BotFather you must remove the bot from the group and add it again; that step was missing, so following the old steps still left the bot silent in groups.

## [0.77.1] - 2026-10-05
### Fixed
- **Changing the admin password on Hostinger now works.** `JAVIS_ADMIN_PASSWORD` used to apply only when no admin existed, so changing it in the Environment box and redeploying still said "Wrong username or password". Now, when the env value differs from last time, Javis resets the account to it; 2FA stays on and old sessions are signed out.
- An unchanged env touches nothing, so a password you change in the dashboard is not overwritten on every restart. This is also the way to recover a forgotten password on a VPS, no SSH needed.
### Improved
- **An eye button on the sign-in password field** so you can check what you typed.

## [0.77.0] - 2026-10-05
### Added
- **The group bot's reply judge reviews and tunes itself.** Once enough feedback has gathered, Javis gives the bot's numbers to your main brain (the strongest model you picked) to find repeated patterns, and it changes at most 3 things: lessons, examples, each group's threshold, eagerness. You get one message whenever it changes something.
- **Wrong turns undo themselves.** After each review the bot is measured again: if it is marked wrong more often, that review is undone. Issues that need a code change are written to `Javis/gop-y-bo-phan-xu.md`.
- **To adjust it, just tell Javis.** "Why is my bot so quiet?", "let the bot answer for me when customers tag me about class times", "undo the last review": Javis reads the real numbers and makes the change. Customer-facing bots never see these tools.
### Fixed
- Messages that start by **@tagging someone else** (say, a customer tagging the owner about the bot's topic) used to be ignored no matter how often you marked them wrong. A thumbs-down now works, and the self-review can turn on considering such messages.

## [0.76.0] - 2026-10-05
### Improved
- **The Skills page is easier to use.** Each skill has its own on/off switch on the right, so there are no longer two look-alike checkboxes where a wrong click turned a skill off. Click a skill to open its details: description, "When to use", usage, and Edit, Export, Delete.
- **Pick several skills to take elsewhere.** A checkbox at the start of every card is always there; pick some and an "Export N skills" button appears. The .zip imports into another Javis, or unzip it into a .claude folder and Claude Code uses it right away. The other way round, importing a bundle with several skill folders now brings them all in, not just the first.
- **Filter and sort:** show On, Off or System skills, sort by Most used or Name. Duplicate groups such as "ai" and "AI" are merged, and saving a skill fixes its group name.
- **Fixes:** turning a skill on or off on page 3 no longer jumps back to page 1. The description box counts characters and warns as soon as it passes 150 (the part Javis cannot read is shown in red), and a failed save now says why instead of closing the form as if it had saved.

## [0.75.1] - 2026-10-05
### Improved
- **The theme now defaults to Auto.** A device that never picked a theme turns light at 06:00 and dark at 18:00 by itself, instead of staying dark all day. If you already picked Dark or Light by hand, that choice stays.

## [0.74.2] - 2026-10-04
### Fixed
- **ChatGPT no longer dies on the first turn with "Could not find home directory".** On some Windows computers Codex could not find the user folder, so it missed the ChatGPT sign-in even though the Models page showed it as connected. Javis now tells Codex where that folder is, so chat, the model list and ChatGPT Live work there.
- **If it still happens, the error says what to do**: sign out of Windows and back in, or restart, instead of one cryptic English line.

## [0.74.1] - 2026-10-04
### Fixed
- **The Zalo bot can see the images customers send.** Tag the bot on a photo (like "@YourBot here it is") and it no longer replies "I can only read the caption": Javis saves the photo into the bot's brain and has ChatGPT on your signed-in plan look at it and describe it, so the bot answers from what the photo actually shows. It also works when you press "Reply for me" in the Inbox.
- **Without ChatGPT signed in, the bot still replies as before**, from the caption, and says plainly it could not see the photo, never guessing what is in it.

## [0.74.0] - 2026-10-04
### Added
- **The theme can follow the clock.** In **Settings → General → Theme** pick Dark, Light or Auto. On Auto the page turns light at the morning time and dark at the evening time by itself, 06:00 and 18:00 by default, and you can change both.
- **Each device chooses for itself.** Your phone can stay on Auto while your computer stays dark. The moon button in the top bar still switches by hand; pick Auto again in Settings to go back.

## [0.73.0] - 2026-10-04
### Added
- **Javis can see the images people post in a Zalo group.** Ask something like "look at the receipt Lan just posted in the Sales group" and Javis fetches it, shows it right in chat and says what is in it, copying text and numbers verbatim. Images come straight from Zalo, so the 2-hour limit is gone.
- **Every brain can see images.** Claude Code and Codex open the image themselves. OpenRouter, Gemini and the other API engines have ChatGPT on your signed-in plan look at it and describe it, no API key needed, for any image in the brain, not only Zalo ones.
### Improved
- **The extra Zalo tools moved to the "Zalo extras" pack on Javis Store.** Sending images, tagging people, notes, reminders, polls and reading group images no longer ship inside the app, so people who do not use Zalo do not carry them. Javis offers the pack right after you scan the Zalo QR.
- **Already using Zalo?** Open the Connections page and press **Install companion pack** once to get every tool back. The Zalo connection, the Inbox and the Zalo chatbot keep working without it.

## [0.72.1] - 2026-10-04
### Fixed
- **When Claude Code is too slow to start, Javis now says where it got stuck instead of guessing "probably a data source".** The error now tells you whether Claude Code reached Javis's tool hub at all, whether the hub answered fast or slow, and quotes the line Claude Code itself printed, such as an expired sign-in. The verdict comes first, so it stays readable on the bot card.
- **The error no longer says "the allowed limit" from the second turn on.** It always names the real number of seconds.
- Full details of every timeout are also written to the server log on a `[claude init timeout]` line.

## [0.71.2] - 2026-10-04
### Fixed
- **A ChatGPT Live call no longer goes silent while Javis works on something long.** Every follow-up question used to wait behind the running job, so "are you done yet?" got no answer, and when the job finished Javis read out a pile of stale replies. Now a progress question is answered at once from the real state: what is running, for how long, and which step it is on.
- **A new request no longer waits for the old one.** Asking for something else while Javis is still working runs it alongside, and each result is read out as it arrives.
- **Javis speaks up during long jobs.** Past one minute, about every minute and a half, Javis says a short line that it is still working, whenever you are not talking. These lines are not saved to the chat history.

## [0.71.1] - 2026-10-03
### Fixed
- **The Models page lists the newest ChatGPT models, such as GPT-6.1-Sol.** On a machine with both Codex Desktop and the Codex CLI, Javis always asked the copy bundled with Codex Desktop, even when it was months old, so the model list stopped at an older generation. Javis now picks the newest Codex on the machine.

## [0.71.0] - 2026-10-03
### Added
- **Chat with Javis on Slack and WhatsApp.** Turn them on from the Channels page, like Telegram and Zalo. Slack even runs on a laptop with no domain; WhatsApp uses Meta's official API and needs Javis on an HTTPS domain.
- **Customer bots on Slack and WhatsApp.** Add an account on the Chatbot page and an agent answers whoever writes in, with every chat in the shared inbox and takeover, as with Telegram and Zalo.
- **Strangers never reach your brain.** An empty allow-list lets nobody in: whoever writes gets a pairing code and you click Allow once. Background work handed over from Slack or WhatsApp reports back there.
- **A step-by-step guide** in docs/en/29-slack-whatsapp.md, with a Slack app manifest you paste and go.

## [0.70.2] - 2026-10-03
### Security
- **The sign-in screen now fully covers the dashboard.** It used to sit over the dashboard behind a blur, so you could still make out the layout underneath, most clearly in the light theme. The backdrop is now solid: until you sign in, all you see is the sign-in box. Your data was already blocked by the server; this hides the rest.

## [0.70.1] - 2026-10-03
### Improved
- **The README explains why your data stays yours.** "Why Javis" now covers the lock-in of keeping all your work on one AI vendor, and lists where each thing you build up (chat history, memory, skills, agents, workflows) lives on your machine, so a new model is a switch, not a fresh start.
- **A row of flags at the top of the README.** Twelve flags, each linking to its translation. Emoji flags show as letters on Windows; these are real images.

## [0.70.0] - 2026-10-03
### Improved
- **Five animated diagrams in the README:** one-command install, a swappable brain that keeps every tool, one chat message turning into the right action, a growing Second Brain, and work running overnight. They are light, sharp on phones, and hold still when the device asks for reduced motion.
- **The README in 7 more languages:** Hindi, Portuguese, Korean, Russian, German, French and Indonesian, 12 in all. Language bars are generated from one list, so they never miss a language or point at a missing page.

## [0.69.0] - 2026-10-03
### Improved
- **The README now also comes in Chinese, Spanish and Japanese**, and so does the quick start. Each says plainly that it is a machine translation, that Javis replies in any language, and that the interface is in English and Vietnamese.
- **Stale translations get flagged.** After an edit to the English README, GitHub points out which translations need updating, without blocking a release.
- **The website folder is gone.** The landing page will live elsewhere, which keeps the repo lean.

## [0.68.1] - 2026-10-03
### Improved
- **The GitHub page shows a real brain.** The screenshot at the top of the README and the link preview image now show the graph of a brain with more than 1,600 notes, instead of an empty one.

## [0.68.0] - 2026-10-03
### Improved
- **The Updates page speaks English.** Devices reading in English see the release notes in English from 0.66.0 on; older releases still show in Vietnamese.
- **Open to international contributors.** The repo now has an English contributing guide, an architecture overview and a glossary of the Vietnamese names used in the code, plus forms for bug reports, feature requests and translation offers.
- **A security policy and a code of conduct.** Security problems are reported privately, never in a public issue.

## [0.67.0] - 2026-10-02
### Improved
- **Javis now speaks English all the way through.** Error messages, the Models page, the connection store (descriptions, guides, permission warnings), the Plugins page and newly created brains all appear in English when your browser is set to English. Vietnamese users see exactly what they saw before.
- **One language per device.** A phone set to Vietnamese and a laptop set to English each see their own language, including the text that comes back from the server.
- **The website has an English version**, with the Vietnamese one a click away under "Tiếng Việt" in the menu.

## [0.66.0] - 2026-10-02
### Improved
- **The GitHub page is now in English**, with real screenshots, a table of the 12 brains and a language bar. The Vietnamese version is complete too, one click away at the top of the page.
- **The interface follows your browser's language** on a device that has not picked one yet. A device already using Vietnamese keeps it.
- **Anything not translated yet shows in English** instead of Vietnamese, so people reading in another language can still follow it.
- **The Linux/macOS install and update scripts print their messages in English.**
