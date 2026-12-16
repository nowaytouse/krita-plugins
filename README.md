# Krita Plugins

[中文](README.zh-CN.md) · [Downloads](https://github.com/nowaytouse/krita-plugins/releases/latest) · [Optional Krita profile](docs/PROFILE.md) · [Tracked revisions](plugins.json) · [Changes](CHANGELOG.md)

Four independently maintained Krita 6 plugin builds alongside the original plugin files. One Rust workspace tracks the upstreams. Each release includes the Python sources, license, upstream revision and SHA-256 checksums. This is a community collection.

| Plugin | Maintained for Krita 6 | Original source | Tracking policy |
| --- | --- | --- | --- |
| [Pigment.O](https://github.com/EyeOdin/Pigment.O) | [Picker + Sampler](https://github.com/nowaytouse/krita-plugins/releases/latest/download/pigment_o-fork.zip) | [ZIP](https://github.com/nowaytouse/krita-plugins/releases/latest/download/pigment_o-upstream.zip) | master + Qt 6 patch |
| [Timer Watch](https://github.com/EyeOdin/Timer_Watch) | [Timer](https://github.com/nowaytouse/krita-plugins/releases/latest/download/timer_watch-fork.zip) | [ZIP](https://github.com/nowaytouse/krita-plugins/releases/latest/download/timer_watch-upstream.zip) | master + Qt 6 patch |
| [Blender Layer Dev](https://github.com/Yuntokon/BlenderLayer/tree/dev) | [Blender Layer](https://github.com/nowaytouse/krita-plugins/releases/latest/download/blender_layer2-fork.zip) | [ZIP](https://github.com/nowaytouse/krita-plugins/releases/latest/download/blender_layer2-upstream.zip) | dev + Qt 6 patch |
| [Krita UI Redesign](https://github.com/veryprofessionaldodo/Krita-UI-Redesign) | [Redesign](https://github.com/nowaytouse/krita-plugins/releases/latest/download/krita-redesign-fork.zip) | [ZIP](https://github.com/nowaytouse/krita-plugins/releases/latest/download/krita-redesign-upstream.zip) | upstream master reverted to PyQt5, maintained build uses the Qt 6 revision |

## Install

Choose **one ZIP per plugin**. Both variants share the same module ID. On Krita 6 use the maintained version. Upstream variants may require Qt 5. Verify the download against [SHA256SUMS](https://github.com/nowaytouse/krita-plugins/releases/latest/download/SHA256SUMS). Save local customizations first. Krita replaces existing plugin folders when importing.

In Krita open **Tools → Scripts → Import Python Plugin**, select the ZIP, restart, enable it under **Configure Krita → Python Plugin Manager**, then restart again. Find panels under **Settings → Dockers**. [Krita documentation](https://docs.krita.org/en/user_manual/python_scripting/install_custom_python_plugin.html)

**Trust boundary.** Plugins run with your account's permissions. Blender Layer uses Python pickle between the client and server. Only use trusted peers on a trusted machine and keep the connection on loopback. Never expose its port to an untrusted network.

## Maintain

Use Git 2.46+, rustup and Python 3.11+ for archive tests. Run from the repository root. The Rust nightly toolchain is selected automatically.

```sh
cargo plugins check
cargo plugins sync
cargo plugins package
python3 tests/packages.py
```

- `check` compares branch tips with the reviewed manifest. Drift and unreachable remotes both return nonzero with distinct messages.
- `sync` fetches changed commits, applies the patches in disposable Git indexes and builds candidates under `target/candidates/<module>/<commit>/`. The proposed `plugins.json` appears only after a successful build of all changes. No plugin is enabled, executed or installed. Unchanged tips produce no proposal.
- `package` builds the reviewed revisions in `target/dist/`. Append a module ID to any command to select one plugin. Single builds have a separate output folder. The cache is under `target/upstreams/`.
- Each day GitHub Actions checks upstream, compiles the candidate Python sources without running them, uploads successful proposals for two days and opens or updates one review issue. Review source diffs, licenses and patches. Test on an isolated Krita profile before accepting a proposed manifest. A held `fork_base` requires an explicit compatibility decision. Push a reviewed `v*` tag to publish the checked release.

The Rust tools use [GPL-3.0-only](LICENSE). Each plugin retains its upstream license and copyright notices. [Attribution and patch scope](THIRD_PARTY_NOTICES.md).

## Brush sources

[Brush catalog](brushes.json) tracks public sources and reference digests. No brush binaries or personal profiles are uploaded by these commands.

- `cargo plugins brushes` validates the catalog offline.
- `cargo plugins brushes "/path/to/krita"` checks regular top-level `.bundle` files offline by filename and SHA-256. Untracked files are counted without printing their names. A file may be installed but disabled.
- `cargo plugins brushes --check` uses authenticated GitHub CLI to check the latest release tag and asset ID or the default branch commit. The daily workflow runs the same check. Changes and lookup errors return a nonzero status. A branch update can be documentation only.

Local inspection reports `MATCH` for reviewed bytes, `DIFFERENT` for changed bytes (including local patches), and `MANUAL` for sources requiring human review. These findings are informational. No command installs or replaces brushes. Verify licenses, preset coverage, dependencies and strokes in an isolated library before updating upstream pins and original file hashes. Keep tilt and handedness variants separate.

### Local brush libraries

Use Python 3.11+ with the CLI. Use a fresh output directory outside Krita's resource folder.

```sh
cargo plugins brushes split stage A.bundle B.bundle
cargo plugins brushes rebuild next stage updates/A.bundle
cargo plugins brushes join standalone next/A.bundle next/B.bundle
```

After indexing, run `cargo plugins brushes verify DIR` with Krita closed. This checks for missing loose tips, textures and presets in the index, verifies linked bytes and checks that the pool is active. It cannot validate stroke appearance.

`split` preserves preset bytes and moves brush tips and patterns to `Krita_Shared.bundle`. It shares matching paths with identical bytes and keeps conflicting variants local. Enable the shared bundle alongside the separate preset packs. Use `join` to restore the original members for independent use. ZIP container bytes can change.

`rebuild` finds managed packs, verifies shared SHA-256 references and optionally substitutes reviewed packs by exact filename. It regenerates the set and checks the round trip before publishing the new directory. Keep the complete set together. `LOCAL` in the directory listing only identifies the reserved name.

Test with a complete copy of the library, including loose brushes. A copied index without its files can trigger Krita's fallback brush assertion. For previously indexed packs, remove the old set from the test folder with Krita closed and restart once before adding the new set to avoid stale entries. Compare tags, variants and strokes before switching. Keep source files available until verified. Never commit the generated bundles.
