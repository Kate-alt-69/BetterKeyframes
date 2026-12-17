# BetterKeyframes — Auto Rest-Pose-Aligned Retargeting Engine (T-Pose <-> A-Pose),
# Root Anchor Origin Modes, Floor-Locked Foot Grounding & Clean Keyframe Baking.

import math
import bpy
from mathutils import Euler, Matrix, Vector

# Only the arm/hand chain undergoes T-Pose <-> A-Pose posture alignment.
# Torso, Hips, Thighs, Calves, Feet, and Toes stay on pure relative rest-delta math
# so Target's native standing rest pose is NEVER overridden.
_ARM_CHAIN_PREFIXES = (
	"upper_arm_",
	"forearm_",
	"hand_",
	"thumb",
	"index",
	"middle",
	"ring",
	"pinky",
)

_FOOT_SLOTS = ("foot_l", "foot_r", "toe_l", "toe_r")


def _is_arm_chain_slot(slot):
	return any(slot.startswith(p) for p in _ARM_CHAIN_PREFIXES)


def get_action_frame_range(source_obj):
	"""Return (frame_start, frame_end) from Source armature's active Action."""
	anim = getattr(source_obj, "animation_data", None)
	if anim is not None and anim.action is not None:
		f0, f1 = anim.action.frame_range
		return int(round(f0)), max(int(round(f0)), int(round(f1)))
	return bpy.context.scene.frame_start, bpy.context.scene.frame_end


def _compute_rig_floor_z(armature_obj, foot_bone_names=None):
	"""Compute the rig's true rest-pose floor Z in world space (immune to floating Object Origins)."""
	mw = armature_obj.matrix_world
	bones = armature_obj.data.bones
	zs = []
	if foot_bone_names:
		for bname in foot_bone_names:
			b = bones.get(bname)
			if b is not None:
				zs.append((mw @ b.head_local).z)
				zs.append((mw @ b.tail_local).z)
	if not zs:
		for b in bones:
			zs.append((mw @ b.head_local).z)
			zs.append((mw @ b.tail_local).z)
	return min(zs) if zs else mw.translation.z


def _compute_pose_min_foot_z(armature_obj, foot_bone_names):
	"""Compute the lowest current posed world Z across the given foot/toe bones."""
	mw = armature_obj.matrix_world
	pbones = armature_obj.pose.bones
	zs = []
	for bname in foot_bone_names:
		pb = pbones.get(bname)
		if pb is not None:
			zs.append((mw @ pb.head).z)
			zs.append((mw @ pb.tail).z)
	return min(zs) if zs else None


def _compute_height_ratio(source_obj, target_obj, src_hip_name, tgt_hip_name, src_floor_z, tgt_floor_z):
	"""Compute true Target/Source hip-above-floor height ratio (independent of Object Origin Z)."""
	if not src_hip_name or not tgt_hip_name:
		return 1.0
	sb = source_obj.data.bones.get(src_hip_name)
	tb = target_obj.data.bones.get(tgt_hip_name)
	if sb is None or tb is None:
		return 1.0
	src_h = (source_obj.matrix_world @ sb.head_local).z - src_floor_z
	tgt_h = (target_obj.matrix_world @ tb.head_local).z - tgt_floor_z
	if src_h < 1e-4 or tgt_h < 1e-4:
		return 1.0
	return tgt_h / src_h


def _arm_offset_matrix(slot, arm_offset_deg):
	"""Optional fine T-Pose <-> A-Pose shoulder/upper-arm rest trim."""
	if abs(arm_offset_deg) < 1e-3:
		return Matrix.Identity(3)
	rad = math.radians(arm_offset_deg)
	if slot == "upper_arm_l":
		return Euler((0.0, rad, 0.0), 'XYZ').to_matrix()
	if slot == "upper_arm_r":
		return Euler((0.0, -rad, 0.0), 'XYZ').to_matrix()
	return Matrix.Identity(3)


def _auto_rest_align_matrix(src_bone_world_rest, tgt_bone_world_rest, r_face):
	"""Compute shortest-arc rotation aligning Target arm rest direction onto Source arm rest direction.

	Compensates for T-Pose vs. A-Pose rest angle differences on the arm/hand chain
	without ever modifying Target's rest pose or distorting torso/leg/foot bones.
	"""
	d_src = (r_face @ (src_bone_world_rest @ Vector((0.0, 1.0, 0.0)))).normalized()
	d_tgt = (tgt_bone_world_rest @ Vector((0.0, 1.0, 0.0))).normalized()
	if d_src.length < 1e-5 or d_tgt.length < 1e-5:
		return Matrix.Identity(3)
	dot = max(-1.0, min(1.0, d_tgt.dot(d_src)))
	if dot > 0.9999:
		return Matrix.Identity(3)
	return d_tgt.rotation_difference(d_src).to_matrix()


