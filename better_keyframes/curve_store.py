# BetterKeyframes — Hidden internal ShaderNodeFloatCurve store for Blender's
# native template_curve_mapping graph widget.
# Using a dot-prefixed node group keeps it invisible in normal user lists while
# giving the popover Blender's exact built-in curve graph editor.

import bpy
from . import presets

_STORE_GROUP_NAME = ".BetterKeyframes_CurveStore"
_CURVE_NODE_NAME = "BK_EaseCurve"


def get_curve_node(create=True):
	"""Return the internal ShaderNodeFloatCurve used by template_curve_mapping."""
	group = bpy.data.node_groups.get(_STORE_GROUP_NAME)
	if group is None:
		if not create:
			return None
		group = bpy.data.node_groups.new(_STORE_GROUP_NAME, 'ShaderNodeTree')
		group.use_fake_user = False

	node = group.nodes.get(_CURVE_NODE_NAME)
	if node is None:
		if not create:
			return None
		node = group.nodes.new('ShaderNodeFloatCurve')
		node.name = _CURVE_NODE_NAME
		mapping = node.mapping
		mapping.use_clip = True
		mapping.clip_min_x = 0.0
		mapping.clip_max_x = 1.0
		mapping.clip_min_y = -0.45
		mapping.clip_max_y = 1.45
		mapping.initialize()

	return node


def sync_curve_widget_from_bezier(mode, p1, p2):
	"""Update the native CurveMapping graph points so it visually mirrors the active ease."""
	node = get_curve_node(create=True)
	if node is None:
		return

	mapping = node.mapping
	mapping.clip_min_x = 0.0
	mapping.clip_max_x = 1.0
	mapping.clip_min_y = -0.45
	mapping.clip_max_y = 1.45

	curve = mapping.curves[0]
	# Reset to 2 endpoints first.
	while len(curve.points) > 2:
		curve.points.remove(curve.points[1])

	if mode == "CONSTANT":
		# Step shape: flat at 0 until the end, then snaps to 1.
		curve.points[0].location = (0.0, 0.0)
		curve.points[0].handle_type = 'VECTOR'
		curve.points[1].location = (1.0, 1.0)
		curve.points[1].handle_type = 'VECTOR'
		pt_mid = curve.points.new(0.98, 0.0)
		pt_mid.handle_type = 'VECTOR'
	elif mode == "LINEAR":
		curve.points[0].location = (0.0, 0.0)
		curve.points[0].handle_type = 'VECTOR'
		curve.points[1].location = (1.0, 1.0)
		curve.points[1].handle_type = 'VECTOR'
	else:
		# Sample 3 interior points along the cubic-bezier so Blender's native CurveMapping
		# displays the exact ease-in, ease-out, anticipation, or overshoot silhouette.
		curve.points[0].location = (0.0, 0.0)
		curve.points[0].handle_type = 'AUTO'
		curve.points[1].location = (1.0, 1.0)
		curve.points[1].handle_type = 'AUTO'
		for t in (0.25, 0.50, 0.75):
			bx, by = presets.eval_cubic_bezier(p1, p2, t)
			pt = curve.points.new(max(0.01, min(0.99, bx)), max(-0.45, min(1.45, by)))
			pt.handle_type = 'AUTO'

	mapping.update()


def extract_bezier_from_curve_widget():
	"""Read the user's edited native CurveMapping graph and estimate normalized (p1, p2)."""
	node = get_curve_node(create=False)
	if node is None:
		return (0.42, 0.0), (0.58, 1.0)

	mapping = node.mapping
	mapping.initialize()
	curve = mapping.curves[0]

	# Sample the native CurveMapping at t=1/3 and t=2/3 to fit a cubic-bezier (p1, p2)
	# that passes through the exact drawn graph shape.
	y1 = mapping.evaluate(curve, 1.0 / 3.0)
	y2 = mapping.evaluate(curve, 2.0 / 3.0)

	# Closed-form cubic-bezier y-control solve for uniform x=(1/3, 2/3) with y(0)=0, y(1)=1.
	# B(1/3) = (4/9)*p1_y + (2/9)*p2_y + 1/27 = y1
	# B(2/3) = (2/9)*p1_y + (4/9)*p2_y + 8/27 = y2
	p1_y = (3.0 * y1) - (1.5 * y2) + (1.0 / 3.0)
	p2_y = (-1.5 * y1) + (3.0 * y2) - (5.0 / 6.0)

	p1 = (1.0 / 3.0, max(-0.6, min(1.6, p1_y)))
	p2 = (2.0 / 3.0, max(-0.6, min(1.6, p2_y)))
	return p1, p2


def cleanup_curve_store():
	"""Remove the hidden internal node group on add-on unregister."""
	group = bpy.data.node_groups.get(_STORE_GROUP_NAME)
	if group is not None and group.users == 0:
		bpy.data.node_groups.remove(group)
