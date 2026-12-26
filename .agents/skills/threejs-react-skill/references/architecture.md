# Architecture and lifecycle

## React and authoritative state

Use a pure deterministic simulation/worker when the application needs it; do not make it mandatory for a small static scene. Commands mutate authoritative state, snapshots drive presentation, and worker navigation/action completion should have a clear contract. Rendering animation must not consume simulation RNG or alter save semantics.

Subscribe to the state slice each component needs. A clock update should not rerender the entire scene tree. Memoisation needs correct inputs and immutable boundaries; it is not a cure for stale props or mutating shared state. Avoid creating geometry, materials, colours or expensive data on every React render when they could be stable.

For Next.js/SSR, keep renderer/browser access inside the correct client boundary and effects. Consult the project's actual framework documentation; do not apply an old dynamic-import workaround blindly. Preserve the owner's dev server and development-only test constraints when present.

## Static batches are snapshots

Merged meshes and vertex colours bake transforms/material inputs at a particular time. If the creator's skin/hair/clothes props change but baked colours do not, inspect cache/effect dependencies and the batch rebuild path. A key tied to the complete appearance can be appropriate, but avoid unstable keys that remount on every simulation tick.

Keep animated skeletons, independently moving parts and dynamic visibility/material changes out of a static batch unless a deliberate update mechanism exists. Preserve per-piece identity when merging: material groups, triangle ranges or instance IDs must still map hits to semantic objects. A lower draw-call count that breaks picking or appearance is not a successful optimisation.

React Strict Mode can replay effects. Attach/detach imperatively created objects and inspector DOM symmetrically; cancel listeners/timers/animation frames and restore originals on cleanup. Do not dispose shared GLTF geometry/materials while cleaning a component-owned wrapper or debug panel.

## Async startup and identity

Guard asynchronous startup against effect cleanup and superseded requests. An abandoned effect must not install its worker snapshot, overwrite newer state or mark an unmounted scene ready. Exercise mount/cleanup/remount and a delayed initial snapshot; await a valid authoritative snapshot before enabling play.

Keys must be unique among siblings and stable for the intended lifetime. Two character subtrees can accidentally reuse a batch key; verify console warnings and rendered identity after appearance changes. Use remounting deliberately for baked inputs, not as a substitute for correct ownership.

## Continuation and recovery

When saves are in scope, distinguish exact device-local continuation from deliberate recovery checkpoints. Persist periodically and at useful lifecycle transitions; mobile browsers may terminate without completing unload work. Preserve position, time, pending action and death state as required, and resume paused when that is the product contract. Scope local data to the account.

Late upload replies must not replace newer local progress. Compare revisions/checkpoint identity, make server conflict checks atomic, and retain deletion tombstones until acknowledged. Do not mark failed deletion as synced. Test background/close, offline reopen, a new checkpoint, stale responses and explicit recovery separately. These are conditional application concerns, not a requirement to add a backend to every scene.

## Demand rendering

`frameloop="demand"` renders on invalidation, not merely because a ref changes. Invalidate after camera/control changes and material/mesh updates, and while walking, ripples, smoke, waving or idle animation remains active. Stop requesting frames when there is genuinely nothing moving. Visibility/background pause and reduced motion are separate choices.

Controls often integrate invalidation already; verify before duplicating loops. Do not call React `setState` every frame merely to force drawing. Start an imperative animation from a rendered state to avoid first-frame jumps. Test idle render counts, active motion and return to idle, rather than claiming zero idle work from a configuration string.

## Resource ownership

One Object3D can have only one parent. Loader caches can return the same scene/resource to multiple consumers. Clone wrappers/scenes appropriately; skinned characters need skeleton-aware cloning. Mutating shared material colours, visibility, geometry or skeletons can change a neighbour or creator unexpectedly.

Document owned vs borrowed resources. R3F auto-disposal, manually inserted primitives, loader caches and shared texture clones have different lifetimes. Dispose per-owner clones when done; leave shared sources intact. Observe resource counts over repeated mounts/appearance changes for a bounded plateau, not an absolute expectation of zero GPU resources.

Official starting points: [R3F performance](https://r3f.docs.pmnd.rs/advanced/scaling-performance), [R3F pitfalls](https://r3f.docs.pmnd.rs/advanced/pitfalls), [React effects](https://react.dev/reference/react/useEffect). Match installed versions.
