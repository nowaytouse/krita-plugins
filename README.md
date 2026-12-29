# Krita Plugins

**[Krita Shelf](docs/SHELF.md)** is an independent Rust + GPUI client for macOS and Windows. Browse brush previews, inspect sources, install and update maintained plugins, manage activation, restore removed plugins and diagnose the library even when Krita cannot start.

[中文](README.zh-CN.md) · [Downloads](https://github.com/nowaytouse/krita-plugins/releases/latest) · [Optional Krita profile](docs/PROFILE.md) · [Tracked revisions](plugins.json) · [Changes](CHANGELOG.md)

This community collection tracks Krita plugins and builds maintained Krita 6 variants alongside upstream code. Each release includes Python sources, licenses, source identities and SHA-256 checksums.

**30-second brush demo after [installation](#install)** · [Brush Variants for Krita 6](https://github.com/nowaytouse/krita-plugins/releases/latest/download/brush_variants-fork.zip) works without Shelf.

On a blank canvas, open **Settings → Dockers → Brush Variants**. Pick a flat brush and paint a stroke. Click **Vary brush** twice, painting after each click. Choose **Restore original** and paint again. Compare the first and last strokes. The middle strokes stay on the canvas.

| Plugin | Maintained for Krita 6 | Original source | Tracking policy |
| --- | --- | --- | --- |
| [Pigment.O](https://github.com/EyeOdin/Pigment.O) | [Picker + Sampler](https://github.com/nowaytouse/krita-plugins/releases/latest/download/pigment_o-fork.zip) | [ZIP](https://github.com/nowaytouse/krita-plugins/releases/latest/download/pigment_o-upstream.zip) | master + Qt 6 patch |
| [Timer Watch](https://github.com/EyeOdin/Timer_Watch) | [Timer](https://github.com/nowaytouse/krita-plugins/releases/latest/download/timer_watch-fork.zip) | [ZIP](https://github.com/nowaytouse/krita-plugins/releases/latest/download/timer_watch-upstream.zip) | master + Qt 6 patch |
| [Blender Layer Dev](https://github.com/Yuntokon/BlenderLayer/tree/dev) | [Blender Layer](https://github.com/nowaytouse/krita-plugins/releases/latest/download/blender_layer2-fork.zip) | [ZIP](https://github.com/nowaytouse/krita-plugins/releases/latest/download/blender_layer2-upstream.zip) | dev + Qt 6 patch |
| [Krita UI Redesign](https://github.com/veryprofessionaldodo/Krita-UI-Redesign) | [Redesign](https://github.com/nowaytouse/krita-plugins/releases/latest/download/krita-redesign-fork.zip) | [ZIP](https://github.com/nowaytouse/krita-plugins/releases/latest/download/krita-redesign-upstream.zip) | upstream master reverted to PyQt5, maintained build uses the Qt 6 revision |
| [Shortcut Composer](https://github.com/wojtryb/Shortcut-Composer) | [Fork](https://github.com/nowaytouse/krita-plugins/releases/latest/download/shortcut_composer-fork.zip) | [ZIP](https://github.com/nowaytouse/krita-plugins/releases/latest/download/shortcut_composer-upstream.zip) | main + Qt 6 input fixes |
| [Comics Preview Docker](https://github.com/IchigoMilk/comics_preview_docker) | [Fork](https://github.com/nowaytouse/krita-plugins/releases/latest/download/comics_preview_docker-fork.zip) | [ZIP](https://github.com/nowaytouse/krita-plugins/releases/latest/download/comics_preview_docker-upstream.zip) | feature/reload + project checks |
| [Brush Variants](https://github.com/KDE/krita/tree/master/plugins/python/mutator) | [Fork](https://github.com/nowaytouse/krita-plugins/releases/latest/download/brush_variants-fork.zip) | [ZIP](https://github.com/nowaytouse/krita-plugins/releases/latest/download/brush_variants-upstream.zip) | KDE Mutator + parameter restore |
| [AI Diffusion](https://github.com/Acly/krita-ai-diffusion) | [Fork](https://github.com/nowaytouse/krita-plugins/releases/latest/download/ai_diffusion-fork.zip) | [ZIP](https://github.com/nowaytouse/krita-plugins/releases/latest/download/ai_diffusion-upstream.zip) | release asset + offline startup |

## New plugin features

To build from source, run `cargo plugins package` with Python 3.11+ and an authenticated GitHub CLI. Choose the corresponding `-fork.zip` in `target/dist`.

* `shortcut_composer` adds pie menus and press/hold actions. Bind an unused key to **Temporary eraser** in keyboard shortcuts.
* `brush_variants` — In builds from main, vary A, vary B, then switch back to each and click **Restore original**. Each preset keeps its first settings until restored. At 16 presets, restore one to free a slot. Changing canvas clears all snapshots. In v0.2.0 restore A before varying B. Disable the bundled Mutator to avoid duplicate panels.
* `comics_preview_docker` previews local KRA pages from a comicConfig.json project in reading order.
* `ai_diffusion` starts disconnected. Automatic updates and Civitai queries default to off. Choose a backend explicitly before generating. Review its data policy before sending artwork.

## Install

Choose **one ZIP per plugin**. Both variants share the same module ID. On Krita 6 use the maintained version. Upstream variants may require Qt 5. Verify the download against [SHA256SUMS](https://github.com/nowaytouse/krita-plugins/releases/latest/download/SHA256SUMS). Save local customizations first. Krita replaces existing plugin folders when importing.

In Krita open **Tools → Scripts → Import Python Plugin**, select the ZIP, restart, enable it under **Configure Krita → Python Plugin Manager**, then restart again. Find panels under **Settings → Dockers**. [Krita documentation](https://docs.krita.org/en/user_manual/python_scripting/install_custom_python_plugin.html)

**Trust boundary.** Plugins run with your account's permissions. Blender Layer uses Python pickle between the client and server. Only use trusted peers on a trusted machine and keep the connection on loopback. Never expose its port to an untrusted network.

## Update installed resources on Windows

Topgrade freezes Krita updates by default, even for explicit steps. Preview first. To opt in, set `krita_updates = true` under `[misc]`. Shelf and Topgrade use separate locks. Run only one at a time.

Use the [native Windows step in Topgrade](https://github.com/nowaytouse/topgrade/blob/main/components/topgrade/profiles/windows/README.md#krita-plugins-and-brushes). Preview with `topgrade --only windows_krita_resources --windows-profile-check-only`. Close Krita and run `topgrade --only windows_krita_resources -y` to register or update installed forks and brushes. Add `"windows_krita_resources"` to the existing `profile_steps` array under `[windows]` to include it in `topgrade -y`. The separate `windows_krita_next` step updates the application.

The step uses the default library at `%APPDATA%\krita` and preserves local edits. First verification downloads the corresponding release packages. No checkout, Python installation or GitHub CLI login is required.

## Update installed resources on macOS

Run `cargo plugins update` from this checkout with Python 3.11+ and authenticated GitHub CLI. To include it in `topgrade -y`, copy [98-krita.toml](topgrade.d/98-krita.toml) into `~/.config/topgrade.d/` and adjust the checkout path if needed. Only use a trusted checkout. Test with `topgrade -y --only custom_commands --custom-commands "Krita Plugins and Brushes"`.

The first run recognizes installed copies matching the latest published fork. Later runs check installed file hashes, GitHub asset digests and SHA256SUMS. Only newer fork releases can replace recognized plugins. Unknown versions and edits stay local. Missing plugins stay uninstalled.

The updater checks installed bundles by exact name. Local pins select the download location and main supplies the verified checksums. Four bundled resources follow the installed /Applications/krita.app after signature verification. A replacement must preserve existing presets, tips, patterns and tags. New resources must not shadow installed assets. Close Krita before applying updates. Pending changes while open return a nonzero status. A failed replacement rolls back. After a hard interruption, inspect `pending-update` in the adjacent `krita-plugin-maintenance` directory before continuing.

Registered development builds show `LOCAL FORK` until their first release. Missing previously released assets stop the update. The supplemental KDE Mutator and AI Diffusion checks track a source blob and a release asset respectively. A replacement under an existing release tag blocks promotion.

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
- `discover` records Git tips and caches both sides of a change for the rolling job. Use `sync` for local candidate builds.

### Automatic releases

[Track plugin updates](../../actions/workflows/upstream.yml) runs daily at 02:27 UTC and on dispatch from main. It follows six Git branches, the KDE Mutator blob, the official AI Diffusion client, five GitHub brush sources and 18 public author downloads. It replays patches with a three-way merge, keeps UI Redesign on its Qt 6 fork base and checks releases for replacements. Manual or renamed brush packs require a source decision.

Changes trigger processor and transaction tests, Python compilation, license and fork checks, a pinned Krita 6 ZIP importer and an isolated canvas callback test. These checks cannot prove interactive behavior or detect every unsafe upstream change. New upstream code is trusted after automated checks. Only enable plugins from sources you trust.

A separate publisher advances main and a patch tag atomically, then compares all uploaded digests before publishing the draft. An interrupted upload retries the same tag while main still points at that automated commit. No changes means no release. A failed job updates one issue with a run link. Fix conflicts or failed checks on main and rerun the workflow. Success closes that issue. Local Topgrade continues to consume published forks only.

The Rust tools use [GPL-3.0-only](LICENSE). Each plugin retains its upstream license and copyright notices. [Attribution and patch scope](THIRD_PARTY_NOTICES.md).

## Brush sources

[Brush catalog](brushes.json) tracks public sources and reference digests. No brush binaries or personal profiles are uploaded by these commands.

- `cargo plugins brushes` validates the catalog offline.
- `cargo plugins brushes "/path/to/krita"` checks regular top-level `.bundle` files offline by filename and SHA-256. Untracked files are counted without printing their names. A file may be installed but disabled.
- `cargo plugins brushes --check` uses authenticated GitHub CLI to check the latest release tag and asset ID or the default branch commit. The daily workflow also checks these sources. Changes and lookup errors return a nonzero status. A branch update can be documentation only.

Local inspection reports `MATCH` for reviewed bytes, `DIFFERENT` for changed bytes (including local patches), and `MANUAL` for sources requiring human review. These findings are informational. Inspection is read-only. Only the separate `update` command replaces recognized installed brush bundles. For new sources, verify licenses, dependencies and strokes in an isolated library before adding them. Keep tilt and handedness variants separate.

Author downloads track a specific URL and optional ZIP member. New filenames or download locations need verification. The daily workflow reports unavailable sources and retains their pins while processing other updates. Local checks return a failure for unresolved downloads. Split packs are recognized by reconstructed contents. Some original manifests list missing resources, so locally repaired copies are kept and new incomplete updates are rejected.

For gated or unverified sources put a complete, legally obtained same-name `.bundle` in `~/Library/Application Support/krita-plugin-maintenance/incoming/`. The next update checks it locally. It never installs unknown names, deletes input files or reapplies the same accepted content.

### Local brush libraries

When a managed pack receives a compatible update, the updater stages the whole shared library, reconstructs every pack and compares every member before replacing changed files. Existing shared assets must survive. A failed readback rolls back the set and receipt. The following commands also support initial setup and independent exports.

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
