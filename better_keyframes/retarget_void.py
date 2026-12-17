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
	"""Return set of Target armature + all child/armature-deformed mesh objects to keep visible in Void Space."""
	keep = {target_obj}
	for obj in bpy.context.scene.objects:
		if obj == target_obj:
			continue
		if obj.parent == target_obj:
			keep.add(obj)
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

	def _frame_target_front(self):
		"""Point the Void Space camera straight at the character's current Front direction."""
		center, _, _, _ = detect.compute_alignment_basis(self._target, self._facing_yaw, 0.0)
		pts = [self._target.matrix_world @ b.head_local for b in self._target.data.bones]
		height = max(0.5, max(p.z for p in pts) - min(p.z for p in pts)) if pts else 1.8

		rv = self._rv3d
		rv.view_perspective = 'ORTHO'
		rv.view_location = center
		rv.view_distance = height * 1.45
		# Front view looking along +Y (toward a -Y facing character), rotated by facing_yaw.
		rv.view_rotation = Euler((math.radians(90.0), 0.0, math.radians(self._facing_yaw)), 'XYZ').to_quaternion()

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

		if event.type == 'MOUSEMOVE':
			if self._dragging_half and self._region:
				dx_px = self._mouse_x - self._drag_start_x
				# Scale pixel drag smoothly to world units proportional to view distance.
				scale = self._rv3d.view_distance / max(200.0, float(self._region.width))
				self._half_offset = max(-1.5, min(1.5, self._drag_start_offset + dx_px * scale))
			self._area.tag_redraw()
			return {'RUNNING_MODAL'}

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

		# Top instruction banner.
		top_w = 500
		top_x = (rw - top_w) * 0.5
		top_y = rh - 44
		_draw_rect(shader, top_x, top_y, top_w, 30, _COL_HUD_BG)
		_draw_text(
			top_x + 14,
			top_y + 9,
			f"VOID ALIGNMENT  |  Drag anywhere to set HALF line   (Facing: {int(self._facing_yaw)}°)",
			size=13,
		)

		# Bottom interactive HUD bar with clickable buttons.
		btn_specs = (
			("Rotate 90° (R)", "ROT90", 112, False),
			("Flip 180° (F)", "FLIP180", 104, False),
			("Swap L/R (S)", "SWAP_LR", 104, False),
			("Center Half", "RESET_HALF", 94, False),
			("Apply & Retarget (Enter)", "CONFIRM", 174, True),
			("Cancel (Esc)", "CANCEL", 98, False),
		)
		gap = 8
		total_w = sum(b[2] for b in btn_specs) + gap * (len(btn_specs) - 1) + 24
		bar_x = (rw - total_w) * 0.5
		bar_y = 22
		_draw_rect(shader, bar_x, bar_y, total_w, 44, _COL_HUD_BG)

		self._buttons = []
		cur_x = bar_x + 12
		btn_y = bar_y + 8
		btn_h = 28
		for label, act_id, bw, is_ok in btn_specs:
			hovered = (cur_x <= self._mouse_x <= cur_x + bw and btn_y <= self._mouse_y <= btn_y + btn_h)
			col = _COL_BTN_OK if is_ok else (_COL_BTN_HOVER if hovered else _COL_BTN)
			_draw_rect(shader, cur_x, btn_y, bw, btn_h, col)
			_draw_text(cur_x + 10, btn_y + 8, label, size=12)
			self._buttons.append((cur_x, btn_y, bw, btn_h, act_id))
			cur_x += bw + gap

		_gpu_blend_set('NONE')
