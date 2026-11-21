# Too Human — Xbox 360 Static Recompilation (Android / Ayn Thor)

*Forked from the upstream Too Human ReXGlue recompilation project (preserved in git history through `b79034b`). All work on `main` from `snapshot-run102` onward targets macOS bring-up and Android / Ayn Thor Max (Adreno 740).*

Start here: `memory-bank/activeContext.md` (current state and next step) · rules: `.clinerules/` and `AGENTS.md` · run history: `RUN_LOG.md` · current plan: `docs/PLAN_THOR_30FPS_V2.md`

## Layout
| Path | Contents |
|---|---|
| `.clinerules/` | Always-loaded agent rules (core constraints, Plan/Act workflow, build commands) |
| `memory-bank/` | Project brief, tech context, architecture, active context, progress |
| `tasks/` | Task cards: `TEMPLATE.md`, `active/`, `done/` |
| `sdk/rexglue-sdk/` | ReXGlue SDK. **Separate git repo**, branch `too-human` (ignored by this repo) |
| `port/` | Recompiled game project: `src/` (hand-written), `generated/` (DO NOT EDIT, ignored), `android/` (APK project), `out/` (builds, ignored) |
| `patches/` | Cumulative SDK diff, plus the SDL3 submodule diff |
| `scripts/` | Android link/profiling scripts, Mac diagnostics |
| `docs/` | Plans, handoffs. `docs/history/` = earlier Antigravity artifacts, screenshots, save backups |
| `extracted/`, `*.iso` | Game data (ignored, never edit) |

## Cline setup
1. Open this folder as the VS Code workspace root (Cline reads `.clinerules/` from there).
2. Cline settings → enable **"Use different models for Plan and Act modes"**.
   - Plan: OpenRouter → Claude.
   - Act: your local Qwen 3.5 (Ollama or LM Studio provider).
3. Give Qwen a big enough context window. Set its context length to **at least 32k, ideally 64k**, in Ollama/LM Studio, and match it in Cline's model settings. Cline's system prompt plus `.clinerules` takes a good chunk of that.
4. If Cline's rules panel also lists `AGENTS.md` as a rule file, you can turn it off: `.clinerules/` already holds the condensed version, which saves Qwen's context.
5. Loop: **Plan** ("Read the memory bank and write the next task card") → switch to **Act** ("Execute tasks/active/T-001-….md") → back to **Plan** ("Review the result, commit, update the memory bank").

## Restore points
| Need | Command |
|---|---|
| Undo uncommitted SDK edits | `git -C sdk/rexglue-sdk checkout -- . && git -C sdk/rexglue-sdk clean -fd` |
| Roll the SDK back to the handoff state | `git -C sdk/rexglue-sdk reset --hard snapshot-run102` |
| Roll the project docs/src back | `git reset --hard snapshot-run102` |
| Rebuild + redeploy after a rollback | `.clinerules/20-build-deploy.md` |
| Total restore (binaries, saves, build trees, everything) | Copy from `~/Snapshots/too-human-2026-11-21-run102/` (`project/` = this folder before the reorganization, `antigravity-brain-0f3ee659/` = the old SDK location + artifacts) |

To restore everything from the frozen copy (APFS clone, near-instant):
```bash
cd "/Users/dangualtieri/Documents/Code Projects"
mv too-human too-human.broken
cp -cRp /Users/dangualtieri/Snapshots/too-human-2026-11-21-run102/project too-human
# The old SDK location is now a symlink into too-human.broken. Swap it back for the original:
OLD=/Users/dangualtieri/.gemini/antigravity/brain/0f3ee659-61f1-4679-a890-b51958562b3e/scratch/rexglue-sdk
rm "$OLD"   # removes the symlink only
cp -cRp /Users/dangualtieri/Snapshots/too-human-2026-11-21-run102/antigravity-brain-0f3ee659/scratch/rexglue-sdk "$OLD"
```
This puts back the exact pre-handoff layout (the SDK under the old Antigravity path, no git, no `.clinerules`).
