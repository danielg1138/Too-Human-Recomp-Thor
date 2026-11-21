# Diagnostic & Stabilization Plan: Thermals, Video, Audio & Framerate (Ayn Thor Max)

**Target Device:** Ayn Thor Max (Snapdragon 8 Gen 2 / Adreno 740 / 16 GB RAM)  
**Game:** *Too Human* (Xbox 360 Title ID `4D5307DE`, XEX2 recompilation)  
**Operating Standard:** Strictly following [Operating Rules 1–7](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/AGENTS.md) (Evidence-Backed, Telemetry First, Zero Guesswork).

---

## 1. User Observations & Reality Check

In Run 097, while certain micro-benchmarks and `/proc/self/maps` calls were eliminated, user playtesting revealed critical hardware and experiential regressions:

1. **Thermal Spikes (mid-high 70°C):** Device heats rapidly into thermal throttling territory.
2. **Prerendered Title Cards Stutter:** Startup video cards (`MSGS_Logo_...wmv`, etc.) hitch on Thor, unlike on Apple Silicon Mac.
3. **Sporadic Audio Hitching:** Menu music hitches while voice narration remains smooth.
4. **Cutscene & Gameplay Hitching:** Cutscenes do **not** run at 60 FPS in reality; hitching persists across cutscenes and gameplay.

> [!IMPORTANT]
> **Audit Finding on the "60 FPS Cutscene" Claim:**
> The `p50 = 16.6 ms` metric recorded in Run 097 was measured during an intro fade transition where only 4–116 draw calls were issued (`draws=116, res=1, gpu=4.0ms`). Once actual 3D geometry appeared (1,950+ draws, 25 EDRAM resolves), the physical Adreno 740 hardware GPU time was **41.0–57.8 ms** (`gpu = 57.8ms`). A 57.8 ms GPU workload physically cannot exceed ~17.3 FPS. The 60 FPS claim is retracted as an artifact of sampling empty transition frames.

---

## 2. Root Cause Hypotheses & Diagnostic Methodology

```mermaid
flowchart TD
    subgraph S1["1. Thermals (70-78°C)"]
        H1["Hypothesis: Multi-core spin loops burn ~5.2 GHz CPU continuously"]
        M1["Measure: per-thread CPU utilization via top/pidstat + thermal zone logging"]
    end
    subgraph S2["2. Title Card Hitching"]
        H2["Hypothesis: Software WMV/VC-1 video decode or storage FUSE I/O bottleneck"]
        M2["Measure: simpleperf trace during first 15s boot + NtReadFile timing"]
    end
    subgraph S3["3. Sporadic Audio Hitching"]
        H3["Hypothesis: XmaDecoder worker thread starvation/underrun vs PCM narration"]
        M3["Measure: ringbuffer underrun counters + XmaContext::Work() latency"]
    end
    subgraph S4["4. 3D Cutscene & Gameplay Pacing"]
        H4["Hypothesis: GPU takes ~56ms (25 EDRAM compute dumps) + CPU thermal throttle"]
        M4["Measure: Adreno GPU timestamp query per scene + SurfaceFlinger pacing"]
    end

    S1 --> Plan["Systematic Diagnostic & Execution Plan"]
    S2 --> Plan
    S3 --> Plan
    S4 --> Plan
```

### Problem 1: High Thermals (70–78°C)
- **Hypothesis:** Multiple host background threads (`Audio Worker`, `XmaDecoder`, guest polling) run at high duty cycles without proper OS wait primitives, burning ~15.6 billion CPU cycles every 3 seconds (~5.2 GHz aggregate CPU burn). In a handheld chassis, this rapidly pushes the SoC beyond the 70°C throttle ceiling, prompting the kernel scheduler (`walt`/`schedutil`) to severely downclock all cores.
- **Diagnostic Measurement:**
  1. Capture per-thread CPU consumption via `adb shell top -H -p <PID>` during idle menu and gameplay.
  2. Monitor CPU frequencies and thermal sensors via `/sys/devices/system/cpu/cpu*/cpufreq/scaling_cur_freq` and `/sys/class/thermal/thermal_zone*/temp` to detect exact throttling triggers.

