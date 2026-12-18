# BetterKeyframes v0.1-beta — Unified Ease Modes (Curated + Native Blender 4.2+),
# Split In/Out Handles, Native Keyframe Tables & Custom Preset Persistence.

import json
import os
import re

# Split In/Out curve handles (P1 = leaving start key, P2 = arriving at next key).
EASE_IN_HANDLES = {
	"INSTANT": (0.00, 1.00),
	"LINEAR": (0.20, 0.20),
	"EASE_IN": (0.42, 0.00),
	"STRONG_IN": (0.72, 0.00),
	"EXPO_IN": (0.88, 0.00),
	"FAST": (0.05, 0.92),
	"ANTICIPATE": (0.36, -0.35),
	"SNAP_IN": (0.12, 1.15),
}

EASE_OUT_HANDLES = {
	"INSTANT": (1.00, 0.00),
	"LINEAR": (0.80, 0.80),
	"EASE_OUT": (0.58, 1.00),
	"STRONG_OUT": (0.28, 1.00),
	"EXPO_OUT": (0.12, 1.00),
	"SLAM": (0.95, 0.12),
	"OVERSHOOT": (0.62, 1.35),
	"SETTLE": (0.35, 1.18),
}

# Unified Ease Mode catalog (Instant, Linear, Smooth, Curated Presets + All Native Blender 4.2+ Modes).
EASE_PRESETS = {
	# Core & Curated Curves
	"INSTANT": {
		"label": "Instant (Constant)",
		"desc": "Constant step hold until the next keyframe",
		"mode": "CONSTANT",
		"in": "INSTANT",
		"out": "INSTANT",
		"p1": (0.00, 0.00),
		"p2": (1.00, 0.00),
	},
	"LINEAR": {
		"label": "Linear",
		"desc": "Constant-speed straight interpolation",
		"mode": "LINEAR",
		"in": "LINEAR",
		"out": "LINEAR",
		"p1": (0.33, 0.33),
		"p2": (0.67, 0.67),
	},
	"SMOOTH": {
		"label": "Smooth (Bezier)",
		"desc": "Classic balanced S-curve ease in-out",
		"mode": "BEZIER",
		"in": "EASE_IN",
		"out": "EASE_OUT",
		"p1": (0.42, 0.00),
		"p2": (0.58, 1.00),
	},
	"EASE_IN": {
		"label": "Ease In",
		"desc": "Gradual launch accelerating into target pose",
		"mode": "BEZIER",
		"in": "EASE_IN",
		"out": "LINEAR",
		"p1": (0.48, 0.00),
		"p2": (0.85, 0.85),
	},
	"EASE_OUT": {
		"label": "Ease Out",
		"desc": "Fast launch that glides smoothly to a stop",
		"mode": "BEZIER",
		"in": "LINEAR",
		"out": "EASE_OUT",
		"p1": (0.15, 0.15),
		"p2": (0.52, 1.00),
	},
	"INSTANT_OUT": {
		"label": "Instant -> Ease Out",
		"desc": "Immediate snap launch with a soft cushion settle",
		"mode": "BEZIER",
		"in": "INSTANT",
		"out": "EASE_OUT",
		"p1": (0.00, 1.00),
		"p2": (0.58, 1.00),
	},
	"SNAPPY_S": {
		"label": "Snappy S-Curve",
		"desc": "Strong mid-acceleration with silky ends",
		"mode": "BEZIER",
		"in": "STRONG_IN",
		"out": "STRONG_OUT",
		"p1": (0.72, 0.00),
		"p2": (0.28, 1.00),
	},
	"EXPO_S": {
		"label": "Expo Whip",
		"desc": "Extreme slow-fast-slow whip",
		"mode": "BEZIER",
		"in": "EXPO_IN",
		"out": "EXPO_OUT",
		"p1": (0.88, 0.00),
		"p2": (0.12, 1.00),
	},
	"PUNCH": {
		"label": "Punch (Fast Out)",
		"desc": "Explosive 2D/3D impact with crisp cushion",
		"mode": "BEZIER",
		"in": "FAST",
		"out": "EXPO_OUT",
		"p1": (0.05, 0.92),
		"p2": (0.12, 1.00),
	},
	"SLAM": {
		"label": "Slam (Heavy In)",
		"desc": "Heavy gravity drop slamming straight into impact",
		"mode": "BEZIER",
		"in": "STRONG_IN",
		"out": "SLAM",
		"p1": (0.72, 0.00),
		"p2": (0.95, 0.12),
	},
	"ANTICIPATE": {
		"label": "Anticipation",
		"desc": "Pulls back before launching forward",
		"mode": "BEZIER",
		"in": "ANTICIPATE",
		"out": "EASE_OUT",
		"p1": (0.36, -0.35),
		"p2": (0.58, 1.00),
	},
	"OVERSHOOT": {
		"label": "Overshoot",
		"desc": "Passes target slightly then settles cleanly",
		"mode": "BEZIER",
		"in": "EASE_IN",
		"out": "OVERSHOOT",
		"p1": (0.42, 0.00),
		"p2": (0.62, 1.35),
	},
	"ANTICIPATE_OVER": {
		"label": "Anticipate + Overshoot",
		"desc": "Full cartoon wind-up and follow-through",
		"mode": "BEZIER",
		"in": "ANTICIPATE",
		"out": "OVERSHOOT",
		"p1": (0.36, -0.35),
		"p2": (0.62, 1.35),
	},
	# Native Blender 4.2+ Equations & Dynamic Effects
	"SINE": {
		"label": "Sinusoidal (Native)",
		"desc": "Blender native gentle sine easing equation",
		"mode": "SINE",
		"in": "EASE_IN",
		"out": "EASE_OUT",
		"p1": (0.37, 0.00),
		"p2": (0.63, 1.00),
	},
	"QUAD": {
		"label": "Quadratic (Native)",
		"desc": "Blender native power-of-2 easing equation",
		"mode": "QUAD",
		"in": "EASE_IN",
		"out": "EASE_OUT",
		"p1": (0.45, 0.00),
		"p2": (0.55, 1.00),
	},
	"CUBIC": {
		"label": "Cubic (Native)",
		"desc": "Blender native power-of-3 easing equation",
		"mode": "CUBIC",
		"in": "STRONG_IN",
		"out": "STRONG_OUT",
		"p1": (0.65, 0.00),
		"p2": (0.35, 1.00),
	},
	"QUART": {
		"label": "Quartic (Native)",
		"desc": "Blender native power-of-4 easing equation",
		"mode": "QUART",
		"in": "STRONG_IN",
		"out": "STRONG_OUT",
		"p1": (0.76, 0.00),
		"p2": (0.24, 1.00),
	},
	"QUINT": {
		"label": "Quintic (Native)",
		"desc": "Blender native power-of-5 easing equation",
		"mode": "QUINT",
		"in": "EXPO_IN",
		"out": "EXPO_OUT",
		"p1": (0.83, 0.00),
		"p2": (0.17, 1.00),
	},
	"EXPO": {
		"label": "Exponential (Native)",
		"desc": "Blender native sharp exponential easing",
		"mode": "EXPO",
		"in": "EXPO_IN",
		"out": "EXPO_OUT",
		"p1": (0.87, 0.00),
		"p2": (0.13, 1.00),
	},
	"CIRC": {
		"label": "Circular (Native)",
		"desc": "Blender native quarter-circle easing",
		"mode": "CIRC",
		"in": "STRONG_IN",
		"out": "STRONG_OUT",
		"p1": (0.85, 0.00),
		"p2": (0.15, 1.00),
	},
	"BACK": {
		"label": "Back (Native)",
		"desc": "Blender native overshooting back curve",
		"mode": "BACK",
		"in": "ANTICIPATE",
		"out": "OVERSHOOT",
		"p1": (0.36, -0.30),
		"p2": (0.64, 1.30),
	},
	"BOUNCE": {
		"label": "Bounce (Native)",
		"desc": "Blender native exponentially decaying bounce",
		"mode": "BOUNCE",
		"in": "LINEAR",
		"out": "SETTLE",
		"p1": (0.20, 0.20),
		"p2": (0.35, 1.18),
	},
	"ELASTIC": {
		"label": "Elastic (Native)",
		"desc": "Blender native damped spring oscillation",
		"mode": "ELASTIC",
		"in": "FAST",
		"out": "OVERSHOOT",
		"p1": (0.05, 0.92),
		"p2": (0.62, 1.35),
	},
}

