# BetterKeyframes v0.1-beta — Blender 3.0+ Keyframe Engine, Motion Tools,
# Grouped Changed-Property Inspector & Direct Keyframe Value Writer.

import math
import random
import re
import bpy
from . import compat

_COPIED_CURVE = {
	"mode": "BEZIER",
	"p1": (0.42, 0.00),
	"p2": (0.58, 1.00),
}

_BONE_PATH_RE = re.compile(r'pose\.bones\["([^"]+)"\]\.(.+)')


def iter_target_fcurves(context):
	"""Yield (owner_label, fcurve) tuples for all unique F-Curves in context."""
	seen = set()
	candidates = []

	if context.active_object is not None:
		candidates.append(context.active_object)
	for obj in getattr(context, "selected_objects", []) or []:
		if obj not in candidates:
			candidates.append(obj)

	def _collect_from_id(owner_name, id_block):
		anim = getattr(id_block, "animation_data", None)
		if anim is None or anim.action is None:
			return
		for fcurve in compat.iter_action_fcurves(anim):
			ptr = fcurve.as_pointer()
			if ptr not in seen:
				seen.add(ptr)
				yield owner_name, fcurve

	for obj in candidates:
		yield from _collect_from_id(obj.name, obj)
		if getattr(obj, "data", None) is not None:
			yield from _collect_from_id(obj.data.name, obj.data)
			shape_keys = getattr(obj.data, "shape_keys", None)
			if shape_keys is not None:
				yield from _collect_from_id(shape_keys.name, shape_keys)

	if context.scene is not None:
		yield from _collect_from_id(context.scene.name, context.scene)


def _iter_fcurves_only(context):
	"""Yield just F-Curve objects."""
	for _, fc in iter_target_fcurves(context):
		yield fc


def _selected_indices(fcurve):
	"""Return indices of selected keyframes on an F-Curve."""
	return [i for i, kp in enumerate(fcurve.keyframe_points) if kp.select_control_point]


def _tag_redraw(context):
	"""Force all animation editors and viewports to redraw cleanly."""
	if context.screen is None:
		return
	for area in context.screen.areas:
		if area.type in {'DOPESHEET_EDITOR', 'GRAPH_EDITOR', 'VIEW_3D', 'NLA_EDITOR'}:
			area.tag_redraw()


def count_selected_keyframes(context):
	"""Return total number of selected keyframes across target F-Curves."""
	total = 0
	for fc in _iter_fcurves_only(context):
		total += sum(1 for kp in fc.keyframe_points if kp.select_control_point)
	return total


# ---------------------------------------------------------------------------
# Smart Changed-Property Inspector & Direct Value Editor Engine
# ---------------------------------------------------------------------------

def _classify_channel(owner_name, data_path):
	"""Parse a Blender F-Curve data_path into (group_name, category, prop_label, is_euler)."""
	m = _BONE_PATH_RE.match(data_path)
	if m:
		group_name = m.group(1)
		prop = m.group(2)
	else:
		group_name = owner_name
		prop = data_path

	if prop == "location":
		return group_name, "LOCATION", "Location", False
	if prop == "rotation_euler":
		return group_name, "ROTATION", "Rotation (Euler °)", True
	if prop == "rotation_quaternion":
		return group_name, "ROTATION", "Rotation (Quat)", False
	if prop == "rotation_axis_angle":
		return group_name, "ROTATION", "Rotation (Axis)", False
	if prop == "scale":
		return group_name, "SCALE", "Scale", False
	return group_name, "OTHER", prop, False


