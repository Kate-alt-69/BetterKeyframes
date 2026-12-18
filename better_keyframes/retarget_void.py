# BetterKeyframes — AccuRIG-Style Void Space Alignment Stage ("What's Half" + Left/Right).
# Isolates ONLY the Target character in a clean dark void viewport (no grid, no clutter,
# no render metadata), draws a draggable vertical Half centerline with live Cyan (Left)
# and Orange (Right) bone side highlights, lets the user confirm or adjust facing/half/swap,
# restores the exact workspace, and commits an atomic Undo/Redo-integrated retarget step.

import math
import blf
import bpy
import gpu
from bpy_extras.view3d_utils import location_3d_to_region_2d
from gpu_extras.batch import batch_for_shader
from mathutils import Euler, Vector

from . import retarget_detect as detect
from . import retarget_engine as engine

_COL_LINE = (0.98, 0.85, 0.24, 0.95)
_COL_LEFT = (0.28, 0.78, 1.00, 0.95)
_COL_RIGHT = (1.00, 0.56, 0.24, 0.95)
_COL_CENTER = (0.94, 0.96, 1.00, 0.92)
_COL_HUD_BG = (0.07, 0.08, 0.10, 0.90)
_COL_BTN = (0.16, 0.18, 0.22, 0.95)
_COL_BTN_OK = (0.16, 0.50, 0.34, 0.98)
_COL_BTN_HOVER = (0.24, 0.28, 0.34, 0.98)


def _draw_rect(shader, x, y, w, h, color):
	verts = ((x, y), (x + w, y), (x + w, y + h), (x, y + h))
	batch = batch_for_shader(shader, 'TRIS', {"pos": verts}, indices=((0, 1, 2), (0, 2, 3)))
	shader.bind()
	shader.uniform_float("color", color)
	batch.draw(shader)


def _draw_circle(shader, cx, cy, r, color, segs=14):
	verts = [(cx, cy)]
	for i in range(segs + 1):
		a = (2.0 * math.pi * i) / segs
		verts.append((cx + math.cos(a) * r, cy + math.sin(a) * r))
	indices = [(0, i, i + 1) for i in range(1, segs + 1)]
	batch = batch_for_shader(shader, 'TRIS', {"pos": verts}, indices=indices)
	shader.bind()
	shader.uniform_float("color", color)
	batch.draw(shader)


def _draw_text(x, y, text, size=13, color=(0.94, 0.96, 0.99, 1.0)):
	try:
		blf.size(0, size)
	except TypeError:
		# Blender 3.0–3.3 requires the DPI argument; newer versions removed it.
		blf.size(0, size, 72)
	blf.color(0, *color)
	blf.position(0, x, y, 0)
	blf.draw(0, text)


def _gpu_blend_set(mode):
	"""Use the GPU state API when present, with the Blender 3.0 BGL fallback."""
	state = getattr(gpu, "state", None)
	setter = getattr(state, "blend_set", None)
	if setter is not None:
		try:
			setter(mode)
			return
		except Exception:
			pass
	try:
		import bgl
		if mode == 'ALPHA':
			bgl.glEnable(bgl.GL_BLEND)
		else:
			bgl.glDisable(bgl.GL_BLEND)
	except Exception:
		pass


def _gpu_line_width_set(width):
	"""Set line width across Blender builds with and without gpu.state support."""
	state = getattr(gpu, "state", None)
	setter = getattr(state, "line_width_set", None)
	if setter is not None:
		try:
			setter(width)
			return
		except Exception:
			pass
	try:
		import bgl
		bgl.glLineWidth(float(width))
	except Exception:
		pass


