# BetterKeyframes v0.1-beta — Zero-Dependency Curve Preview Icon Generator (PNG + SVG)
# & Blender bpy.utils.previews Manager.
# Generates crisp anti-aliased 64x64 PNG icons (for Blender's native dropdowns and
# template_icon previews) plus matching vector SVG files without requiring Pillow.

import math
import os
import struct
import zlib

from . import presets

_PREVIEW_COLL = None
_ICONS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icons")


def _sample_curve_points(mode, p1, p2, samples=48):
	"""Sample normalized (x, y) polyline points representing an easing curve."""
	pts = []
	if mode == "CONSTANT":
		return [(0.0, 0.0), (0.94, 0.0), (0.94, 1.0), (1.0, 1.0)]
	if mode == "LINEAR":
		return [(0.0, 0.0), (1.0, 1.0)]
	if mode == "BOUNCE":
		# Classic ease-out bounce silhouette.
		for i in range(samples + 1):
			t = i / float(samples)
			if t < 1.0 / 2.75:
				y = 7.5625 * t * t
			elif t < 2.0 / 2.75:
				u = t - 1.5 / 2.75
				y = 7.5625 * u * u + 0.75
			elif t < 2.5 / 2.75:
				u = t - 2.25 / 2.75
				y = 7.5625 * u * u + 0.9375
			else:
				u = t - 2.625 / 2.75
				y = 7.5625 * u * u + 0.984375
			pts.append((t, y))
		return pts
	if mode == "ELASTIC":
		# Damped spring oscillation silhouette.
		for i in range(samples + 1):
			t = i / float(samples)
			if t <= 0.0:
				y = 0.0
			elif t >= 1.0:
				y = 1.0
			else:
				y = 1.0 - math.pow(2.0, -7.0 * t) * math.cos(t * math.pi * 4.5)
			pts.append((t, y))
		return pts

	for i in range(samples + 1):
		t = i / float(samples)
		pts.append(presets.eval_cubic_bezier(p1, p2, t))
	return pts


def _write_png_rgba(filepath, width, height, rgba_bytes):
	"""Encode raw RGBA bytes to a valid PNG file using only Python stdlib."""
	def _chunk(tag, data):
		crc = zlib.crc32(tag + data) & 0xFFFFFFFF
		return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

	raw_rows = bytearray()
	stride = width * 4
	for y in range(height):
		raw_rows.append(0)  # Filter type 0 (None)
		start = y * stride
		raw_rows.extend(rgba_bytes[start:start + stride])

	ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
	compressed = zlib.compress(bytes(raw_rows), level=6)
	png = (
		b"\x89PNG\r\n\x1a\n"
		+ _chunk(b"IHDR", ihdr)
		+ _chunk(b"IDAT", compressed)
		+ _chunk(b"IEND", b"")
	)
	with open(filepath, "wb") as f:
		f.write(png)


def _blend_pixel(buf, width, height, x, y, r, g, b, a):
	"""Alpha-blend a single RGBA color onto the pixel buffer."""
	if x < 0 or x >= width or y < 0 or y >= height or a <= 0.0:
		return
	idx = (y * width + x) * 4
	src_a = max(0.0, min(1.0, a))
	dst_a = buf[idx + 3] / 255.0
	out_a = src_a + dst_a * (1.0 - src_a)
	if out_a <= 0.0:
		return
	buf[idx] = int((r * src_a + buf[idx] * dst_a * (1.0 - src_a)) / out_a)
	buf[idx + 1] = int((g * src_a + buf[idx + 1] * dst_a * (1.0 - src_a)) / out_a)
	buf[idx + 2] = int((b * src_a + buf[idx + 2] * dst_a * (1.0 - src_a)) / out_a)
	buf[idx + 3] = int(out_a * 255.0)


