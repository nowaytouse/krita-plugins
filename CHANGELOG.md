# Changelog

## Unreleased

- Running package checks with Krita's importer no longer adds Python bytecode to the signed application.

## 0.1.1 (2026-12-17)

- Stop the maintained Pigment.O picker from querying the active layer when Krita detaches a canvas. Resume color tracking when the next view attaches.
- Expand the optional manual profile to 94 preferences for brush browsing, stroke smoothing, docked tools and fills. Keep personal window positions and brush files local.

## 0.1.0 (2026-12-16)

- Ship separate upstream and Krita 6 source ZIPs for Pigment.O, Timer Watch, Blender Layer Dev and Krita UI Redesign.
- Restore Qt 6 mouse interaction, selector painting and sampler resources. Keep Blender's development features and avoid duplicate shortcut files on fresh imports.
- Track upstream changes daily with isolated patch application, candidate review and SHA-256 verification before release.
