extends VBoxContainer
## Session Explorer (Loops 60–62): the dense left panel. A search field, filter chips with their counts, a sort and
## three densities above one drawn list: repository groups that fold, sessions in rows (only the rows on screen are
## drawn, so fifty or five hundred cost the same), the archives apart at the bottom. What each row says comes from
## explorer_model.gd; this file draws and listens.
##
## Standalone: it needs the sessions (set_data), and gives back what the owner did through signals; Agent Manager
## (main.gd) selects, opens menus and saves the preferences in its own settings file (never in the engine).

signal picked(id: String)
signal menu(id: String, at: Vector2)
signal restore(id: String)
signal prefs_changed(prefs: Dictionary)

const Model := preload("res://modules/explorer/explorer_model.gd")
const TOOL_BADGE := {"claude": ["✻", Color("d97757")], "codex": ["◎", Color("10a37f")], "shell": ["❯", Color("8b98a8")],
	"terminal": ["▣", Color("e0b354")]}   # the same glyphs and colours as the session cards (session_card.gd)

var prefs: Dictionary = Model.clean_prefs({})
var sessions: Array = []
var archived: Array = []
var selected := ""
var now_fn: Callable = func() -> float: return Time.get_unix_time_from_system()

var search: LineEdit
var chips: HFlowContainer
var sort_btn: OptionButton
var dens_btns := {}
var scroll: ScrollContainer
var canvas: ListCanvas
var result: Label
var still_btn: Button


func _init() -> void:
	size_flags_vertical = SIZE_EXPAND_FILL
	size_flags_horizontal = SIZE_EXPAND_FILL
	add_theme_constant_override("separation", 6)
	search = LineEdit.new()
	search.placeholder_text = "Search sessions  ( / )"
	search.clear_button_enabled = true
	search.tooltip_text = "Every word must match: name, repository, branch, tool, model, loop, last words"
	search.text_changed.connect(func(t: String) -> void:
		prefs["query"] = t
		_changed(false))
	search.gui_input.connect(func(e: InputEvent) -> void:
		if e is InputEventKey and e.pressed and e.keycode == KEY_DOWN:
			canvas.grab_focus()
			canvas.move(1)
			search.accept_event()
		elif e is InputEventKey and e.pressed and e.keycode == KEY_ESCAPE:
			if search.text != "":
				search.text = ""
				prefs["query"] = ""
				_changed()
			canvas.grab_focus()
			search.accept_event())
	add_child(search)
	result = Label.new()
	result.add_theme_font_size_override("font_size", 11)
	result.add_theme_color_override("font_color", AmTheme.col("MUTED"))
	result.visible = false
	add_child(result)
	chips = HFlowContainer.new()
	chips.add_theme_constant_override("h_separation", 4)
	chips.add_theme_constant_override("v_separation", 4)
	add_child(chips)
	var bar := HBoxContainer.new()
	bar.add_theme_constant_override("separation", 4)
	add_child(bar)
	sort_btn = OptionButton.new()
	sort_btn.tooltip_text = "Order of the sessions in each repository (favourites first)"
	sort_btn.size_flags_horizontal = SIZE_EXPAND_FILL
	sort_btn.clip_text = true
	sort_btn.custom_minimum_size.x = 60
	sort_btn.add_theme_font_size_override("font_size", 12)
	for k in Model.SORTS:
		sort_btn.add_item(Model.SORTS[k])
		sort_btn.set_item_metadata(sort_btn.item_count - 1, k)
	sort_btn.item_selected.connect(func(i: int) -> void:
		prefs["sort"] = str(sort_btn.get_item_metadata(i))
		_changed())
	bar.add_child(sort_btn)
	for d in [["standard", "▤", "Standard: two lines, what it does and its last words"], ["compact", "≡", "Compact: one line per session"],
			["ultra", "☰", "Ultra-compact: the most sessions on screen"]]:
		var b := Button.new()
		b.text = d[1]
		b.toggle_mode = true
		b.tooltip_text = d[2]
		b.focus_mode = Control.FOCUS_ALL
		b.pressed.connect(func() -> void:
			prefs["density"] = d[0]
			_changed())
		bar.add_child(b)
		dens_btns[d[0]] = b
	still_btn = Button.new()
	still_btn.text = "◌"
	still_btn.toggle_mode = true
	still_btn.tooltip_text = "Still: no breathing dots, no fades (the states keep their shapes and words)"
	still_btn.pressed.connect(func() -> void:
		prefs["still"] = still_btn.button_pressed
		_changed())
	bar.add_child(still_btn)
	scroll = ScrollContainer.new()
	scroll.size_flags_vertical = SIZE_EXPAND_FILL
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	add_child(scroll)
	canvas = ListCanvas.new(self)
	scroll.add_child(canvas)
	scroll.get_v_scroll_bar().value_changed.connect(func(_v: float) -> void: canvas.queue_redraw())