def collect_inspected_channels(context):
	"""Analyze all selected keyframes and group them by Bone/Object + Property.

	Returns:
		(telemetry_dict, category_summary_dict, grouped_channel_rows_list)
	"""
	key_count = 0
	curve_count = 0
	min_f = None
	max_f = None
	groups = {}
	group_order = []

	for owner_name, fc in iter_target_fcurves(context):
		sel = _selected_indices(fc)
		if not sel:
			continue
		curve_count += 1
		key_count += len(sel)

		group_name, category, prop_label, is_euler = _classify_channel(owner_name, fc.data_path)
		gkey = (owner_name, fc.data_path)
		if gkey not in groups:
			groups[gkey] = {
				"owner_name": owner_name,
				"group_name": group_name,
				"category": category,
				"prop_label": prop_label,
				"data_path": fc.data_path,
				"is_euler": is_euler,
				"channels": {},
				"key_count": 0,
				"changed": False,
				"min_f": None,
				"max_f": None,
			}
			group_order.append(gkey)

		entry = groups[gkey]
		vals = [fc.keyframe_points[i].co.y for i in sel]
		frames = [fc.keyframe_points[i].co.x for i in sel]
		f_lo, f_hi = min(frames), max(frames)
		min_f = f_lo if min_f is None else min(min_f, f_lo)
		max_f = f_hi if max_f is None else max(max_f, f_hi)
		entry["min_f"] = f_lo if entry["min_f"] is None else min(entry["min_f"], f_lo)
		entry["max_f"] = f_hi if entry["max_f"] is None else max(entry["max_f"], f_hi)

		v_first = vals[0]
		v_last = vals[-1]
		v_span = max(vals) - min(vals)
		if v_span > 1e-4:
			entry["changed"] = True

		entry["key_count"] += len(sel)
		entry["channels"][fc.array_index] = {
			"first": v_first,
			"last": v_last,
			"avg": sum(vals) / float(len(vals)),
			"changed": v_span > 1e-4,
			"count": len(sel),
		}

	# Build per-category summary for the compact popover Inspector card.
	cat_summary = {
		"LOCATION": {"groups": 0, "changed_groups": 0, "sample": ""},
		"ROTATION": {"groups": 0, "changed_groups": 0, "sample": ""},
		"SCALE": {"groups": 0, "changed_groups": 0, "sample": ""},
		"OTHER": {"groups": 0, "changed_groups": 0, "sample": ""},
	}

	rows = []
	for gkey in group_order:
		entry = groups[gkey]
		cat = entry["category"]
		cs = cat_summary[cat]
		cs["groups"] += 1
		if entry["changed"]:
			cs["changed_groups"] += 1

		# Format a concise human-readable value/change summary.
		scale_unit = (180.0 / math.pi) if entry["is_euler"] else 1.0
		unit_suffix = "°" if entry["is_euler"] else ""
		axis_names = ("W", "X", "Y", "Z") if "Quat" in entry["prop_label"] else ("X", "Y", "Z", "W")
		parts = []
		for idx in sorted(entry["channels"].keys()):
			ch = entry["channels"][idx]
			ax = axis_names[idx] if idx < 4 else str(idx)
			v0 = ch["first"] * scale_unit
			v1 = ch["last"] * scale_unit
			if ch["count"] == 1 or abs(v1 - v0) < 1e-3:
				parts.append(f"{ax}:{v0:.1f}{unit_suffix}")
			else:
				parts.append(f"{ax}:{v0:.1f}->{v1:.1f}{unit_suffix}")
		summary_str = " ".join(parts[:3])
		entry["summary"] = summary_str
		if not cs["sample"] or (entry["changed"] and "->" not in cs["sample"]):
			cs["sample"] = f"{entry['group_name']}: {summary_str}"
		rows.append(entry)

	fps = context.scene.render.fps / max(1e-4, context.scene.render.fps_base)
	span_f = (max_f - min_f) if (min_f is not None and max_f is not None) else 0.0
	telemetry = {
		"key_count": key_count,
		"curve_count": curve_count,
		"min_f": min_f,
		"max_f": max_f,
		"span_f": span_f,
		"span_sec": span_f / max(1.0, fps),
	}
	return telemetry, cat_summary, rows


