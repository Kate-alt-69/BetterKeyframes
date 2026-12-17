# BetterKeyframes

A lightweight, native-feeling **Blender 4.2+** animation and smart retargeting extension built for fast 2D/3D hybrid workflows on low-end hardware.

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

## Installation (Blender 4.2+)

1. Build the extension `.zip` (or download a release `.zip`):
   ```bash
   python build.py
   ```
2. In Blender: **Edit → Preferences → Get Extensions → ▾ → Install from Disk...**
3. Select `dist/better_keyframes_v0.2-beta.zip`.

## Development

- Strict **TAB** indentation across all Python files.
- Run `python build.py` to validate Python syntax/indentation and package `dist/better_keyframes_v0.2-beta.zip`.

## License

MIT License — see `LICENSE`.