def _collect_target_hierarchy(target_obj):
	"""Return the Target, all descendants, and any meshes deformed by its armature."""
	keep = {target_obj}
	for obj in bpy.context.scene.objects:
		parent = obj.parent
		while parent is not None:
			if parent == target_obj:
				keep.add(obj)
				break
			parent = parent.parent
		if obj in keep:
			continue
		for mod in getattr(obj, "modifiers", ()):
			if mod.type == 'ARMATURE' and mod.object == target_obj:
				keep.add(obj)
				break
	return keep


class BETTERKF_OT_retarget_apply(bpy.types.Operator):
	"""Atomic Undo/Redo-integrated Smart Retarget bake operator (native Ctrl+Z / Ctrl+Shift+Z)."""

	bl_idname = "better_keyframes.retarget_apply"
	bl_label = "Smart Retarget"
	bl_description = "Bake retargeted animation onto Target armature as a single native Undo/Redo step"
	bl_options = {'REGISTER', 'UNDO'}

	facing_yaw: bpy.props.FloatProperty(name="Facing Yaw", default=0.0)
	half_offset: bpy.props.FloatProperty(name="Half Offset", default=0.0)
	swap_lr: bpy.props.BoolProperty(name="Swap L/R", default=False)

	def execute(self, context):
		props = context.scene.better_keyframes_retarget
		src = props.source_armature
		tgt = props.target_armature
		if src is None or tgt is None or src == tgt:
			self.report({'WARNING'}, "Select both a Source and a different Target armature first")
			return {'CANCELLED'}

		yaw_int = int(round(self.facing_yaw)) % 360
		props.facing_yaw = "-90" if yaw_int == 270 else str(yaw_int)
		props.half_offset = self.half_offset
		props.swap_lr = self.swap_lr

		raw_pairs = [
			{"slot": it.slot, "source": it.source_bone, "target": it.target_bone}
			for it in props.bone_map
			if it.enabled and it.source_bone and it.target_bone
		]
		if not raw_pairs:
			raw_pairs = detect.auto_map_armatures(src, tgt)

		resolved_pairs = detect.resolve_pairs_from_half_plane(
			tgt,
			raw_pairs,
			self.facing_yaw,
			self.half_offset,
			swap_lr=self.swap_lr,
		)
		_, _, twist_links = detect.classify_bones(tgt)

		action_name, count = engine.bake_retarget(
			context,
			src,
			tgt,
			resolved_pairs,
			props.root_anchor_bone,
			props.root_anchor_mode,
			props.origin_mode,
			self.facing_yaw,
			math.degrees(props.arm_offset_rad),
			twist_links,
			props.detail_mode == "TWIST",
			frame_step=props.frame_step,
		)
		context.view_layer.update()
		self.report({'INFO'}, f"Retargeted {count} frames -> '{action_name}' (Ctrl+Z / Ctrl+Shift+Z)")
		return {'FINISHED'}


class BETTERKF_OT_align_void(bpy.types.Operator):
	"""Enter AccuRIG-style Void Space to set the Half centerline & Left/Right alignment before retargeting."""

	bl_idname = "better_keyframes.align_void"
	bl_label = "Void Alignment & Retarget"
	bl_description = "Isolate Target in a clean void space to set the Half centerline and verify Left/Right mapping"
	bl_options = {'REGISTER'}

	def invoke(self, context, event):
		props = context.scene.better_keyframes_retarget
		src = props.source_armature
		tgt = props.target_armature
		if src is None or tgt is None or src == tgt:
			self.report({'WARNING'}, "Select both a Source and a different Target armature first")
			return {'CANCELLED'}

		view3d = context.area if (context.area and context.area.type == 'VIEW_3D') else None
		if view3d is None:
			view3d = next((a for a in context.screen.areas if a.type == 'VIEW_3D'), None)
		if view3d is None:
			self.report({'WARNING'}, "Open a 3D Viewport to run Void Alignment")
			return {'CANCELLED'}

		self._area = view3d
		self._region = next((r for r in view3d.regions if r.type == 'WINDOW'), None)
		self._space = view3d.spaces.active
		self._rv3d = self._space.region_3d
		self._target = tgt
		self._source = src

		self._facing_yaw = float(props.facing_yaw)
		self._half_offset = float(props.half_offset)
		self._swap_lr = bool(props.swap_lr)
		self._dragging_half = False
		self._drag_start_x = 0.0
		self._drag_start_offset = 0.0
		self._mouse_x = 0.0
		self._mouse_y = 0.0
		self._buttons = []
		self._handle = None

		self._enter_void(context)
		self._handle = bpy.types.SpaceView3D.draw_handler_add(
			self._draw_overlay, (context,), 'WINDOW', 'POST_PIXEL'
		)
		context.window_manager.modal_handler_add(self)
		self._area.tag_redraw()
		return {'RUNNING_MODAL'}

	def _enter_void(self, context):
		"""Isolate Target in a clean dark void space and frame straight-on from Front."""
		keep = _collect_target_hierarchy(self._target)
		self._kept_objects = keep
		self._saved_hide = {}
		for obj in context.view_layer.objects:
			self._saved_hide[obj.name] = obj.hide_viewport
			if obj not in keep:
				obj.hide_viewport = True

		sh = self._space.shading
		ov = self._space.overlay
		rv = self._rv3d

		self._saved_shading = (sh.background_type, tuple(sh.background_color))
		self._saved_overlay = (
			ov.show_floor,
			ov.show_axis_x,
			ov.show_axis_y,
			ov.show_axis_z,
			ov.show_text,
			ov.show_extras,
			ov.show_relationship_lines,
			ov.show_bones,
		)
		self._saved_view = (
			rv.view_location.copy(),
			rv.view_rotation.copy(),
			rv.view_distance,
			rv.view_perspective,
		)

		sh.background_type = 'VIEWPORT'
		sh.background_color = (0.045, 0.050, 0.060)
		ov.show_floor = False
		ov.show_axis_x = False
		ov.show_axis_y = False
		ov.show_axis_z = False
		ov.show_text = False
		ov.show_extras = False
		ov.show_relationship_lines = False
		ov.show_bones = False

		self._frame_target_front()

	def _target_view_points(self):
		"""Collect armature and mesh bounds so the whole character is framed, not just bone heads."""
		points = []
		world = self._target.matrix_world
		for bone in self._target.data.bones:
			points.append(world @ bone.head_local)
			points.append(world @ bone.tail_local)

		for obj in getattr(self, "_kept_objects", ()):
			if obj.type != 'MESH':
				continue
			try:
				points.extend(obj.matrix_world @ Vector(corner) for corner in obj.bound_box)
			except (AttributeError, TypeError, ValueError):
				continue
		return points

	def _fit_target_to_view(self, points):
		"""Fit the projected character bounds inside the area left clear by the HUD."""
		region = self._region
		rv = self._rv3d
		if region is None or not points:
			return

		rw = max(1.0, float(region.width))
		rh = max(1.0, float(region.height))
		compact_hud = rw < 820.0
		left_px = 28.0
		right_px = rw - 28.0
		bottom_px = 112.0 if compact_hud else 92.0
		top_px = rh - 76.0
		available_w = max(80.0, right_px - left_px)
		available_h = max(80.0, top_px - bottom_px)
		target_x = (left_px + right_px) * 0.5
		target_y = (bottom_px + top_px) * 0.5

		# Increase the orthographic distance only as much as needed to clear the
		# available viewport rectangle. The extra 6% leaves room around the rig.
		for _ in range(5):
			projected = [
				location_3d_to_region_2d(region, rv, point)
				for point in points
			]
			projected = [point for point in projected if point is not None]
			if not projected:
				return
			min_x = min(point.x for point in projected)
			max_x = max(point.x for point in projected)
			min_y = min(point.y for point in projected)
			max_y = max(point.y for point in projected)
			width_px = max(1.0, max_x - min_x)
			height_px = max(1.0, max_y - min_y)
			fit_scale = max(
				width_px / (available_w * 0.88),
				height_px / (available_h * 0.88),
			)
			if fit_scale <= 1.001:
				break
			rv.view_distance = max(0.25, rv.view_distance * fit_scale * 1.02)

		# Center the projected bounds in the free area rather than the full region;
		# this keeps the head clear of the instruction strip and feet clear of buttons.
		projected = [
			location_3d_to_region_2d(region, rv, point)
			for point in points
		]
		projected = [point for point in projected if point is not None]
		if not projected:
			return
		center_px_x = (min(point.x for point in projected) + max(point.x for point in projected)) * 0.5
		center_px_y = (min(point.y for point in projected) + max(point.y for point in projected)) * 0.5
		view_center = rv.view_location.copy()
		right_axis = rv.view_rotation @ Vector((1.0, 0.0, 0.0))
		up_axis = rv.view_rotation @ Vector((0.0, 1.0, 0.0))
		origin_2d = location_3d_to_region_2d(region, rv, view_center)
		right_2d = location_3d_to_region_2d(region, rv, view_center + right_axis)
		up_2d = location_3d_to_region_2d(region, rv, view_center + up_axis)
		if origin_2d is None or right_2d is None or up_2d is None:
			return
		px_per_right = math.hypot(right_2d.x - origin_2d.x, right_2d.y - origin_2d.y)
		px_per_up = math.hypot(up_2d.x - origin_2d.x, up_2d.y - origin_2d.y)
		if px_per_right > 1e-5 and px_per_up > 1e-5:
			rv.view_location += right_axis * ((center_px_x - target_x) / px_per_right)
			rv.view_location += up_axis * ((center_px_y - target_y) / px_per_up)

	def _frame_target_front(self):
		"""Frame the full Target character in a front orthographic view, leaving HUD clearance."""
		points = self._target_view_points()
		if not points:
			points = [self._target.matrix_world.translation.copy()]

		min_v = Vector((
			min(point.x for point in points),
			min(point.y for point in points),
			min(point.z for point in points),
		))
		max_v = Vector((
			max(point.x for point in points),
			max(point.y for point in points),
			max(point.z for point in points),
		))
		center = (min_v + max_v) * 0.5

		rv = self._rv3d
		rv.view_perspective = 'ORTHO'
		# Front view looking along +Y (toward a -Y facing character), rotated by facing_yaw.
		rv.view_rotation = Euler((math.radians(90.0), 0.0, math.radians(self._facing_yaw)), 'XYZ').to_quaternion()
		rv.view_location = center

		right_axis = rv.view_rotation @ Vector((1.0, 0.0, 0.0))
		up_axis = rv.view_rotation @ Vector((0.0, 1.0, 0.0))
		right_values = [point.dot(right_axis) for point in points]
		up_values = [point.dot(up_axis) for point in points]
		view_width = max(right_values) - min(right_values)
		view_height = max(up_values) - min(up_values)
		if self._region is not None:
			rw = max(1.0, float(self._region.width - 56))
			rh = max(1.0, float(self._region.height - (188 if rw < 820 else 168)))
			aspect = rw / rh
		else:
			aspect = 1.0
		rv.view_distance = max(0.5, max(view_height, view_width / max(0.1, aspect)) * 1.75)
		self._fit_target_to_view(points)

	def _exit_void(self, context):
		"""Restore every single scene object and viewport setting cleanly."""
		if self._handle is not None:
			bpy.types.SpaceView3D.draw_handler_remove(self._handle, 'WINDOW')
			self._handle = None

		for name, was_hidden in getattr(self, "_saved_hide", {}).items():
			obj = context.view_layer.objects.get(name)
			if obj is not None:
				obj.hide_viewport = was_hidden

		if hasattr(self, "_saved_shading"):
			sh = self._space.shading
			sh.background_type, sh.background_color = self._saved_shading

		if hasattr(self, "_saved_overlay"):
			ov = self._space.overlay
			(
				ov.show_floor,
				ov.show_axis_x,
				ov.show_axis_y,
				ov.show_axis_z,
				ov.show_text,
				ov.show_extras,
				ov.show_relationship_lines,
				ov.show_bones,
			) = self._saved_overlay

		if hasattr(self, "_saved_view"):
			rv = self._rv3d
			rv.view_location, rv.view_rotation, rv.view_distance, rv.view_perspective = self._saved_view

		if self._area:
			self._area.tag_redraw()

	def _commit_and_bake(self, context):
		"""Exit Void Space first, then run the atomic UNDO-registered Smart Retarget operator."""
		self._exit_void(context)
		bpy.ops.better_keyframes.retarget_apply(
			'EXEC_DEFAULT',
			True,
			facing_yaw=self._facing_yaw,
			half_offset=self._half_offset,
			swap_lr=self._swap_lr,
		)

	def modal(self, context, event):
		self._mouse_x = event.mouse_region_x
		self._mouse_y = event.mouse_region_y

		if event.type == 'ESC' and event.value == 'PRESS':
			self._exit_void(context)
			self.report({'INFO'}, "Void Alignment cancelled")
			return {'CANCELLED'}

		if event.type in {'RET', 'NUMPAD_ENTER'} and event.value == 'PRESS':
			self._commit_and_bake(context)
			return {'FINISHED'}

		if event.type == 'HOME' and event.value == 'PRESS':
			self._frame_target_front()
			self._area.tag_redraw()
			return {'RUNNING_MODAL'}

		if event.type == 'R' and event.value == 'PRESS':
			self._facing_yaw = (self._facing_yaw + 90.0) % 360.0
			self._frame_target_front()
			self._area.tag_redraw()
			return {'RUNNING_MODAL'}

		if event.type == 'F' and event.value == 'PRESS':
			self._facing_yaw = (self._facing_yaw + 180.0) % 360.0
			self._frame_target_front()
			self._area.tag_redraw()
			return {'RUNNING_MODAL'}

		if event.type == 'S' and event.value == 'PRESS':
			self._swap_lr = not self._swap_lr
			self._area.tag_redraw()
			return {'RUNNING_MODAL'}

		if event.type == 'LEFTMOUSE':
			if event.value == 'PRESS':
				# Check bottom HUD buttons first.
				for bx, by, bw, bh, action_id in self._buttons:
					if bx <= self._mouse_x <= bx + bw and by <= self._mouse_y <= by + bh:
						if action_id == "ROT90":
							self._facing_yaw = (self._facing_yaw + 90.0) % 360.0
							self._frame_target_front()
						elif action_id == "FLIP180":
							self._facing_yaw = (self._facing_yaw + 180.0) % 360.0
							self._frame_target_front()
						elif action_id == "SWAP_LR":
							self._swap_lr = not self._swap_lr
						elif action_id == "RESET_HALF":
							self._half_offset = 0.0
						elif action_id == "FIT":
							self._frame_target_front()
						elif action_id == "CONFIRM":
							self._commit_and_bake(context)
							return {'FINISHED'}
						elif action_id == "CANCEL":
							self._exit_void(context)
							return {'CANCELLED'}
						self._area.tag_redraw()
						return {'RUNNING_MODAL'}

				# Otherwise start dragging the vertical Half centerline.
				self._dragging_half = True
				self._drag_start_x = self._mouse_x
				self._drag_start_offset = self._half_offset
				return {'RUNNING_MODAL'}

			elif event.value == 'RELEASE' and self._dragging_half:
				self._dragging_half = False
				return {'RUNNING_MODAL'}

		# Let Blender handle its normal viewport navigation while this modal tool is active.
		# MMB/Shift+MMB pans or orbits, the wheel zooms, and trackpads/NDOF stay native.
		if event.type in {
			'MIDDLEMOUSE', 'WHEELUPMOUSE', 'WHEELDOWNMOUSE',
			'TRACKPADPAN', 'TRACKPADZOOM', 'NDOF_MOTION',
			'NUMPAD_1', 'NUMPAD_2', 'NUMPAD_3', 'NUMPAD_4',
			'NUMPAD_5', 'NUMPAD_6', 'NUMPAD_7', 'NUMPAD_8',
			'NUMPAD_9', 'NUMPAD_0', 'NUMPAD_PLUS', 'NUMPAD_MINUS',
		}:
			return {'PASS_THROUGH'}

		if event.type == 'MOUSEMOVE':
			if self._dragging_half and self._region:
				dx_px = self._mouse_x - self._drag_start_x
				# Scale pixel drag smoothly to world units proportional to view distance.
				scale = self._rv3d.view_distance / max(200.0, float(self._region.width))
				self._half_offset = max(-1.5, min(1.5, self._drag_start_offset + dx_px * scale))
				self._area.tag_redraw()
				return {'RUNNING_MODAL'}
			self._area.tag_redraw()
			return {'PASS_THROUGH'}

		return {'RUNNING_MODAL'}

	def _draw_overlay(self, context):
		region = self._region
		rv3d = self._rv3d
		if region is None or rv3d is None:
			return

		try:
			shader = gpu.shader.from_builtin('UNIFORM_COLOR')
		except Exception:
			# Blender 3.0–3.3 used the 2D-prefixed built-in shader names.
			shader = gpu.shader.from_builtin('2D_UNIFORM_COLOR')
		_gpu_blend_set('ALPHA')

		rw = region.width
		rh = region.height

		center, _, left_axis, up_axis = detect.compute_alignment_basis(
			self._target, self._facing_yaw, self._half_offset
		)

		# Project Half centerline top & bottom into 2D screen space.
		pts = [self._target.matrix_world @ b.head_local for b in self._target.data.bones]
		if pts:
			z_min = min(p.z for p in pts) - 0.15
			z_max = max(p.z for p in pts) + 0.15
		else:
			z_min, z_max = center.z - 1.0, center.z + 1.0

		p_bot_3d = Vector((center.x, center.y, z_min))
		p_top_3d = Vector((center.x, center.y, z_max))
		p_bot = location_3d_to_region_2d(region, rv3d, p_bot_3d)
		p_top = location_3d_to_region_2d(region, rv3d, p_top_3d)

		if p_bot and p_top:
			_gpu_line_width_set(2.5)
			batch_line = batch_for_shader(shader, 'LINES', {"pos": ((p_bot.x, p_bot.y), (p_top.x, p_top.y))})
			shader.bind()
			shader.uniform_float("color", _COL_LINE)
			batch_line.draw(shader)
			_gpu_line_width_set(1.0)

			# Top "HALF" badge + Left / Right side banners.
			mid_x = 0.5 * (p_bot.x + p_top.x)
			_draw_text(mid_x - 22, min(rh - 38, p_top.y + 10), "HALF", size=14, color=_COL_LINE)
			left_label = "RIGHT (R)" if self._swap_lr else "LEFT (L)"
			right_label = "LEFT (L)" if self._swap_lr else "RIGHT (R)"
			left_col = _COL_RIGHT if self._swap_lr else _COL_LEFT
			right_col = _COL_LEFT if self._swap_lr else _COL_RIGHT
			_draw_text(mid_x + 36, min(rh - 66, p_top.y - 24), left_label, size=15, color=left_col)
			_draw_text(mid_x - 110, min(rh - 66, p_top.y - 24), right_label, size=15, color=right_col)

		# Draw live spatial Left (Cyan) / Right (Orange) / Center (White) Core bone dots.
		for bone in self._target.data.bones:
			if detect.is_detail_bone(bone.name):
				continue
			w_pos = self._target.matrix_world @ bone.head_local
			p2d = location_3d_to_region_2d(region, rv3d, w_pos)
			if p2d is None:
				continue
			side = detect.classify_bone_side_spatial(
				self._target, bone.name, center, left_axis, swap_lr=self._swap_lr
			)
			col = _COL_LEFT if side == "L" else (_COL_RIGHT if side == "R" else _COL_CENTER)
			_draw_circle(shader, p2d.x, p2d.y, 4.2, col)

		# Compact the instruction strip on narrow viewports.
		top_w = max(80.0, min(500.0, rw - 24.0))
		top_x = max(0.0, (rw - top_w) * 0.5)
		top_y = rh - 44
		if rw >= 540:
			top_label = f"VOID ALIGNMENT  |  Drag anywhere to set HALF line   (Facing: {int(self._facing_yaw)}°)"
			top_size = 13
		else:
			top_label = f"VOID ALIGNMENT  |  Drag HALF  |  Facing: {int(self._facing_yaw)}°"
			top_size = 10
		_draw_rect(shader, top_x, top_y, top_w, 30, _COL_HUD_BG)
		_draw_text(top_x + 10, top_y + (30 - top_size) * 0.5, top_label, size=top_size)

		# Bottom controls stay on one row when there is room and wrap to two rows
		# on narrow viewports so the actions remain clickable instead of clipping.
		btn_specs = (
			("Rotate 90° (R)", "ROT90", 112, False),
			("Flip 180° (F)", "FLIP180", 104, False),
			("Swap L/R (S)", "SWAP_LR", 104, False),
			("Center Half", "RESET_HALF", 94, False),
			("Fit View (Home)", "FIT", 84, False),
			("Apply & Retarget (Enter)", "CONFIRM", 174, True),
			("Cancel (Esc)", "CANCEL", 98, False),
		)
		compact_hud = rw < 820
		rows = (btn_specs[:3], btn_specs[3:]) if compact_hud else (btn_specs,)
		gap = 7 if compact_hud else 8
		padding = 8
		row_gap = 5 if compact_hud else 0
		btn_h_base = 25 if compact_hud else 28
		row_widths = [
			sum(button[2] for button in row) + gap * (len(row) - 1)
			for row in rows
		]
		bar_width_base = max(row_widths) + padding * 2
		scale = min(1.0, max(0.35, (rw - 24.0) / max(1.0, bar_width_base)))
		bar_width = bar_width_base * scale
		btn_h = btn_h_base * scale
		bar_height = (padding * 2 + len(rows) * btn_h_base + row_gap * (len(rows) - 1)) * scale
		bar_x = (rw - bar_width) * 0.5
		bar_y = 18
		_draw_rect(shader, bar_x, bar_y, bar_width, bar_height, _COL_HUD_BG)

		self._buttons = []
		font_size = max(8, int(round(12 * scale)))
		for row_index, row in enumerate(rows):
			row_width = row_widths[row_index] * scale
			cur_x = bar_x + (bar_width - row_width) * 0.5
			btn_y = bar_y + (padding + row_index * (btn_h_base + row_gap)) * scale
			for label, act_id, base_width, is_ok in row:
				btn_w = base_width * scale
				hovered = (
					cur_x <= self._mouse_x <= cur_x + btn_w
					and btn_y <= self._mouse_y <= btn_y + btn_h
				)
				col = _COL_BTN_OK if is_ok else (_COL_BTN_HOVER if hovered else _COL_BTN)
				_draw_rect(shader, cur_x, btn_y, btn_w, btn_h, col)
				_draw_text(
					cur_x + 8 * scale,
					btn_y + max(1.0, (btn_h - font_size) * 0.5),
					label,
					size=font_size,
				)
				self._buttons.append((cur_x, btn_y, btn_w, btn_h, act_id))
				cur_x += btn_w + gap * scale

		_gpu_blend_set('NONE')
