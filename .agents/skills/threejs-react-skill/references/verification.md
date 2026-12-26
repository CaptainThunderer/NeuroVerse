# Browser verification

## Readiness and observability

Use a development-only scene probe where useful: renderer, scene, camera and semantic entity IDs, exposed only in permitted test/dev builds. Do not expose account data or powerful debug mutation endpoints in production. Await the selected scene/zone, loaded assets and relevant entities rather than only a resource HUD or a fixed delay. A transient chunk/HMR error can be a dev readiness/concurrency problem; investigate before changing simulation logic.

Collect console/page errors, shader failures and failed asset/network requests. Inspect the actual frame and state after an interaction. Use the current browser automation/debugging skill and its page-targeting rules; do not assume a specific assistant tool namespace. Keep tests on an isolated server/port/test data setup if the project requires that. Never stop the owner's server or run a production build when it is explicitly forbidden.

## Test the boundary that broke

- Creator appearance: change real controls, then inspect actual colours/geometry/hair visibility and a render. Checking only store values misses a stale static batch.
- Clones: render two characters/flats, mutate or unmount one, verify the other is intact.
- Picking: click the actual projected canvas location and verify the intended semantic object/action; include decorative water and merged geometry cases.
- Sleep: use the object's menu, approach a reachable bedside cell, verify deformed body contact/lying wrapper, then real ground click or keyboard movement and eventual arrival. Cover dismantled support and Stop/natural completion when touched.
- Async startup: interrupt an initial load, remount, and delay worker/asset responses; verify only the current session becomes ready and no stale callback installs old state.
- Demand rendering: observe no unnecessary idle renders, ongoing active motion, correct invalidation after a material update and return to idle. A configured `frameloop` value is not sufficient evidence.
- UI overlays: verify open/switch/close keeps canvas bounds/camera stable; test backdrop/Escape/focus, no background walking, scroll and narrow layouts.
- Offline/save work: distinguish device continuation, recovery checkpoints, asset cache and account session. Use synthetic accounts/test mail/database; verify stale writers/tombstones/conflicts if changed. True production offline installation is not established by cutting only API requests in a hot-reloading dev page.

## Meaningful assertions

Prefer geometric/state invariants over arbitrary screenshots or one quaternion component: feet/back vs intended surface, world-space bounds, reachable cell, changed rendered appearance and unchanged other clone. Use stable identities and actual loaded geometry. Screenshot comparisons need stable fixture/camera/quality and reasonable animation control; do not hide real failure behind huge tolerances or tests that mirror implementation constants.

Run relevant typecheck/lint/unit/browser checks. A material-only change may need focused visual/lifecycle verification rather than a full campaign; a state/worker rewrite warrants broader tests. When a case fails, inspect trace, console and readiness before repeatedly broadening/retrying. Report exact profiles and remaining limits: browser mobile emulation is not physical-device GPU, touch, thermal, haptic or store/export validation.

Capture and inspect orthographic diagnostics for layout **and** the actual perspective game. A good AABB report does not prove the art has the intended style, lenses are readable or model contact looks convincing.
