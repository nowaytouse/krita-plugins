# Plugin provenance

Each archive includes license notices and ORIGIN.txt with its channel and source identity. Reviewed Git revisions are in [plugins.json](plugins.json). [Supplemental source pins](crates/processor/src/update.py) cover the AI release asset and the KDE Mutator file.

| Upstream | Applicable license | Changes by nowaytouse |
| --- | --- | --- |
| [Shortcut Composer](https://github.com/wojtryb/Shortcut-Composer) | GPL v3 or later | [Qt key release and repeat handling](patches/shortcut_composer.patch) |
| [Comics Preview Docker](https://github.com/IchigoMilk/comics_preview_docker) | GPL v3 or later | [Project containment and coalesced refresh](patches/comics_preview_docker.patch) |
| [Krita Mutator](https://github.com/KDE/krita/tree/master/plugins/python/mutator) | MIT | [Brush Variants, Qt 6 button, HSV bounds and parameter restore](patches/brush_variants.patch). Both archives use a separate module and desktop file. The upstream code registers Krita's original Mutator IDs. Disable the bundled Mutator before using that archive. |
| [AI Diffusion](https://github.com/Acly/krita-ai-diffusion/releases/tag/v2.0.1) | GPL v3, bundled websockets license included | [Explicit connection and privacy defaults](patches/ai_diffusion.patch). Both archives contain the bundled websocket runtime and license, omitting non-runtime examples and tests. The fork renames the action file for Krita 6. |
| [Pigment.O, Ricardo Jeremias](https://github.com/EyeOdin/Pigment.O) | [GPL v3](https://github.com/EyeOdin/Pigment.O/blob/master/LICENSE) | [Qt 6 enums, painting, input, settings parsing, dock identity and platform paths](patches/pigment_o.patch) |
| [Timer Watch, Ricardo Jeremias](https://github.com/EyeOdin/Timer_Watch) | [GPL v3](https://github.com/EyeOdin/Timer_Watch/blob/master/LICENSE) | [Qt 6 events and dock, settings parsing and Chinese label](patches/timer_watch.patch) |
| [Blender Layer, Yuntokon](https://github.com/Yuntokon/BlenderLayer/tree/dev) | [GPL v3](https://github.com/Yuntokon/BlenderLayer/blob/dev/LICENSE) | [Qt 6 events, drawing, image buffers and importer action naming](patches/blender_layer2.patch) |
| [Krita UI Redesign, veryprofessionaldodo and contributors](https://github.com/veryprofessionaldodo/Krita-UI-Redesign) | [GPL v3](https://github.com/veryprofessionaldodo/Krita-UI-Redesign/blob/master/LICENSE) | Select the [Qt 6 revision](https://github.com/veryprofessionaldodo/Krita-UI-Redesign/commit/5623247a2cb36114e1698c65324b7dde06b4a4bf) without additional code changes |

Blender Layer includes Body-chan and Body-kun by [vinchau](https://blendswap.com/blend/23521), credited as CC0 by the upstream project. The projects and their authors do not endorse this collection.