func set_prefs(p: Variant) -> void:
	prefs = Model.clean_prefs(p)
	search.text = str(prefs["query"])
	_sync_controls()
	canvas.rebuild()


func set_data(live: Array, arch: Array, sel: String) -> void:
	sessions = live
	archived = arch
	selected = sel
	_render_chips()
	canvas.rebuild()


func _changed(save := true) -> void:
	_sync_controls()
	_render_chips()
	canvas.rebuild()
	if save:
		prefs_changed.emit(prefs.duplicate(true))
	else:
		prefs_changed.emit(prefs.duplicate(true))   # the query too: it comes back where it was (it filters, it deletes nothing)


func _sync_controls() -> void:
	for i in sort_btn.item_count:
		if sort_btn.get_item_metadata(i) == prefs["sort"]:
			sort_btn.select(i)
	for d in dens_btns:
		dens_btns[d].button_pressed = d == prefs["density"]
	still_btn.button_pressed = bool(prefs["still"])


func _render_chips() -> void:
	for c in chips.get_children():
		c.queue_free()
	var n := Model.counts(sessions)
	n["favorites"] = sessions.filter(func(s): return (prefs["favorites"] as Dictionary).has(str(s.get("id", "")))).size()
	for k in Model.FILTERS:
		var b := Button.new()
		b.toggle_mode = true
		b.button_pressed = prefs["filter"] == k
		b.text = ("%s %d" % [Model.FILTERS[k], n.get(k, 0)]) if k != "all" else "All %d" % n["all"]
		if k == "favorites":
			b.text = "★ %d" % n["favorites"]
		b.tooltip_text = {"all": "Every live session", "attention": "Waiting for your OK or an answer, or gone",
			"working": "Working, starting or writing a summary", "favorites": "Your starred sessions (F on a row)",
			"ended": "Done, ended or gone"}[k]
		b.add_theme_font_size_override("font_size", 11)
		if k == "attention" and n["attention"] > 0:
			b.add_theme_color_override("font_color", Color("b4521a") if AmTheme.is_light() else Color("ff9e64"))   # the app's « your OK » colour
		b.pressed.connect(func() -> void:
			prefs["filter"] = "all" if prefs["filter"] == k and k != "all" else k
			_changed())
		chips.add_child(b)


func toggle_fold(group: String) -> void:
	var f: Dictionary = prefs["folded"]
	if f.get(group, false):
		f.erase(group)
	else:
		f[group] = true
	_changed()


func toggle_favorite(id: String) -> void:
	var f: Dictionary = prefs["favorites"]
	if f.has(id):
		f.erase(id)
	else:
		f[id] = true
	_changed()


func toggle_archives() -> void:
	prefs["archives_open"] = not bool(prefs["archives_open"])
	_changed()


func cycle_density() -> void:
	prefs["density"] = Model.DENSITIES[(Model.DENSITIES.find(prefs["density"]) + 1) % Model.DENSITIES.size()]
	_changed()


func clear_search() -> void:
	search.text = ""
	prefs["query"] = ""
	_changed()


func focus_search() -> void:
	search.grab_focus()
	search.select_all()


