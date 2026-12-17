# BetterKeyframes — Smart Rig Fingerprinting, Dynamic Rest-Pose Pattern Recognition,
# Normal vs. Detail Bone Classification, Root Anchor Detection & Spatial Half-Plane Mapping.

import math
import re
from mathutils import Euler, Vector

_DETAIL_PATTERNS = (
	re.compile(r"twist", re.IGNORECASE),
	re.compile(r"sharebone", re.IGNORECASE),
	re.compile(r"corrective", re.IGNORECASE),
	re.compile(r"helper", re.IGNORECASE),
	re.compile(r"roll", re.IGNORECASE),
	re.compile(r"(?:^|[_\.\-\s])(eye|eyelid|brow|cheek|lip|jaw|tongue|teeth|nose|ear|chin|facial)", re.IGNORECASE),
	re.compile(r"(?:^|[_\.\-\s])(hair|cloth|skirt|coat|jacket|cape|breast|pec|butt|belly|rib)", re.IGNORECASE),
	re.compile(r"(bigtoe|indextoe|midtoe|ringtoe|pinkytoe|toe[0-9]|toe_)", re.IGNORECASE),
)

_CORE_EXCEPTIONS = (
	re.compile(r"necktwist01$", re.IGNORECASE),
)

_ROOT_BONE_HINTS = (
	re.compile(r"^(cc_base_|rl_)?boneroot$", re.IGNORECASE),
	re.compile(r"^root$", re.IGNORECASE),
	re.compile(r"^armature_?root$", re.IGNORECASE),
	re.compile(r"^master$", re.IGNORECASE),
	re.compile(r"^rig_?root$", re.IGNORECASE),
)

_CORE_SLOTS = (
	("hips", ("hips", "hip", "pelvis")),
	("spine", ("waist", "spine", "spine0", "spine00")),
	("spine1", ("spine1", "spine01", "chest", "torso")),
	("spine2", ("spine2", "spine02", "upperchest", "chest1")),
	("neck", ("neck", "neck1", "neck01", "necktwist01")),
	("head", ("head",)),
	("shoulder", ("shoulder", "clavicle", "collar")),
	("upper_arm", ("arm", "upperarm", "uparm", "shoulder1")),
	("forearm", ("forearm", "lowerarm", "lowarm", "elbow")),
	("hand", ("hand", "wrist")),
	("thigh", ("upleg", "thigh", "upperleg", "hipleg")),
	("shin", ("leg", "calf", "shin", "lowerleg", "knee")),
	("foot", ("foot", "ankle")),
	("toe", ("toebase", "toe", "ball")),
	("thumb1", ("handthumb1", "thumb1", "thumb01")),
	("thumb2", ("handthumb2", "thumb2", "thumb02")),
	("thumb3", ("handthumb3", "thumb3", "thumb03")),
	("index1", ("handindex1", "index1", "index01")),
	("index2", ("handindex2", "index2", "index02")),
	("index3", ("handindex3", "index3", "index03")),
	("middle1", ("handmiddle1", "middle1", "mid1", "middle01", "mid01")),
	("middle2", ("handmiddle2", "middle2", "mid2", "middle02", "mid02")),
	("middle3", ("handmiddle3", "middle3", "mid3", "middle03", "mid03")),
	("ring1", ("handring1", "ring1", "ring01")),
	("ring2", ("handring2", "ring2", "ring02")),
	("ring3", ("handring3", "ring3", "ring03")),
	("pinky1", ("handpinky1", "pinky1", "pinky01", "little1", "little01")),
	("pinky2", ("handpinky2", "pinky2", "pinky02", "little2", "little02")),
	("pinky3", ("handpinky3", "pinky3", "pinky03", "little3", "little03")),
)

_PREFIX_RE = re.compile(r"^(mixamorig\d*[:_]|cc_base_|rl_|def-|org-|mch-|bip01[_\s]|valvebiped\.)", re.IGNORECASE)


