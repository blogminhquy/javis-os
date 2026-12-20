# Privacy policy

JAVIS OS is software you install and run yourself, on your own computer or server. There is no JAVIS OS cloud service and no JAVIS OS account. The developer does not receive your notes, your chats, your files, your settings or anything about how you use the app beyond the daily install count. The one thing Javis sends about itself on its own is the daily install count described below, which is on by default and has a switch to turn it off.

**This program will not transfer any information to other networked systems unless specifically requested by the user or the person installing or operating it, with one exception: the daily install count below, which is on by default and is turned off with one switch in Settings.**

## What stays on your machine

Everything Javis stores: your brain (notes, memory, wiki), chat history, settings, connection tokens and API keys. They live in the install folder (`JavisOS` in your user folder for the desktop installers). API keys and tokens are encrypted in `settings.json` with a key that stays on that machine.

No analytics, no crash reports, no advertising identifiers. The only signal Javis sends about itself is the daily install count.

## Daily install count (on by default)

So that we know how many machines run Javis, Javis sends one small message to the JAVIS OS counting server at `https://api.javisos.com/api/ping`. It is on by default and starts without asking at install.

- **What is sent:** a random ID made on this machine the first time it is needed (a random string, not taken from your hardware, your account or anything else), the Javis version number, and one yes or no: whether a permission add-on (a plugin that manages other people's accounts) is active, which tells a free install from a paid one. As JSON: `{"id": "<32 random characters>", "version": "0.758.0", "paid": false}`. Nothing else: no names, no chats, no files, no settings and none of your data.
- **How often:** at most once a day, when the server starts or when Javis does real work (a chat turn or a background job).
- **How to turn it off:** the **Count this install** switch at the bottom of the **Settings** page, next to the version number. Off means nothing is sent at all, not even a message saying it is off.
- **What the counting server keeps:** it does not store your IP address, it keeps only daily totals without any IDs, and it deletes everything older than 12 months.

## What Javis downloads on its own

To tell you that an update exists, Javis reads public files over HTTPS. These requests carry no information about you or your data. As with any download, the server sees your IP address.

- **Javis's code address** (`git.javisos.com`, which passes the request to GitHub, GitLab or Cloudflare R2, whichever answers): the current version number, the changelog, community announcements, the catalog of the add-on store and, when you press **Update**, the new release.
- **PyPI** (`pypi.org`): the latest version number of the Claude Agent SDK.

JAVIS OS itself is updated only when you press **Update**. The AI command-line tools are different: once a day Javis runs the vendor's own update command for Claude Code and Antigravity CLI, and takes a newer Claude Agent SDK from PyPI, so that new models and security fixes arrive. The Claude part has a switch on the Models page (or `JAVIS_CLAUDE_AUTO_UPDATE=0`); `JAVIS_AGY_AUTO_UPDATE=0` turns the Antigravity part off.

## What is sent because you asked

Javis is a tool for talking to AI models and to the services you connect. When you use those features, the data they need goes to the service **you** chose, under that service's own privacy policy:

- **The AI brain you pick on the Models page** (Anthropic, OpenAI, Google, xAI, OpenRouter, Groq, DeepSeek, Ollama and others) receives the messages you send it, together with the context Javis attaches: the files, notes and tool results that the conversation needs.
- **Connections you add** (Telegram, Zalo, Slack, Discord, Google, Meta, a POS, any MCP server) exchange data with that service when you or a job you scheduled uses them.
- **Web search and web pages** the AI opens at your request are fetched from the sites concerned.
- **Voice** features send audio or text to the speech service you selected.
- **GitHub backup**, when you turn it on, pushes your brain to the private repository you name.
- **GitHub sign-in**, when you connect it, uses the Javis OS GitHub App. The app can act only on the repositories you install it on. There it has read and write access to nearly every repository permission: code, pull requests, issues, Actions and workflows, checks, secrets, webhooks, deployments, Pages, packages and more. It has no Administration access, so it cannot delete a repository or change its settings, and it asks for nothing on your account or organization. The access token stays on your Javis; it is not sent to the JAVIS OS project. You can narrow the repositories or remove the app at any time on GitHub under Settings, Applications.

Nothing in this list happens until you configure it.

## Software the installer adds

The Windows and macOS installers download JAVIS OS from GitHub and install Git, Python and Node.js if they are missing. They also install four AI command-line tools (on Windows this is an option you can untick) from their vendors: Claude Code (Anthropic), Codex (OpenAI), Antigravity CLI (Google) and Grok Build (xAI). Those are separate products with their own terms and privacy policies. JAVIS OS does not control what they send to their vendors.

## People who talk to your bots

If you run Javis as a chatbot for your own customers (Telegram, Zalo, Messenger and so on), their messages are stored on **your** machine and you are responsible for them towards those people.

## Questions

Open an issue at <https://git.javisos.com/javis-os/issues>. For a security problem, follow [SECURITY.md](SECURITY.md).