def apply_inspector_channel_edits(context, edited_items, edit_mode="DELTA"):
	"""Write edited values directly into selected keyframes without moving the playhead.

	edited_items: list of dicts with keys:
		owner_name, data_path, is_euler, updates={array_index: (new_val_ui, orig_val_ui)}
	edit_mode: 'DELTA' (shift selected keys by new-orig) or 'EXACT' (set selected keys to new).
	"""
	lookup = {(it["owner_name"], it["data_path"]): it for it in edited_items}
	modified = 0

	for owner_name, fc in iter_target_fcurves(context):
		item = lookup.get((owner_name, fc.data_path))
		if item is None:
			continue
		upd = item["updates"].get(fc.array_index)
		if upd is None:
			continue
		new_ui, orig_ui = upd
		if abs(new_ui - orig_ui) < 1e-6:
			continue

		to_internal = (math.pi / 180.0) if item["is_euler"] else 1.0
		new_val = new_ui * to_internal
		delta_val = (new_ui - orig_ui) * to_internal

		sel = _selected_indices(fc)
		if not sel:
			continue
		for idx in sel:
			kp = fc.keyframe_points[idx]
			if edit_mode == "EXACT":
				dy = new_val - kp.co.y
				kp.co.y = new_val
			else:
				dy = delta_val
				kp.co.y += delta_val
			kp.handle_left.y += dy
			kp.handle_right.y += dy
		fc.update()
		modified += 1

	_tag_redraw(context)
	return modified


# ---------------------------------------------------------------------------
# Easing & Curve Application
# ---------------------------------------------------------------------------

def apply_cubic_bezier(context, p1, p2):
	"""Apply normalized cubic Bezier (p1, p2) to every selected keyframe segment."""
	modified = 0
	for fc in _iter_fcurves_only(context):
		kps = fc.keyframe_points
		sel = _selected_indices(fc)
		if not sel:
			continue
		touched = False
		for idx in sel:
			if idx >= len(kps) - 1:
				continue
			k0 = kps[idx]
			k1 = kps[idx + 1]
			dx = k1.co.x - k0.co.x
			dy = k1.co.y - k0.co.y
			if abs(dx) < 1e-6:
				continue
			k0.interpolation = 'BEZIER'
			k0.handle_right_type = 'FREE'
			k1.handle_left_type = 'FREE'
			k0.handle_right.x = k0.co.x + dx * p1[0]
			k0.handle_right.y = k0.co.y + dy * p1[1]
			k1.handle_left.x = k0.co.x + dx * p2[0]
			k1.handle_left.y = k0.co.y + dy * p2[1]
			touched = True
		if touched:
			fc.update()
			modified += 1
	_tag_redraw(context)
	return modified


def apply_interpolation(context, interp_mode, easing_type=None):
	"""Apply any native Blender 4.2+ interpolation mode and optional easing direction."""
	modified = 0
	for fc in _iter_fcurves_only(context):
		sel = _selected_indices(fc)
		if not sel:
			continue
		touched = False
		for idx in sel:
			kp = fc.keyframe_points[idx]
			try:
				kp.interpolation = interp_mode
				touched = True
			except (TypeError, ValueError):
				continue
			if easing_type is not None:
				try:
					kp.easing = easing_type
				except (TypeError, ValueError):
					pass
		if touched:
			fc.update()
			modified += 1
	_tag_redraw(context)
	return modified


def set_keyframe_type(context, kf_type):
	"""Set Blender 4.2+ keyframe marker type on all selected keyframes."""
	modified = 0
	for fc in _iter_fcurves_only(context):
		sel = _selected_indices(fc)
		if not sel:
			continue
		for idx in sel:
			try:
				fc.keyframe_points[idx].type = kf_type
			except Exception:
				pass
		fc.update()
		modified += 1
	_tag_redraw(context)
	return modified


def set_handle_type(context, handle_type):
	"""Set native handle type on selected keys."""
	modified = 0
	for fc in _iter_fcurves_only(context):
		sel = _selected_indices(fc)
		if not sel:
			continue
		for idx in sel:
			kp = fc.keyframe_points[idx]
			kp.handle_left_type = handle_type
			kp.handle_right_type = handle_type
		fc.update()
		modified += 1
	_tag_redraw(context)
	return modified