## The list itself: drawn, not made of nodes. Keyboard: ↑ ↓ move, Home/End, PageUp/PageDown, Enter opens, Space or
## ← → fold a repository (← on a session goes to its repository), F stars, D changes the density, Menu key or
## Shift+F10 opens the session's menu, / goes to the search and Esc clears it. Ctrl+F stays the Focus view's key.
class ListCanvas extends Control:
	var panel
	var rs: Array = []
	var lay: Array = []
	var cursor := -1
	var hover := -1
	var phase := 0.0

	func _init(p) -> void:
		panel = p
		focus_mode = Control.FOCUS_ALL
		size_flags_horizontal = Control.SIZE_EXPAND_FILL
		mouse_filter = Control.MOUSE_FILTER_STOP
		clip_contents = true

	func density() -> String:
		return str(panel.prefs["density"])

	func rebuild() -> void:
		var keep_key: String = rs[cursor]["key"] if cursor >= 0 and cursor < rs.size() else ""
		rs = Model.rows(panel.sessions, panel.archived, panel.prefs, panel.now_fn.call())
		lay = Model.layout(rs, density())
		custom_minimum_size.y = (lay[-1][0] + lay[-1][1] + 8.0) if not lay.is_empty() else 0.0
		var line := Model.result_line(rs, panel.sessions, panel.prefs)
		panel.result.text = line
		panel.result.visible = line != ""
		cursor = -1
		for i in rs.size():
			if rs[i]["key"] == keep_key or (keep_key == "" and rs[i]["kind"] == "session" and str(rs[i]["s"].get("id", "")) == panel.selected):
				cursor = i
		queue_redraw()

	func _process(delta: float) -> void:
		phase = fmod(phase + delta, 2.0)
		if not bool(panel.prefs["still"]) and rs.any(func(r): return r["kind"] == "session" and Model.activity(r["s"]) in ["working", "approval", "awaiting_trust"]):
			queue_redraw()   # the working dots breathe, softly; nothing else moves

	func row_at(y: float) -> int:
		var lo := 0
		var hi := lay.size() - 1
		while lo <= hi:   # rows are in order: a binary search, the same for 50 or 500
			var mid := (lo + hi) / 2
			if y < lay[mid][0]:
				hi = mid - 1
			elif y >= lay[mid][0] + lay[mid][1]:
				lo = mid + 1
			else:
				return mid
		return -1

	func _gui_input(e: InputEvent) -> void:
		if e is InputEventMouseMotion:
			var h := row_at(e.position.y)
			if h != hover:
				hover = h
				queue_redraw()
		elif e is InputEventMouseButton and e.pressed:
			var i := row_at(e.position.y)
			if i < 0:
				return
			cursor = i
			grab_focus()
			if e.button_index == MOUSE_BUTTON_RIGHT and rs[i]["kind"] == "session":
				panel.menu.emit(str(rs[i]["s"]["id"]), get_global_mouse_position())
			elif e.button_index == MOUSE_BUTTON_LEFT:
				if rs[i]["kind"] == "session" and e.position.x > size.x - 26.0:
					panel.toggle_favorite(str(rs[i]["s"]["id"]))   # the star at the right end
				else:
					activate(i, e.double_click)
			accept_event()
			queue_redraw()
		elif e is InputEventKey and e.pressed:
			var k: int = e.keycode
			if k == KEY_DOWN: move(1)
			elif k == KEY_UP: move(-1)
			elif k == KEY_HOME: move(-100000)
			elif k == KEY_END: move(100000)
			elif k == KEY_PAGEDOWN: move(12)
			elif k == KEY_PAGEUP: move(-12)
			elif k in [KEY_ENTER, KEY_KP_ENTER]: activate(cursor, true)
			elif k == KEY_SPACE or ((k == KEY_LEFT or k == KEY_RIGHT) and cursor >= 0 and rs[cursor]["kind"] == "group"): activate(cursor, false)
			elif k == KEY_LEFT and cursor >= 0 and rs[cursor]["kind"] == "session": jump_to_group()
			elif k == KEY_F and not e.ctrl_pressed and cursor >= 0 and rs[cursor]["kind"] == "session": panel.toggle_favorite(str(rs[cursor]["s"]["id"]))
			elif k == KEY_SLASH: panel.focus_search()
			elif k == KEY_D: panel.cycle_density()
			elif k == KEY_ESCAPE and str(panel.prefs["query"]) != "": panel.clear_search()
			elif (k == KEY_MENU or (k == KEY_F10 and e.shift_pressed)) and cursor >= 0 and rs[cursor]["kind"] == "session":
				panel.menu.emit(str(rs[cursor]["s"]["id"]), global_position + Vector2(40, lay[cursor][0] + lay[cursor][1]))
			else:
				return
			accept_event()

	func move(d: int) -> void:
		if rs.is_empty():
			return
		cursor = clampi((cursor if cursor >= 0 else -1) + d, 0, rs.size() - 1)
		if rs[cursor]["kind"] == "empty":
			cursor = clampi(cursor + (1 if d > 0 else -1), 0, rs.size() - 1)
		var y: float = lay[cursor][0]
		var sb: ScrollContainer = panel.scroll
		if y < sb.scroll_vertical:
			sb.scroll_vertical = int(y)
		elif y + lay[cursor][1] > sb.scroll_vertical + sb.size.y:
			sb.scroll_vertical = int(y + lay[cursor][1] - sb.size.y)
		tooltip_text = _get_tooltip(Vector2(4, y + 1)).get_slice("\n", 0) + " · " + _get_tooltip(Vector2(4, y + 1)).get_slice("\n", 1)
		if "accessibility_name" in self:   # Godot's screen-reader name, where this build has it: the focused row in words
			set("accessibility_name", tooltip_text)
		queue_redraw()

	func jump_to_group() -> void:
		var g: String = rs[cursor]["group"]
		for i in range(cursor, -1, -1):
			if rs[i]["kind"] == "group" and rs[i]["group"] == g:
				cursor = i
				move(0)
				return

	func activate(i: int, open: bool) -> void:
		if i < 0 or i >= rs.size():
			return
		var r: Dictionary = rs[i]
		match r["kind"]:
			"group": panel.toggle_fold(str(r["group"]))
			"archives": panel.toggle_archives()
			"session": panel.picked.emit(str(r["s"]["id"]))
			"archived":
				if open:
					panel.restore.emit(str(r["s"]["id"]))

	## Words for a screen reader's tooltip and for the owner's pointer: every colour also said in words.
	func _get_tooltip(at: Vector2) -> String:
		var i := row_at(at.y)
		if i < 0:
			return ""
		var r: Dictionary = rs[i]
		match r["kind"]:
			"group":
				return "%s: %d session%s, %d need%s you, %d working · click or Space to %s" % [r["group"], r["count"], "" if r["count"] == 1 else "s",
					r["attention"], "s" if r["attention"] == 1 else "", r["working"], "unfold" if r["folded"] else "fold"]
			"archives":
				return "Closed sessions (History): nothing deleted; Enter on one restores it to the sidebar, not started"
			"archived":
				return "%s · archived · Enter or double click: Restore (not started)" % str(r["s"].get("name", ""))
			"session":
				var s: Dictionary = r["s"]
				var sup: Dictionary = r["sup"]
				var lines := PackedStringArray([str(s.get("name", "")),
					"State: " + _state_word(s),
					"Repository: %s · branch %s" % [r["group"], str(s.get("branch", "")) if str(s.get("branch", "")) != "" else Model.UNKNOWN],
					"Model: " + str(sup["model"]) + ("" if sup["model_known"] else " (not reported)"),
					"Loop: " + str(sup["loop"]) + ("" if sup["loop_known"] else " (not said by the session)"),
					"MCP: " + str(sup["mcp"])])
				if not (r["alert"] as Array).is_empty():
					lines.append("Look: " + str(r["alert"][0]))
				if str(s.get("message", "")) != "":
					lines.append("Last words: " + str(s["message"]).left(160))
				lines.append("Enter opens · F stars · Menu key: more")
				return "\n".join(lines)
		return ""

	static func _state_word(s: Dictionary) -> String:
		return {"working": "working", "approval": "waits for your OK", "awaiting_trust": "asks to trust its folder",
			"starting": "starting", "waiting": "asks you something", "done": "done", "idle": "ready", "exited": "ended",
			"missing": "gone", "wrapping": "writing its summary"}.get(Model.activity(s), Model.activity(s))

	static func state_col(a: String) -> Color:
		match a:
			"working": return AmTheme.col("INFO")
			"approval", "awaiting_trust": return Color("b4521a") if AmTheme.is_light() else Color("ff9e64")
			"waiting": return AmTheme.col("WARN")
			"done": return AmTheme.col("FOREST_LIGHT") if AmTheme.is_light() else AmTheme.col("MINT")
			"exited": return AmTheme.col("WARM").darkened(0.2)
			"missing": return AmTheme.col("ERROR")
			"wrapping": return AmTheme.col("WARM")
		return AmTheme.col("FAINT")

	func _draw() -> void:
		var sb: ScrollContainer = panel.scroll
		var top := float(sb.scroll_vertical) - 40.0
		var bottom := top + sb.size.y + 80.0
		var f := AmTheme.ui_font(400)
		var b := AmTheme.ui_font(650)
		var d := density()
		var w := size.x
		var i0 := maxi(row_at(maxf(top, 0.0)), 0)
		for i in range(i0, rs.size()):
			var y: float = lay[i][0]
			if y > bottom:
				break
			var h: float = lay[i][1]
			var r: Dictionary = rs[i]
			var rect := Rect2(0, y, w, h)
			match r["kind"]:
				"group", "archives": _draw_group(r, rect, f, b, d, i)
				"session", "archived": _draw_session(r, rect, f, b, d, i)
				"empty": draw_string(f, Vector2(10, y + 22), str(r["text"]), HORIZONTAL_ALIGNMENT_LEFT, w - 20, 12, AmTheme.col("FAINT"))
			if i == cursor and has_focus():   # the keyboard's place: a ring, not only a colour
				draw_style_box(AmTheme.box(Color(0, 0, 0, 0), 6, AmTheme.col("MINT_SOFT"), 2, 0), rect.grow(-1))

	## Text that fits its width, cut with « … » (the whole of it is in the tooltip).
	static func fit(text: String, font: Font, px: int, width: float) -> String:
		if width <= 8.0 or text == "":
			return ""
		if font.get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1, px).x <= width:
			return text
		var lo := 0
		var hi := text.length()
		while lo < hi:   # the longest start that fits with its « … »
			var mid := (lo + hi + 1) / 2
			if font.get_string_size(text.left(mid) + "…", HORIZONTAL_ALIGNMENT_LEFT, -1, px).x <= width:
				lo = mid
			else:
				hi = mid - 1
		return text.left(lo).strip_edges() + "…"

	## A state's mark: its colour and its shape, so it is read without the colour too.
	func _mark(c: Vector2, rad: float, shape: String, col: Color) -> void:
		match shape:
			"dot": draw_circle(c, rad, col)
			"diamond": draw_colored_polygon(PackedVector2Array([c + Vector2(0, -rad - 1), c + Vector2(rad + 1, 0), c + Vector2(0, rad + 1), c + Vector2(-rad - 1, 0)]), col)
			"triangle": draw_colored_polygon(PackedVector2Array([c + Vector2(0, -rad - 1), c + Vector2(rad + 1, rad), c + Vector2(-rad - 1, rad)]), col)
			"half":
				draw_arc(c, rad - 0.5, 0, TAU, 20, Color(col, 0.45), 1.5)
				draw_arc(c, rad - 0.5, -PI / 2, PI / 2, 12, col, 2.0)
			"check": draw_polyline(PackedVector2Array([c + Vector2(-rad, 0), c + Vector2(-rad * 0.3, rad * 0.8), c + Vector2(rad, -rad * 0.8)]), col, 2.0)
			"dash": draw_line(c - Vector2(rad, 0), c + Vector2(rad, 0), col, 2.0)
			"cross":
				draw_line(c + Vector2(-rad, -rad), c + Vector2(rad, rad), col, 2.0)
				draw_line(c + Vector2(-rad, rad), c + Vector2(rad, -rad), col, 2.0)
			_: draw_arc(c, rad - 0.5, 0, TAU, 20, col, 1.5)

	func _draw_group(r: Dictionary, rect: Rect2, f: Font, b: Font, d: String, i: int) -> void:
		var y := rect.position.y
		var hcol := AmTheme.col("FOREST_LIGHT") if AmTheme.is_light() else AmTheme.col("MINT")
		if i == hover:
			draw_rect(rect, Color(AmTheme.col("PANEL_2"), 0.6))
		var size_px := 11 if d == "ultra" else 12
		var base := y + rect.size.y * 0.5 + size_px * 0.38
		if r["kind"] == "archives":
			draw_line(Vector2(6, y + 1), Vector2(rect.size.x - 6, y + 1), AmTheme.col("BORDER"), 1.0)
			draw_string(b, Vector2(8, base), "%s  ARCHIVES  %d" % ["▾" if r["open"] else "▸", r["count"]], HORIZONTAL_ALIGNMENT_LEFT, rect.size.x - 16, size_px, AmTheme.col("MUTED"))
			draw_string(f, Vector2(8, base), "closed, nothing deleted", HORIZONTAL_ALIGNMENT_RIGHT, rect.size.x - 16, 10, AmTheme.col("FAINT"))
			return
		var label := "%s  %s" % ["▸" if r["folded"] else "▾", str(r["group"]).to_upper()]
		draw_string(b, Vector2(8, base), fit(label, b, size_px, rect.size.x - 110), HORIZONTAL_ALIGNMENT_LEFT, -1, size_px, hcol)
		# right side: count, then a soft badge when some need you, a thin bar of how many work
		var x := rect.size.x - 10.0
		var cnt := str(r["count"])
		var cw := f.get_string_size(cnt, HORIZONTAL_ALIGNMENT_LEFT, -1, size_px).x
		draw_string(f, Vector2(x - cw, base), cnt, HORIZONTAL_ALIGNMENT_LEFT, -1, size_px, AmTheme.col("MUTED"))
		x -= cw + 8.0
		if int(r["attention"]) > 0:
			var t := "%d need%s you" % [r["attention"], "s" if r["attention"] == 1 else ""] if d == "standard" else "%d!" % r["attention"]
			var tw := f.get_string_size(t, HORIZONTAL_ALIGNMENT_LEFT, -1, 10).x + 10.0
			var bx := Rect2(x - tw, rect.position.y + rect.size.y * 0.5 - 8, tw, 16)
			var wc := Color("b4521a") if AmTheme.is_light() else Color("ff9e64")
			draw_style_box(AmTheme.box(Color(wc, 0.16), 8, Color(wc, 0.5), 1, 0), bx)
			draw_string(f, Vector2(bx.position.x + 5, bx.position.y + 12), t, HORIZONTAL_ALIGNMENT_LEFT, -1, 10, wc)
		if int(r["working"]) > 0 and int(r["count"]) > 0:
			var frac := float(r["working"]) / float(r["count"])
			draw_rect(Rect2(8, rect.end.y - 2, (rect.size.x - 16) * frac, 1.5), Color(AmTheme.col("INFO"), 0.55))

	func _draw_session(r: Dictionary, rect: Rect2, f: Font, b: Font, d: String, i: int) -> void:
		var s: Dictionary = r["s"]
		var y := rect.position.y
		var w := rect.size.x
		var arch: bool = r["kind"] == "archived"
		var sel: bool = not arch and str(s.get("id", "")) == panel.selected
		var a := "archived" if arch else Model.activity(s)
		var col := AmTheme.col("FAINT") if arch else state_col(a)
		var inner := rect.grow_individual(-4, -1, -4, -1)
		if sel:
			draw_style_box(AmTheme.box(AmTheme.col("PANEL_2"), 7, AmTheme.col("MINT"), 1, 0), inner)
		elif i == hover:
			draw_style_box(AmTheme.box(Color(AmTheme.col("PANEL_2"), 0.7), 7), inner)
		var alert: Array = r.get("alert", [])
		if not alert.is_empty():   # a quiet edge on the left: the alert is seen, it does not interrupt
			draw_rect(Rect2(inner.position.x, inner.position.y + 3, 2.5, inner.size.y - 6), AmTheme.col(str(alert[1])) if alert[1] != "WARM" else state_col("approval"))
		var tb: Array = TOOL_BADGE.get(str(s.get("tool", "")), ["•", AmTheme.col("MUTED")])
		var fs: int = {"standard": 13, "compact": 12, "ultra": 11}[d]
		var line1: float = y + ({"standard": 17.0, "compact": rect.size.y * 0.5 + 4.5, "ultra": rect.size.y * 0.5 + 4.0}[d])
		var x := 14.0
		# the state dot (breathing while it works or waits for you)
		var dot := Vector2(x + 3, line1 - fs * 0.36)
		var rad := 4.0 if d != "ultra" else 3.0
		if a in ["working", "approval", "awaiting_trust"] and not bool(panel.prefs["still"]):
			var k := 0.5 + 0.5 * sin(phase * PI)
			draw_circle(dot, rad + 2.5 * k, Color(col, 0.18 * k))
		_mark(dot, rad, Model.shape_of(a), col)
		x += 14.0
		draw_string(f, Vector2(x, line1), str(tb[0]), HORIZONTAL_ALIGNMENT_LEFT, -1, fs, tb[1] if not arch else AmTheme.col("FAINT"))
		x += 16.0
		var star_w := 22.0
		var right := ""
		if arch:
			right = "archived"
		elif d == "standard":
			right = SessionCard._ago(float(s.get("since", 0)))
		else:
			right = {"approval": "your OK", "awaiting_trust": "trust?", "waiting": "asks", "missing": "gone", "working": "", "idle": "", "done": "done", "exited": "ended", "starting": "…", "wrapping": "summary"}.get(a, "")
		if w < 260.0 and not arch:
			right = ""   # narrow: the state stays as its shape, the word is in the tooltip
		var rw := f.get_string_size(right, HORIZONTAL_ALIGNMENT_LEFT, -1, fs - 2).x if right != "" else 0.0
		var name_w := w - x - star_w - rw - 14.0
		draw_string(b if sel else f, Vector2(x, line1), fit(str(s.get("name", "")), b if sel else f, fs, name_w), HORIZONTAL_ALIGNMENT_LEFT, -1, fs, AmTheme.col("TEXT") if not arch else AmTheme.col("MUTED"), TextServer.JUSTIFICATION_NONE, TextServer.DIRECTION_AUTO, TextServer.ORIENTATION_HORIZONTAL)
		if right != "":
			draw_string(f, Vector2(w - star_w - rw - 6, line1), right, HORIZONTAL_ALIGNMENT_LEFT, -1, fs - 2, col if a in ["approval", "awaiting_trust", "waiting", "missing"] else AmTheme.col("FAINT"))
		if not arch:
			var fav: bool = r.get("favorite", false)
			if fav or i == hover or (i == cursor and has_focus()):
				draw_string(f, Vector2(w - star_w + 2, line1), "★" if fav else "☆", HORIZONTAL_ALIGNMENT_LEFT, -1, fs, AmTheme.col("WARM") if fav else AmTheme.col("FAINT"))
		if d != "standard":
			return
		# the second line: supervision, each value known or plainly unknown
		var sup: Dictionary = r.get("sup", Model.supervise(s))
		var bits := PackedStringArray()
		bits.append(str(sup["model"]).replace("claude-", "") if sup["model_known"] else "model —")
		if sup["loop_known"]:
			bits.append("loop " + str(sup["loop"]))
		var mcps: Array = s.get("mcps", []) if s.get("mcps") is Array else []
		if not mcps.is_empty():
			bits.append("⌁%d" % mcps.size())
		if str(s.get("branch", "")) != "" and str(s.get("branch")) != "main":
			bits.append("⎇ " + str(s["branch"]))
		var msg := str(alert[0]) if not alert.is_empty() else str(s.get("message", ""))
		if msg != "":
			bits.append(msg)
		draw_string(f, Vector2(44, y + 33), fit(" · ".join(bits), f, 11, w - 58), HORIZONTAL_ALIGNMENT_LEFT, -1, 11, AmTheme.col("MUTED") if alert.is_empty() else col)
