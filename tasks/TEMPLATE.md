# T-NNN: <short title>

**Run:** <e.g. Run 103(a)>   **Type:** instrumentation | performance (visually invariant) | visual | build/infra
**Written by:** Plan mode, <date>

## Goal (1–3 sentences)
<What changes and why. Link the hypothesis being tested, if any.>

## Files to read
- `sdk/rexglue-sdk/src/...` (function `...`, around line N)

## Exact change
1. In `<file>`, function `<name>`: <precise instruction, with a snippet if subtle>
2. ...

Constraints for this card:
- New state goes in file-`static` or `thread_local` variables in the `.cpp`. **No** new members in `include/` headers.
- Log format to add (exact): `[port-xxx] key=%.1fms key2=%u`

## Do not touch
- `port/generated/**`, `port/toohuman_manifest.toml`, `include/rex/**` class layouts
- <anything else specific>

## Build / verify (run exactly; stop if a step fails twice)
```bash
cmake --build sdk/rexglue-sdk/out/build/android-arm64 --target rexruntime rexgpu-xenos -j8
```
Success = the build ends with no `error:` lines and `<other check>`.

## Act report (filled in by Act mode)
- Files changed:
- Commands run + last lines of output:
- Anything unexpected:
