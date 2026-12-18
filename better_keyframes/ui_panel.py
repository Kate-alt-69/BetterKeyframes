# BetterKeyframes v0.1-beta — Clean Native Blender 3.0+ Popover UI, Native Undo/Redo,
# 1-Click Action Menus & Playhead-Free Keyframe Value Inspector Dialog.

import math
import bpy
from . import compat
from . import curve_store
from . import icon_gen
from . import keyframe_ops as kops
from . import presets

_IS_SYNCING = False
_ENUM_CACHE = {}


def _push_undo(message):
	"""Push a named Blender Undo/Redo snapshot so Ctrl+Z / Ctrl+Shift+Z work on every live edit."""
	try:
		bpy.ops.ed.undo_push(message=f"BetterKeyframes: {message}")
	except Exception:
		pass


def _safe_icon(icon_name, fallback="NONE"):
	"""Return icon_name if supported in this Blender build, otherwise fallback."""
	try:
		enum_items = bpy.types.UILayout.bl_rna.functions["prop"].parameters["icon"].enum_items
		if icon_name in enum_items:
			return icon_name
	except Exception:
		pass
	return fallback


def _get_ease_preset_items(self, context):
	items = []
	idx = 0
	native_modes = compat.available_interpolation_modes()
	for pid, spec in presets.get_all_presets().items():
		icon_id = icon_gen.get_icon_id(f"preset_{pid.lower()}")
		label = spec["label"]
		description = spec["desc"]
		if spec.get("mode", "BEZIER") not in native_modes:
			label += " (Bezier)"
			description += " Uses the matching Bezier approximation on this Blender version."
		items.append((pid, label, description, icon_id, idx))
		idx += 1
	custom_icon = icon_gen.get_icon_id("preset_custom")
	items.append(("CUSTOM", "Custom / Mixed", "Mix In & Out below or sculpt the Curve Graph", custom_icon, idx))
	_ENUM_CACHE["ease_preset"] = items
	return items


def _get_ease_in_items(self, context):
	items = []
	for idx, (in_id, label, desc) in enumerate(presets.EASE_IN_META):
		icon_id = icon_gen.get_icon_id(f"in_{in_id.lower()}")
		items.append((in_id, label, desc, icon_id, idx))
	_ENUM_CACHE["ease_in"] = items
	return items


def _get_ease_out_items(self, context):
	items = []
	for idx, (out_id, label, desc) in enumerate(presets.EASE_OUT_META):
		icon_id = icon_gen.get_icon_id(f"out_{out_id.lower()}")
		items.append((out_id, label, desc, icon_id, idx))
	_ENUM_CACHE["ease_out"] = items
	return items


def _get_kf_type_items(self, context):
	items = []
	available_types = compat.available_keyframe_type_ids()
	for idx, (kid, label, desc, icon_name) in enumerate(presets.NATIVE_KEYFRAME_TYPES):
		if kid not in available_types:
			continue
		items.append((kid, label, desc, _safe_icon(icon_name, "KEYFRAME"), idx))
	_ENUM_CACHE["kf_type"] = items
	return items


def _get_handle_items(self, context):
	items = []
	for idx, (hid, label, desc, icon_name) in enumerate(presets.NATIVE_HANDLE_TYPES):
		items.append((hid, label, desc, _safe_icon(icon_name, "HANDLE_AUTO"), idx))
	_ENUM_CACHE["handle_type"] = items
	return items


def _get_extrap_items(self, context):
	items = []
	for idx, (eid, label, desc, icon_name) in enumerate(presets.NATIVE_EXTRAPOLATION_MODES):
		items.append((eid, label, desc, _safe_icon(icon_name, "IPO_CONSTANT"), idx))
	_ENUM_CACHE["extrap"] = items
	return items


def _resolve_active_curve(props):
	all_presets = presets.get_all_presets()
	preset_id = props.ease_preset
	if preset_id != "CUSTOM" and preset_id in all_presets:
		spec = all_presets[preset_id]
		mode = spec["mode"]
		p1 = tuple(spec["p1"])
		p2 = tuple(spec["p2"])
	else:
		mode, p1, p2 = presets.resolve_split_ease(props.ease_in, props.ease_out)

	if mode == "BEZIER" and abs(props.curve_intensity - 1.0) > 1e-4:
		p1, p2 = presets.apply_curve_intensity(p1, p2, props.curve_intensity)
	return mode, p1, p2


def _apply_active_ease(context, props, undo_label="Ease"):
	mode, p1, p2 = _resolve_active_curve(props)
	curve_store.sync_curve_widget_from_bezier(mode, p1, p2)
	if mode == "BEZIER" or mode not in compat.available_interpolation_modes():
		kops.apply_cubic_bezier(context, p1, p2)
	else:
		kops.apply_interpolation(context, mode)
	_push_undo(undo_label)