def _apply_frame_pose(
	context,
	source_obj,
	target_obj,
	bone_pairs,
	root_anchor_name,
	root_anchor_mode,
	origin_mode,
	facing_yaw_deg,
	arm_offset_deg,
	twist_links,
	apply_twist,
	src_hip_name,
	tgt_hip_name,
	src_hip_rest_world,
	src_hip_fstart_world,
	src_foot_bones,
	tgt_foot_bones,
	src_floor_z,
	tgt_floor_z,
	height_ratio,
	frame,
):
	"""Compute and keyframe exact rest-pose-preserving transforms and grounded hips for one frame.

	Never modifies Target Armature Object origin/placement or mesh vertices.
	"""
	w_src = source_obj.matrix_world.to_3x3().normalized()
	w_tgt_rot = target_obj.matrix_world.to_3x3().normalized()
	w_tgt_rot_inv = w_tgt_rot.inverted()
	w_tgt_full_inv = target_obj.matrix_world.to_3x3().inverted()
	r_face = Euler((0.0, 0.0, math.radians(facing_yaw_deg)), 'XYZ').to_matrix()

	tgt_pose_rot = {}
	tgt_bones = target_obj.data.bones
	tgt_pbones = target_obj.pose.bones
	src_bones = source_obj.data.bones
	src_pbones = source_obj.pose.bones

	def _get_tgt_pose_rot(bone):
		"""Propagate updated parent pose matrices cleanly through any unmapped intermediate bones."""
		if bone is None:
			return Matrix.Identity(3)
		if bone.name in tgt_pose_rot:
			return tgt_pose_rot[bone.name]
		if bone.parent is None:
			return bone.matrix_local.to_3x3()
		p_pose = _get_tgt_pose_rot(bone.parent)
		p_rest = bone.parent.matrix_local.to_3x3()
		return p_pose @ (p_rest.inverted() @ bone.matrix_local.to_3x3())

	# 1. Core Bone Rotations top-down:
	#    - Torso, Hips, Thighs, Calves, Feet, Toes -> pure relative rest-delta (preserves Target's exact stance)
	#    - Arm/Hand chain -> automatic T-Pose <-> A-Pose rest alignment
	core_basis_quats = {}
	for pair in bone_pairs:
		sname = pair["source"]
		tname = pair["target"]
		slot = pair["slot"]

		sb = src_bones.get(sname)
		spb = src_pbones.get(sname)
		tb = tgt_bones.get(tname)
		tpb = tgt_pbones.get(tname)
		if sb is None or spb is None or tb is None or tpb is None:
			continue

		m_s_rest = w_src @ sb.matrix_local.to_3x3()
		m_s_pose = w_src @ spb.matrix.to_3x3().normalized()
		r_delta_world = m_s_pose @ m_s_rest.inverted()

		m_t_rest = tb.matrix_local.to_3x3()
		m_t_world_rest = w_tgt_rot @ m_t_rest

		if _is_arm_chain_slot(slot):
			r_rest_align = _auto_rest_align_matrix(m_s_rest, m_t_world_rest, r_face)
		else:
			r_rest_align = Matrix.Identity(3)

		r_delta_aligned = r_face @ r_delta_world @ r_face.inverted()
		r_arm_off = _arm_offset_matrix(slot, arm_offset_deg)

		m_t_world_desired = r_delta_aligned @ r_rest_align @ m_t_world_rest
		r_t_arm = (w_tgt_rot_inv @ m_t_world_desired) @ r_arm_off

		if tb.parent is not None:
			p_pose = _get_tgt_pose_rot(tb.parent)
			p_rest = tb.parent.matrix_local.to_3x3()
			rest_rel = p_rest.inverted() @ m_t_rest
			basis_mat = (p_pose @ rest_rel).inverted() @ r_t_arm
		else:
			basis_mat = m_t_rest.inverted() @ r_t_arm

		q_basis = basis_mat.to_quaternion().normalized()
		tgt_pose_rot[tname] = r_t_arm
		core_basis_quats[tname] = q_basis

		if tpb.rotation_mode == 'QUATERNION':
			tpb.rotation_quaternion = q_basis
			tpb.keyframe_insert(data_path="rotation_quaternion", frame=frame)
		elif tpb.rotation_mode == 'AXIS_ANGLE':
			axis, angle = q_basis.to_axis_angle()
			tpb.rotation_axis_angle = (angle, axis.x, axis.y, axis.z)
			tpb.keyframe_insert(data_path="rotation_axis_angle", frame=frame)
		else:
			tpb.rotation_euler = q_basis.to_euler(tpb.rotation_mode)
			tpb.keyframe_insert(data_path="rotation_euler", frame=frame)

	# 2. Optional smooth twist distribution onto Detail Twist bones.
	if apply_twist and twist_links:
		for detail_name, parent_core_name, weight in twist_links:
			q_parent = core_basis_quats.get(parent_core_name)
			dpb = tgt_pbones.get(detail_name)
			if q_parent is None or dpb is None:
				continue
			eul_p = q_parent.to_euler('YXZ')
			twist_q = Euler((0.0, eul_p.y * weight, 0.0), 'YXZ').to_quaternion()
			if dpb.rotation_mode == 'QUATERNION':
				dpb.rotation_quaternion = twist_q
				dpb.keyframe_insert(data_path="rotation_quaternion", frame=frame)
			else:
				dpb.rotation_euler = twist_q.to_euler(dpb.rotation_mode)
				dpb.keyframe_insert(data_path="rotation_euler", frame=frame)

	# 3. Root Anchor & Hip Translation according to Origin Mode (None | Target | Source).
	src_hip_pb = src_pbones.get(src_hip_name) if src_hip_name else None
	tgt_hip_pb = tgt_pbones.get(tgt_hip_name) if tgt_hip_name else None
	root_pb = tgt_pbones.get(root_anchor_name) if root_anchor_name else None

	if src_hip_pb is not None and tgt_hip_pb is not None:
		src_hip_world = source_obj.matrix_world @ src_hip_pb.matrix.translation
		# Vertical hip drop is referenced to Source's REST Pose Z so knee bends lower the hips naturally.
		dz_world = (src_hip_world.z - src_hip_rest_world.z) * height_ratio
		# Horizontal sway / locomotion is referenced to Frame 1 XY so Target stays anchored at its start spot.
		dxy_world = Vector((
			src_hip_world.x - src_hip_fstart_world.x,
			src_hip_world.y - src_hip_fstart_world.y,
			0.0,
		)) * height_ratio

		dxy_aligned = r_face @ dxy_world
		delta_xy_arm = w_tgt_full_inv @ dxy_aligned
		delta_z_arm = w_tgt_full_inv @ Vector((0.0, 0.0, dz_world))
		delta_full_arm = delta_xy_arm + delta_z_arm

		hip_rest_inv = tgt_bones[tgt_hip_name].matrix_local.to_3x3().inverted()

		if origin_mode == "NONE":
			if root_anchor_mode == "DEDICATED_ROOT" and root_pb is not None:
				root_pb.location = Vector((0.0, 0.0, 0.0))
				root_pb.keyframe_insert(data_path="location", frame=frame)
			tgt_hip_pb.location = hip_rest_inv @ delta_full_arm

		elif origin_mode == "TARGET":
			if root_anchor_mode == "DEDICATED_ROOT" and root_pb is not None:
				root_rest_inv = tgt_bones[root_anchor_name].matrix_local.to_3x3().inverted()
				root_pb.location = root_rest_inv @ delta_xy_arm
				tgt_hip_pb.location = hip_rest_inv @ delta_z_arm
				root_pb.keyframe_insert(data_path="location", frame=frame)
			else:
				tgt_hip_pb.location = hip_rest_inv @ delta_full_arm

		elif origin_mode == "SOURCE":
			src_in_tgt = target_obj.matrix_world.inverted() @ src_hip_world
			hip_rest = tgt_bones[tgt_hip_name].head_local
			abs_delta = src_in_tgt - hip_rest
			if root_anchor_mode == "DEDICATED_ROOT" and root_pb is not None:
				abs_world = target_obj.matrix_world.to_3x3() @ abs_delta
				abs_xy_arm = w_tgt_full_inv @ Vector((abs_world.x, abs_world.y, 0.0))
				abs_z_arm = w_tgt_full_inv @ Vector((0.0, 0.0, abs_world.z))
				root_rest_inv = tgt_bones[root_anchor_name].matrix_local.to_3x3().inverted()
				root_pb.location = root_rest_inv @ abs_xy_arm
				tgt_hip_pb.location = hip_rest_inv @ abs_z_arm
				root_pb.keyframe_insert(data_path="location", frame=frame)
			else:
				tgt_hip_pb.location = hip_rest_inv @ abs_delta

		# 4. Foot-Ground Contact Stabilization (eliminates floating/sinking from leg proportion differences).
		if origin_mode in {"NONE", "TARGET"} and src_foot_bones and tgt_foot_bones:
			context.view_layer.update()
			src_min_z = _compute_pose_min_foot_z(source_obj, src_foot_bones)
			tgt_min_z = _compute_pose_min_foot_z(target_obj, tgt_foot_bones)
			if src_min_z is not None and tgt_min_z is not None:
				src_lift = max(0.0, src_min_z - src_floor_z)
				desired_tgt_z = tgt_floor_z + src_lift * height_ratio
				z_fix_world = desired_tgt_z - tgt_min_z
				z_fix_arm = w_tgt_full_inv @ Vector((0.0, 0.0, z_fix_world))
				tgt_hip_pb.location = tgt_hip_pb.location + (hip_rest_inv @ z_fix_arm)

		tgt_hip_pb.keyframe_insert(data_path="location", frame=frame)


