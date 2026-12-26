# T-058: Periodic Resolve Classification Report (`perf_res_classify_period_s`, Plan v5 Step 3.1)

**Run:** Run 103ch   **Type:** instrumentation
**Written by:** Antigravity, 2026-12-26

## Goal
`NotifyResolveFrameEnd` currently captures only the 3rd and 20th frames with ≥20 resolves, which both fire during the intro (and bridge idle has 19 resolves/f). Add a default-off hot-reload cvar `perf_res_classify_period_s` (default `0`) so Step 3.1 can capture real bridge and combat resolve classification reports (`[port-res-classify]`) alongside `[port-perf-xfer-pairs]`.

## Files changed
- `sdk/rexglue-sdk/src/graphics/vulkan/render_target_cache.cpp`: add `perf_res_classify_period_s` (default `0`), periodic 5-frame capture/print in `NotifyResolveFrameEnd` for frames with ≥10 resolves when `perf_res_classify_period_s > 0`.
- `sdk/rexglue-sdk/src/graphics/command_processor.cpp`: bump `build_tag` to `R103ch-resaudit`.

## Constraints & Sanity Expectation
- No changes to `include/` headers or `port/generated/**`. Zero overhead when `perf_res_classify_period_s = 0` (default).
- Sanity expectation: when `perf_res_classify_period_s = 10` on bridge idle (`4,305 d/f`), `[port-res-classify] RESOLVE CLASSIFICATION REPORT (19 Resolves, ...)` prints during the bridge idle segment (not just intro).