def _dist_to_segment(px, py, x1, y1, x2, y2):
	"""Compute Euclidean distance from point (px, py) to segment (x1,y1)-(x2,y2)."""
	dx = x2 - x1
	dy = y2 - y1
	l2 = dx * dx + dy * dy
	if l2 <= 1e-8:
		return math.hypot(px - x1, py - y1)
	t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / l2))
	proj_x = x1 + t * dx
	proj_y = y1 + t * dy
	return math.hypot(px - proj_x, py - proj_y)


def render_curve_png(filepath, mode, p1, p2, accent=(74, 184, 255), size=64):
	"""Render a crisp anti-aliased curve preview PNG suitable for Blender dropdowns."""
	buf = bytearray(size * size * 4)

	# Rounded dark card background matching Blender's native dark theme.
	margin = 3.0
	radius = 8.0
	for y in range(size):
		for x in range(size):
			dx = max(margin + radius - x, 0.0, x - (size - 1 - margin - radius))
			dy = max(margin + radius - y, 0.0, y - (size - 1 - margin - radius))
			dist = math.hypot(dx, dy) - radius
			if dist < 1.0:
				cov = max(0.0, min(1.0, 0.5 - dist))
				# Subtle border highlight near edge.
				if -1.3 <= dist <= 0.5:
					_blend_pixel(buf, size, size, x, y, 78, 84, 96, cov * 0.85)
				else:
					_blend_pixel(buf, size, size, x, y, 34, 37, 43, cov * 0.94)

	# Plot bounds inside the card (supports anticipation <0 and overshoot >1).
	pad_x = 11.0
	pad_top = 14.0
	pad_bot = 14.0
	plot_w = size - 2.0 * pad_x
	plot_h = size - pad_top - pad_bot

	def to_px(nx, ny):
		px = pad_x + nx * plot_w
		py = (size - pad_bot) - ny * plot_h
		return px, py

	# Subtle baseline & ceiling reference lines (y=0 and y=1).
	y0 = int(round(to_px(0.0, 0.0)[1]))
	y1 = int(round(to_px(0.0, 1.0)[1]))
	for x in range(int(pad_x), int(size - pad_x) + 1):
		_blend_pixel(buf, size, size, x, y0, 100, 108, 120, 0.35)
		_blend_pixel(buf, size, size, x, y1, 100, 108, 120, 0.35)

	# Sample polyline in pixel space.
	raw_pts = _sample_curve_points(mode, p1, p2, samples=44)
	px_pts = [to_px(nx, ny) for nx, ny in raw_pts]

	# Draw anti-aliased curve stroke with subtle glow.
	stroke_r = 2.0
	glow_r = 4.2
	ar, ag, ab = accent
	for y in range(int(margin), size - int(margin)):
		for x in range(int(margin), size - int(margin)):
			min_d = 999.0
			for i in range(len(px_pts) - 1):
				x1, y1_p = px_pts[i]
				x2, y2_p = px_pts[i + 1]
				# Quick bounding box skip for speed.
				if (
					x < min(x1, x2) - glow_r
					or x > max(x1, x2) + glow_r
					or y < min(y1_p, y2_p) - glow_r
					or y > max(y1_p, y2_p) + glow_r
				):
					continue
				d = _dist_to_segment(x, y, x1, y1_p, x2, y2_p)
				if d < min_d:
					min_d = d
			if min_d < glow_r:
				if min_d <= stroke_r:
					cov = max(0.0, min(1.0, stroke_r - min_d + 0.5))
					_blend_pixel(buf, size, size, x, y, ar, ag, ab, cov)
				else:
					glow = (1.0 - (min_d - stroke_r) / (glow_r - stroke_r)) * 0.28
					_blend_pixel(buf, size, size, x, y, ar, ag, ab, glow)

	# Draw crisp start & end keyframe diamond/dots.
	for ex, ey in (px_pts[0], px_pts[-1]):
		for dy in range(-4, 5):
			for dx in range(-4, 5):
				d = math.hypot(dx, dy)
				if d <= 3.2:
					cov = max(0.0, min(1.0, 3.2 - d))
					_blend_pixel(buf, size, size, int(round(ex + dx)), int(round(ey + dy)), 245, 248, 255, cov)

	os.makedirs(os.path.dirname(filepath), exist_ok=True)
	_write_png_rgba(filepath, size, size, buf)