def bake_retarget(
	context,
	source_obj,
	target_obj,
	bone_pairs,
	root_anchor_name,
	root_anchor_mode,
	origin_mode,
	facing_yaw_deg,
	arm_offset_deg,
	twist_links,
	apply_twist,
	frame_start=None,
	frame_end=None,
	frame_step=1,
):
	"""Bake the full retargeted animation cleanly onto Target's Action."""
	auto_s, auto_e = get_action_frame_range(source_obj)
	f_start = auto_s if frame_start is None else int(frame_start)
	f_end = auto_e if frame_end is None else int(frame_end)
	if f_end < f_start:
		f_end = f_start

	if context.mode not in {'OBJECT', 'POSE'}:
		try:
			bpy.ops.object.mode_set(mode='OBJECT')
		except Exception:
			pass

	if target_obj.animation_data is None:
		target_obj.animation_data_create()
	src_act_name = source_obj.animation_data.action.name if (source_obj.animation_data and source_obj.animation_data.action) else source_obj.name
	new_action = bpy.data.actions.new(name=f"BK_Retarget_{src_act_name}")
	target_obj.animation_data.action = new_action

	# Reset Target pose bones to clean rest state before baking so no stale pose bleeds in.
	for pb in target_obj.pose.bones:
		pb.location = (0.0, 0.0, 0.0)
		pb.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)
		pb.rotation_euler = (0.0, 0.0, 0.0)
		pb.rotation_axis_angle = (0.0, 0.0, 1.0, 0.0)

	src_hip = next((p["source"] for p in bone_pairs if p["slot"] == "hips"), "")
	tgt_hip = next((p["target"] for p in bone_pairs if p["slot"] == "hips"), "")
	src_foot_bones = [p["source"] for p in bone_pairs if p["slot"] in _FOOT_SLOTS]
	tgt_foot_bones = [p["target"] for p in bone_pairs if p["slot"] in _FOOT_SLOTS]

	src_floor_z = _compute_rig_floor_z(source_obj, src_foot_bones)
	tgt_floor_z = _compute_rig_floor_z(target_obj, tgt_foot_bones)
	height_ratio = _compute_height_ratio(source_obj, target_obj, src_hip, tgt_hip, src_floor_z, tgt_floor_z)

	src_hip_rest_world = (
		source_obj.matrix_world @ source_obj.data.bones[src_hip].head_local
		if src_hip in source_obj.data.bones
		else source_obj.matrix_world.translation.copy()
	)

	orig_frame = context.scene.frame_current
	context.scene.frame_set(f_start)
	src_hip_fstart_world = (
		source_obj.matrix_world @ source_obj.pose.bones[src_hip].matrix.translation
		if src_hip in source_obj.pose.bones
		else src_hip_rest_world.copy()
	)

	frames_baked = 0
	for frame in range(f_start, f_end + 1, max(1, int(frame_step))):
		context.scene.frame_set(frame)
		_apply_frame_pose(
			context,
			source_obj,
			target_obj,
			bone_pairs,
			root_anchor_name,
			root_anchor_mode,
			origin_mode,
			facing_yaw_deg,
			arm_offset_deg,
			twist_links,
			apply_twist,
			src_hip,
			tgt_hip,
			src_hip_rest_world,
			src_hip_fstart_world,
			src_foot_bones,
			tgt_foot_bones,
			src_floor_z,
			tgt_floor_z,
			height_ratio,
			frame=frame,
		)
		frames_baked += 1

	context.scene.frame_set(orig_frame)
	return new_action.name, frames_baked
