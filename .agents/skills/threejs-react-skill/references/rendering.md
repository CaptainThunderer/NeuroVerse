# Rendering quality and performance

Screen resolution, DPR/internal render scale, MSAA/postprocess AA, shadow-map texels, filtering and material/shader frequencies are separate budgets. Inspect the actual active renderer and render targets, including independent canvases used for creator/lenses. An antialiasing constructor option or high-resolution screenshot alone does not establish high quality.

## Shadows and camera framing

Measure the scene bounds and aim the light target at the actual scene, not an assumed origin. Fit the directional shadow camera to relevant casters/receivers and update its projection after changing frustum settings. Check near/far, map size, bias, normal bias and the installed renderer's shadow implementation. A clipped rectangle can be a misaligned light frustum rather than insufficient map resolution; sawtooth edges can mean too many world metres per texel. Raising resolution without fitting the useful area wastes memory/work.

Check normal gameplay, close zoom, day/night, known adjacent scenes and the actual high-resolution device viewport. Keep the intended low-poly facets; AA is not a reason to smooth all normals. Verify postprocessing does not add blur, ghosting, banding, broken transparency or washed-out dark scenes. Tone mapping and colour-space defaults change across Three.js versions, so inspect configured and installed behavior.

## Resources and budgets

Reuse shared geometry/materials safely; merge compatible static objects or instance repeated effects where measurements justify it. Avoid a DOM sprite or draw call per puff when an appropriate instanced billboard effect will do. Preserve picking, shadow participation and dynamic updates. Small decorative pieces need not all cast shadows if the visual difference is negligible and the project accepts it.

Use repeated textures at an intentional world scale. Generate mipmaps where supported and choose anisotropic filtering for oblique surfaces; increasing texture resolution alone may increase shimmer. Test lower quality without optional normals/effects. Ship the selected models/maps rather than entire source libraries, with content-addressed URLs/provenance when appropriate. If the app has a service worker, update its actual asset/precache contract and test loaded/offline resources without exposing source credentials.

Dynamic resolution needs bounded levels/hysteresis rather than oscillating render-target allocations. Do not derive a mobile-performance guarantee from device names, desktop emulation, a small spike or software-rendered browser timings. Mobile and PC can reasonably have different budgets; graphics preferences generally belong to the device rather than a server account schema.

## Measure the correct thing

Capture draw calls/triangles/resource counts from the renderer and measure CPU/React/worker costs separately. `requestAnimationFrame` interval includes scheduling and display pacing: it is not GPU time. A demand-rendered idle scene can legitimately issue no new draws during a sampling interval. Multipass/postprocessing/shadow rendering complicates `renderer.info.autoReset`; save and restore any instrumentation changes and count actual renders rather than assuming one draw per browser frame.

Warm up shaders, state hardware/browser/renderer/resolution, compare equivalent scenes and watch resource counts over repeated lifecycle changes. A native GPU timer is different from an emulated browser timing; neither is complete campaign validation. Avoid publishing historical improvement numbers as current benchmarks without remeasurement.

Official sources: [Three.js shadows](https://threejs.org/manual/en/shadows.html), [renderer cleanup](https://threejs.org/manual/en/cleanup.html), [R3F performance](https://r3f.docs.pmnd.rs/advanced/scaling-performance).
