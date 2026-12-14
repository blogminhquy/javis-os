# 38 - Browser

*[Tiếng Việt](../38-trinh-duyet.md) · **English***

The **Browser** page (Capabilities group, right after Coding) runs a real Chromium on the machine where Javis is installed and shows it inside the dashboard. You type addresses, click, type and open several tabs as in any browser, from a computer or a phone.

The main job of this page is **signing in to an account and saving the session for Javis to use**. When Javis runs on a VPS you sign in from that very machine, so the site sees the same IP that Javis will use later and asks for verification less often. No Cookie-Editor extension, no exporting cookies by hand.

## The picture is a stream, not a Chrome tab on your device

The browser runs on the Javis machine. The dashboard only receives a continuous stream of screenshots (a page that does not move sends almost none) and sends your actions back: clicks, scrolling, keys. So:

- The picture is a little softer than the real page and small text can blur. The page is for signing in and basic use, not for watching video or long reading.
- Pages load from the IP of the machine that runs Javis, not yours.
- The passwords you type travel over your dashboard connection to that machine. Open the dashboard over HTTPS when Javis is on a VPS.

## Toolbar

- **Back, Forward, Reload** as in Chrome.
- **Address bar:** a site name (`shopee.vn`) opens the site, anything else searches Google. Only `http` and `https` addresses open: `file://`, `javascript:` and `chrome://` are refused.
- **Save sign-in chip:** stores the session of the page you are on in the Cookies page. When the vault already has a sign-in for the site, the chip shows its name.
- **Download button:** opens the Downloads panel.
- **Three dots:** switch the page layout between Computer and Phone, copy the selected text, open the Cookies page, see the RAM in use, and Turn off the browser.
- **Tab strip** under the toolbar, at most 6 tabs. A page that opens a new window (a `target=_blank` link, a "Sign in with Google" button) gets a new tab.

The page has no page header (since 2026-12-14 no page has one): the rail already says Browser, so that height goes to the web page.

**Start page.** A blank tab (right after the browser starts, or after New tab) shows a large address box in the middle; type and press the arrow or the Go key on a phone keyboard. On a computer the box takes the keyboard at once; on a phone the keyboard comes up when you tap the box, or right after New tab. When an address is refused, the start page comes back with what you typed. Each tab keeps its own text, so a new tab always starts with an empty box. A blank window a web page opens itself (a receipt, a print preview) gets no start page over it, since the page may have written into it.

Page dialogs (alerts, confirmations, text prompts, "leave this page?") show as a Javis popup with the same text and buttons.

## Sign in, then save to Cookies

1. Open the Browser page, type the address of the site, and sign in as you would in Chrome, OTP codes and captchas included.
2. Press the **Save sign-in** chip. The popup names the site. When the vault already has a sign-in for it, you choose **Update** that sign-in or **Save as a new sign-in**. Update replaces only the cookies of the sites you chose; the sign-in keeps its other sites.
3. If the sign-in spans several domains (you sign in at `accounts.abc.com` and land on `abc.vn`), open **Other sites to save too** and add the other domain.
4. Press **Save**. The sign-in goes to the Cookies page, encrypted like every other one. From then on Javis reads pages with it (tool `javis_login`) and can watch pages that need it.

A new sign-in starts with **Let Javis use it** and **Let Javis click and fill forms** on, as the Add cookies form does. The risk is stated right above the Save button, with the details behind the (i).

## Signing in again when a session expires

On the Cookies page every card has a **Sign in again in the Browser** button. It takes you to the Browser page, removes that site's old cookies from the browser and opens the sign-in's test page (or its first domain when no test page is set). After signing in, press the chip: the popup already has **Update** selected for that sign-in.

The **Add cookies** form also starts with a **Sign in in the Browser** option. Pasting cookies from Cookie-Editor works as before.

## Where the session lives

- Each run of the browser uses a private profile, like an incognito window: **cookies live in RAM only** and are never written to disk.
- On start, Javis loads every sign-in from the Cookies page (one per site), including those with Let Javis use it switched off, because that switch is about the AI. Typing an address takes you straight to the signed-in page.
- Turning the browser off loses any session you **did not save**. A session linked to a vault sign-in is saved back to the vault before the browser stops, but only when the last page load of that site was still signed in.

## Stops by itself when idle

When nobody watches the Browser page, or the dashboard tab is hidden, for more than **10 minutes**, Javis turns the browser off to give the RAM back. Opening the page starts it again in about a second, with the old tabs back in a "sleeping" state (they load when you click them). One device watches at a time: opening the page on another device shows a **Use it here** button on the first one to take it back.

