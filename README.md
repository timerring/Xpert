# Xpert

An independently implemented Chrome Manifest V3 extension for managing mutes on X (Twitter), keeping a local post archive, and finding pages you previously visited on X.

See the [Privacy Policy](PRIVACY.md) for details about local data handling and X requests.

## Features

- Injects one-click buttons into timelines, search results, follower/following lists, notifications, hashtags, communities, engagement lists, and profiles
- Mutes accounts using the signed-in X session while preserving follows[^why-mute]
- Offers **Undo** for 10 seconds after a one-click mute; hovering or focusing the prompt keeps it available
- Provides **Unmute** beside each local ledger entry, with progress, error feedback, and removal after X confirms success
- Imports bulk account lists from text, X links, CSV, or JSON
- Processes queued accounts through background profile tabs, with stop, retry, and run-history support
- Stores a Mute ledger for each detected X `@handle`
- Supports ledger search, full JSON exports, selective restore, and local data cleanup
- Stores extension settings and mute records in `chrome.storage.local`
- Adds native muted words in batches, with a preview, duplicate detection, pause/resume, and per-word results
- Opens a muted-word draft from text selected in a post, with X's native scope and duration controls
- Reads, searches, edits, and removes words from the signed-in account's native muted-word list
- Imports your official X archive into **My Posts** for local date filtering, text search, and JSON / Markdown export
- Records actively visited X posts, profiles, and search pages after you enable **Browsing History**, with local text search, browsing-date filters, and JSON / Markdown exports

### Why Mute Instead of Block?

| Difference | Mute | Block |
| --- | --- | --- |
| Posts shown in your timeline | Generally hidden | Generally hidden |
| Can the account follow you? | Yes | No; blocking also makes both accounts unfollow each other |
| Can the account interact with your posts? | Yes | No |
| Can the account send you Direct Messages? | Possibly; muting does not change Direct Message permissions | No |
| Will the account know? | No notification, and muting is invisible to the muted account | No notification, but the account can discover the block by visiting your profile |
| Can the account see your public posts? | Yes | **Currently yes**, but it cannot interact with them |
| Best suited for | Noisy or irrelevant content when you do not want to disrupt the relationship | Harassment, malicious interaction, or a clear boundary against contact |

The final row reflects this project's product rationale; the behavior rows are based on X's official documentation.[^x-sources]

## Local Installation