def detect_rig_profile(armature_obj):
	"""Fingerprint an armature's rig style (Mixamo, AccuRIG, Rigify, Unreal, Generic)."""
	if armature_obj is None or armature_obj.type != 'ARMATURE':
		return "NONE"
	low = [b.name.lower() for b in armature_obj.data.bones]
	if any("mixamorig" in n for n in low):
		return "Mixamo"
	if any(n.startswith("cc_base_") or n.startswith("rl_") for n in low):
		return "AccuRIG / CC_Base"
	if any(n.startswith("def-") or n.startswith("org-") for n in low):
		return "Rigify"
	if any(n in {"pelvis", "spine_01", "thigh_l", "clavicle_l"} for n in low):
		return "Unreal / Mannequin"
	if any("bip01" in n for n in low):
		return "Biped / 3ds Max"
	return "Generic Humanoid"


def is_detail_bone(bone_name):
	"""Return True if bone_name is a Detail/helper bone (twist, share, facial, toes, cloth)."""
	for exc in _CORE_EXCEPTIONS:
		if exc.search(bone_name):
			return False
	for pat in _DETAIL_PATTERNS:
		if pat.search(bone_name):
			return True
	return False


def _extract_side(name):
	s = _PREFIX_RE.sub("", name).strip()
	low = s.lower()
	if re.search(r"(^|[_\.\-\s])(left|l)([_\.\-\s]|$)", low) or low.startswith("left"):
		cleaned = re.sub(r"(^|[_\.\-\s])(left|l)(?=[_\.\-\s]|$)", "", low)
		cleaned = re.sub(r"^left", "", cleaned)
		return "l", cleaned
	if re.search(r"(^|[_\.\-\s])(right|r)([_\.\-\s]|$)", low) or low.startswith("right"):
		cleaned = re.sub(r"(^|[_\.\-\s])(right|r)(?=[_\.\-\s]|$)", "", low)
		cleaned = re.sub(r"^right", "", cleaned)
		return "r", cleaned
	return "", low


def canonical_slot(bone_name):
	"""Map a bone name to a normalized canonical humanoid slot (or None if unmapped)."""
	if is_detail_bone(bone_name):
		return None
	side, cleaned = _extract_side(bone_name)
	token = re.sub(r"[^a-z0-9]+", "", cleaned)
	if not token:
		return None
	for slot_base, aliases in _CORE_SLOTS:
		if token in aliases:
			if slot_base in {"hips", "spine", "spine1", "spine2", "neck", "head"}:
				return slot_base
			return f"{slot_base}_{side}" if side else slot_base
	return None


def detect_root_anchor(armature_obj):
	"""Detect the Target's Root Anchor bone ('DEDICATED_ROOT' vs 'HIP_FALLBACK')."""
	if armature_obj is None or armature_obj.type != 'ARMATURE':
		return "", "NONE"
	bones = armature_obj.data.bones
	if not bones:
		return "", "NONE"

	top_bones = [b for b in bones if b.parent is None]
	for b in top_bones:
		if any(pat.match(b.name) for pat in _ROOT_BONE_HINTS):
			return b.name, "DEDICATED_ROOT"

	if len(top_bones) == 1:
		root_b = top_bones[0]
		if canonical_slot(root_b.name) != "hips":
			return root_b.name, "DEDICATED_ROOT"
		return root_b.name, "HIP_FALLBACK"

	for b in bones:
		if canonical_slot(b.name) == "hips":
			return b.name, "HIP_FALLBACK"

	best = max(top_bones, key=lambda b: len(b.children_recursive))
	return best.name, "HIP_FALLBACK"


def classify_bones(armature_obj):
	"""Classify all armature bones into core_bones, detail_bones, and twist_links."""
	core_bones = []
	detail_bones = []
	twist_links = []
	if armature_obj is None or armature_obj.type != 'ARMATURE':
		return core_bones, detail_bones, twist_links

	root_name, root_mode = detect_root_anchor(armature_obj)
	for bone in armature_obj.data.bones:
		if root_mode == "DEDICATED_ROOT" and bone.name == root_name:
			core_bones.append(bone.name)
			continue
		if is_detail_bone(bone.name):
			detail_bones.append(bone.name)
			if "twist" in bone.name.lower() and bone.parent is not None and not is_detail_bone(bone.parent.name):
				weight = 0.5 if "02" in bone.name else 0.35
				twist_links.append((bone.name, bone.parent.name, weight))
		else:
			core_bones.append(bone.name)
	return core_bones, detail_bones, twist_links