Left idle the browser uses about 150 MB of RAM. Real sites such as Shopee or Facebook are much heavier, an estimated 100 to 250 MB per tab, hence the default limit of 6 tabs. The RAM in use shows in the three-dots menu. With less than 300 MB of RAM free, Javis does not start the browser and says why.

## On a phone

- The page opens in the **Phone** layout: the site sees a phone and fits the screen. Switch to **Computer** in the three-dots menu when the mobile site lacks a feature; the whole desktop page is then scaled down to fit.
- Tap to click, swipe to scroll, pinch with two fingers to zoom the picture (tap the % label to go back to 100%).
- The keyboard does not open by itself as in a native app. Tap a field on the page and the **keyboard** button on the toolbar lights up: press it to type. Vietnamese input (Telex, VNI, phone keyboards) comes out right.
- The tab list and the menu open as sheets that slide up from the bottom.

## Downloads

Files downloaded from a page are saved in the brain, under `attachments/browser/<date>/`, so they open right away in Javis's file viewer and can be attached to notes. Each file can be up to 200 MB.

The **Downloads** panel (download button on the toolbar) lists files by day, with an **In use** tag when a note, a project or a chat still points to the file. There you can:

- **Open** a file or **Delete** it. For a file in use, Javis asks again before deleting.
- Press **Clean up**: delete files older than 7, 30 or 90 days, or all of them. Javis first counts the files and the space it will free, then asks you to confirm. Files in use are always kept, even with All: delete those one by one. The real run deletes only the files shown in the preview, so a file downloaded meanwhile stays.
- Turn on **Auto delete files older than 30 days** to have Javis clean up every day (off by default).

Javis's automatic media sweeper never touches this folder: downloads go away only when you delete them or turn on auto delete.

## Safety

- The Browser page needs a **real dashboard sign-in**, like the Cookies and Terminal pages. An API token, even a full one, cannot open it, see its picture or save a sign-in from it.
- **The AI does not drive this browser.** It is yours. The AI keeps its own Playwright browser (Apps page) and gets sign-ins only through the Cookies page.
- Pages opened in it cannot call Javis itself (Javis's port on the machine) or the cloud metadata service (`169.254.169.254` and the like). Other ports on your local network stay reachable.
- No extensions, no saved passwords, no Google account sync.

## Getting a browser

Javis uses, in this order: the path in `JAVIS_BROWSER_PATH`, the Chromium downloaded on the Tools page (the lighter headless shell first), then a Chrome or Edge already installed on the machine. With none of these the page shows a button to the Tools page to download Chromium.

## Settings

| Variable | Meaning | Default |
|---|---|---|
| `JAVIS_BROWSER` | `0` turns the Browser page off on this machine | On |
| `JAVIS_BROWSER_PATH` | Path to the Chromium, Chrome or Edge to use | Found automatically |
| `JAVIS_BROWSER_IDLE_MIN` | Minutes without a viewer before it stops | `10` |
| `JAVIS_BROWSER_MAX_TABS` | Maximum number of tabs | `6` |
| `JAVIS_BROWSER_MAX_DOWNLOAD_MB` | Largest single download | `200` |
| `JAVIS_BROWSER_SEARCH` | Search address, `%s` is where the words go | Google |

## Technical details

Javis runs Chromium without a window and drives it over the Chrome DevTools Protocol through a pipe (`--remote-debugging-pipe`): on Linux and macOS no network port is opened. On Windows it uses a port on `127.0.0.1` instead, which pages in the browser cannot reach, and the browser sits in a Windows Job object: however Javis ends, a crash or Task Manager included, the browser ends with it. The picture comes from `Page.startScreencast` (JPEG, quality lowered automatically on a slow link); one frame travels to the dashboard at a time and the newest one waits its turn. Typing goes through a hidden text box: on every change the dashboard works out how many characters to erase and what to insert, so Vietnamese input methods and phone keyboards that rewrite a word mid-way still come out right.

Code: `server/browser_panel.py` (browser lifecycle, tabs, picture, input, loading and saving sign-ins), `server/cdp_client.py` (DevTools connection), `server/browser_downloads.py` (downloads, clean up), `server/routes/browser.py` (WebSocket `/ws/browser` and the `/browser/...` routes), page `dashboard/browser-panel.js` and `dashboard/browser-panel.css`. Spec: `docs/dev/2026-12-trinh-duyet-tren-javis-spec.txt`.
