"""Headless compatibility smoke test; run with Blender's bundled Python."""

import os
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
	sys.path.insert(0, REPO_ROOT)

import bpy
import better_keyframes
from better_keyframes import compat
from better_keyframes import keyframe_ops


def main():
	version = tuple(bpy.app.version)
	if version < (3, 0, 0):
		raise RuntimeError("BetterKeyframes requires Blender 3.0 or newer")

	registered = False
	obj = None
	try:
		better_keyframes.register()
		registered = True

		obj = bpy.data.objects.new("BK_Compatibility_Smoke", None)
		bpy.context.scene.collection.objects.link(obj)
		obj.location = (0.0, 0.0, 0.0)
		obj.keyframe_insert(data_path="location", frame=1)
		obj.location = (1.0, 2.0, 3.0)
		obj.keyframe_insert(data_path="location", frame=12)

		curves = list(compat.iter_action_fcurves(obj.animation_data))
		if len(curves) != 3:
			raise AssertionError("Expected 3 location F-Curves; received %d" % len(curves))

		for selected in list(bpy.context.selected_objects):
			selected.select_set(False)
		bpy.context.view_layer.objects.active = obj
		obj.select_set(True)
		for fcurve in curves:
			for keyframe in fcurve.keyframe_points:
				keyframe.select_control_point = True

		context_curves = list(keyframe_ops.iter_target_fcurves(bpy.context))
		if len(context_curves) < 3:
			raise AssertionError("Context F-Curve discovery did not find the keyed object")

		changed = keyframe_ops.apply_interpolation(bpy.context, "BEZIER")
		if changed < 1:
			raise AssertionError("Keyframe interpolation edit did not run")

		available_types = compat.available_keyframe_type_ids()
		if "KEYFRAME" not in available_types:
			raise AssertionError("KEYFRAME marker type is unavailable")

		print(
			"BetterKeyframes compatibility smoke test passed on Blender %s "
			"(%d F-Curves, %d supported keyframe types)"
			% (bpy.app.version_string, len(curves), len(available_types))
		)
	finally:
		if registered:
			better_keyframes.unregister()
		if obj is not None and bpy.data.objects.get(obj.name) is not None:
			bpy.data.objects.remove(obj, do_unlink=True)


if __name__ == "__main__":
	main()