def set_extrapolation(context, mode):
	"""Set F-Curve extrapolation or cyclic F-Modifier on F-Curves with selected keys."""
	modified = 0
	for fc in _iter_fcurves_only(context):
		if not _selected_indices(fc):
			continue
		if mode in {'CONSTANT', 'LINEAR'}:
			fc.extrapolation = mode
		elif mode == 'MAKE_CYCLIC':
			if not [m for m in fc.modifiers if m.type == 'CYCLES']:
				fc.modifiers.new(type='CYCLES')
		elif mode == 'CLEAR_CYCLIC':
			for m in [m for m in fc.modifiers if m.type == 'CYCLES']:
				fc.modifiers.remove(m)
		fc.update()
		modified += 1
	_tag_redraw(context)
	return modified


# ---------------------------------------------------------------------------
# Copy / Paste Curve
# ---------------------------------------------------------------------------

def sample_selected_curve(context):
	"""Sample normalized Bezier or interpolation from the first selected keyframe segment."""
	global _COPIED_CURVE
	for fc in _iter_fcurves_only(context):
		kps = fc.keyframe_points
		for idx in _selected_indices(fc):
			if idx >= len(kps) - 1:
				continue
			k0 = kps[idx]
			k1 = kps[idx + 1]
			dx = k1.co.x - k0.co.x
			dy = k1.co.y - k0.co.y
			if k0.interpolation != 'BEZIER':
				_COPIED_CURVE = {"mode": k0.interpolation, "p1": (0.33, 0.33), "p2": (0.67, 0.67)}
				return _COPIED_CURVE
			if abs(dx) < 1e-6:
				continue
			p1x = max(0.0, min(1.0, (k0.handle_right.x - k0.co.x) / dx))
			p2x = max(0.0, min(1.0, (k1.handle_left.x - k0.co.x) / dx))
			if abs(dy) < 1e-6:
				p1y, p2y = 0.0, 1.0
			else:
				p1y = max(-0.8, min(1.8, (k0.handle_right.y - k0.co.y) / dy))
				p2y = max(-0.8, min(1.8, (k1.handle_left.y - k0.co.y) / dy))
			_COPIED_CURVE = {"mode": "BEZIER", "p1": (p1x, p1y), "p2": (p2x, p2y)}
			return _COPIED_CURVE
	return None


def get_copied_curve():
	return _COPIED_CURVE


# ---------------------------------------------------------------------------
# Motion, Timing & Stepped Utilities
# ---------------------------------------------------------------------------

def apply_stepped_timing(context, step_size, frame_offset=0.0):
	"""Toggle non-destructive Stepped Interpolation F-Curve modifier (Smooth / 2s / 3s / Ns)."""
	modified = 0
	for fc in _iter_fcurves_only(context):
		if not _selected_indices(fc):
			continue
		existing = [m for m in fc.modifiers if m.type == 'STEPPED']
		if step_size <= 1:
			for mod in existing:
				fc.modifiers.remove(mod)
		else:
			mod = existing[0] if existing else fc.modifiers.new(type='STEPPED')
			mod.frame_step = float(step_size)
			mod.frame_offset = float(frame_offset)
		fc.update()
		modified += 1
	_tag_redraw(context)
	return modified


def apply_tween_breakdown(context, factor):
	"""Blend selected keyframes between their previous and next unselected neighbors."""
	modified = 0
	for fc in _iter_fcurves_only(context):
		kps = fc.keyframe_points
		sel = _selected_indices(fc)
		if not sel:
			continue
		prev_i = sel[0] - 1
		next_i = sel[-1] + 1
		if prev_i < 0 or next_i >= len(kps):
			continue
		y_prev = kps[prev_i].co.y
		y_next = kps[next_i].co.y
		target_y = y_prev + (y_next - y_prev) * factor
		for idx in sel:
			delta = target_y - kps[idx].co.y
			kps[idx].co.y = target_y
			kps[idx].handle_left.y += delta
			kps[idx].handle_right.y += delta
		fc.update()
		modified += 1
	_tag_redraw(context)
	return modified


