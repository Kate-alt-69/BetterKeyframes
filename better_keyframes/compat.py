"""Small API-compatibility helpers for Blender 3.0 through current Blender releases."""

import bpy


def iter_action_fcurves(animation_data):
	"""Yield the F-Curves assigned to an AnimData block.

	Blender 3.0–4.2 exposes Action.fcurves. Blender 4.3/4.4 introduced
	Action Slots and Channel Bags, and Blender 5.0 removed Action.fcurves.
	Use the assigned slot whenever the layered Action API is available.
	"""
	action = getattr(animation_data, "action", None)
	if action is None:
		return

	slot = getattr(animation_data, "action_slot", None)
	layers = getattr(action, "layers", None)
	if slot is not None and layers is not None:
		yielded = False
		seen = set()
		for layer in layers:
			for strip in getattr(layer, "strips", ()):
				channelbag = None

				# Blender 4.4+ API: channelbag(slot).
				get_channelbag = getattr(strip, "channelbag", None)
				if callable(get_channelbag):
					try:
						channelbag = get_channelbag(slot)
					except (TypeError, RuntimeError, ReferenceError):
						channelbag = None

				# Transitional Blender 4.3 API: channels(slot_handle).
				if channelbag is None:
					get_channels = getattr(strip, "channels", None)
					if callable(get_channels):
						try:
							channelbag = get_channels(slot.handle)
						except (TypeError, RuntimeError, ReferenceError, AttributeError):
							channelbag = None

				if channelbag is None:
					continue
			for fcurve in getattr(channelbag, "fcurves", ()):
					pointer = fcurve.as_pointer()
					if pointer not in seen:
						seen.add(pointer)
						yield fcurve
						yielded = True

		if yielded:
			return

	# Legacy Action API, used by Blender 3.0–4.2 and as a fallback for 4.3/4.4.
	legacy_fcurves = getattr(action, "fcurves", None)
	if legacy_fcurves is not None:
		for fcurve in legacy_fcurves:
			yield fcurve


def available_interpolation_modes():
	"""Return native keyframe interpolation identifiers supported by this Blender build."""
	try:
		prop = bpy.types.Keyframe.bl_rna.properties["interpolation"]
		return {item.identifier for item in prop.enum_items}
	except Exception:
		return {"BEZIER", "LINEAR", "CONSTANT"}


def available_keyframe_type_ids():
	"""Return keyframe marker identifiers supported by the running Blender build."""
	try:
		prop = bpy.types.Keyframe.bl_rna.properties["type"]
		return {item.identifier for item in prop.enum_items}
	except Exception:
		# These five identifiers are available in the Blender 3.x legacy API.
		return {"KEYFRAME", "BREAKDOWN", "MOVING_HOLD", "EXTREME", "JITTER"}