def render_curve_svg(filepath, mode, p1, p2, accent="#4AB8FF", size=64):
	"""Write a clean vector SVG source for the curve preview icon."""
	pad_x = 11.0
	pad_top = 14.0
	pad_bot = 14.0
	plot_w = size - 2.0 * pad_x
	plot_h = size - pad_top - pad_bot

	def to_px(nx, ny):
		return pad_x + nx * plot_w, (size - pad_bot) - ny * plot_h

	raw_pts = _sample_curve_points(mode, p1, p2, samples=40)
	px_pts = [to_px(nx, ny) for nx, ny in raw_pts]
	path_d = "M " + " L ".join(f"{x:.2f},{y:.2f}" for x, y in px_pts)
	y0 = to_px(0.0, 0.0)[1]
	y1 = to_px(0.0, 1.0)[1]
	sx, sy = px_pts[0]
	ex, ey = px_pts[-1]

	svg = (
		f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 {size} {size}">\n'
		f'\t<rect x="3" y="3" width="{size - 6}" height="{size - 6}" rx="8" fill="#22252B" stroke="#4E5460" stroke-width="1.5"/>\n'
		f'\t<line x1="{pad_x}" y1="{y0:.1f}" x2="{size - pad_x}" y2="{y0:.1f}" stroke="#646C78" stroke-opacity="0.4" stroke-width="1"/>\n'
		f'\t<line x1="{pad_x}" y1="{y1:.1f}" x2="{size - pad_x}" y2="{y1:.1f}" stroke="#646C78" stroke-opacity="0.4" stroke-width="1"/>\n'
		f'\t<path d="{path_d}" fill="none" stroke="{accent}" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round"/>\n'
		f'\t<circle cx="{sx:.2f}" cy="{sy:.2f}" r="2.8" fill="#F5F8FF"/>\n'
		f'\t<circle cx="{ex:.2f}" cy="{ey:.2f}" r="2.8" fill="#F5F8FF"/>\n'
		f'</svg>\n'
	)
	os.makedirs(os.path.dirname(filepath), exist_ok=True)
	with open(filepath, "w", encoding="utf-8") as f:
		f.write(svg)


def generate_builtin_icons(target_dir=None):
	"""Generate PNG + SVG icons for all built-in presets and split In/Out handles."""
	out_dir = target_dir or _ICONS_DIR
	os.makedirs(out_dir, exist_ok=True)

	# 1. Main Ease Presets (cyan accent).
	for pid, spec in presets.EASE_PRESETS.items():
		key = f"preset_{pid.lower()}"
		render_curve_png(os.path.join(out_dir, f"{key}.png"), spec["mode"], spec["p1"], spec["p2"], accent=(74, 184, 255))
		render_curve_svg(os.path.join(out_dir, f"{key}.svg"), spec["mode"], spec["p1"], spec["p2"], accent="#4AB8FF")

	# Custom placeholder icon (gold accent).
	render_curve_png(os.path.join(out_dir, "preset_custom.png"), "BEZIER", (0.28, -0.15), (0.72, 1.15), accent=(255, 196, 72))
	render_curve_svg(os.path.join(out_dir, "preset_custom.svg"), "BEZIER", (0.28, -0.15), (0.72, 1.15), accent="#FFC448")

	# 2. Split Ease In icons (paired with neutral linear Out, orange accent).
	for in_id, _, _ in presets.EASE_IN_META:
		mode, p1, p2 = presets.resolve_split_ease(in_id, "LINEAR")
		key = f"in_{in_id.lower()}"
		render_curve_png(os.path.join(out_dir, f"{key}.png"), mode, p1, p2, accent=(255, 152, 68))
		render_curve_svg(os.path.join(out_dir, f"{key}.svg"), mode, p1, p2, accent="#FF9844")

	# 3. Split Ease Out icons (paired with neutral linear In, mint-green accent).
	for out_id, _, _ in presets.EASE_OUT_META:
		mode, p1, p2 = presets.resolve_split_ease("LINEAR", out_id)
		key = f"out_{out_id.lower()}"
		render_curve_png(os.path.join(out_dir, f"{key}.png"), mode, p1, p2, accent=(82, 224, 162))
		render_curve_svg(os.path.join(out_dir, f"{key}.svg"), mode, p1, p2, accent="#52E0A2")