def detect_rest_pose(armature_obj):
	"""Dynamically recognize an armature's Rest Pose (T-Pose, A-Pose, I-Pose, Star-Pose) & facing axis.

	Strictly read-only on armature.data.bones — never modifies or overrides the rig's rest pose.
	Returns:
		dict: {"label": str, "arm_angle_deg": float, "facing_yaw_deg": float, "facing_axis": str}
	"""
	default_res = {
		"label": "Unknown",
		"arm_angle_deg": 0.0,
		"facing_yaw_deg": 0.0,
		"facing_axis": "-Y",
	}
	if armature_obj is None or armature_obj.type != 'ARMATURE':
		return default_res

	slot_bones = {}
	for b in armature_obj.data.bones:
		s = canonical_slot(b.name)
		if s and s not in slot_bones:
			slot_bones[s] = b

	mw = armature_obj.matrix_world

	# 1. Measure arm elevation/drop angle relative to world horizontal (0 deg = T-Pose, -45 deg = A-Pose).
	arm_angles = []
	for u_slot, f_slot in (("upper_arm_l", "forearm_l"), ("upper_arm_r", "forearm_r")):
		ub = slot_bones.get(u_slot)
		fb = slot_bones.get(f_slot)
		if ub is not None:
			p0 = mw @ ub.head_local
			p1 = mw @ (fb.head_local if fb is not None else ub.tail_local)
			vec = p1 - p0
			horiz = math.hypot(vec.x, vec.y)
			if horiz > 1e-4 or abs(vec.z) > 1e-4:
				arm_angles.append(math.degrees(math.atan2(vec.z, max(1e-5, horiz))))

	arm_deg = sum(arm_angles) / float(len(arm_angles)) if arm_angles else 0.0
	if arm_deg >= 15.0:
		pose_label = "Star-Pose"
	elif arm_deg >= -18.0:
		pose_label = "T-Pose"
	elif arm_deg >= -62.0:
		pose_label = "A-Pose"
	else:
		pose_label = "I-Pose"

	# 2. Detect Rest Facing Direction from Left->Right shoulder axis x World Up (and foot->toe forward check).
	fwd_vec = Vector((0.0, -1.0, 0.0))
	bl = slot_bones.get("upper_arm_l") or slot_bones.get("thigh_l")
	br = slot_bones.get("upper_arm_r") or slot_bones.get("thigh_r")
	if bl is not None and br is not None:
		left_dir = ((mw @ bl.head_local) - (mw @ br.head_local))
		left_dir.z = 0.0
		if left_dir.length > 1e-4:
			left_dir.normalize()
			# Right-hand rule: Up (0,0,1) x Left (+X) = Forward (-Y) -> Left x Up = +Y, so Up x Left = -Y!
			# Wait: (0,0,1) x (1,0,0) = (0,1,0) (+Y). Character's Left is +X when facing -Y, so Forward = Left x Up?
			# (1,0,0) x (0,0,1) = (0,-1,0) = -Y! Exact!
			fwd_vec = left_dir.cross(Vector((0.0, 0.0, 1.0))).normalized()

	# Snap detected facing to nearest 90-degree cardinal axis relative to Blender standard Front (-Y).
	# Angle from (0, -1) to (fwd.x, fwd.y): atan2(fwd.x, -fwd.y)
	raw_yaw = math.degrees(math.atan2(fwd_vec.x, -fwd_vec.y))
	snapped_yaw = round(raw_yaw / 90.0) * 90.0
	snapped_yaw = ((snapped_yaw + 180.0) % 360.0) - 180.0
	if snapped_yaw == -180.0:
		snapped_yaw = 180.0

	axis_map = {0.0: "-Y", 90.0: "+X", 180.0: "+Y", -90.0: "-X"}
	facing_axis = axis_map.get(snapped_yaw, f"{int(snapped_yaw)}°")

	return {
		"label": pose_label,
		"arm_angle_deg": round(arm_deg, 1),
		"facing_yaw_deg": snapped_yaw,
		"facing_axis": facing_axis,
	}


def compute_auto_facing_delta(source_obj, target_obj):
	"""Return nearest 90-degree facing yaw needed to align Source's rest front onto Target's rest front."""
	s_info = detect_rest_pose(source_obj)
	t_info = detect_rest_pose(target_obj)
	delta = ((t_info["facing_yaw_deg"] - s_info["facing_yaw_deg"] + 180.0) % 360.0) - 180.0
	if delta == -180.0:
		delta = 180.0
	return delta