def _on_ease_preset_update(self, context):
	global _IS_SYNCING
	if _IS_SYNCING:
		return
	_IS_SYNCING = True
	try:
		all_presets = presets.get_all_presets()
		if self.ease_preset in all_presets:
			spec = all_presets[self.ease_preset]
			if spec.get("in") in presets.EASE_IN_HANDLES:
				self.ease_in = spec["in"]
			if spec.get("out") in presets.EASE_OUT_HANDLES:
				self.ease_out = spec["out"]
		self.curve_intensity = 1.0
		_apply_active_ease(context, self, f"Ease ({self.ease_preset})")
	finally:
		_IS_SYNCING = False


def _on_split_ease_update(self, context):
	global _IS_SYNCING
	if _IS_SYNCING:
		return
	_IS_SYNCING = True
	try:
		self.ease_preset = "CUSTOM"
		_apply_active_ease(context, self, f"Split Ease ({self.ease_in}/{self.ease_out})")
	finally:
		_IS_SYNCING = False


def _on_intensity_update(self, context):
	if _IS_SYNCING:
		return
	_apply_active_ease(context, self, "Curve Intensity")


def _on_kf_type_update(self, context):
	if _IS_SYNCING:
		return
	kops.set_keyframe_type(context, self.keyframe_type)
	_push_undo(f"Keyframe Type ({self.keyframe_type})")


def _on_handle_type_update(self, context):
	if _IS_SYNCING:
		return
	kops.set_handle_type(context, self.handle_type)
	_push_undo(f"Handle Type ({self.handle_type})")


def _on_extrap_update(self, context):
	if _IS_SYNCING:
		return
	kops.set_extrapolation(context, self.extrapolation_mode)
	_push_undo(f"Extrapolation ({self.extrapolation_mode})")


def _on_stepped_mode_update(self, context):
	if _IS_SYNCING:
		return
	mapping = {"SMOOTH": 1, "ON_2S": 2, "ON_3S": 3, "ON_4S": 4}
	step = mapping.get(self.stepped_mode, self.step_custom)
	kops.apply_stepped_timing(context, step, frame_offset=self.step_offset)
	_push_undo(f"Stepped Timing ({step}s)")


def _on_step_custom_update(self, context):
	if _IS_SYNCING or self.stepped_mode != "CUSTOM":
		return
	kops.apply_stepped_timing(context, self.step_custom, frame_offset=self.step_offset)
	_push_undo(f"Stepped Timing ({self.step_custom}s)")


def _on_tween_update(self, context):
	if _IS_SYNCING:
		return
	kops.apply_tween_breakdown(context, self.tween_factor)
	_push_undo("Breakdown / Tween")


def _on_blend_neighbor_update(self, context):
	if _IS_SYNCING:
		return
	kops.apply_blend_to_neighbor(context, self.blend_neighbor)
	_push_undo("Blend to Neighbor")


def _on_push_pull_update(self, context):
	if _IS_SYNCING:
		return
	kops.apply_push_pull(context, self.push_pull)
	_push_undo("Push / Pull")


def _on_ease_shift_update(self, context):
	if _IS_SYNCING:
		return
	kops.apply_ease_shift(context, self.ease_shift)
	_push_undo("Ease Shift")


# ---------------------------------------------------------------------------
# PropertyGroups
# ---------------------------------------------------------------------------

class BetterKeyframesChannelItem(bpy.types.PropertyGroup):
	"""One editable bone/object property row inside the Keyframe Value Editor dialog."""

	owner_name: bpy.props.StringProperty()
	group_name: bpy.props.StringProperty()
	category: bpy.props.StringProperty()
	prop_label: bpy.props.StringProperty()
	data_path: bpy.props.StringProperty()
	is_euler: bpy.props.BoolProperty(default=False)
	is_quat: bpy.props.BoolProperty(default=False)
	changed: bpy.props.BoolProperty(default=False)
	key_count: bpy.props.IntProperty(default=0)
	summary: bpy.props.StringProperty()

	has_0: bpy.props.BoolProperty(default=False)
	has_1: bpy.props.BoolProperty(default=False)
	has_2: bpy.props.BoolProperty(default=False)
	has_3: bpy.props.BoolProperty(default=False)

	val_0: bpy.props.FloatProperty(name="X", precision=3)
	val_1: bpy.props.FloatProperty(name="Y", precision=3)
	val_2: bpy.props.FloatProperty(name="Z", precision=3)
	val_3: bpy.props.FloatProperty(name="W", precision=3)

	orig_0: bpy.props.FloatProperty()
	orig_1: bpy.props.FloatProperty()
	orig_2: bpy.props.FloatProperty()
	orig_3: bpy.props.FloatProperty()


