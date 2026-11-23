# T-010: Directory-listing cache for host-path misses (H-VFS1 fix) + VFS counters

**Run:** Run 103v (its own run)   **Type:** performance (visually invariant; file behavior must stay the same)
**Written by:** Claude Code, 2026-11-23   **Build tag:** `R103v-vfscache`   **Status:** implemented (SDK `33f5b4e`), awaiting Run 103v

## Goal
Run 103u (profiler + code) found the holder of `global_critical_region` behind the menu stutter and most combat long frames: a game thread in `NtQueryFullAttributesFile` → `VirtualFileSystem::ResolvePath` (lock held for the whole call, `src/filesystem/virtual_file_system.cpp:106`) → `HostPathDevice::ResolvePath` → `ListFiles` → `getdents64` on `/sdcard`. That was 70.7% of the 20 s menu capture, and ~2.4 of 3.0 s of combat long-frame lock wait.

- **Hypothesis H-VFS1 (from code, not measured):** the game keeps querying files that don't exist. On a miss, `HostPathDevice::ResolvePath` (`src/filesystem/devices/host_path_device.cpp:59`) stats the exact name, then lists the whole host directory (`ListFiles` = `readdir` **plus one `stat` per entry**, `src/core/filesystem_posix.cpp:270`) for a case-insensitive match. Nothing about the miss is remembered, so every repeat lists the directory again, under the global lock.
- **Fix:** remember each listed directory's case-folded names, and trust that memory while the directory's modification time is unchanged. A repeat miss then costs one `stat` of the directory instead of a listing.
- **Measurement in the same build:** counters for `ResolvePath` calls/time, `ListFiles` calls/time, cache answers, and the most frequent missing paths. That both tests H-VFS1 (are misses repeated? which paths?) and shows the fix working.

## Files to read
- `src/filesystem/devices/host_path_device.cpp` (whole file, 129 lines; `ResolvePath` 59–114)
- `src/filesystem/virtual_file_system.cpp` (`ResolvePath`, 105–153)
- `src/filesystem/entry.cpp` (`GetChild` 53, `CreateEntry` 93, `Delete` 112, `Rename` 138)
- `src/filesystem/devices/host_path_entry.cpp` (`CreateEntryInternal` 88, `DeleteEntryInternal` 109, `RenameEntryInternal` 122)
- `src/system/port_lock_stats.{h,cpp}` (T-009 window-line pattern to copy)
- `src/graphics/command_processor.cpp` (line 118 declaration, line 1533 window call, line 428 build tag)
- `include/rex/string/utf8.h` (`utf8_lower_ascii` line 34, `utf8_equal_case` line 46)

## Why a mtime-checked listing cache (and not the other options)
| Option | Behavior risk | Notes |
|---|---|---|
| (a) negative cache of missing names, cleared on `CreateEntry`/`Delete` | Stale if a file appears another way: `Rename` moves the host file but doesn't move the tree entry; any host-side write outside the VFS | Needs hooks in several mutators |
| **(b′) per-directory folded-name set, valid while the directory's mtime is unchanged (chosen)** | Any create/delete/rename in a directory changes its mtime (POSIX), whoever did it, so a stale answer needs a change inside the same mtime tick (guarded below) | Self-contained in `host_path_device.cpp`; works whether misses repeat one name or many names in one directory |
| (c) don't hold the global lock during host I/O | Changes locking; other code assumes the lock | Later, only if (b′) isn't enough |

## Exact change