def auto_map_armatures(source_obj, target_obj):
	"""Auto-map Core bones from Source to Target ordered top-down by Target hierarchy."""
	if source_obj is None or target_obj is None:
		return []

	src_by_slot = {}
	for b in source_obj.data.bones:
		slot = canonical_slot(b.name)
		if slot and slot not in src_by_slot:
			src_by_slot[slot] = b.name

	tgt_by_slot = {}
	for b in target_obj.data.bones:
		slot = canonical_slot(b.name)
		if slot and slot not in tgt_by_slot:
			tgt_by_slot[slot] = b.name

	depth_map = {}
	for b in target_obj.data.bones:
		d = 0
		p = b.parent
		while p is not None:
			d += 1
			p = p.parent
		depth_map[b.name] = d

	pairs = []
	for slot, src_name in src_by_slot.items():
		tgt_name = tgt_by_slot.get(slot)
		if tgt_name:
			pairs.append({
				"slot": slot,
				"source": src_name,
				"target": tgt_name,
				"depth": depth_map.get(tgt_name, 0),
			})

	pairs.sort(key=lambda item: (item["depth"], item["slot"]))
	return pairs


def compute_alignment_basis(target_obj, facing_yaw_deg, half_offset):
	"""Return (center_world, forward_axis, left_axis, up_axis) from Target bounds + user Half offset."""
	bones = target_obj.data.bones
	if not bones:
		origin = target_obj.matrix_world.translation.copy()
		return origin, Vector((0.0, -1.0, 0.0)), Vector((1.0, 0.0, 0.0)), Vector((0.0, 0.0, 1.0))

	pts = [target_obj.matrix_world @ b.head_local for b in bones]
	min_v = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
	max_v = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
	center = (min_v + max_v) * 0.5

	rot = Euler((0.0, 0.0, math.radians(facing_yaw_deg)), 'XYZ').to_matrix()
	forward = (rot @ Vector((0.0, -1.0, 0.0))).normalized()
	left = (rot @ Vector((1.0, 0.0, 0.0))).normalized()
	up = Vector((0.0, 0.0, 1.0))

	center = center + left * half_offset
	return center, forward, left, up


def classify_bone_side_spatial(target_obj, bone_name, center_world, left_axis, swap_lr=False, eps=0.015):
	"""Classify a Target bone as 'L', 'R', or 'C' based on which side of the user's Half plane it sits on."""
	bone = target_obj.data.bones.get(bone_name)
	if bone is None:
		return "C"
	pos = target_obj.matrix_world @ bone.head_local
	d = (pos - center_world).dot(left_axis)
	if swap_lr:
		d = -d
	if d > eps:
		return "L"
	if d < -eps:
		return "R"
	return "C"


def resolve_pairs_from_half_plane(target_obj, bone_pairs, facing_yaw_deg, half_offset, swap_lr=False):
	"""Verify and align Left/Right Target bone assignments against the user's confirmed Half plane."""
	if not bone_pairs or target_obj is None:
		return bone_pairs

	center, _, left_axis, _ = compute_alignment_basis(target_obj, facing_yaw_deg, half_offset)

	votes_match = 0
	votes_flip = 0
	for p in bone_pairs:
		slot = p["slot"]
		if slot.endswith("_l"):
			side = classify_bone_side_spatial(target_obj, p["target"], center, left_axis, swap_lr=swap_lr)
			if side == "L":
				votes_match += 1
			elif side == "R":
				votes_flip += 1
		elif slot.endswith("_r"):
			side = classify_bone_side_spatial(target_obj, p["target"], center, left_axis, swap_lr=swap_lr)
			if side == "R":
				votes_match += 1
			elif side == "L":
				votes_flip += 1

	if votes_flip <= votes_match:
		return bone_pairs

	by_slot = {p["slot"]: p["target"] for p in bone_pairs}
	resolved = []
	for p in bone_pairs:
		slot = p["slot"]
		tgt = p["target"]
		if slot.endswith("_l"):
			tgt = by_slot.get(slot[:-2] + "_r", tgt)
		elif slot.endswith("_r"):
			tgt = by_slot.get(slot[:-2] + "_l", tgt)
		resolved.append({"slot": slot, "source": p["source"], "target": tgt})
	return resolved