def apply_blend_to_neighbor(context, factor):
	"""Pull selected keys toward left neighbor (factor < 0) or right neighbor (factor > 0)."""
	modified = 0
	for fc in _iter_fcurves_only(context):
		kps = fc.keyframe_points
		sel = _selected_indices(fc)
		if not sel:
			continue
		prev_i = sel[0] - 1
		next_i = sel[-1] + 1
		target_y = None
		weight = abs(factor)
		if factor < 0.0 and prev_i >= 0:
			target_y = kps[prev_i].co.y
		elif factor > 0.0 and next_i < len(kps):
			target_y = kps[next_i].co.y
		if target_y is None:
			continue
		for idx in sel:
			new_y = kps[idx].co.y + (target_y - kps[idx].co.y) * weight
			delta = new_y - kps[idx].co.y
			kps[idx].co.y = new_y
			kps[idx].handle_left.y += delta
			kps[idx].handle_right.y += delta
		fc.update()
		modified += 1
	_tag_redraw(context)
	return modified


def apply_push_pull(context, amount):
	"""Exaggerate (amount > 0) or dampen (amount < 0) selected keys around their mean."""
	scale = 1.0 + amount
	modified = 0
	for fc in _iter_fcurves_only(context):
		kps = fc.keyframe_points
		sel = _selected_indices(fc)
		if len(sel) < 2:
			continue
		avg_y = sum(kps[i].co.y for i in sel) / float(len(sel))
		for idx in sel:
			new_y = avg_y + (kps[idx].co.y - avg_y) * scale
			delta = new_y - kps[idx].co.y
			kps[idx].co.y = new_y
			kps[idx].handle_left.y += delta
			kps[idx].handle_right.y += delta
		fc.update()
		modified += 1
	_tag_redraw(context)
	return modified


def apply_ease_shift(context, strength):
	"""Shift interior selected keyframes along an exponential ease curve."""
	modified = 0
	power = 2.0 ** (strength * 2.5)
	for fc in _iter_fcurves_only(context):
		kps = fc.keyframe_points
		sel = _selected_indices(fc)
		if len(sel) < 3:
			continue
		k_start = kps[sel[0]]
		k_end = kps[sel[-1]]
		dx = k_end.co.x - k_start.co.x
		dy = k_end.co.y - k_start.co.y
		if abs(dx) < 1e-6:
			continue
		for idx in sel[1:-1]:
			t = max(0.0, min(1.0, (kps[idx].co.x - k_start.co.x) / dx))
			new_y = k_start.co.y + dy * (t ** power)
			delta = new_y - kps[idx].co.y
			kps[idx].co.y = new_y
			kps[idx].handle_left.y += delta
			kps[idx].handle_right.y += delta
		fc.update()
		modified += 1
	_tag_redraw(context)
	return modified


def apply_smooth_gaussian(context, iterations=1):
	"""Apply 3-tap Gaussian smoothing across selected interior keyframes."""
	modified = 0
	for fc in _iter_fcurves_only(context):
		kps = fc.keyframe_points
		sel = _selected_indices(fc)
		if len(sel) < 3:
			continue
		for _ in range(max(1, iterations)):
			new_vals = {}
			for pos in range(1, len(sel) - 1):
				i_prev, i_cur, i_next = sel[pos - 1], sel[pos], sel[pos + 1]
				new_vals[i_cur] = 0.25 * kps[i_prev].co.y + 0.50 * kps[i_cur].co.y + 0.25 * kps[i_next].co.y
			for idx, ny in new_vals.items():
				delta = ny - kps[idx].co.y
				kps[idx].co.y = ny
				kps[idx].handle_left.y += delta
				kps[idx].handle_right.y += delta
		fc.update()
		modified += 1
	_tag_redraw(context)
	return modified


