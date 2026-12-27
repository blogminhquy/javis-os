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
- **Star** at the end of the address bar: bookmarks the page you are on (in the three-dots menu on a phone).
- **Save sign-in chip:** stores the session of the page you are on in the Cookies page. When the vault already has a sign-in for the site, the chip shows its name.
- **Puzzle piece:** the list of extensions. Extensions that are on get their own icon next to it, at most 4 (in the three-dots menu on a phone).
- **Download button:** opens the Downloads panel.
- **Three dots:** switch the page layout between Computer and Phone, copy the selected text, open the Cookies page, see the RAM in use, and Turn off the browser.
- **Tab strip** under the toolbar, at most 6 tabs. A page that opens a new window (a `target=_blank` link, a "Sign in with Google" button) gets a new tab.

The page has no page header (since 2026-12-14 no page has one): the rail already says Browser, so that height goes to the web page.

**Start page.** A blank tab (right after the browser starts, or after New tab) shows a large address box in the middle; type and press the arrow or the Go key on a phone keyboard. On a computer the box takes the keyboard at once; on a phone the keyboard comes up when you tap the box, or right after New tab. When an address is refused, the start page comes back with what you typed. Each tab keeps its own text, so a new tab always starts with an empty box. A blank window a web page opens itself (a receipt, a print preview) gets no start page over it, since the page may have written into it.

Page dialogs (alerts, confirmations, text prompts, "leave this page?") show as a Javis popup with the same text and buttons.

## Bookmarks

- **Save:** press the star and the page is saved at once. The small form that opens renames it or puts it in a folder; ignore it if you need neither.
- **Open:** on a computer the bookmarks form a bar under the address bar; drag them to change the order or drop them into a folder. On both computer and phone, a new tab shows your bookmarks as tiles.
- **Bring them from Chrome:** in Chrome, Edge or Firefox open the bookmark manager and choose Export bookmarks. In Javis open the list of bookmarks (the arrow at the end of the bar, or the three-dots menu on a phone), press **Import** and pick that file. Bookmarks you already have are skipped.
- Deleted one by mistake? Press **Undo** on the notice.

Bookmarks are stored on the machine that runs Javis and are shared by every brain and every device that opens the dashboard.

## Extensions

Chrome extensions can be installed in Javis's browser (uBlock Origin Lite, Bitwarden or Google Translate, for example):

1. Press the puzzle piece, then **Open Chrome Web Store**, find the extension and open its page. An **Install in Javis's browser** button shows right on the page. You can also paste the extension's link into the box in the list, or install from a `.crx` or `.zip` file.
2. Javis downloads it, checks its signature, then says what the extension is allowed to do. Nothing is installed until you press **Install**.
3. The first extension makes the browser open again once, with your tabs and sign-ins kept. A page that was already open needs a reload before the extension works on it.

In the list you switch each extension on or off, update it, open its settings or remove it. Javis does not update extensions by itself: press **Update** when you want to; if the new version asks for more access, Javis asks you again.

This needs the **full Chromium** (a download of about 210 MB) or a Chrome or Edge installed on the machine, because the light version cannot run extensions. Without one, the list of extensions shows a **Download** button. While an extension is on, the browser runs the full version and uses more RAM; with every extension off, the next start goes back to the light one.

Good to know:

- **Install only what you trust.** Many extensions can read and change every page you open, signed-in pages included. Javis shows you what an extension may do but cannot check what it does inside.
- Extensions cannot read files on the machine, cannot call Javis, and cannot open addresses of the machine that runs Javis (`localhost`, `127.0.0.1`).
- So while an extension is on, you cannot open those addresses in a tab either. To open one, turn every extension off, then stop the browser and start it again. Other addresses on your network open as usual.
- Two ways stay open: the machine's own address on your network, and another name that points to `127.0.0.1` (a public domain, or a name in the machine's hosts file). Other services on that machine should still have a password.
- When the machine that runs Javis goes online through a proxy on itself, set by a PAC file or in the Linux network settings, pages may not open while an extension is on. Turn the extensions off and start the browser again to go back to normal.
- An extension's settings and data are on the disk of the machine that runs Javis and outlive the browser. Removing the extension deletes them. The tabs' cookies still live in RAM only.
- What does not work: extensions made for the old standard (Manifest V2), any part that needs a program installed on the machine, and files an extension downloads by itself (files you download from a web page still go to the brain).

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
- Pages opened in it cannot call Javis itself (Javis's port on the machine) or the cloud metadata service (`169.254.169.254` and the like). Other ports on your local network stay reachable (stricter while an extension is on, see Extensions).
- No saved passwords, no Google account sync. Extensions are there only when you install them (see Extensions).

## Getting a browser

Javis uses, in this order: the path in `JAVIS_BROWSER_PATH`, the Chromium downloaded on the Tools page (the lighter headless shell first), then a Chrome or Edge already installed on the machine. With an extension on, the full version comes first. With none of these the page shows a button to the Tools page to download Chromium.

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

Javis runs Chromium without a window and drives it over the Chrome DevTools Protocol through a pipe (`--remote-debugging-pipe`): on Linux and macOS no network port is opened. On Windows it uses a port on `127.0.0.1` instead, which pages in the browser cannot reach, and the browser sits in a Windows Job object: however Javis ends, a crash or Task Manager included, the browser ends with it. The picture comes from `Page.startScreencast` (JPEG). Javis measures the delay and speed of the link to the dashboard and sends just as many frames as that link carries: the newest frame waits its turn, older ones are dropped, and frames get lighter while a page moves on a slow link. Scrolling and mouse moves are merged before they are sent, so the page stops when your hand stops. Typing goes through a hidden text box: on every change the dashboard works out how many characters to erase and what to insert, so Vietnamese input methods and phone keyboards that rewrite a word mid-way still come out right.

Code: `server/browser_panel.py` (browser lifecycle, tabs, picture, input, loading and saving sign-ins), `server/browser_stream.py` (pace of the picture, merging of input), `server/browser_bookmarks.py` (bookmarks), `server/browser_extensions.py` and `server/browser_ext_host.py` (extensions), `server/cdp_client.py` (DevTools connection), `server/browser_downloads.py` (downloads, clean up), `server/routes/browser.py` (WebSocket `/ws/browser` and the `/browser/...` routes), page `dashboard/browser-panel.js`, `dashboard/browser-marks.js`, `dashboard/browser-exts.js` and `dashboard/browser-panel.css`. Spec: `docs/dev/2026-12-trinh-duyet-tren-javis-spec.txt`.
