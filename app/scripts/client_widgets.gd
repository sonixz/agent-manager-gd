extends RefCounted
## Loop 50: a client from outside (ChatGPT through OpenAI's tunnel), drawn. At the left a cloud (where ChatGPT runs), a
## tunnel's arch, and this computer: the dots on the path travel while the client called in the last seconds, and
## stay still otherwise. Then its name, its level as a chip with a glyph (◉: it reads; ▶: it drives) and
## its cap, then how many calls and when the last one came. A level is never said by its colour alone.
## Loaded with preload, not by a class name (see setup_probe.gd).


class Card extends Control:
	const H := 74.0
	var client: Dictionary
	var phase := 0.0
	var font: Font
	var bold: Font

	func _init(c: Dictionary) -> void:
		client = c
		font = AmTheme.ui_font(400)
		bold = AmTheme.ui_font(650)
		custom_minimum_size = Vector2(0, H)
		size_flags_horizontal = Control.SIZE_EXPAND_FILL
		tooltip_text = "%s · id %s · level %s%s" % [str(c.get("name", "")), str(c.get("id", "")), str(c.get("level", "")),
			(" · sessions at most « %s »" % str(c.get("cap", ""))) if str(c.get("level", "")) == "drive" else ""]
		set_process(live())

	func live() -> bool:
		return Time.get_unix_time_from_system() - float(client.get("last_call", 0)) < 8.0

	func _process(delta: float) -> void:
		phase = fmod(phase + delta * 0.8, 1.0)
		if not live():
			set_process(false)
		queue_redraw()

	static func ago(t: float) -> String:
		if t <= 0:
			return "never called yet"
		var s := Time.get_unix_time_from_system() - t
		if s < 60:
			return "last call just now"
		if s < 3600:
			return "last call %d min ago" % int(s / 60)
		if s < 86400:
			return "last call %d h ago" % int(s / 3600)
		return "last call %d days ago" % int(s / 86400)

	func _draw() -> void:
		var ink := AmTheme.col("TEXT")
		var muted := AmTheme.col("MUTED")
		var faint := AmTheme.col("FAINT")
		var drive := str(client.get("level", "")) == "drive"
		var accent: Color = AmTheme.col("WARM") if drive else AmTheme.col("MINT")
		var cy := H / 2.0
		# the cloud
		for c in [[Vector2(20, cy + 2), 9.0], [Vector2(31, cy - 4), 11.0], [Vector2(42, cy + 2), 9.0]]:
			draw_circle(c[0], c[1], AmTheme.col("PANEL_2"))
			draw_arc(c[0], c[1], 0, TAU, 24, muted, 1.2, true)
		draw_rect(Rect2(14, cy + 2, 34, 9), AmTheme.col("PANEL_2"))
		draw_line(Vector2(12, cy + 11), Vector2(50, cy + 11), muted, 1.2, true)
		# the tunnel's arch, and the path through it
		var a0 := Vector2(62, cy + 12)
		var a1 := Vector2(112, cy + 12)
		draw_arc(Vector2(87, cy + 12), 25, PI, TAU, 28, faint, 3.0, true)
		draw_line(a0, a1, faint, 1.0, true)
		var moving := live()
		for i in 5:
			var f := (float(i) / 5.0 + (phase if moving else 0.0))
			f = fmod(f, 1.0)
			var p := Vector2(lerpf(52.0, 124.0, f), cy + 6)
			draw_circle(p, 2.6 if moving else 2.0, accent if moving else faint)
		# this computer: a small screen on its foot
		var sx := 128.0
		draw_rect(Rect2(sx, cy - 10, 26, 18), AmTheme.col("PANEL_2"))
		draw_rect(Rect2(sx, cy - 10, 26, 18), muted, false, 1.2)
		draw_line(Vector2(sx + 13, cy + 8), Vector2(sx + 13, cy + 13), muted, 1.2)
		draw_line(Vector2(sx + 6, cy + 13), Vector2(sx + 20, cy + 13), muted, 1.2)
		# the name, the level chip, the cap, the calls
		var x := 172.0
		draw_string(bold, Vector2(x, cy - 8), str(client.get("name", "")), HORIZONTAL_ALIGNMENT_LEFT, -1, 15, ink)
		var chip := ("◉ reads" if not drive else "▶ drives") + ("" if not drive else " · at most " + str(client.get("cap", "")))
		var cw := font.get_string_size(chip, HORIZONTAL_ALIGNMENT_LEFT, -1, 12).x + 16
		draw_style_box(AmTheme.box(Color(accent, 0.18), 9, accent, 1, 0), Rect2(x, cy + 2, cw, 20))
		draw_string(font, Vector2(x + 8, cy + 16), chip, HORIZONTAL_ALIGNMENT_LEFT, -1, 12, ink)
		var n := int(client.get("calls", 0))
		var words := "%d call%s · %s" % [n, "" if n == 1 else "s", ago(float(client.get("last_call", 0)))]
		if drive:
			var r := (client.get("repos", []) as Array).size()
			words += " · %d repositor%s" % [r, "y" if r == 1 else "ies"]
		draw_string(font, Vector2(x + cw + 12, cy + 16), words, HORIZONTAL_ALIGNMENT_LEFT, -1, 12, muted)