def apply_hold_pose(context, hold_frames=6):
	"""Duplicate selected keyframes forward by hold_frames with flat VECTOR handles."""
	modified = 0
	for fc in _iter_fcurves_only(context):
		sel = _selected_indices(fc)
		if not sel:
			continue
		to_insert = []
		for idx in sel:
			kp = fc.keyframe_points[idx]
			kp.interpolation = 'BEZIER'
			kp.handle_right_type = 'VECTOR'
			to_insert.append((kp.co.x + hold_frames, kp.co.y, kp.type))
		for fx, fy, ktype in to_insert:
			new_kp = fc.keyframe_points.insert(fx, fy)
			new_kp.type = ktype
			new_kp.interpolation = 'BEZIER'
			new_kp.handle_left_type = 'VECTOR'
			new_kp.handle_right_type = 'AUTO_CLAMPED'
			new_kp.select_control_point = True
		fc.update()
		modified += 1
	_tag_redraw(context)
	return modified


def apply_stagger(context, step_frames=1.0, order_mode="ASC"):
	"""Offset selected keyframes sequentially per bone/channel for overlapping action."""
	grouped = {}
	order = []
	for fc in _iter_fcurves_only(context):
		sel = _selected_indices(fc)
		if not sel:
			continue
		group_key = fc.data_path.rsplit(".", 1)[0] if "." in fc.data_path else fc.data_path
		if group_key not in grouped:
			grouped[group_key] = []
			order.append(group_key)
		grouped[group_key].append((fc, sel))

	if order_mode == "DESC":
		order.reverse()
	elif order_mode == "RANDOM":
		random.shuffle(order)

	modified = 0
	for rank, gkey in enumerate(order):
		shift = rank * step_frames
		if abs(shift) < 1e-6:
			continue
		for fc, sel in grouped[gkey]:
			for idx in sel:
				kp = fc.keyframe_points[idx]
				kp.co.x += shift
				kp.handle_left.x += shift
				kp.handle_right.x += shift
			fc.update()
			modified += 1
	_tag_redraw(context)
	return modified


def apply_retime_scale(context, factor, anchor="FIRST", snap_whole=True):
	"""Scale timing of selected keyframes around FIRST, CFRA, or LAST frame."""
	all_frames = []
	targets = []
	for fc in _iter_fcurves_only(context):
		sel = _selected_indices(fc)
		if sel:
			targets.append((fc, sel))
			for idx in sel:
				all_frames.append(fc.keyframe_points[idx].co.x)

	if not all_frames:
		return 0

	if anchor == "FIRST":
		pivot = min(all_frames)
	elif anchor == "LAST":
		pivot = max(all_frames)
	else:
		pivot = float(context.scene.frame_current)

	modified = 0
	for fc, sel in targets:
		for idx in sel:
			kp = fc.keyframe_points[idx]
			old_x = kp.co.x
			new_x = pivot + (old_x - pivot) * factor
			if snap_whole:
				new_x = round(new_x)
			hl_dx = (kp.handle_left.x - old_x) * factor
			hr_dx = (kp.handle_right.x - old_x) * factor
			kp.co.x = new_x
			kp.handle_left.x = new_x + hl_dx
			kp.handle_right.x = new_x + hr_dx
		fc.update()
		modified += 1
	_tag_redraw(context)
	return modified


def snap_to_whole_frames(context):
	"""Round all selected keyframe timestamps to integer frames (fixes FBX/Mixamo drift)."""
	modified = 0
	for fc in _iter_fcurves_only(context):
		sel = _selected_indices(fc)
		if not sel:
			continue
		for idx in sel:
			kp = fc.keyframe_points[idx]
			new_x = round(kp.co.x)
			dx = new_x - kp.co.x
			if abs(dx) > 1e-6:
				kp.co.x = new_x
				kp.handle_left.x += dx
				kp.handle_right.x += dx
		fc.update()
		modified += 1
	_tag_redraw(context)
	return modified


