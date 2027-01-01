# Changelog

## 0.2.1 (2026-12-30)

- Refresh ai_diffusion.

## Unreleased

- Open Shelf in a visual gallery with live search, keyboard previews, local favorites and a return path from each brush pack.
- Install an individual catalog brush pack from Shelf or `install-brush`. Check pinned downloads, dependencies and local conflicts before adding it to the library.

- Fix isolated Git index creation and archive paths when packaging plugins on Windows.

- Browse indexed materials in Krita Shelf, filter by tags and sources, save local favorites and compare preset settings. Try a brush on a fresh document with the optional Shelf Trial plugin.
- Inspect release notes and local plugin checks, narrow down reproducible failures in repair mode and submit public sources for review.
- Check upstream MIME patch drift separately from signed Krita updates.

## 0.2.0 (2026-12-17)

- Add Shortcut Composer, Comics Preview Docker, Brush Variants and AI Diffusion. Track the Mutator source and the official AI client release alongside Git branch checks.

- Add an opt-in macOS Topgrade step for installed fork plugins and reviewed brush bundles. Preserve local edits, recognize repackaged files without reinstalling and defer replacements while Krita is open.
- Restore brush parameters after experimenting with variants. Keep AI Diffusion disconnected by default and avoid adding AI identifiers to ordinary documents while disconnected.

- Running package checks with Krita's importer no longer adds Python bytecode to the signed application.

## 0.1.1 (2026-12-17)

- Stop the maintained Pigment.O picker from querying the active layer when Krita detaches a canvas. Resume color tracking when the next view attaches.
- Expand the optional manual profile to 94 preferences for brush browsing, stroke smoothing, docked tools and fills. Keep personal window positions and brush files local.

## 0.1.0 (2026-12-16)

- Ship separate upstream and Krita 6 source ZIPs for Pigment.O, Timer Watch, Blender Layer Dev and Krita UI Redesign.
- Restore Qt 6 mouse interaction, selector painting and sampler resources. Keep Blender's development features and avoid duplicate shortcut files on fresh imports.
- Track upstream changes daily with isolated patch application, candidate review and SHA-256 verification before release.