EASE_IN_META = [
	("INSTANT", "Instant", "Immediate jump out of the start keyframe"),
	("LINEAR", "Linear", "Straight constant-velocity exit"),
	("EASE_IN", "Ease In", "Classic smooth acceleration out"),
	("STRONG_IN", "Strong In", "Deep slow start before accelerating"),
	("EXPO_IN", "Expo In", "Dramatic hold-then-whip start"),
	("FAST", "Fast Punch", "Snappy high-velocity launch"),
	("ANTICIPATE", "Anticipate", "Pulls back before launching forward"),
	("SNAP_IN", "Snap Kick", "Instant over-kick launch"),
]

EASE_OUT_META = [
	("INSTANT", "Instant", "Abrupt stop arriving at next keyframe"),
	("LINEAR", "Linear", "Straight constant-velocity arrival"),
	("EASE_OUT", "Ease Out", "Classic smooth deceleration into pose"),
	("STRONG_OUT", "Strong Out", "Long gentle glide into pose"),
	("EXPO_OUT", "Expo Out", "Ultra-smooth motion-graphics settle"),
	("SLAM", "Slam", "Accelerates straight into impact"),
	("OVERSHOOT", "Overshoot", "Passes target slightly then settles back"),
	("SETTLE", "Soft Settle", "Subtle micro-overshoot cushion"),
]