def reverse_selected_keys(context):
	"""Mirror selected keyframe timing left-to-right within their bounding span."""
	modified = 0
	for fc in _iter_fcurves_only(context):
		sel = _selected_indices(fc)
		if len(sel) < 2:
			continue
		kps = fc.keyframe_points
		xs = [kps[i].co.x for i in sel]
		mid = 0.5 * (min(xs) + max(xs))
		for idx in sel:
			kp = kps[idx]
			old_hl = kp.handle_left.copy()
			old_hr = kp.handle_right.copy()
			kp.co.x = 2.0 * mid - kp.co.x
			kp.handle_left.x = 2.0 * mid - old_hr.x
			kp.handle_left.y = old_hr.y
			kp.handle_right.x = 2.0 * mid - old_hl.x
			kp.handle_right.y = old_hl.y
		fc.update()
		modified += 1
	_tag_redraw(context)
	return modified


def delete_selected_keys(context):
	"""Delete all currently selected keyframes cleanly."""
	deleted = 0
	for fc in _iter_fcurves_only(context):
		sel = _selected_indices(fc)
		if not sel:
			continue
		for idx in reversed(sel):
			fc.keyframe_points.remove(fc.keyframe_points[idx], fast=True)
			deleted += 1
		fc.update()
	_tag_redraw(context)
	return deleted


def add_quick_modifier(context, mod_type):
	"""Add or clear F-Curve modifiers (NOISE, CYCLES, LIMITS, CLEAR) on selected channels."""
	modified = 0
	for fc in _iter_fcurves_only(context):
		if not _selected_indices(fc):
			continue
		if mod_type == 'CLEAR':
			while len(fc.modifiers) > 0:
				fc.modifiers.remove(fc.modifiers[0])
		else:
			mod = fc.modifiers.new(type=mod_type)
			if mod_type == 'NOISE':
				mod.scale = 12.0
				mod.strength = 0.15
		fc.update()
		modified += 1
	_tag_redraw(context)
	return modified


# ---------------------------------------------------------------------------
# Context-Aware Native Blender 4.2+ Operator Dispatcher
# ---------------------------------------------------------------------------

def run_native_blender_op(context, op_name, **kwargs):
	"""Invoke the matching native Blender 4.2+ Graph/DopeSheet/Timeline operator safely."""
	space_type = getattr(context.space_data, "type", "DOPESHEET_EDITOR")
	is_graph = (space_type == 'GRAPH_EDITOR')

	if op_name == "NATIVE_MENU":
		if is_graph:
			bpy.ops.wm.call_menu(name="GRAPH_MT_context_menu")
		else:
			mode = getattr(context.space_data, "mode", "DOPESHEET")
			menu = "TIME_MT_context_menu" if mode == 'TIMELINE' else "DOPESHEET_MT_context_menu"
			if hasattr(bpy.types, menu):
				bpy.ops.wm.call_menu(name=menu)
			else:
				bpy.ops.wm.call_menu(name="DOPESHEET_MT_context_menu")
		return True

	ops_ns = bpy.ops.graph if is_graph else bpy.ops.action
	op_map = {
		"INSERT": "keyframe_insert",
		"DUPLICATE": "duplicate_move",
		"COPY": "copy",
		"PASTE": "paste",
		"CLEAN": "clean",
		"DECIMATE": "decimate",
		"SMOOTH": "smooth",
		"SAMPLE": "sample",
		"BAKE": "bake_keys",
		"SNAP": "snap",
		"MIRROR": "mirror",
	}
	func_name = op_map.get(op_name)
	if not func_name or not hasattr(ops_ns, func_name):
		return False

	op_call = getattr(ops_ns, func_name)
	if not op_call.poll():
		return False

	try:
		if kwargs:
			op_call(**kwargs)
		else:
			op_call()
		return True
	except Exception:
		try:
			op_call('INVOKE_DEFAULT')
			return True
		except Exception:
			return False