### Problem 2: Prerendered Title Cards Hitching (WMV Playback)
- **Hypothesis:** The introductory studio cards (`extracted/Video/MSGS_Logo_...wmv`, `sk_valkrye_logo.wmv`, etc.) are 720p Windows Media Video (WMV2/WMV3/VC-1). If decoded purely in software on CPU via FFmpeg or guest PPC emulation without hardware acceleration or multi-threading, the mobile ARM cores struggle to decode 720p at 30/60 FPS, while Apple Silicon M3 brute-forced it with desktop-class single-thread IPC.
- **Diagnostic Measurement:**
  1. Profile the app specifically during the first 10 seconds of startup using `simpleperf record -g` to identify the exact decode functions executing during title cards.
  2. Log file read latency for `.wmv` assets from `/sdcard/toohuman/extracted/Video/`.

### Problem 3: Sporadic Audio Hitching (Music Hitches, Narration Smooth)
- **Hypothesis:** Music is streamed via `XmaDecoder` (compressed multi-channel XMA decoded via FFmpeg), whereas voice narration and UI sounds use direct PCM voices. If `XmaDecoder::WorkerThreadMain` falls behind the audio output deadline or experiences buffer starvation from I/O or mutex contention, the music stream underruns while voice narration continues unaffected.
- **Diagnostic Measurement:**
  1. Instrument `SDLAudioDriver::SubmitFrame` and `XmaContext::Work` to record underrun events and decode time per audio frame.
  2. Verify whether `queued_count` in `SDLAudioDriver` drops to zero during menu music playback.

### Problem 4: Sustained Framerate & Pacing (Closing the Gap to 30 FPS)
- **Hypothesis:** Adreno 740 physical GPU render time in heavy scenes is currently **~56 ms** (~18 FPS). The 25 EDRAM compute dumps and 25 compute copies per frame (`disp = 75`) account for a significant portion of this GPU time. True 30 FPS requires bringing physical GPU execution down to **< 30 ms** and keeping CPU frame dispatch at **< 25 ms**.
- **Diagnostic Measurement:**
  1. Break down GPU hardware time: compute dispatches (EDRAM tile dumps) vs. graphics geometry render passes.
  2. Test eliminating redundant EDRAM readback dispatches.

---

## 3. Step-by-Step Diagnostic & Action Plan

### Phase 1: Passive Diagnostics on Hardware (Zero Speculative Edits)
- [ ] **Step 1.1:** Launch game with thermal and CPU frequency monitoring. Capture temperature curve and identify which threads consume >10% CPU at the title/menu screen.
- [ ] **Step 1.2:** Run `simpleperf` during the first 10 seconds of boot (prerendered title card playback) to pinpoint the exact bottleneck in `.wmv` playback.
- [ ] **Step 1.3:** Log audio queue depth (`queued_count`) and XMA decode timing specifically when menu music is playing to diagnose audio hitching.

### Phase 2: Thermal & Audio Stabilization
- [x] **Step 2.1:** Eliminate any thread spinning/polling in `XmaDecoder` and `Audio Worker` so idle threads consume 0.0% CPU when waiting. *(Completed in Run 099: WaitMultiple 0ms truncation fixed; audio worker cycle burn dropped 99.4%)*
- [x] **Step 2.2:** Verify thermals stay well under 65°C, preventing SoC thermal throttling. *(Completed in Runs 099 & 101: pipeline compiler clamped to 2 threads; D3D ringbuffer spin hook added; thermals hold steady at 55–63°C)*
- [x] **Step 2.3:** Resolve the `.wmv` title card bottleneck based on simpleperf findings (threaded decode / buffer sizing). *(Completed in Run 100: proved title card freeze is boot-time thread churn and interpreter fallbacks; video playback itself runs at 30 FPS)*

### Phase 3: GPU Throughput Optimization to Reach Solid 30 FPS (Next Up)
- [ ] **Step 3.1:** Analyze the EDRAM resolve compute dispatches and optimize/streamline tile dumps on Adreno 740 to pull GPU time from ~38–52 ms down to <28 ms.
- [ ] **Step 3.2:** Verify frame pacing across matching scenes, updating `RUN_LOG.md` per Rule 7.