1. Open `chrome://extensions`.
2. Enable **Developer mode** in the top-right corner.
3. Click **Load unpacked**.
4. Select this repository's directory.
5. Open or refresh [X](https://x.com).

Before using the bulk queue, make sure you are signed in to X. The queue creates inactive temporary tabs and closes each one after processing the account.

### Undo a Mute

After clicking Mute, select **Undo** in the confirmation prompt to unmute the account and restore the original post when it is still on the page. Each account has its own prompt. After a prompt expires, open **Mute Ledger** and click **Unmute**. The ledger creates a temporary X profile tab, uses your signed-in session, and closes the tab when finished. Refresh open X pages to update their timelines after using the ledger. Older records saved before the signed-in account was identified offer **Open on X** for unmuting through X's profile menu.

X request failures keep the ledger entry available for retry. Local record failures are reported separately from successful actions on X. **Clear Mute Ledger** only clears local records; use **Unmute** to change the account's status on X.

### Native Muted Words

Select text in a post to see **Mute word** and **Ask Grok**. **Ask Grok** opens X's lower-right Grok drawer and adds the selection to its draft, appending to an existing draft for follow-up questions. Review or extend the draft and send it with Grok's own controls. Grok accepts selections up to 10,000 characters, while Mute word appears for phrases within X's 140-character limit. The drawer must be available for your X account and window layout.

Open **Muted Words** in the Control Center and connect to your signed-in X account. Paste one word or phrase per line, select **Preview words**, and review the terms and target account before choosing **Apply**. Each batch accepts up to 100 unique phrases of up to 140 Unicode characters each. Spaces inside phrases, Chinese text, hashtags, mentions, and emoji are preserved. Every word is checked against the current X list before adding it. Matching existing words are skipped, keeping their original settings.

Choose Home timeline, notifications, or both. The notification audience can be everyone or people you do not follow. Durations match X: forever, 24 hours, 7 days, or 30 days. When editing an existing word, **Keep current expiry** preserves its current expiry time. X applies these rules to the account; search results can still contain the words. See [X's native muted-word documentation](https://help.x.com/en/using-x/advanced-x-mute-options).

To start from a post, select text within its body and click **Mute word**. Xpert opens a draft in the Control Center for review. Adding the word requires the explicit **Apply** action there.

Batch processing is sequential. An error pauses the batch with its progress retained. After resolving a login or rate-limit issue, resume to reconcile the current X list and continue. Browser restarts leave unfinished work paused for review. Pause takes effect after the current request finishes. The list supports search, editing, and reviewed removal of up to 100 selected words. **Clear batch results** clears the local batch record; the native rules remain on X.

Native word rules live on X. Xpert's JSON backup covers the existing local account ledger and settings; manage native words through **Muted Words** or X's settings. Keep the same X account signed in while a batch is running.

### My Posts: Local Archive

Open **My Posts** in the Control Center. Request and download your archive through [X's archive settings](https://help.x.com/en/managing-your-account/how-to-download-your-x-archive), then choose its ZIP file, its extracted folder, or the account and post data files together. You can also import a JSON export created by **My Posts**. Review the archive account, date span, valid posts, and warnings before importing.

The local library belongs to one stable X account ID. Repeated imports merge posts by their string ID. Export and clear the library before importing a different account. Importing preserves the existing library if the save fails.

Filter by inclusive start and end dates in your device's time zone or UTC. Choose original posts, replies, quotes, and reposts separately. Text search matches literal text locally, including Chinese and emoji. JSON and Markdown exports contain every matching post across all result pages. My Posts JSON exports can be imported again, including exports of a selected range.

The library saves post text, timestamps, links, reply/quote references, and media links. Keep the original X archive for image and video files. Media links require an internet connection and may later become unavailable. Long-form data that can be joined by an explicit post ID is merged into the post; unsupported data is reported for inspection. The displayed date span describes imported records, and an archive snapshot or search result cannot prove that every historical post is present.

Import limits are 128 MB per account/post data file, 256 MB of selected data, and 200,000 post records per import. Media files inside ZIPs are skipped. Extract ZIP64 or split archives first and select the data folder. The importer checks the selected ZIP entries' sizes and checksums before presenting the preview.

Posts are stored in an independent IndexedDB database on this device. **My Posts** exports and **Clear local post library** apply to this database. The existing **Backup & Restore** page continues to manage mute records, queue history, and settings. Keep a downloaded JSON export as a separate backup before uninstalling the extension or clearing its data.

This version imports local files. Online timeline retrieval is being investigated separately; see the [read-only investigation](docs/online-posts-investigation.md) for observed pagination behavior and remaining coverage limits.

### Browsing History

Open **Browsing History** in the Control Center and enable recording. Xpert records supported post details, profile pages, and search pages when they are visible in the active tab. The popup shows recent pages and links to the complete history. Recording starts from pages you visit after enabling it; refresh existing X tabs after installing this version.

Each visit saves its canonical X URL, page type, author or profile handle when available, and browsing timestamp. A post saves the body that X has loaded for that specific post; replies and quoted posts keep their own identities. Profiles save the displayed name and bio, while searches save the query and selected search category. Pages whose content is still loading keep their link and receive text when it becomes available. Only supported X pages participate; timeline impressions, Direct Messages, and other websites remain outside this feature.

Search literal text, titles, authors, and links locally, then filter by page type or inclusive browsing dates in your device's time zone or UTC. Repeated visits appear together with the latest visit and a count. Date filters apply to each visit, so revisiting an older post still appears under the day you opened it. JSON and Markdown exports contain every matching visit across all result pages, including individual timestamps. History exports are separate from **My Posts** and the mute/settings backup.

Recording starts disabled and can be paused at any time. Choose a retention period of 30 days, 90 days (default), or Keep until cleared. The history holds up to 20,000 visits, removing the oldest visits as needed. The history page supports deleting selected results and clearing the full history. Pausing keeps saved visits available for search and export. Local history uses a separate extension IndexedDB database and stays on your device; exported files remain under your control. Incognito pages are excluded.

Saved text represents what was loaded during your visit. Open or expand a post to save more of its text. Media files and previously unrecorded page bodies require their original sources. Xpert reads the current page through its existing X site access; this feature uses the existing permission set.

## Development and Validation

No build step is required; Chrome can load the repository directly.

```bash
node --test
find src -name '*.js' -exec node --check {} \;
```

The browser layout regression checks rendered alignment across 46 viewport sizes,
11 CSS zoom levels, and five display densities, plus resizing, animations, themes,
scrolling, native control replacement, and shortcut settings. With Playwright and
its Chromium installed, run:

```bash
node scripts/check-shortcut-layout.cjs
node scripts/check-undo-mute.cjs
node scripts/check-keywords.cjs
node scripts/check-posts.cjs
node scripts/check-posts-ui.cjs
node scripts/check-history-store.cjs
node scripts/check-history.cjs
node scripts/check-history-ui.cjs
node scripts/check-history-extension.cjs
```

Set `PLAYWRIGHT_MODULE` to an existing Playwright module path and `CHROME_PATH` to
an existing Chrome executable to use a local browser installation. CSS zoom and
display density checks cover scaling geometry; manual browser zoom and real X
page checks complement this synthetic fixture.

The undo regression uses mocked X requests and Chrome messaging to exercise success,
request failures, retries, rapid clicks, prompt expiry, and the ledger UI without
changing real X accounts.

The keyword regression also uses mocked requests. It checks batch reconciliation,
scope and duration parameters, account changes, partial failures, text selection,
and responsive controls. The native endpoint contract was checked against X's
current muted-word settings page and its loaded client code on November 7, 2026.

The post checks use synthetic archives and a fresh IndexedDB database. They cover
ZIP validation, precise post IDs, Unicode text, time-zone boundaries, duplicate
imports, atomic rollback, cross-tab updates, a 10,000-post library, filtered export
and restoration, and responsive layouts. UI screenshots use synthetic posts.

The history checks cover active-page capture, SPA navigation, exact post and
profile attribution, delayed text and emoji, revisits, inclusive browsing dates,
local exports, concurrent writes, retention, quota failures, and deletion while
captures are pending. A fresh Chromium profile also loads the complete extension
against synthetic X pages to verify real Chrome messages and IndexedDB storage.
The history UI is checked at 48 viewport sizes; screenshots contain synthetic data.

## Automated Releases

PRs targeting `main` run the Node tests, Chromium regressions, and package validation in **CI**. Use Conventional Commit titles when squash merging, such as `fix: ...` for a patch or `feat: ...` for a minor release.

Release Please tracks versions from v0.2.6 and maintains a release PR with the version in `manifest.json`, its own version metadata, and the changelog. Review the proposed version and merge the release PR after its checks pass. The **Release** workflow creates a tag and draft, tests the tagged commit, then uploads the ZIP and `SHA256SUMS` before publishing the draft.

GitHub Actions needs **Allow GitHub Actions to create and approve pull requests** in this repository's Actions settings. The workflow uses that permission to create release PRs. It dispatches read-only CI on the release branch so the bot's approval-gated PR event is not needed for the checks.

If testing or publication fails, rerun the failed jobs. You can also run **Release** manually on `main` to retry the draft for its current version. For local packaging from a clean checkout:

```bash
python3 scripts/package-extension.py dist
(cd dist && shasum -a 256 -c SHA256SUMS)
```

With store automation enabled, **Release** sends the published ZIP to the **Chrome Web Store** workflow for review. It verifies the tag, checksum, packaged files, and permission changes before submitting. Google publishes after approval. For a read-only check or manual retry, run **Chrome Web Store** from `main` with the latest release tag. See the [store setup and recovery guide](docs/chrome-web-store.md).

For an unpacked local update, extract the verified GitHub Release ZIP into the fixed `dist/Xpert` directory and reload Xpert in the browser.

## Implementation Notes

X is a continuously changing single-page application. The extension prefers relatively stable `data-testid` attributes and URL structures to identify page elements, and uses `MutationObserver` to support infinite scrolling and in-app navigation. Mute and unmute actions use X's web-session endpoints, so results, rate limits, and account permissions are determined by X. These endpoints and page structures may change. Storage mutations run serially in the extension service worker so concurrent UI and queue operations preserve each other's updates.

Native word requests also require X's current client transaction metadata. A bundled script on X settings pages calls the already-loaded, cached X metadata adapter for four fixed keyword endpoints. It returns only a request identifier to the isolated content script. Account checks, credentials, fixed request URLs, and all batch logic remain in the isolated script and service worker. The adapter uses X's internal module interface; a change to that interface pauses processing with an update/refresh message. Xpert bundles its own code and adds no remote script loader or code evaluator.

This project independently implements publicly described product behavior. The selection toolbar uses the native X Mute and Grok icon paths to identify those platform actions.

[^why-mute]: This extension uses Mute because it removes unwanted posts from the timeline without unfollowing the account or disrupting an existing social connection. Block remains the stronger option for safety, harassment, or firm contact boundaries.
[^x-sources]: Sources: X Help Center — [How to mute accounts on X](https://help.x.com/en/using-x/x-mute) and [Blocking on X](https://help.x.com/en/using-x/blocking-and-unblocking-accounts).