NATIVE_KEYFRAME_TYPES = [
	("KEYFRAME", "Keyframe", "Normal keyframe", "KEYTYPE_KEYFRAME_VEC"),
	("BREAKDOWN", "Breakdown", "Breakdown pose", "KEYTYPE_BREAKDOWN_VEC"),
	("MOVING_HOLD", "Moving Hold", "Moving hold keyframe", "KEYTYPE_MOVING_HOLD_VEC"),
	("EXTREME", "Extreme", "Extreme pose keyframe", "KEYTYPE_EXTREME_VEC"),
	("JITTER", "Jitter", "Jitter / texture keyframe", "KEYTYPE_JITTER_VEC"),
	("GENERATED", "Generated", "Auto-generated / baked keyframe (Blender 4.2+)", "KEYTYPE_GENERATED_VEC"),
]

NATIVE_HANDLE_TYPES = [
	("AUTO_CLAMPED", "Auto Clamped", "Automatic handles clamped to prevent overshoot", "HANDLE_AUTOCLAMPED"),
	("AUTO", "Automatic", "Automatic smooth handles", "HANDLE_AUTO"),
	("VECTOR", "Vector", "Straight-line handles pointing to neighbors", "HANDLE_VECTOR"),
	("ALIGNED", "Aligned", "Collinear handles maintaining tangent continuity", "HANDLE_ALIGNED"),
	("FREE", "Free", "Independent left and right handles", "HANDLE_FREE"),
]

NATIVE_EXTRAPOLATION_MODES = [
	("CONSTANT", "Constant", "Hold flat outside keyframe range", "IPO_CONSTANT"),
	("LINEAR", "Linear", "Continue slope linearly outside range", "IPO_LINEAR"),
	("MAKE_CYCLIC", "Make Cyclic (Loop)", "Add Cycles F-Modifier for looping", "FILE_REFRESH"),
	("CLEAR_CYCLIC", "Clear Cyclic", "Remove Cycles F-Modifier", "X"),
]

_CUSTOM_PRESETS = {}


def resolve_split_ease(ease_in_id, ease_out_id):
	"""Combine independent In and Out ease choices into (mode, p1, p2)."""
	if ease_in_id == "INSTANT" and ease_out_id == "INSTANT":
		return "CONSTANT", (0.0, 0.0), (1.0, 0.0)
	if ease_in_id == "LINEAR" and ease_out_id == "LINEAR":
		return "LINEAR", (0.33, 0.33), (0.67, 0.67)
	p1 = EASE_IN_HANDLES.get(ease_in_id, (0.42, 0.00))
	p2 = EASE_OUT_HANDLES.get(ease_out_id, (0.58, 1.00))
	return "BEZIER", p1, p2