### 1. New file `src/filesystem/port_vfs_stats.cpp` (add to `src/filesystem/CMakeLists.txt` sources)
File-static state only, in namespace `rex::filesystem`:
```cpp
// T-010 (H-VFS1): VFS lookup counters. Instrumentation only.
struct PortVfsCounters {
  std::atomic<uint64_t> res_n{0}, res_ns{0}, res_max_ns{0};   // VirtualFileSystem::ResolvePath
  std::atomic<uint64_t> tree_hit{0}, stat_hit{0};              // HostPathDevice::ResolvePath outcomes
  std::atomic<uint64_t> list_n{0}, list_ns{0}, list_max_ns{0}; // ListFiles calls in ResolvePath
  std::atomic<uint64_t> list_hit{0};                           // listing found a case-only match
  std::atomic<uint64_t> cache_neg{0};                          // miss answered from the cache (no listing)
  std::atomic<uint64_t> cache_stale{0};                        // cache entry rejected (mtime changed / racy)
  std::atomic<uint64_t> miss{0};                               // HostPathDevice::ResolvePath returned nullptr
};
```
Functions (declared in a private header `src/filesystem/port_vfs_stats.h`, not under `include/`):
- `void PortVfsResolveRecord(uint64_t ns);` (count, sum, max via CAS loop like T-009)
- `void PortVfsListRecord(uint64_t ns);`
- `void PortVfsCount(PortVfsEvent e);` for the plain counters
- `void PortVfsMissPath(std::string_view device_mount, std::string_view rel_path);` stores into a file-static `std::unordered_map<std::string, uint32_t>` guarded by its own `std::mutex` (only on misses, so cheap). Cap 64 distinct paths per window; past that, count into `miss_paths_dropped`.
- `void PortVfsLogWindow(float f_count);` exchanges every counter to 0 and prints, when `f_count > 0`:
  ```text
  [port-vfs] res=#{:.1f}/f {:.2f}ms/f max={:.1f} | tree={:.1f}/f stat={:.1f}/f list=#{:.2f}/f {:.2f}ms/f max={:.1f} list_hit={} | cache_neg={:.1f}/f stale={} miss={:.1f}/f | cache={}
  [port-vfs-miss] n={} dropped={} | {count}x {mount}{path} | {count}x ... (top 5 by count)
  ```
  `cache=` prints the cvar value (`on`/`off`) so every window shows which arm ran. `[port-vfs-miss]` only prints when the window had misses. Clear the map after printing.

### 2. `src/filesystem/virtual_file_system.cpp`, `ResolvePath` (line 105)
Keep the lock line first. Right after it, start a timer (`steady_clock`); record it with `PortVfsResolveRecord` on every return (use a small RAII scope struct in the `.cpp`, like `PortLockHoldScope`). The timer covers lock-held time only (it starts after `Acquire()`), which is what blocks the CP. No other change.

