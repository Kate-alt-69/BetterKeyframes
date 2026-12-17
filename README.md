# BetterKeyframes

A lightweight, native-feeling **Blender 3.0+** animation and smart retargeting add-on built for fast 2D/3D hybrid workflows on low-end hardware.

## Features

### Keyframes Popover & Value Editor (`Shift + Right-Click`)
- **Unified Ease & Curve Presets:** Single-line Keyframe Type, unified Ease Mode dropdown (`Instant (Constant)` at top, curated presets, all 13 native Blender 4.2+ modes, and custom JSON presets) with crisp curve preview icons.
- **Split In / Out Controls & Live Curve Graph:** Independent In/Out easing plus an interactive `ShaderNodeFloatCurve` editor.
- **Playhead-Free Keyframe Value Editor:** Inspect and edit Location, Rotation (Euler degrees), Scale, and Other channels across selected keyframes without scrubbing the timeline.
- **2D/3D Motion & Timing:** Live Stepped Timing (`On 2s / 3s / 4s`), Pose & Curve sliders, Hold/Stagger/Retime tools, and 1-click native Keyframe Actions.
- **Full Native Undo/Redo:** Every live edit integrates cleanly with Blender's Undo stack (`Ctrl+Z` / `Ctrl+Shift+Z`).

### Smart Retargeter (`3D Viewport → N-Panel → BetterKeyframes`)
- **Rig Fingerprinting & Dynamic Rest-Pose Recognition:** Auto-detects Mixamo, AccuRIG/`CC_Base`, Rigify, Unreal, Biped, and Generic rigs, recognizing `T-Pose`, `A-Pose`, `I-Pose`, and `Star-Pose` read-only without overriding your Target's rest pose.
- **Core vs. Detail Bone Separation:** Protects Twist, ShareBone, facial, toe, and cloth bones, with optional smooth twist roll distribution.
- **Root Anchor & Origin Modes (`None | Target | Source`):** Detects dedicated `RootBone` (or `Hips` fallback) without touching Object origin or mesh placement, with true hip-to-floor scaling and per-frame foot-ground stabilization.
- **Void Space Half Alignment:** Isolates the Target character in a clean void to verify Facing, Half centerline, and Left/Right mapping before baking an atomic Undo/Redo-integrated Action.

## Blender compatibility

BetterKeyframes targets Blender **3.0 and newer**, including the current 5.x series.

- **Blender 3.0–4.1:** install it as a legacy add-on. The package includes `bl_info` metadata for Blender's Add-ons installer.
- **Blender 4.2+:** install it from **Edit → Preferences → Get Extensions → ▾ → Install from Disk...**. Blender uses `blender_manifest.toml` for the Extension install path.

The manifest keeps `blender_version_min = "4.2.0"` because Blender's Extensions system begins in 4.2. That does not prevent Blender 3.x–4.1 from installing the same ZIP through the legacy Add-ons installer.

## Installation

1. Build the ZIP (or download a release ZIP):
   ```bash
   python build.py
   ```
2. Install the ZIP using the matching path above.
3. Select `dist/better_keyframes_v0.2-beta.zip` and enable BetterKeyframes if Blender does not enable it automatically.

## Development

- Strict **TAB** indentation across all Python files.
- Run `python build.py` to validate Python syntax/indentation and package `dist/better_keyframes_v0.2-beta.zip`. The Blender compatibility workflow smoke-tests representative 3.x, 4.x and 5.x releases.

## License

MIT License — see `LICENSE`.