def eval_cubic_bezier(p1, p2, t):
	"""Evaluate normalized cubic Bezier from (0,0) to (1,1) with control points p1, p2."""
	u = 1.0 - t
	tt = t * t
	uu = u * u
	ttt = tt * t
	x = 3.0 * uu * t * p1[0] + 3.0 * u * tt * p2[0] + ttt
	y = 3.0 * uu * t * p1[1] + 3.0 * u * tt * p2[1] + ttt
	return x, y


def apply_curve_intensity(p1, p2, intensity):
	"""Scale curve contrast around linear (1/3, 1/3) and (2/3, 2/3) by intensity factor."""
	lin1 = (1.0 / 3.0, 1.0 / 3.0)
	lin2 = (2.0 / 3.0, 2.0 / 3.0)
	np1 = (
		max(0.0, min(1.0, lin1[0] + (p1[0] - lin1[0]) * intensity)),
		max(-0.8, min(1.8, lin1[1] + (p1[1] - lin1[1]) * intensity)),
	)
	np2 = (
		max(0.0, min(1.0, lin2[0] + (p2[0] - lin2[0]) * intensity)),
		max(-0.8, min(1.8, lin2[1] + (p2[1] - lin2[1]) * intensity)),
	)
	return np1, np2


def get_user_presets_dir():
	"""Return a persistent directory for custom user presets and generated icons."""
	try:
		import bpy
		extension_path_user = getattr(bpy.utils, "extension_path_user", None)
		if callable(extension_path_user):
			return extension_path_user(__package__, path="user_presets", create=True)
		user_resource = getattr(bpy.utils, "user_resource", None)
		if callable(user_resource):
			path = user_resource("CONFIG", path="better_keyframes", create=True)
			if path:
				os.makedirs(path, exist_ok=True)
				return path
	except Exception:
		pass
	fallback = os.path.join(os.path.dirname(os.path.abspath(__file__)), "user_presets")
	os.makedirs(fallback, exist_ok=True)
	return fallback


def _custom_presets_file():
	return os.path.join(get_user_presets_dir(), "custom_presets.json")


def load_custom_presets():
	"""Load user-saved presets from disk into memory."""
	global _CUSTOM_PRESETS
	fpath = _custom_presets_file()
	if not os.path.isfile(fpath):
		_CUSTOM_PRESETS = {}
		return _CUSTOM_PRESETS
	try:
		with open(fpath, "r", encoding="utf-8") as f:
			data = json.load(f)
		_CUSTOM_PRESETS = data if isinstance(data, dict) else {}
	except Exception:
		_CUSTOM_PRESETS = {}
	return _CUSTOM_PRESETS


def save_custom_preset(name, mode, p1, p2):
	"""Persist a new custom curve preset and return its normalized ID."""
	clean_name = name.strip() or "My Curve"
	slug = re.sub(r"[^A-Za-z0-9_]+", "_", clean_name.upper()).strip("_") or "CURVE"
	preset_id = f"USER_{slug}"
	_CUSTOM_PRESETS[preset_id] = {
		"label": clean_name,
		"desc": f"Custom saved curve ({clean_name})",
		"mode": mode,
		"in": "EASE_IN",
		"out": "EASE_OUT",
		"p1": [round(float(p1[0]), 4), round(float(p1[1]), 4)],
		"p2": [round(float(p2[0]), 4), round(float(p2[1]), 4)],
	}
	with open(_custom_presets_file(), "w", encoding="utf-8") as f:
		json.dump(_CUSTOM_PRESETS, f, indent=2)
	return preset_id


def delete_custom_preset(preset_id):
	"""Delete a user-saved custom preset by ID."""
	if preset_id not in _CUSTOM_PRESETS:
		return False
	del _CUSTOM_PRESETS[preset_id]
	with open(_custom_presets_file(), "w", encoding="utf-8") as f:
		json.dump(_CUSTOM_PRESETS, f, indent=2)
	return True


def get_all_presets():
	"""Return combined dict of built-in and custom user presets."""
	merged = dict(EASE_PRESETS)
	merged.update(_CUSTOM_PRESETS)
	return merged


def get_custom_presets():
	"""Return only user-saved custom presets."""
	return _CUSTOM_PRESETS
