# Mobile search, contact controls and Reader regressions

The original mobile work used `c1ff32d`. For an isolated comparison against the clinical headings from #550, use that branch as the previous distribution. Compare the joint change against `c1ff32d` in mixed mode. The site is authored in `dist/`. Reuse the current stylesheet and Reader references when reviewing a later revision. All checks here intercept requests and serve local bytes. No test is intended to contact the practice, open chat or submit information.

## What changed

- On the home page, short landscape views and narrow layouts with large text use tighter spacing. A container query puts search before the non-interactive subtitle on compact landscape layouts. It places the fallback link in the same grid row before the Reader initializes. A narrow layout also reserves space for the wrapped opening hours before the live status arrives. On shorter screens the field follows the bar after a short scroll. Link order, font sizes and contact targets are preserved. Only an actual intersection between the input or result list and the contact links makes the bar yield pointer access. Empty wrapper padding does not count. Focusing the controls restores them. On a query or resize the Reader moves the results clear of the bar if necessary. It keeps keyboard focus in the list's visible area after reflow and resets stale list scroll for a new query.
- Back to top yields to intersecting topic links and search controls. Its enlarged tap area counts toward the intersection. Focus restores the button. The observers refresh on size and Reader changes without adding scroll-time layout reads.
- Action labels wrap within their own links. Where the navigation is narrower than 19 rem, the decorative icons give way to the labels and smaller corner radii keep wrapped text on its background. The clinic facts limit each linked value to the width of the column, including the social handle at enlarged font sizes in WebKit. The phone number keeps its left-to-right order, its digits and its original call target. The active transcript cue keeps the general focus outline during keyboard navigation.
- A table's scroll hint is hidden when all columns fit. Observing the table and its body covers both column resizing and changes to the available width. The default CSS hint remains available if the observer is unavailable.
- A template's inert owner document stores cached articles. Preparing an unmounted view no longer starts the portrait's fallback download. The visible picture still selects its own supported source.
- A height change leaves a search that is entirely above the viewport alone. This covers a browser toolbar moving while a reader has scrolled down without blurring the field. Entering a new query still runs the usual field and results positioning.
- On a dedicated watch page, the Reader first aligns the heading. When it has accepted a timestamp, including zero, it scrolls only the extra distance needed for the bottom of the player to clear the top of the contact bar by 8 CSS pixels. After navigation, a width change can refit the same focused, paused video. Rotation alone needs no second tap or seek. Height-only changes, zoom, playback, independent scrolling, a change of view or focus, and user input are excluded from the adjustment. Media events never initiate a follow-up scroll. The existing observer for the back-to-top target also covers video elements with native controls, including those in the expanded guide. The contact bar remains available. In very short views a targeted player can shrink to accommodate enlarged controls and the bottom safe area. The minimum height in that cap is 96 CSS pixels.
- Previous production assets remain accessible to tabs opened before the update. Relative to the clinical branch, HTML changes are limited to asset paths and their matching integrity attributes. Check the generated manifest after any future asset change.

## Reproduce

From the repository root use the Python and Playwright dependencies in the README. Install Chromium and WebKit with Playwright, or pass `--chromium /path/to/chromium` to use an existing Chromium executable. Keep the comparison checkout complete, including `docs/semantic-changes.json`.

```sh
python tools/validate.py --compare-visible ../before/dist --semantic-upgrade --headers 4096
python tests/browser_smoke.py dist --compare ../before/dist
python tests/reader_paths.py dist
python tests/reader_mutation.py dist
python tests/mobile_video_history.py dist
python tests/reader_delivery.py dist --engines chromium --output /tmp/reader-delivery.json
for engine in chromium webkit
do
  python tests/mobile_css.py dist --engine "$engine" --log "/tmp/mobile-$engine.json"
  python tests/mobile_reader.py dist --engine "$engine"
  python tests/mobile_video.py dist --engine "$engine"
  for motion in reduce no-preference
  do
    python tests/mobile_search.py dist --engine "$engine" --motion "$motion"
    python tests/mobile_topics.py dist --engine "$engine" --motion "$motion"
  done
done
```

Use the CSS, Reader and topic tests with `../before/dist --baseline` to inspect the old behavior. The search test asserts the fixed behavior directly. The 568 by 320 baseline failure occurs when a tap on the field or first result hits consultation instead. The tests sample actual viewport coordinates so Playwright cannot repair the overlap by scrolling a target first. They check all three contact links before any search interaction. For the largest text on the shortest screens they also check that both the input and all contacts are usable after a manual scroll. The topic test waits for initialization and measures inside the actual link/button intersection.

Text enlargement changes the root font size. The fallback fixture changes the declared AVIF type for a single test. Neither method reproduces every browser or OS setting. Confirm the actual iOS keyboard, orientation, safe-area insets and pinch zoom on a device before drawing conclusions about them. The project's historical 50,000-byte header simulation is separate from the current 4,096-byte comparison. Inspect the reported fetch margin with actual response headers for deployment.

## Timed player and reading position

Use the new tests from this checkout with an earlier dist path to reproduce the bug. Use the PR base for a production comparison. Earlier experiments used a local, unpublished intermediate revision for the video-only comparison.

- Run `python tests/mobile_video.py ../before/dist --engine chromium --baseline` and repeat with WebKit. The baseline flag records geometry failures. Both modes still require actual video readiness, the requested time, focus, and a paused player. Candidate mode also checks the visible player, clearance and hit targets. Three probes at 20%, 50% and 80% of the player width sample the horizontal strip 20 CSS pixels above the bottom. This identifies the native video host. A hit on the host does not prove which native control a particular OS exposes there.
- The test rotates each focused player from portrait to landscape at a fixed timestamp and checks cancellation after manual scrolling. It also includes the four individual videos, a campaign URL, the expanded guide, chapters including zero, large text, and one untimed reference. A short landscape viewport can lose sight of the heading to make room for the requested frame. Untimed navigation keeps the original heading alignment. The tests do not enforce any particular scroll offset across fonts or engines.
- The Chromium history check holds video delivery, wheels the document away, releases the real local media, opens another chapter, then checks the positions after Back and Forward. The resize check in `mobile_search.py` changes height only. A full orientation change can also trigger the browser's own focus scrolling.
- On a physical iPhone with a private test copy, open `/video-saeed-ghezelbash-kurdish-patient-review?t=7` then expand the guide and choose the 4-second chapter. Also try `/video-saeed-ghezelbash-jalupro-vs-profhilo?t=7` in landscape. Check play, scrub, captions, return navigation and toolbar changes. Confirm that the chat and call links remain visible without activating them. With the iOS keyboard open, check search and result selection before and after a rotation.

## Keeping open tabs usable during a rollback

Keep immutable files used by any version that may still have open tabs. Returning to a previous HTML snapshot alone can leave a newer tab without the matching deferred guide. Its source signature check rejects an incompatible homepage, so expanding the guide can fail until the tab reloads.

For a return from the combined version to the original public version, retain the newer stylesheet, Reader script, guide, guide metadata and search index at their existing fingerprinted URLs. Derive the filenames and digests from the version being withdrawn. If only the mobile changes are withdrawn and the clinical guide stays in place, only the two newer UI files are additional. Keep the restored pages on their original references. Verify the compatibility URLs, check the integrity plan and refresh the manifest from the resulting files. Exercise expanding an already-open article, searching, navigating home, following a clinical link, going back and forward, and reloading before switching traffic.
