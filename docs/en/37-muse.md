# 37 - Muse (Meta's AI)

*[Tiếng Việt](../37-muse.md) · **English***

Muse is Meta's AI (the app at muse.ai). Javis can use Muse in two ways; pick one:

| | Way 1: a Meta API key | Way 2: a Muse account cookie |
|---|---|---|
| Card on the Models page | **OpenAI Compatible** | **Muse** |
| What you need | An API key made at dev.meta.ai | A Muse account and the separate **Muse Gateway** program |
| Cost | Meta bills by usage, a payment method is required | Uses the account's own allowance |
| Official | Yes | No, the account may be locked by Muse |
| Support | Like any API card | Beta, on your own |

**Way 1 is recommended.** Way 2 suits you if you want the Muse account's own allowance and accept the risk of a locked account.

For the usage order, fallback models and the background work model, see [Models and engines](10-models-and-engines.md).

## Way 1: a Meta API key (recommended)

1. Go to dev.meta.ai, sign in and create an API key. Meta asks for a payment method and bills by usage.
2. In Javis open the **Models** page, card **OpenAI Compatible**.
3. Enter the Base URL `https://api.meta.ai/v1` and the new API key, then press **Connect**.
4. Javis reads Meta's model list. Pick a Muse model, for example `muse-spark-1.3`. Model names change over time, so check the current list at dev.meta.ai.

This is the official API, so Javis calls it like any other API provider: chat, background work and agents all run, with nothing else to install.

## Way 2: a Muse account cookie (beta)

A regular Muse account has no API. **Muse Gateway** is a separate program that runs on your machine: it signs in with each Muse account's cookie and serves an OpenAI-style API. Javis only talks to that gateway. The cookies stay in the gateway; Javis does not keep them.

### Install Muse Gateway

Muse Gateway does not come with Javis; install it once on the machine that runs Javis. Javis builds it from the open source code (MIT licence, by SuncodeVN.Com) and hosts it at `https://git.javisos.com/dl/muse/latest/`, with checksums and the source.

- **Windows:** open PowerShell from the Start menu (not from inside another app) and paste:
  ```powershell
  irm https://git.javisos.com/dl/muse/latest/install.ps1 | iex
  ```
- **macOS and Linux:**
  ```bash
  curl -fsSL https://git.javisos.com/dl/muse/latest/install.sh | sh
  ```

The installer downloads the right build for the machine, checks its checksum and sets the gateway to start with the computer. The gateway's admin page then opens at `http://127.0.0.1:8080/admin/`. To skip the autostart, download the `muse-<os>-<arch>` file from that page and double-click it.

Handy commands: `muse info` (address, admin key, data folder), `muse uninstall` (removes the autostart, keeps the data).

### Javis running in Docker (VPS, Hostinger)

Run the gateway as a service next to Javis, in the same compose file:

1. Open Javis's compose file. On Hostinger: Docker Manager, open the Javis project, edit the YAML.
2. Under `services:`, at the same level as `javis:`, add:
   ```yaml
     muse:
       image: git.javisos.com/muse-gateway:latest
       restart: unless-stopped
       volumes:
         - muse-data:/data
   ```
   and add a `muse-data:` line to the `volumes:` section at the end of the file.
3. Deploy again. Open the logs of the `muse` service and copy the key on the `Admin key` line.
4. In Javis: **Muse** card, **Muse Gateway on another machine?**, enter the address `http://muse:8080` and the key you copied.

This service opens no port to the internet; only Javis in the same compose can reach it. The gateway's own admin page is not needed: accounts are added with a cookie on Javis's Muse card.

### Where Javis looks for the gateway

- **Address:** `http://127.0.0.1:8080` by default, meaning the gateway runs on the same machine as Javis. A gateway in Docker next to Javis is `http://muse:8080`.
- **Admin key:** the gateway's `muse info` command prints it. With the gateway on the same machine, Javis reads the key from the gateway's config file by itself:
  - Windows: `%APPDATA%\MuseGateway\config.json`
  - macOS: `~/Library/Application Support/MuseGateway/config.json`
  - Linux: `~/.config/MuseGateway/config.json`
- Gateway on another machine, or Javis cannot read the key: in the **Muse** card open **Muse Gateway on another machine?** and enter the address and the admin key.

**Port 8080 is already taken by another program:** run `muse serve --port 8090` once (any free port). The gateway saves the new port in its config file, and Javis on the same machine reads it by itself, with no address to type.

### Connect an account

1. Open muse.ai on a computer and sign in.
2. Press F12, choose the **Network** tab, reload the page.
3. Click the first row and copy the whole **Cookie** line under Request Headers (the line with `hatch_sess=`).
4. In Javis: **Models** page, **Muse** card, give it a name, paste the cookie, press **Connect Muse**. Javis tests the account, which can take up to a minute.

To add more accounts press **Add an account**: the gateway gives each request to the least busy account. An account that says **Needs a new cookie** has an expired session: open that row and choose **Paste a new cookie**.

If the gateway serves other models (for example `muse-wonder-1.0`), type their names in the **Other models** box of the gateway section, separated by commas.

### Good to know

- This route is unofficial, and an account used this way may be locked by Muse. Do not use an account you cannot lose.
- Muse cannot call tools by itself, so Javis teaches it to call them in text. Background work still runs, but slower and less reliably than on Claude or ChatGPT.
- You can also point the **OpenAI Compatible** card straight at the gateway (Base URL `http://127.0.0.1:8080/v1`, an `mk_live_...` key made on the gateway's admin page, model `muse-1`). That way Muse can only chat and cannot call any Javis tool, because the gateway ignores the tools part. The **Muse** card can run background work.
- Never send a cookie or the admin key to anyone in a chat.

## Troubleshooting

- **Cannot reach Muse Gateway:** the gateway is not running, or the address or port is wrong. Run `muse info` for the address, start it with `muse serve`, then check **Muse Gateway on another machine?** (leave it empty when the gateway is on the same machine).
- **Muse Gateway refused the admin key:** run `muse info` for the right key and enter it again in the gateway section.
- **The cookie must contain hatch_sess=...:** part of it is missing. Copy the whole Cookie line from muse.ai as in step 3.
- Way 1 reports a wrong key or shows no models: check that the Base URL ends in `/v1` and that the key is still valid at dev.meta.ai.