def _load_icon_into_collection(key, filepath):
	"""Load or reload a single PNG icon into Blender's preview collection."""
	global _PREVIEW_COLL
	if _PREVIEW_COLL is None or not os.path.isfile(filepath):
		return 0
	if key in _PREVIEW_COLL:
		return _PREVIEW_COLL[key].icon_id
	img = _PREVIEW_COLL.load(key, filepath, 'IMAGE')
	return img.icon_id


def register_icons():
	"""Initialize bpy.utils.previews and load all built-in and custom curve PNG icons."""
	global _PREVIEW_COLL
	import bpy.utils.previews

	if _PREVIEW_COLL is not None:
		unregister_icons()

	_PREVIEW_COLL = bpy.utils.previews.new()

	# Ensure built-in icons exist on disk (normally pre-bundled in the zip).
	if not os.path.isdir(_ICONS_DIR) or not os.listdir(_ICONS_DIR):
		generate_builtin_icons(_ICONS_DIR)

	for fname in sorted(os.listdir(_ICONS_DIR)):
		if fname.lower().endswith(".png"):
			key = os.path.splitext(fname)[0]
			_load_icon_into_collection(key, os.path.join(_ICONS_DIR, fname))

	# Load any user-saved custom preset icons.
	user_dir = presets.get_user_presets_dir()
	for pid, spec in presets.get_custom_presets().items():
		key = f"preset_{pid.lower()}"
		png_path = os.path.join(user_dir, f"{key}.png")
		if not os.path.isfile(png_path):
			render_curve_png(png_path, spec["mode"], tuple(spec["p1"]), tuple(spec["p2"]), accent=(210, 130, 255))
		_load_icon_into_collection(key, png_path)


def register_custom_preset_icon(preset_id, mode, p1, p2):
	"""Generate and load a fresh PNG + SVG icon for a newly saved user preset."""
	user_dir = presets.get_user_presets_dir()
	key = f"preset_{preset_id.lower()}"
	png_path = os.path.join(user_dir, f"{key}.png")
	svg_path = os.path.join(user_dir, f"{key}.svg")
	render_curve_png(png_path, mode, p1, p2, accent=(210, 130, 255))
	render_curve_svg(svg_path, mode, p1, p2, accent="#D282FF")
	if _PREVIEW_COLL is not None and key in _PREVIEW_COLL:
		# Force reload if overwriting an existing custom preset name.
		del _PREVIEW_COLL[key]
	return _load_icon_into_collection(key, png_path)


def get_icon_id(key):
	"""Return Blender preview icon_id for a curve key, or 0 if unavailable."""
	if _PREVIEW_COLL is None:
		return 0
	item = _PREVIEW_COLL.get(key)
	return item.icon_id if item is not None else 0


def unregister_icons():
	"""Release bpy.utils.previews resources cleanly on add-on unload."""
	global _PREVIEW_COLL
	if _PREVIEW_COLL is not None:
		import bpy.utils.previews
		bpy.utils.previews.remove(_PREVIEW_COLL)
		_PREVIEW_COLL = None