class BetterKeyframesSettings(bpy.types.PropertyGroup):
	"""Scene-level native Blender properties driving the clean BetterKeyframes popover."""

	show_graph: bpy.props.BoolProperty(name="Curve Graph", default=True)
	show_motion: bpy.props.BoolProperty(name="Motion & Timing", default=False)
	show_controls: bpy.props.BoolProperty(name="Keyframe Controls", default=False)
	show_inspector: bpy.props.BoolProperty(name="Changed Values", default=True)

	keyframe_type: bpy.props.EnumProperty(
		name="Type",
		description="Set Blender 4.2+ keyframe marker type (live + undoable)",
		items=_get_kf_type_items,
		update=_on_kf_type_update,
	)

	ease_preset: bpy.props.EnumProperty(
		name="Mode",
		description="Unified easing presets and Blender 4.2+ interpolation modes (live + undoable)",
		items=_get_ease_preset_items,
		update=_on_ease_preset_update,
	)

	ease_in: bpy.props.EnumProperty(
		name="In",
		description="Outgoing ease leaving the start keyframe (live + undoable)",
		items=_get_ease_in_items,
		update=_on_split_ease_update,
	)

	ease_out: bpy.props.EnumProperty(
		name="Out",
		description="Incoming ease arriving at the next keyframe (live + undoable)",
		items=_get_ease_out_items,
		update=_on_split_ease_update,
	)

	curve_intensity: bpy.props.FloatProperty(
		name="Intensity",
		description="Dial curve snap softer (<1.0) or punchier (>1.0)",
		default=1.0,
		min=0.0,
		max=2.0,
		subtype='FACTOR',
		update=_on_intensity_update,
	)

	custom_preset_name: bpy.props.StringProperty(
		name="Preset Name",
		default="My Curve",
	)

	stepped_mode: bpy.props.EnumProperty(
		name="Stepped",
		description="Non-destructive 2D/3D stepped timing (live + undoable)",
		items=[
			("SMOOTH", "Smooth (1s)", "Remove stepped modifier for smooth playback"),
			("ON_2S", "On 2s", "Hold every 2 frames (classic 12fps 2D/3D feel)"),
			("ON_3S", "On 3s", "Hold every 3 frames (stylized 8fps feel)"),
			("ON_4S", "On 4s", "Hold every 4 frames"),
			("CUSTOM", "Custom...", "Live custom frame step and offset"),
		],
		default="SMOOTH",
		update=_on_stepped_mode_update,
	)

	step_custom: bpy.props.IntProperty(name="Step", default=4, min=1, max=24, update=_on_step_custom_update)
	step_offset: bpy.props.FloatProperty(name="Offset", default=0.0, min=-24.0, max=24.0, update=_on_step_custom_update)

	pose_tool: bpy.props.EnumProperty(
		name="Pose Slider",
		description="Live pose/curve slider (auto-applies with Undo)",
		items=[
			("BREAKDOWN", "Breakdown / Tween", "Blend selected keys between previous and next pose"),
			("NEIGHBOR", "Blend to Neighbor", "Pull selected keys toward left or right neighbor"),
			("PUSH_PULL", "Push / Pull", "Exaggerate or dampen pose contrast"),
			("EASE_SHIFT", "Ease Shift", "Exponential ease shift across selected range"),
		],
		default="BREAKDOWN",
	)

	tween_factor: bpy.props.FloatProperty(
		name="Factor", default=0.5, min=-0.25, max=1.25, subtype='FACTOR', update=_on_tween_update,
	)
	blend_neighbor: bpy.props.FloatProperty(
		name="Blend", default=0.0, min=-1.0, max=1.0, subtype='FACTOR', update=_on_blend_neighbor_update,
	)
	push_pull: bpy.props.FloatProperty(
		name="Amount", default=0.0, min=-1.0, max=1.0, subtype='FACTOR', update=_on_push_pull_update,
	)
	ease_shift: bpy.props.FloatProperty(
		name="Shift", default=0.0, min=-1.0, max=1.0, subtype='FACTOR', update=_on_ease_shift_update,
	)

	timing_tool: bpy.props.EnumProperty(
		name="Timing",
		items=[
			("HOLD", "Hold Pose", "Duplicate selected keys forward with flat hold"),
			("STAGGER", "Stagger Channels", "Offset channels sequentially for overlapping action"),
			("RETIME", "Retime / Scale", "Scale timing faster or slower around an anchor"),
		],
		default="HOLD",
	)

	hold_frames: bpy.props.IntProperty(name="Frames", default=6, min=1, max=240)
	stagger_frames: bpy.props.FloatProperty(name="Offset", default=1.0, min=-30.0, max=30.0)
	stagger_order: bpy.props.EnumProperty(
		name="Order",
		items=[("ASC", "Asc", "Ascending"), ("DESC", "Desc", "Reverse"), ("RANDOM", "Rand", "Random")],
		default="ASC",
	)
	retime_factor: bpy.props.FloatProperty(name="Scale", default=1.0, min=0.1, max=5.0)
	retime_anchor: bpy.props.EnumProperty(
		name="Anchor",
		items=[("FIRST", "First", "First key"), ("CFRA", "Playhead", "Playhead"), ("LAST", "Last", "Last key")],
		default="FIRST",
	)

	handle_type: bpy.props.EnumProperty(
		name="Handles",
		description="Set Blender native handle type (live + undoable)",
		items=_get_handle_items,
		update=_on_handle_type_update,
	)

	extrapolation_mode: bpy.props.EnumProperty(
		name="Extrapolate",
		description="Set channel extrapolation or cyclic looping (live + undoable)",
		items=_get_extrap_items,
		update=_on_extrap_update,
	)

	# Inspector Dialog Collection & Filters.
	inspector_items: bpy.props.CollectionProperty(type=BetterKeyframesChannelItem)
	inspector_category: bpy.props.EnumProperty(
		name="Property",
		items=[
			("ALL", "All", "Show all keyed properties"),
			("LOCATION", "Location", "Show Location channels only"),
			("ROTATION", "Rotation", "Show Rotation channels only"),
			("SCALE", "Scale", "Show Scale channels only"),
			("OTHER", "Other", "Show custom / shape key / other channels"),
		],
		default="ALL",
	)
	inspector_search: bpy.props.StringProperty(name="Search", default="")
	inspector_only_changed: bpy.props.BoolProperty(name="Changed Only", default=True)
	inspector_edit_mode: bpy.props.EnumProperty(
		name="Write Mode",
		items=[
			("DELTA", "Offset (Δ)", "Shift all selected keys on that channel by the change you type"),
			("EXACT", "Set Exact", "Set all selected keys on that channel to the exact value you type"),
		],
		default="DELTA",
	)
	inspector_page: bpy.props.IntProperty(name="Page", default=0, min=0)


