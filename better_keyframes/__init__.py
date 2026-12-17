# BetterKeyframes v0.2-beta — Entry point, Preferences, Icons, Keymaps & Retargeter Registration.

# Legacy Add-on metadata for Blender 3.0–4.1. Blender 4.2+ also reads
# blender_manifest.toml when installing this package as an Extension.
bl_info = {
	"name": "BetterKeyframes",
	"author": "Kastrick8",
	"version": (0, 2, 0),
	"blender": (3, 0, 0),
	"location": "Dope Sheet / Graph Editor and 3D Viewport",
	"description": "Keyframe editing tools and a smart animation retargeter",
	"category": "Animation",
}

import importlib
import sys
import bpy

# Hot-reload all submodules in dependency order when reinstalling inside an active Blender session.
_SUBMODULES = (
	"compat",
	"presets",
	"icon_gen",
	"curve_store",
	"keyframe_ops",
	"ui_panel",
	"retarget_detect",
	"retarget_engine",
	"retarget_void",
	"retarget_ui",
)
for _sub in _SUBMODULES:
	_full = f"{__package__}.{_sub}"
	if _full in sys.modules:
		importlib.reload(sys.modules[_full])

from . import curve_store
from . import icon_gen
from . import presets
from . import retarget_ui
from . import ui_panel

_ADDON_KEYMAPS = []

_KEYMAP_TARGETS = (
	("Dopesheet", "DOPESHEET_EDITOR"),
	("Graph Editor", "GRAPH_EDITOR"),
)


def _refresh_keymaps():
	"""Rebuild BetterKeyframes keymaps according to current Add-on Preferences."""
	_clear_keymaps()
	wm = bpy.context.window_manager
	kc = wm.keyconfigs.addon
	if kc is None:
		return

	override_rmb = False
	addon_entry = bpy.context.preferences.addons.get(__package__)
	if addon_entry is not None:
		override_rmb = bool(addon_entry.preferences.override_default_rmb)

	for km_name, space_type in _KEYMAP_TARGETS:
		km = kc.keymaps.new(name=km_name, space_type=space_type)
		kmi_shift = km.keymap_items.new(
			ui_panel.BETTERKF_OT_open_popover.bl_idname,
			type='RIGHTMOUSE',
			value='PRESS',
			shift=True,
		)
		_ADDON_KEYMAPS.append((km, kmi_shift))

		if override_rmb:
			kmi_rmb = km.keymap_items.new(
				ui_panel.BETTERKF_OT_open_popover.bl_idname,
				type='RIGHTMOUSE',
				value='PRESS',
				shift=False,
			)
			_ADDON_KEYMAPS.append((km, kmi_rmb))


def _clear_keymaps():
	for km, kmi in _ADDON_KEYMAPS:
		try:
			km.keymap_items.remove(kmi)
		except Exception:
			pass
	_ADDON_KEYMAPS.clear()


def _on_override_update(self, context):
	_refresh_keymaps()


class BetterKeyframesPreferences(bpy.types.AddonPreferences):
	"""User-configurable preferences for BetterKeyframes."""

	bl_idname = __package__

	override_default_rmb: bpy.props.BoolProperty(
		name="Override Blender Default Right-Click Menu",
		description=(
			"When enabled, plain Right-Click in Timeline, Dope Sheet & Graph Editor opens "
			"BetterKeyframes directly (Stock Menu stays accessible from the header). "
			"Disabled by default (Shift + Right-Click)."
		),
		default=False,
		update=_on_override_update,
	)

	def draw(self, context):
		layout = self.layout
		box = layout.box()
		box.label(text="BetterKeyframes v0.2-beta", icon='IPO_BEZIER')
		box.prop(self, "override_default_rmb")
		box.label(text="Keyframe Popover: Shift + Right-Click in Timeline, Dope Sheet & Graph Editor.")
		box.label(text="Smart Retargeter: 3D Viewport N-Panel -> BetterKeyframes tab.")


def _draw_context_menu_item(self, context):
	self.layout.operator(
		ui_panel.BETTERKF_OT_open_popover.bl_idname,
		text="BetterKeyframes Popover...",
		icon='IPO_BEZIER',
	)
	self.layout.separator()


_CONTEXT_MENUS = (
	"DOPESHEET_MT_context_menu",
	"GRAPH_MT_context_menu",
	"TIME_MT_context_menu",
)


def register():
	presets.load_custom_presets()
	icon_gen.register_icons()

	bpy.utils.register_class(BetterKeyframesPreferences)
	for cls in ui_panel.CLASSES:
		bpy.utils.register_class(cls)
	for cls in retarget_ui.CLASSES:
		bpy.utils.register_class(cls)

	bpy.types.Scene.better_keyframes = bpy.props.PointerProperty(
		type=ui_panel.BetterKeyframesSettings
	)
	bpy.types.Scene.better_keyframes_retarget = bpy.props.PointerProperty(
		type=retarget_ui.BetterKeyframesRetargetSettings
	)

	for menu_name in _CONTEXT_MENUS:
		menu_cls = getattr(bpy.types, menu_name, None)
		if menu_cls is not None:
			menu_cls.prepend(_draw_context_menu_item)

	_refresh_keymaps()


def unregister():
	_clear_keymaps()

	for menu_name in _CONTEXT_MENUS:
		menu_cls = getattr(bpy.types, menu_name, None)
		if menu_cls is not None:
			try:
				menu_cls.remove(_draw_context_menu_item)
			except Exception:
				pass

	if hasattr(bpy.types.Scene, "better_keyframes_retarget"):
		del bpy.types.Scene.better_keyframes_retarget
	if hasattr(bpy.types.Scene, "better_keyframes"):
		del bpy.types.Scene.better_keyframes

	for cls in reversed(retarget_ui.CLASSES):
		bpy.utils.unregister_class(cls)
	for cls in reversed(ui_panel.CLASSES):
		bpy.utils.unregister_class(cls)
	bpy.utils.unregister_class(BetterKeyframesPreferences)

	curve_store.cleanup_curve_store()
	icon_gen.unregister_icons()
