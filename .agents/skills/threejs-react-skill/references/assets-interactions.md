# Assets, transforms and interactions

## Measure the imported object

Verify source license/provenance, actual dimensions, origin, orientation, scale, animation clips and shipped resource size. Fit the selected asset to the intended footprint/surface; do not assume that its origin is its feet or centre. Keep the relevant source attribution and reproducible preparation steps; never commit download credentials or temporary authenticated URLs.

Refresh ancestor/descendant world matrices before measuring. A world-space vertical correction is not a local `position.y` increment under a rotated or scaled parent. Convert the desired world origin back to parent-local coordinates. Treat noninvertible transforms explicitly. Helpers should return derived values that can inform source layout rather than making production placement depend on runtime evaluation order.

Use `threejs-layout` for orthographic diagrams, AABB reports and placement helpers. Exclude debug helpers/lights and choose semantic entities. Use supported precise bounds for rotated/deformed geometry, updating the pose first. Hidden descendants, stale instance bounds, concave shapes and nested compositions can make AABBs misleading. A nested/concentric label is not proof that overlap is intended; a world envelope does not identify the mattress's top or the basin's cavity.

If an ambient model only needs a fixed pose, consider baking its evaluated skinned vertices into a static mesh and removing unused rig/animation data. Validate the resulting pose, normals, bounds and scale against the animated source; exporting bind-pose geometry can flatten or distort the intended silhouette. Compare actual shipped bytes and render cost, not polygon count alone. Recheck day/night readability after adding textures, and include newly shipped assets in the existing offline cache and credits.

## Characters

Inspect actual bone names, rest poses and hierarchy. Derive animation axes in a consistent local/model/skeleton space and test after actor rotation or appearance reconfiguration. Avoid asserting one world-quaternion component whose value changes with heading. Inspect the actual lying wrapper or deformed vertices when validating surface contact.

Clone skinned characters independently with an appropriate skeleton-aware utility. Shared source geometry is fine if not mutated unexpectedly; cloned skeletons, per-person palette changes and hair visibility must not leak across instances. Validate the creator and two simultaneous people, then rebuild/remove one and verify the other still renders.

Idle should be restrained and not slide the feet. Distinguish moving, seated, lying and waving states. Reduced motion should produce a deliberate static or restrained presentation rather than a forced loop. Ambient phase variation belongs to presentation, not authoritative RNG.

## Picking and behavior

Transparent water, lens borders, helper meshes and decorative overlays must not steal raycasts from their intended target. Check pointer propagation and semantic IDs after batching. Use the real canvas hit in tests; invoking an inspector/action directly bypasses this boundary.

Approach position, clicked object's centre and final pose anchor are separate. Walk beside a bed before lying down. If its frame is dismantled but a mattress remains, update visuals, picking and navigation coherently. A move request while asleep must cancel work, reset the pose/height, exit to a safe cell and then route. Do not leave a pending arrival callback that starts work after cancellation, or equate an unreachable route with already-at-target.

For furniture/water contact, validate the visible geometry at low/half/full levels and different camera angles. A translucent box inside a rounded basin can pass a coarse bounds test yet look wrong. Use a fitted surface when needed, without adding opaque sides/shadows or z-fighting.

Useful official references: [Box3](https://threejs.org/docs/pages/Box3.html), [Object3D](https://threejs.org/docs/pages/Object3D.html), [SkeletonUtils](https://threejs.org/docs/pages/module-SkeletonUtils.html), [Drei Clone](https://drei.docs.pmnd.rs/abstractions/clone).