# ---------------------------------------------------------------------------
# Operators & 1-Click Native Action Menu
# ---------------------------------------------------------------------------

class BETTERKF_OT_open_popover(bpy.types.Operator):
	"""Open the clean native BetterKeyframes floating popover."""

	bl_idname = "better_keyframes.open_popover"
	bl_label = "BetterKeyframes"

	def execute(self, context):
		curve_store.get_curve_node(create=True)
		bpy.ops.wm.call_panel(name="BETTERKF_PT_popover", keep_open=True)
		return {'FINISHED'}


class BETTERKF_OT_undo_redo(bpy.types.Operator):
	"""Trigger Blender's native Undo or Redo directly from the popover header."""

	bl_idname = "better_keyframes.undo_redo"
	bl_label = "Undo / Redo"

	mode: bpy.props.StringProperty(default="UNDO")

	def execute(self, context):
		try:
			if self.mode == "REDO":
				bpy.ops.ed.redo()
			else:
				bpy.ops.ed.undo()
		except Exception:
			pass
		return {'FINISHED'}


class BETTERKF_OT_inspector_dialog(bpy.types.Operator):
	"""Open the full Keyframe Value Editor to inspect and edit changed keyframe values without moving the playhead."""

	bl_idname = "better_keyframes.inspector_dialog"
	bl_label = "Keyframe Value Editor"
	bl_description = "Inspect and directly edit changed keyframe values across all selected bones and channels"
	bl_options = {'REGISTER', 'UNDO'}

	initial_category: bpy.props.StringProperty(default="ALL")

	def invoke(self, context, event):
		props = context.scene.better_keyframes
		props.inspector_category = self.initial_category if self.initial_category in {"ALL", "LOCATION", "ROTATION", "SCALE", "OTHER"} else "ALL"
		props.inspector_page = 0

		_, _, rows = kops.collect_inspected_channels(context)
		props.inspector_items.clear()

		max_keys = max((r["key_count"] for r in rows), default=1)
		props.inspector_edit_mode = "EXACT" if max_keys <= 3 else "DELTA"

		for r in rows:
			item = props.inspector_items.add()
			item.owner_name = r["owner_name"]
			item.group_name = r["group_name"]
			item.category = r["category"]
			item.prop_label = r["prop_label"]
			item.data_path = r["data_path"]
			item.is_euler = r["is_euler"]
			item.is_quat = ("Quat" in r["prop_label"])
			item.changed = r["changed"]
			item.key_count = r["key_count"]
			item.summary = r["summary"]

			unit = (180.0 / math.pi) if r["is_euler"] else 1.0
			for idx in range(4):
				ch = r["channels"].get(idx)
				if ch is not None:
					setattr(item, f"has_{idx}", True)
					val_ui = ch["first"] * unit
					setattr(item, f"val_{idx}", val_ui)
					setattr(item, f"orig_{idx}", val_ui)

		return context.window_manager.invoke_props_dialog(self, width=620)

	def _filtered_items(self, props):
		cat = props.inspector_category
		query = props.inspector_search.strip().lower()
		only_chg = props.inspector_only_changed
		out = []
		for item in props.inspector_items:
			if cat != "ALL" and item.category != cat:
				continue
			if only_chg and not item.changed and item.key_count > 3:
				continue
			if query and query not in item.group_name.lower() and query not in item.prop_label.lower():
				continue
			out.append(item)
		return out

	def draw(self, context):
		layout = self.layout
		props = context.scene.better_keyframes

		row_f = layout.row(align=True)
		row_f.prop(props, "inspector_category", expand=True)

		row_s = layout.row(align=True)
		row_s.prop(props, "inspector_search", text="", icon='VIEWZOOM')
		row_s.prop(props, "inspector_only_changed", toggle=True)
		row_s.prop(props, "inspector_edit_mode", text="")

		filtered = self._filtered_items(props)
		per_page = 14
		total = len(filtered)
		max_page = max(0, (total - 1) // per_page)
		page = min(props.inspector_page, max_page)
		start = page * per_page
		slice_items = filtered[start:start + per_page]

		row_pg = layout.row(align=True)
		row_pg.label(text=f"Showing {len(slice_items)} of {total} channel groups (click OK to write directly to keyframes)")
		if max_page > 0:
			op_prev = row_pg.operator(BETTERKF_OT_inspector_page.bl_idname, text="", icon='TRIA_LEFT')
			op_prev.delta = -1
			row_pg.label(text=f"{page + 1}/{max_page + 1}")
			op_next = row_pg.operator(BETTERKF_OT_inspector_page.bl_idname, text="", icon='TRIA_RIGHT')
			op_next.delta = 1

		if not slice_items:
			box_empty = layout.box()
			box_empty.label(text="No matching channels. Try disabling 'Changed Only' or clearing search.", icon='INFO')
			return

		box = layout.box()
		for item in slice_items:
			row = box.row(align=True)
			split = row.split(factor=0.44, align=True)
			col_lbl = split.column(align=True)
			badge = "*" if item.changed else " "
			col_lbl.label(text=f"{badge} {item.group_name} · {item.prop_label}")

			row_vals = split.row(align=True)
			labels = ("W", "X", "Y", "Z") if item.is_quat else ("X", "Y", "Z", "W")
			for idx in range(4):
				if getattr(item, f"has_{idx}"):
					row_vals.prop(item, f"val_{idx}", text=labels[idx])

	def execute(self, context):
		props = context.scene.better_keyframes
		edits = []
		for item in props.inspector_items:
			updates = {}
			for idx in range(4):
				if getattr(item, f"has_{idx}"):
					updates[idx] = (getattr(item, f"val_{idx}"), getattr(item, f"orig_{idx}"))
			if updates:
				edits.append({
					"owner_name": item.owner_name,
					"data_path": item.data_path,
					"is_euler": item.is_euler,
					"updates": updates,
				})

		count = kops.apply_inspector_channel_edits(context, edits, edit_mode=props.inspector_edit_mode)
		if count > 0:
			self.report({'INFO'}, f"Updated {count} F-Curve(s) directly (Ctrl+Z to undo)")
		else:
			self.report({'INFO'}, "No values were modified")
		return {'FINISHED'}


class BETTERKF_OT_inspector_page(bpy.types.Operator):
	bl_idname = "better_keyframes.inspector_page"
	bl_label = "Inspector Page"

	delta: bpy.props.IntProperty(default=1)

	def execute(self, context):
		props = context.scene.better_keyframes
		props.inspector_page = max(0, props.inspector_page + self.delta)
		return {'FINISHED'}


class BETTERKF_OT_apply_graph(bpy.types.Operator):
	bl_idname = "better_keyframes.apply_graph"
	bl_label = "Use Graph"
	bl_description = "Sync your hand-sculpted Curve Graph above onto the selected keyframes (Ctrl+Z undoable)"
	bl_options = {'REGISTER', 'UNDO'}

	def execute(self, context):
		p1, p2 = curve_store.extract_bezier_from_curve_widget()
		count = kops.apply_cubic_bezier(context, p1, p2)
		self.report({'INFO'}, f"Synced curve to {count} F-Curve(s)")
		return {'FINISHED'}


class BETTERKF_OT_reset_graph(bpy.types.Operator):
	bl_idname = "better_keyframes.reset_graph"
	bl_label = "Reset"
	bl_options = {'REGISTER', 'UNDO'}

	def execute(self, context):
		props = context.scene.better_keyframes
		props.curve_intensity = 1.0
		props.ease_preset = "SMOOTH"
		return {'FINISHED'}


class BETTERKF_OT_invert_graph(bpy.types.Operator):
	bl_idname = "better_keyframes.invert_graph"
	bl_label = "Invert"
	bl_description = "Mirror the active curve diagonally (Ctrl+Z undoable)"
	bl_options = {'REGISTER', 'UNDO'}

	def execute(self, context):
		p1, p2 = curve_store.extract_bezier_from_curve_widget()
		inv_p1 = (1.0 - p2[0], 1.0 - p2[1])
		inv_p2 = (1.0 - p1[0], 1.0 - p1[1])
		curve_store.sync_curve_widget_from_bezier("BEZIER", inv_p1, inv_p2)
		kops.apply_cubic_bezier(context, inv_p1, inv_p2)
		return {'FINISHED'}


class BETTERKF_OT_save_custom_preset(bpy.types.Operator):
	bl_idname = "better_keyframes.save_custom_preset"
	bl_label = "Save Preset"
	bl_description = "Save current graph curve into the Ease Mode dropdown with a curve icon"
	bl_options = {'REGISTER', 'UNDO'}

	def execute(self, context):
		props = context.scene.better_keyframes
		p1, p2 = curve_store.extract_bezier_from_curve_widget()
		pid = presets.save_custom_preset(props.custom_preset_name, "BEZIER", p1, p2)
		icon_gen.register_custom_preset_icon(pid, "BEZIER", p1, p2)
		props.ease_preset = pid
		self.report({'INFO'}, f"Saved preset '{props.custom_preset_name}'")
		return {'FINISHED'}


class BETTERKF_OT_delete_custom_preset(bpy.types.Operator):
	bl_idname = "better_keyframes.delete_custom_preset"
	bl_label = "Delete Preset"
	bl_options = {'REGISTER', 'UNDO'}

	def execute(self, context):
		props = context.scene.better_keyframes
		if presets.delete_custom_preset(props.ease_preset):
			props.ease_preset = "SMOOTH"
			self.report({'INFO'}, "Deleted custom preset")
		return {'FINISHED'}


class BETTERKF_OT_run_action(bpy.types.Operator):
	"""Execute any 1-click keyframe, timing, filter, or native Blender action with full Undo/Redo."""

	bl_idname = "better_keyframes.run_action"
	bl_label = "Keyframe Action"
	bl_options = {'REGISTER', 'UNDO'}

	action: bpy.props.StringProperty(default="REVERSE")

	def execute(self, context):
		props = context.scene.better_keyframes
		act = self.action

		if act == "STOCK_MENU":
			kops.run_native_blender_op(context, "NATIVE_MENU")
		elif act == "TIMING_RUN":
			if props.timing_tool == "HOLD":
				kops.apply_hold_pose(context, hold_frames=props.hold_frames)
			elif props.timing_tool == "STAGGER":
				kops.apply_stagger(context, step_frames=props.stagger_frames, order_mode=props.stagger_order)
			elif props.timing_tool == "RETIME":
				kops.apply_retime_scale(context, props.retime_factor, anchor=props.retime_anchor, snap_whole=True)
		elif act == "COPY_CURVE":
			sampled = kops.sample_selected_curve(context)
			if sampled:
				curve_store.sync_curve_widget_from_bezier(sampled["mode"], sampled["p1"], sampled["p2"])
				self.report({'INFO'}, f"Sampled {sampled['mode']} curve")
		elif act == "PASTE_CURVE":
			copied = kops.get_copied_curve()
			curve_store.sync_curve_widget_from_bezier(copied["mode"], copied["p1"], copied["p2"])
			if copied["mode"] == "BEZIER":
				kops.apply_cubic_bezier(context, copied["p1"], copied["p2"])
			else:
				kops.apply_interpolation(context, copied["mode"])
		elif act == "SMOOTH_GAUSS":
			kops.apply_smooth_gaussian(context, iterations=1)
		elif act == "SNAP_WHOLE":
			kops.snap_to_whole_frames(context)
		elif act == "REVERSE":
			kops.reverse_selected_keys(context)
		elif act == "DELETE":
			kops.delete_selected_keys(context)
		elif act == "SNAP_CFRA":
			kops.run_native_blender_op(context, "SNAP", type="CFRA")
		elif act == "SNAP_FRAME":
			kops.run_native_blender_op(context, "SNAP", type="NEAREST_FRAME")
		elif act == "SNAP_MARKER":
			kops.run_native_blender_op(context, "SNAP", type="NEAREST_MARKER")
		elif act == "MIRROR_CFRA":
			kops.run_native_blender_op(context, "MIRROR", type="CFRA")
		elif act == "MIRROR_VAL":
			kops.run_native_blender_op(context, "MIRROR", type="XAXIS")
		elif act == "MOD_NOISE":
			kops.add_quick_modifier(context, "NOISE")
		elif act == "MOD_CLEAR":
			kops.add_quick_modifier(context, "CLEAR")
		else:
			kops.run_native_blender_op(context, act)
		return {'FINISHED'}


class BETTERKF_MT_actions(bpy.types.Menu):
	"""Native 1-click dropdown menu for all Blender 4.2+ keyframe actions (zero Run/Apply button)."""

	bl_idname = "BETTERKF_MT_actions"
	bl_label = "Keyframe Actions"

	def draw(self, context):
		layout = self.layout
		entries = (
			("Insert Keyframes", "INSERT", "KEY_HLT"),
			("Duplicate", "DUPLICATE", "DUPLICATE"),
			("Copy Keys", "COPY", "COPYDOWN"),
			("Paste Keys", "PASTE", "PASTEDOWN"),
			None,
			("Reverse Timing", "REVERSE", "ARROW_LEFTRIGHT"),
			("Snap to Playhead", "SNAP_CFRA", "SNAP_ON"),
			("Snap Nearest Frame", "SNAP_FRAME", "SNAP_GRID"),
			("Fix Sub-Frame Drift", "SNAP_WHOLE", "SNAP_GRID"),
			("Snap Nearest Marker", "SNAP_MARKER", "MARKER"),
			("Mirror over Playhead", "MIRROR_CFRA", "MOD_MIRROR"),
			("Mirror over Value 0", "MIRROR_VAL", "MOD_MIRROR"),
			None,
			("Gaussian Smooth", "SMOOTH_GAUSS", "SMOOTHCURVE"),
			("Smooth Keys (Native)", "SMOOTH", "SMOOTHCURVE"),
			("Clean Keyframes", "CLEAN", "BRUSH_DATA"),
			("Decimate Keys", "DECIMATE", "MOD_DECIM"),
			("Bake Keys", "BAKE", "ACTION"),
			None,
			("Add Noise Modifier", "MOD_NOISE", "RNDCURVE"),
			("Clear F-Modifiers", "MOD_CLEAR", "X"),
			None,
			("Delete Selected Keys", "DELETE", "TRASH"),
		)
		for entry in entries:
			if entry is None:
				layout.separator()
				continue
			label, act, icon = entry
			op = layout.operator(BETTERKF_OT_run_action.bl_idname, text=label, icon=_safe_icon(icon, "NONE"))
			op.action = act


# ---------------------------------------------------------------------------
# Clean, Zero-Clutter Native Blender Floating Popover
# ---------------------------------------------------------------------------

class BETTERKF_PT_popover(bpy.types.Panel):
	"""Clean, native Blender 4.2+ floating popover for BetterKeyframes."""

	bl_label = "BetterKeyframes"
	bl_idname = "BETTERKF_PT_popover"
	bl_space_type = 'DOPESHEET_EDITOR'
	bl_region_type = 'WINDOW'
	bl_ui_units_x = 16

	def draw(self, context):
		layout = self.layout
		props = context.scene.better_keyframes
		tel, cat_summary, _ = kops.collect_inspected_channels(context)

		# Clean Top Header with native Undo / Redo & Stock Menu icons.
		head = layout.row(align=True)
		head.label(text="BetterKeyframes", icon='IPO_BEZIER')
		sub_r = head.row(align=True)
		sub_r.alignment = 'RIGHT'
		sub_r.label(text=f"{tel['key_count']:,} keys")
		op_u = sub_r.operator(BETTERKF_OT_undo_redo.bl_idname, text="", icon='LOOP_BACK', emboss=False)
		op_u.mode = "UNDO"
		op_r = sub_r.operator(BETTERKF_OT_undo_redo.bl_idname, text="", icon='LOOP_FORWARDS', emboss=False)
		op_r.mode = "REDO"
		op_stock = sub_r.operator(BETTERKF_OT_run_action.bl_idname, text="", icon='COLLAPSEMENU', emboss=False)
		op_stock.action = "STOCK_MENU"

		layout.separator(factor=0.4)

		# Core Type & Unified Ease Mode (all live + undoable, zero Apply buttons).
		col_core = layout.column(align=True)
		col_core.use_property_split = True
		col_core.use_property_decorate = False
		col_core.prop(props, "keyframe_type", text="Type")
		col_core.prop(props, "ease_preset", text="Ease")

		row_io = layout.row(align=True)
		row_io.prop(props, "ease_in", text="In")
		row_io.prop(props, "ease_out", text="Out")

		# Collapsible Native Curve Graph.
		box_g = layout.box()
		row_gh = box_g.row(align=True)
		row_gh.prop(
			props,
			"show_graph",
			text="Curve Graph",
			icon='TRIA_DOWN' if props.show_graph else 'TRIA_RIGHT',
			emboss=False,
		)
		if props.show_graph:
			curve_node = curve_store.get_curve_node(create=False)
			if curve_node is not None:
				box_g.template_curve_mapping(curve_node, "mapping", type='NONE')
			box_g.prop(props, "curve_intensity", slider=True)
			row_ga = box_g.row(align=True)
			row_ga.operator(BETTERKF_OT_apply_graph.bl_idname, text="Use Graph", icon='CHECKMARK')
			row_ga.operator(BETTERKF_OT_invert_graph.bl_idname, text="Invert", icon='ARROW_LEFTRIGHT')
			row_ga.operator(BETTERKF_OT_reset_graph.bl_idname, text="", icon='LOOP_BACK')
			op_cp = row_ga.operator(BETTERKF_OT_run_action.bl_idname, text="", icon='EYEDROPPER')
			op_cp.action = "COPY_CURVE"
			op_ps = row_ga.operator(BETTERKF_OT_run_action.bl_idname, text="", icon='PASTEDOWN')
			op_ps.action = "PASTE_CURVE"

			row_sv = box_g.row(align=True)
			row_sv.prop(props, "custom_preset_name", text="")
			row_sv.operator(BETTERKF_OT_save_custom_preset.bl_idname, text="Save", icon='FILE_TICK')
			if props.ease_preset.startswith("USER_"):
				row_sv.operator(BETTERKF_OT_delete_custom_preset.bl_idname, text="", icon='TRASH')

		# Collapsible Changed Values Inspector (click any row -> opens full Keyframe Value Editor).
		box_ins = layout.box()
		row_ih = box_ins.row(align=True)
		span_txt = f" ({tel['min_f']:.0f}-{tel['max_f']:.0f}f)" if tel["min_f"] is not None else ""
		row_ih.prop(
			props,
			"show_inspector",
			text=f"Changed Values{span_txt}",
			icon='TRIA_DOWN' if props.show_inspector else 'TRIA_RIGHT',
			emboss=False,
		)
		if props.show_inspector:
			if tel["key_count"] == 0:
				box_ins.label(text="Select keyframes to inspect changed values.", icon='INFO')
			else:
				cat_defs = (
					("LOCATION", "Location", "ORIENTATION_LOCAL"),
					("ROTATION", "Rotation", "ORIENTATION_GIMBAL"),
					("SCALE", "Scale", "FULLSCREEN_ENTER"),
					("OTHER", "Other", "PROPERTIES"),
				)
				any_shown = False
				for cid, clabel, cicon in cat_defs:
					info = cat_summary[cid]
					if info["groups"] == 0:
						continue
					any_shown = True
					chg_txt = f"{info['changed_groups']}/{info['groups']} changed"
					op_open = box_ins.operator(
						BETTERKF_OT_inspector_dialog.bl_idname,
						text=f"{clabel} ({chg_txt})",
						icon=_safe_icon(cicon, "INFO"),
					)
					op_open.initial_category = cid
					if info["sample"]:
						sub_s = box_ins.row()
						sub_s.scale_y = 0.72
						sub_s.label(text=f"   {info['sample']}")
				if any_shown:
					op_all = box_ins.operator(
						BETTERKF_OT_inspector_dialog.bl_idname,
						text="Edit All Selected Keyframe Values...",
						icon='PREFERENCES',
					)
					op_all.initial_category = "ALL"

		# Collapsible Motion & Timing (single-line live dropdowns, zero Apply buttons).
		box_m = layout.box()
		row_mh = box_m.row(align=True)
		row_mh.prop(
			props,
			"show_motion",
			text="Motion & Timing",
			icon='TRIA_DOWN' if props.show_motion else 'TRIA_RIGHT',
			emboss=False,
		)
		if props.show_motion:
			col_m = box_m.column(align=True)
			col_m.use_property_split = True
			col_m.use_property_decorate = False

			col_m.prop(props, "stepped_mode", text="Stepped")
			if props.stepped_mode == "CUSTOM":
				row_sc = box_m.row(align=True)
				row_sc.prop(props, "step_custom", text="Step")
				row_sc.prop(props, "step_offset", text="Offset")

			col_m.prop(props, "pose_tool", text="Pose")
			pt = props.pose_tool
			if pt == "BREAKDOWN":
				col_m.prop(props, "tween_factor", text="Factor", slider=True)
			elif pt == "NEIGHBOR":
				col_m.prop(props, "blend_neighbor", text="Blend", slider=True)
			elif pt == "PUSH_PULL":
				col_m.prop(props, "push_pull", text="Amount", slider=True)
			else:
				col_m.prop(props, "ease_shift", text="Shift", slider=True)

			col_m.prop(props, "timing_tool", text="Timing")
			row_tm = box_m.row(align=True)
			if props.timing_tool == "HOLD":
				row_tm.prop(props, "hold_frames", text="Frames")
				btn_lbl = "Hold"
			elif props.timing_tool == "STAGGER":
				row_tm.prop(props, "stagger_frames", text="Off")
				row_tm.prop(props, "stagger_order", text="")
				btn_lbl = "Stagger"
			else:
				row_tm.prop(props, "retime_factor", text="Scale")
				row_tm.prop(props, "retime_anchor", text="")
				btn_lbl = "Retime"
			op_tm = row_tm.operator(BETTERKF_OT_run_action.bl_idname, text=btn_lbl)
			op_tm.action = "TIMING_RUN"

		# Collapsible Native Blender 4.2+ Controls (live dropdowns + 1-click Actions menu).
		box_c = layout.box()
		row_ch = box_c.row(align=True)
		row_ch.prop(
			props,
			"show_controls",
			text="Keyframe Controls",
			icon='TRIA_DOWN' if props.show_controls else 'TRIA_RIGHT',
			emboss=False,
		)
		if props.show_controls:
			col_c = box_c.column(align=True)
			col_c.use_property_split = True
			col_c.use_property_decorate = False
			col_c.prop(props, "handle_type", text="Handles")
			col_c.prop(props, "extrapolation_mode", text="Extrapolate")
			box_c.menu(BETTERKF_MT_actions.bl_idname, text="Keyframe Actions...", icon='ACTION')


CLASSES = (
	BetterKeyframesChannelItem,
	BetterKeyframesSettings,
	BETTERKF_OT_open_popover,
	BETTERKF_OT_undo_redo,
	BETTERKF_OT_inspector_dialog,
	BETTERKF_OT_inspector_page,
	BETTERKF_OT_apply_graph,
	BETTERKF_OT_reset_graph,
	BETTERKF_OT_invert_graph,
	BETTERKF_OT_save_custom_preset,
	BETTERKF_OT_delete_custom_preset,
	BETTERKF_OT_run_action,
	BETTERKF_MT_actions,
	BETTERKF_PT_popover,
)
