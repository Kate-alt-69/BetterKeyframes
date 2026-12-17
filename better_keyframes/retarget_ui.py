# BetterKeyframes — Clean Native Blender 3D Viewport Smart Retargeter N-Panel.

import math
import bpy
from . import retarget_detect as detect
from . import retarget_void


def _is_armature(self, obj):
	return obj is not None and obj.type == 'ARMATURE'


def _sync_detection(props):
	"""Run rig fingerprinting, Rest-Pose recognition, Root Anchor detection, and Core bone mapping."""
	src = props.source_armature
	tgt = props.target_armature

	if src:
		s_rest = detect.detect_rest_pose(src)
		props.source_profile = f"{detect.detect_rig_profile(src)} · {s_rest['label']} ({s_rest['arm_angle_deg']:.0f}°, {s_rest['facing_axis']})"
	else:
		props.source_profile = "None"

	if tgt:
		t_rest = detect.detect_rest_pose(tgt)
		root_name, root_mode = detect.detect_root_anchor(tgt)
		core_bones, detail_bones, _ = detect.classify_bones(tgt)
		props.target_profile = f"{detect.detect_rig_profile(tgt)} · {t_rest['label']} ({t_rest['arm_angle_deg']:.0f}°, {t_rest['facing_axis']})"
		props.root_anchor_bone = root_name
		props.root_anchor_mode = root_mode
		props.core_count = len(core_bones)
		props.detail_count = len(detail_bones)
	else:
		props.target_profile = "None"
		props.root_anchor_bone = ""
		props.root_anchor_mode = "NONE"
		props.core_count = 0
		props.detail_count = 0

	props.bone_map.clear()
	if src and tgt and src != tgt:
		auto_yaw = int(round(detect.compute_auto_facing_delta(src, tgt)))
		if str(auto_yaw) in {"0", "90", "180", "-90"}:
			props.facing_yaw = str(auto_yaw)

		pairs = detect.auto_map_armatures(src, tgt)
		for p in pairs:
			item = props.bone_map.add()
			item.slot = p["slot"]
			item.source_bone = p["source"]
			item.target_bone = p["target"]
			item.enabled = True


def _on_armature_change(self, context):
	_sync_detection(self)


class BetterKeyframesBoneMapItem(bpy.types.PropertyGroup):
	"""One auto-detected Core bone pair (Source -> Target)."""

	slot: bpy.props.StringProperty()
	source_bone: bpy.props.StringProperty(name="Source")
	target_bone: bpy.props.StringProperty(name="Target")
	enabled: bpy.props.BoolProperty(name="Use", default=True)


class BetterKeyframesRetargetSettings(bpy.types.PropertyGroup):
	"""Scene-level settings for the BetterKeyframes Smart Retargeter."""

	source_armature: bpy.props.PointerProperty(
		name="Source",
		description="Source animation armature (e.g. imported Mixamo FBX)",
		type=bpy.types.Object,
		poll=_is_armature,
		update=_on_armature_change,
	)

	target_armature: bpy.props.PointerProperty(
		name="Target",
		description="Your character armature to receive the retargeted keyframes (Target rest pose is never modified)",
		type=bpy.types.Object,
		poll=_is_armature,
		update=_on_armature_change,
	)

	origin_mode: bpy.props.EnumProperty(
		name="Origin",
		description="How root/origin placement is handled during retargeting",
		items=[
			("NONE", "None", "Keep Target's placement & origin untouched; transfer pose motion cleanly"),
			("TARGET", "Target", "Drive locomotion on Target's RootBone (or Hips) starting from Target's position"),
			("SOURCE", "Source", "Follow Source clip's world-space root movement on Target's Root Anchor"),
		],
		default="NONE",
	)

	detail_mode: bpy.props.EnumProperty(
		name="Detail Bones",
		description="How Target Detail/helper bones (Twist, ShareBone, facial, toes) are handled",
		items=[
			("TWIST", "Preserve + Twist", "Protect Detail bones and drive subtle forearm/upperarm twist roll"),
			("PRESERVE", "Preserve Only", "Leave all Detail bones completely untouched"),
		],
		default="TWIST",
	)

	root_anchor_bone: bpy.props.StringProperty(
		name="Root Anchor",
		description="Detected RootBone (or Hips fallback) used as the motion origin anchor",
		default="",
	)

	root_anchor_mode: bpy.props.StringProperty(default="NONE")
	source_profile: bpy.props.StringProperty(default="None")
	target_profile: bpy.props.StringProperty(default="None")
	core_count: bpy.props.IntProperty(default=0)
	detail_count: bpy.props.IntProperty(default=0)

	facing_yaw: bpy.props.EnumProperty(
		name="Facing",
		items=[("0", "0°", ""), ("90", "+90°", ""), ("180", "180°", ""), ("-90", "-90°", "")],
		default="0",
	)
	half_offset: bpy.props.FloatProperty(name="Half Offset", default=0.0, min=-1.5, max=1.5)
	swap_lr: bpy.props.BoolProperty(name="Swap L/R", default=False)

	arm_offset_rad: bpy.props.FloatProperty(
		name="Arm Rest Trim",
		description="Optional fine shoulder angle trim on top of automatic T-Pose/A-Pose matching",
		default=0.0,
		min=-math.radians(45.0),
		max=math.radians(45.0),
		subtype='ANGLE',
	)

	frame_step: bpy.props.IntProperty(
		name="Step",
		description="Key every N frames (1 = full framerate)",
		default=1,
		min=1,
		max=8,
	)

	show_bone_map: bpy.props.BoolProperty(name="Bone Map", default=False)
	bone_map: bpy.props.CollectionProperty(type=BetterKeyframesBoneMapItem)


