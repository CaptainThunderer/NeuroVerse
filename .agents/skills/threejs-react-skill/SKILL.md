---
name: threejs-react
description: Build, debug and visually verify Three.js scenes and React Three Fiber applications, including GLTF assets, animation, batching, demand rendering, picking, quality and lifecycle. Use for browser 3D or React-to-3D integration; not ordinary React-only UI, native Godot work or geometry-placement diagnosis alone.
---

# Three.js + React

Agent-independent instructions for browser 3D. No prior conversation, tool namespace, model or mandatory MCP server is assumed. Use plain Three.js for existing plain scenes and React Three Fiber (R3F) for an existing React scene; this skill does not require converting either architecture into the other.

## Establish the current application

Read applicable project instructions and design/handoff/performance notes. Identify installed versions of `three`, React, `@react-three/fiber`, Drei and any postprocessing library; they evolve independently. Inspect package scripts, bundler/SSR boundaries, renderer, worker/state architecture, current server ownership and browser tests. Do not start a second conflicting server, stop the owner's server, run a production build or overwrite real saves merely to inspect a scene.

Verify uncertain APIs against the installed source/types and official version-appropriate documentation. Do not assume WebGL and WebGPU have identical postprocessing, shadows or capture paths. Keep application data/state rules separate from render objects and device-local quality preferences.

## Route to the needed depth

- **React, worker snapshots, batching updates, cached resources and demand frames:** [architecture and lifecycle](references/architecture.md).
- **Imported models, skeletons, animation spaces, picking and semantic layout:** [assets and interactions](references/assets-interactions.md).
- **AA, shadows, materials, effects, desktop/mobile and performance claims:** [rendering and performance](references/rendering.md).
- **Scene readiness, probes, actual canvas interactions, screenshots and tests:** [browser verification](references/verification.md).
- **Companion skills, browser tools, integration discovery and graceful fallbacks:** [tool routing](references/tool-routing.md).

For measured positioning/overlap/grounding, use the available **threejs-layout** skill or [its toolkit](https://github.com/breakerh/threejs-layout). Read its current instructions rather than duplicating or assuming its API. If unavailable, measure world-space bounds and relevant visible/deformed geometry directly. Bounding boxes alone cannot prove contact, walkability, visual style or correct actions.

## Working rules

1. Reproduce the actual failure before changing presets or architecture. A visible HUD is not a loaded 3D scene, a React prop is not proof that baked geometry changed, and a DOM button is not proof that canvas picking works.
2. Separate simulation, React lifecycle and GPU rendering. Frequent worker snapshots should not rebuild static furniture. Per-frame motion normally belongs in refs/`useFrame`, not high-frequency React state updates. Static batches must be rebuilt or updated when their actual inputs change.
3. Respect ownership: cached GLTF scenes are shared resources, one Object3D cannot have multiple parents, and skinned clones require correct skeleton binding. Clone mutable resources deliberately; dispose only what this owner created.
4. Keep the real scene coherent: navigation approach position, interaction target and pose anchor are different concepts. Pick semantic objects after batching, filter noninteractive overlays and validate cancellation/arrival behavior.
5. Verify appearance with real renders at the target camera, resolution and device-pixel ratio. Check console/network/shader errors too. A headless typecheck or low-resolution screenshot cannot establish 4K shadow quality.
6. Run focused meaningful checks, then broaden if new failures or cross-cutting changes justify it. Report scope: software browser timing, mobile emulation and a tiny spike are not real-phone performance for a complete game.

## Tools and deliverables

Use the host's current browser/debugging skill for application inspection; load its required instructions first. Use design, asset or image-generation skills only where relevant and available. Companion skills do not grant permission for external installs, publishing or account actions. Keep authenticated URLs, tokens, private logs and raw conversation history out of public artifacts.

Deliver native project changes with relevant test/render evidence and explicit remaining gaps. Generalise technical lessons in reusable skills; keep local machine paths, ports, story details, closed-source game code and commit conventions in project-local instructions. Never claim that a short fixture suite establishes full game parity.