### 3. `src/filesystem/devices/host_path_device.cpp`, `ResolvePath`
Add above the function (file-static, cvar defined in this `.cpp`):
```cpp
REXCVAR_DEFINE_BOOL(vfs_dir_listing_cache, true, "Kernel/VFS",
                    "T-010: remember host directory listings for missed lookups (mtime-checked)");

namespace {
struct DirListingCache {
  std::filesystem::path host_path;                 // also guards against a reused HostPathEntry* key
  std::filesystem::file_time_type mtime;
  std::unordered_set<std::string> folded_names;    // utf8_lower_ascii of each entry name
};
// Keyed by the directory's HostPathEntry. Accessed only on the miss path, which runs under
// global_critical_region (VFS::ResolvePath holds it; the miss path re-acquires it, recursive).
std::unordered_map<const HostPathEntry*, DirListingCache> s_dir_cache;
constexpr size_t kDirCacheMax = 256;               // clear all when exceeded (devices come and go)
constexpr auto kRacyWindow = std::chrono::seconds(2);
}  // namespace
```
Then, inside the existing `if (!child) {` block (line 77), **before** the exact-name `stat` (line 81):
1. `auto global_lock = global_critical_region_.Acquire();` (no-op cost when already held; protects `s_dir_cache` if a caller ever arrives without the VFS lock).
2. If the cvar is on and `s_dir_cache` has an entry for `current_entry` whose `host_path == current_entry->host_path()`:
   - read `std::filesystem::last_write_time(current_entry->host_path(), ec)` (one `stat`);
   - if no error, `mtime` equal, and `utf8_lower_ascii(part)` is **not** in `folded_names` → count `cache_neg`, record the miss path, `return nullptr`;
   - if the folded name **is** in the set → fall through to the existing code unchanged (it will find and add the entry; next time it's a tree hit);
   - if the mtime differs or `ec` is set → erase the cache entry, count `cache_stale`, fall through.
3. Existing exact-name `stat` path: unchanged, plus `PortVfsCount(stat_hit)` when it succeeds.
4. Existing `ListFiles` call (line 93): wrap in a timer → `PortVfsListRecord`. Then, if the cvar is on, **before** the `find_if`, build the cache entry: read the directory mtime with `last_write_time` (if `ec` is set, don't cache); don't cache when `file_time_type::clock::now() - mtime < kRacyWindow` (a change in the same tick as the listing could otherwise be missed; count `cache_stale`); else fill `folded_names` from `child_infos` and store it (clear the whole map first if it holds `kDirCacheMax` entries).
5. `match == end` → record the miss path (device `mount_path()` + the full relative `path`), count `miss`, return `nullptr` as today. Found → count `list_hit`, unchanged behavior.
6. The tree hit at line 63–66: count `tree_hit`. Any other `return nullptr` → count `miss`.

Folding: use `rex::string::utf8_lower_ascii` for both the stored names and `part`. Checked (code, 2026-11-23): `utf8_equal_case` (`src/core/utf8.cpp:207`) compares codepoints with `equal_ascii_case`, and `utf8_lower_ascii` (`src/core/utf8.cpp:74`) applies `lower_ascii` per codepoint, so "folded names equal" ⇔ `utf8_equal_case` is true, and the set test agrees with the existing `find_if`.

### 4. `src/graphics/command_processor.cpp`
- Line 118 area: declare `namespace rex::filesystem { void PortVfsLogWindow(float f_count); }` (defined in librexruntime, same as T-009).
- Line 1533: add `PortVfsLogWindow(f_count);  // T-010` on the line after `PortLockLogWindow(f_count);` (keep that line).
- Line 428: build tag `R103u-lockhold` → `R103v-vfscache`.

### What this card does not change
- T-008/T-009 counters stay. Run 103u has the same counters, so it is the matching baseline, and `[port-spike] lockw=` (T-008/T-009) is the success measurement. Their ~2–3 ms idle overhead is in both arms.
- No change to `Entry`, `HostPathEntry`, locking, `ListFiles`, `GetInfo`, `PopulateEntry`, or the found-path behavior.

Constraints:
- New state only in file-`static` / anonymous-namespace variables in `.cpp` files. **No** new members in `include/rex/filesystem/**` (`HostPathDevice`, `Device`, `Entry` layouts unchanged).
- Log formats exactly as above.

## Do not touch
- `port/generated/**`, `toohuman_pch.h`, `port/toohuman_manifest.toml`, any `include/rex/**` class layout
- `src/core/filesystem_posix.cpp` (`ListFiles` per-entry `stat` stays; it's also used at boot by `PopulateEntry`)
- Save/content code (`src/system/xam/content_manager.cpp`)

## Build / verify (run exactly; stop if a step fails twice)
```bash
cmake --build sdk/rexglue-sdk/out/build/android-arm64 --target rexruntime rexgpu-xenos -j8
```
```bash
strings sdk/rexglue-sdk/out/linux-arm64/librexgpu-xenos.so | grep -c R103v-vfscache
```
```bash
strings sdk/rexglue-sdk/out/linux-arm64/librexruntime.so | grep -c "port-vfs"
```
Success = no `error:` lines; both counts ≥ 1. Then deploy per `.clinerules/20-build-deploy.md` (cp, `cmp`, Gradle, `adb install -r`, unzip + `cmp` the APK libs). The Mac build is still broken (stale PCHs), so Android only.

## Run 103v plan
1. Smoke (≤ 30 s): `thor_log.py pull --expect-tag R103v-vfscache`; `[port-vfs] … cache=on` prints; no `Failed to open`, no new `VFS: entry not found` storm compared with Run 103u.
2. **Arm A, cache on (default):** user does the Run 103u route: attract → Start → main menu (~20 s) → load benchmark save → bridge idle ~30 s → combat ~40 s → pause → quit. **Don't go past the bridge.** File-behavior check (revised 2026-11-23): the game rewrote all four save files when the bridge loaded in Run 103u (device times 2026-11-22 23:51, bridge from 23:51:26), so loading the bridge already exercises the save write path (Hypothesis from timestamps). Check: save file times/md5 change during Arm A, and Arm B loads to the menu with no save error. Before the run the device save was backed up to `docs/history/save_backups/2026-11-23_thor_pre_run103v/`; restore it after the run with `adb push docs/history/save_backups/2026-11-23_thor_pre_run103v/B13EBABEBABEBABE /sdcard/toohuman/user/`.
3. **Arm B, cache off, menu only:** relaunch with `--vfs_dir_listing_cache=false` added to the `am start` args, attract → Start → menu ~20 s. This gives the same-build A/B for the menu stutter and the miss counters without the cache.
4. Pull the log after each arm, then force-stop right away (thermals).

## Success criteria (Hypothesis → Measurement)
| Check | Baseline | Pass |
|---|---|---|
| H-VFS1: misses repeat | — | Arm B: `[port-vfs-miss]` shows the same paths every window and `list=#` > 0 each window |
| Listing gone | Arm B `list=#…/f`, `list ms/f` | Arm A: `list=#` ≈ 0 after the first window per directory, `cache_neg` ≈ Arm B's miss rate |
| Menu stutter | Run 103u: `[port-spike]` frames of 737–753 ms with `lockw` 553–717 ms after Start | Arm A: no menu `[port-spike]` with `lockw` > 50 ms, or far fewer than Arm B |
| Combat lock-bound frames | Run 103u: 106 frames with `lockw` > 50 ms over the whole run (25.1 s) | Clearly fewer in Arm A on a matching combat segment (`draws/f` ~4,500–4,900) |
| Idle not worse | Run 103u idle p50 50.0, hist 14/77/9 | Arm A idle p50 and histogram no worse |
| VFS lock hold | Arm B `res max` | Arm A `res max` < 5 ms |
| Behavior | — | Save files rewritten in Arm A (times/md5) and the next launch shows no save error; visuals identical (user); no new missing-file errors |

If `res ms/f` stays high in Arm A (each miss still pays one directory `stat` on `/sdcard`), the next card is option (c) or a time-bounded negative cache, as its own run.

## Act report (Claude Code, 2026-11-23, approved by user)
- Files changed (SDK `33f5b4e`): new `src/filesystem/port_vfs_stats.{h,cpp}`; `src/filesystem/CMakeLists.txt` (+1 source); `src/filesystem/virtual_file_system.cpp` (RAII timer after `Acquire()`); `src/filesystem/devices/host_path_device.cpp` (cvar, `s_dir_cache`, cache check before the exact `stat`, cache fill after `ListFiles`, counters; `Initialize` reports the cvar for `cache=`); `src/graphics/command_processor.cpp` (declaration, window call after `PortLockLogWindow`, build tag).
- Commands: Android build `[7/10] Linking … librexgpu-xenos.so`, exit 0, no `error:`; `strings … librexgpu-xenos.so | grep -c R103v-vfscache` → 1; `strings … librexruntime.so | grep -c port-vfs` → 2; `llvm-nm -DC`: `T rex::graphics::PortVfsLogWindow(float)` in librexruntime, `U` in librexgpu-xenos.
- Deviations from the card: the counter functions live in namespace `rex::graphics` (same as T-009's `PortLockLogWindow`) so librexgpu-xenos can declare them in its existing block. A cache entry whose `host_path` doesn't match (reused `HostPathEntry*`) is erased without counting `stale`.
- Review against hard constraints: no generated code, no `include/` change, all new state file-static / anonymous namespace. Found-path behavior unchanged; only a miss in a directory whose mtime is unchanged since a listing ≥ 2 s after its last change returns early.
- Not yet done: deploy + Run 103v (Arm A cache on, Arm B `--vfs_dir_listing_cache=false` menu only). The Mac build is still broken, so nothing was run on the Mac.