class BETTERKF_OT_retarget_detect(bpy.types.Operator):
	"""Re-scan Source and Target armatures to refresh rig profiles, Rest Pose, Root Anchor, and Core mapping."""

	bl_idname = "better_keyframes.retarget_detect"
	bl_label = "Auto-Detect Rigs"
	bl_options = {'REGISTER', 'UNDO'}

	def execute(self, context):
		props = context.scene.better_keyframes_retarget
		_sync_detection(props)
		self.report({'INFO'}, f"Mapped {len(props.bone_map)} core bones (Root: {props.root_anchor_bone or 'None'})")
		return {'FINISHED'}


class BETTERKF_PT_retargeter(bpy.types.Panel):
	"""Clean native Blender 3D Viewport panel for the BetterKeyframes Smart Retargeter."""

	bl_label = "Smart Retargeter"
	bl_idname = "BETTERKF_PT_retargeter"
	bl_space_type = 'VIEW_3D'
	bl_region_type = 'UI'
	bl_category = "BetterKeyframes"

	def draw(self, context):
		layout = self.layout
		props = context.scene.better_keyframes_retarget

		col = layout.column(align=True)
		col.use_property_split = True
		col.use_property_decorate = False
		col.prop(props, "source_armature", text="Source")
		col.prop(props, "target_armature", text="Target")

		if props.source_armature or props.target_armature:
			box = layout.box()
			c = box.column(align=True)
			if props.source_armature:
				c.label(text=f"Source: {props.source_profile}", icon='ARMATURE_DATA')
			if props.target_armature:
				c.label(text=f"Target: {props.target_profile}", icon='OUTLINER_OB_ARMATURE')
				root_kind = "Dedicated Root" if props.root_anchor_mode == "DEDICATED_ROOT" else "Hips Fallback"
				c.label(text=f"Root: {props.root_anchor_bone or 'None'} ({root_kind}) · {props.core_count}c/{props.detail_count}d", icon='EMPTY_AXIS')

		col_s = layout.column(align=True)
		col_s.use_property_split = True
		col_s.use_property_decorate = False
		col_s.prop(props, "origin_mode", text="Origin")
		col_s.prop(props, "detail_mode", text="Detail Bones")
		col_s.prop(props, "arm_offset_rad", text="Arm Trim")
		col_s.prop(props, "frame_step", text="Step")
		if props.target_armature:
			col_s.prop_search(props, "root_anchor_bone", props.target_armature.data, "bones", text="Root Bone")

		if props.source_armature and props.target_armature:
			box_map = layout.box()
			row_mh = box_map.row(align=True)
			row_mh.prop(
				props,
				"show_bone_map",
				text=f"Bone Map ({len(props.bone_map)} core mapped)",
				icon='TRIA_DOWN' if props.show_bone_map else 'TRIA_RIGHT',
				emboss=False,
			)
			row_mh.operator(BETTERKF_OT_retarget_detect.bl_idname, text="", icon='FILE_REFRESH', emboss=False)

			if props.show_bone_map:
				for item in props.bone_map:
					r = box_map.row(align=True)
					r.prop(item, "enabled", text="")
					r.prop_search(item, "source_bone", props.source_armature.data, "bones", text="")
					r.label(text="", icon='FORWARD')
					r.prop_search(item, "target_bone", props.target_armature.data, "bones", text="")

		layout.separator(factor=0.4)
		row_go = layout.row()
		row_go.scale_y = 1.3
		row_go.operator(retarget_void.BETTERKF_OT_align_void.bl_idname, text="Align Half & Retarget...", icon='MOD_MIRROR')


CLASSES = (
	BetterKeyframesBoneMapItem,
	BetterKeyframesRetargetSettings,
	BETTERKF_OT_retarget_detect,
	retarget_void.BETTERKF_OT_retarget_apply,
	retarget_void.BETTERKF_OT_align_void,
	BETTERKF_PT_retargeter,
)
