# DekuDeals Home Assistant

A Home Assistant custom integration for synchronizing a public DekuDeals collection and tracking physical game copies and loans.

**Latest published beta: [`v0.4.24-beta.2`](https://github.com/kraroed/ha-dekudeals/releases/tag/v0.4.24-beta.2) (published 2026-11-30).** Its tag resolves to main commit `131ca0bdb641506b68d26a84c700c1ece9100413`.

**Next beta candidate: `0.4.24-beta.3` (not yet published).** This candidate includes the follow-up reconciliation fix from PR #39: a source-row fingerprint bucket that disappears completely is now treated as an ambiguous count reduction, preventing an existing physical copy from being silently reassigned to a newly appearing source row. The regression test uses synthetic records and verifies that unaffected copy associations and active-loan data remain intact. Python, Home Assistant, and HACS checks passed on the PR #39 head before merge. The fix is merged to main at `5b72cabb54621643a4c79397d432f51fb4556219`; post-merge workflow results have not yet been confirmed. The fix has not yet been installed and live-tested in Home Assistant.

The older `v0.4.24-beta.1` tag points to an earlier main-branch commit whose manifest reports `0.4.22`; it does not contain the inventory-persistence and reconciliation fixes. Do not use that tag to validate those fixes.

Beta.2 includes the reviewed inventory-persistence, conservative duplicate reconciliation, TheGamesDB cooldown, artwork-refresh coordination, refresh-scoped reconciliation handling, bounded failure diagnostics, and regression-test changes. Initial live Home Assistant OS validation after beta.2 installation confirmed inventory counts persist across restarts and artwork refreshes, with no unmatched copies, review items, or unexpected lending-history events. The ambiguous duplicate-count-reduction scenario was deliberately not tested against the live collection to avoid altering user data.

This remains a beta because the public DekuDeals JSON export is undocumented and live validation does not cover every possible collection-change scenario.

Version 0.4.21 improves artwork coverage for DLC and makes TheGamesDB lookup outcomes diagnosable. DLC parent artwork inheritance now resolves missing or `Unknown` item platforms using the configured console, and only reuses a verified parent cover from the same platform. TheGamesDB lookups now expose explicit per-item statuses for missing API keys, platform mapping, provider/network failures, exact-title misses, and covers that fail verification. Transient failures remain eligible for retry, while definitive misses retain their retry interval. The Artwork URL Coverage sensor now includes bounded counts and samples grouped by lookup status.

Version 0.4.20 adds persistent Home Assistant notifications for `dekudeals.refresh_artwork`. The notification updates when the service is called, when the forced refresh starts, and when it completes or fails, so progress is visible without searching the logs.

Version 0.4.19 adds service-boundary diagnostics for `dekudeals.refresh_artwork`, logging when the service is received, which config entry is selected, whether the refresh completes, and any exception raised by the handler.

Version 0.4.18 adds exact-title, exact-platform TheGamesDB lookups for DLC parent games that are not present in the collection. Verified parent front covers are cached and reused across matching DLC, with bounded lookup volume and retry intervals. Existing verified standalone DLC artwork retains priority.

Version 0.4.17 adds detailed missing-artwork diagnostics, including counts and sample titles grouped by reason. Version 0.4.16 fixes a missing import that caused metadata enrichment to fail when applying verified parent-game artwork to DLC. Version 0.4.15 introduced conservative artwork inheritance: DLC can reuse a verified parent game's cover only when the DekuDeals item page explicitly identifies the parent. Standalone verified DLC covers retain priority, and inherited artwork is marked with `artwork_inherited: true`.

Version 0.4.14 adds the Artwork URL Coverage diagnostic sensor, reports its value as a Home Assistant percentage measurement, and retries transient TheGamesDB lookup failures on the next collection refresh instead of suppressing them for seven days. Definitive no-match lookups retain the normal seven-day retry interval.

Version 0.4.13 fixes incomplete artwork downloads by reading the complete upstream image stream in bounded chunks, enforcing the 8 MiB limit during streaming, and asking upstream servers and caches not to transform the original image bytes. This preserves sharp, fully loaded cover art in Lovelace.

Version 0.4.12 fixes the artwork proxy's Home Assistant request context so signed artwork URLs are served correctly.

Version 0.4.11 adds in-app artwork diagnostics to help distinguish provider/CDN failures from Lovelace display issues.

Version 0.4.10 restores TheGamesDB artwork through the signed, same-origin Home Assistant proxy. The proxy follows up to three redirects only when every destination remains an approved HTTPS TheGamesDB front-cover URL. It validates image content types and enforces an 8 MiB response limit. Collection data, cached artwork metadata, physical inventory, loans, and lending history are preserved.

Version 0.4.8 serves TheGamesDB front-cover images through a signed, same-origin Home Assistant endpoint. This avoids direct CDN image requests from the Home Assistant app while restricting the proxy to approved HTTPS front-cover URLs. Redirects are disabled, and image content type and response size are checked. The original cached image URLs, collection data, and physical inventory remain unchanged.

Version 0.4.7 improves TheGamesDB front-cover selection and adds the `dekudeals.refresh_artwork` service to retry cached artwork lookups on demand. Artwork refresh runs a normal collection refresh to apply newly enriched collection data. It preserves locally stored physical-copy records, loans, lending history, and previously verified covers unless their source data is explicitly updated. Metadata enrichment now processes up to 50 items per refresh. TheGamesDB HTTP errors are logged with their status code without exposing API credentials.

Version 0.4.3 excludes large collection and inventory list attributes from Recorder history. These attributes remain available in live entity state for the Lovelace card, while count values and small status attributes continue to be recorded.

Version 0.4.2 retries previou