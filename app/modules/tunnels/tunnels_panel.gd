extends VBoxContainer
## Tunnels (Loop 59): the panel. One drawn card per tunnel MCP Tunnel Manager knows (health light, port, what it
## serves, who runs it, where its key lives — by kind only —, the reason when it is not healthy), the other
## tunnel-clients running here (shown, never adopted), the last actions. Start, stop and restart only for a tunnel the
## manager manages and the owner ticked here, the name typed back to confirm. Needs a service (tunnels_service.gd)
## and a confirm callable `ask(text, typed_name, done)`; nothing else from Agent Manager.

const Service := preload("res://modules/tunnels/tunnels_service.gd")

var svc
var toast: Callable    # toast(text)
var ask: Callable      # ask(text: String, name: String, done: Callable(typed: String))
var body: VBoxContainer


func _init(service, toast_fn: Callable, ask_fn: Callable) -> void:
	svc = service
	toast = toast_fn
	ask = ask_fn
	size_flags_horizontal = SIZE_EXPAND_FILL
	add_theme_constant_override("separation", 12)
	body = VBoxContainer.new()
	body.add_theme_constant_override("separation", 10)
	add_child(body)


func reload(fresh := false) -> void:
	var s: Dictionary = await svc.load(fresh)
	render(s)


func render(s: Dictionary) -> void:
	for c in body.get_children():
		c.queue_free()
	var head := HBoxContainer.new()
	var t := Label.new()
	t.text = "⇄ Tunnels"
	t.add_theme_font_size_override("font_size", 22)
	head.add_child(t)
	var sp := Control.new()
	sp.size_flags_horizontal = SIZE_EXPAND_FILL
	head.add_child(sp)
	var again := Button.new()
	again.text = "Look again"
	again.pressed.connect(func() -> void: reload(true))
	head.add_child(again)
	body.add_child(head)
	if s.has("error"):
		body.add_child(_words(str(s["error"]), "ERROR"))
		return
	var m: Dictionary = s.get("manager", {})
	if not m.get("found", false):
		body.add_child(Banner.new("MCP Tunnel Manager was not found", str(m.get("hint", "")), "WARN"))
		for r in m.get("refused", []):
			body.add_child(_words("%s (%s): %s" % [r.get("path", ""), r.get("how", ""), r.get("why", "")], "MUTED"))
		return
	body.add_child(_words("%s · read from MCP Tunnel Manager (%s); your tunnels keep running whatever happens here." % [
		Service.summary(s), m.get("how", "")], "MUTED"))
	for e in s.get("errors", []):
		body.add_child(_words("The manager said: " + str(e), "WARN"))
	for tn in s.get("tunnels", []):
		body.add_child(_card(tn))
	var ext: Array = s.get("external", [])
	if not ext.is_empty():
		body.add_child(_words("Running here, not registered in MCP Tunnel Manager (shown, never adopted from here):", "TEXT"))
		for e in ext:
			body.add_child(Card.new({"name": "pid %d" % int(e.get("pid", 0)), "tunnel": str(e.get("tunnel", "")),
				"kind": str(e.get("kind", "external")), "verdict": e.get("verdict", ""), "live": e.get("live"),
				"ready": e.get("ready"), "port": _port(str(e.get("health_url", ""))), "reason": str(e.get("reason", ""))}))
	var hist: Array = s.get("audit", [])
	if not hist.is_empty():
		body.add_child(_words("Last actions from here:", "TEXT"))
		for a in hist.slice(-5):
			var what := "you chose which tunnels may be driven here" if a.get("event", "") == "policy" else "%s %s" % [a.get("event", ""), a.get("tunnel", "")]
			body.add_child(_words("%s %s · %s%s" % [Time.get_datetime_string_from_unix_time(int(a.get("time", 0)), true).substr(11, 5),
				what, a.get("result", "done"),
				(" — " + str(a.get("why", ""))) if a.has("why") else ""], "MUTED"))


func _card(tn: Dictionary) -> Control:
	var box := VBoxContainer.new()
	box.add_child(Card.new(tn))
	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 8)
	if tn.get("managed", false):
		var tick := CheckBox.new()
		tick.text = "may be started and stopped here"
		tick.button_pressed = tn.get("allowed", false)
		tick.toggled.connect(func(on: bool) -> void:
			var r: Dictionary = await svc.allow(str(tn["name"]), on)
			if r.has("error"):
				toast.call(str(r["error"]))
			reload(true))
		row.add_child(tick)
	for act in ["start", "stop", "restart"]:
		if (tn.get("actions", []) as Array).has(act):
			var b := Button.new()
			b.text = act.capitalize() + "…"
			b.pressed.connect(_act.bind(str(tn["name"]), act))
			row.add_child(b)
	var why := Service.why_not(tn)
	if why != "":
		row.add_child(_words(why, "FAINT"))
	box.add_child(row)
	return box


func _act(name: String, action: String) -> void:
	ask.call("%s the tunnel « %s » through MCP Tunnel Manager? Type its name to confirm." % [action.capitalize(), name], name,
		func(typed: String) -> void:
			var r: Dictionary = await svc.act(name, action, typed)
			toast.call(str(r.get("error", "%s: %s %s" % [name, action, r.get("result", "")])))
			reload(true))


static func _port(url: String) -> String:
	var tail := url.rsplit(":", true, 1)
	return tail[1].split("/")[0] if tail.size() == 2 and tail[1].split("/")[0].is_valid_int() else ""


func _words(text: String, role: String) -> Label:
	var l := Label.new()
	l.text = text
	l.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	l.size_flags_horizontal = SIZE_EXPAND_FILL
	l.add_theme_color_override("font_color", AmTheme.col(role))
	return l


## A banner: a coloured edge, a title and a line.
class Banner extends Control:
	var title: String
	var line: String
	var role: String

	func _init(t: String, l: String, r: String) -> void:
		title = t
		line = l
		role = r
		custom_minimum_size.y = 64
		size_flags_horizontal = SIZE_EXPAND_FILL

	func _draw() -> void:
		draw_style_box(AmTheme.box(AmTheme.col("PANEL_2"), 10, AmTheme.col(role), 1, 0), Rect2(Vector2.ZERO, size))
		draw_rect(Rect2(0, 8, 4, size.y - 16), AmTheme.col(role))
		draw_string(AmTheme.ui_font(650), Vector2(18, 26), title, HORIZONTAL_ALIGNMENT_LEFT, size.x - 30, 15, AmTheme.col("TEXT"))
		draw_string(AmTheme.ui_font(400), Vector2(18, 48), line, HORIZONTAL_ALIGNMENT_LEFT, size.x - 30, 12, AmTheme.col("MUTED"))


## One tunnel, drawn: a health light with a soft halo, its name and port, what it serves, who runs it, its key's kind,
## and the reason when it is not healthy.
class Card extends Control:
	var t: Dictionary
	var phase := 0.0

	func _init(tunnel: Dictionary) -> void:
		t = tunnel
		custom_minimum_size.y = 92
		size_flags_horizontal = SIZE_EXPAND_FILL
		mouse_filter = Control.MOUSE_FILTER_IGNORE

	func _process(delta: float) -> void:
		phase = fmod(phase + delta, 2.4)
		if Service.health(t)[0] == "healthy":
			queue_redraw()

	func _draw() -> void:
		var hw: Array = Service.health(t)
		var col: Color = AmTheme.col(hw[1])
		var f := AmTheme.ui_font(400)
		var b := AmTheme.ui_font(650)
		draw_style_box(AmTheme.box(AmTheme.col("PANEL"), 12, AmTheme.col("BORDER"), 1, 0), Rect2(Vector2.ZERO, size))
		var c := Vector2(30, 30)
		if hw[0] == "healthy":
			var k := 0.5 + 0.5 * sin(phase / 2.4 * TAU)
			draw_circle(c, 13.0 + 3.0 * k, Color(col, 0.12 + 0.08 * k))
		draw_circle(c, 8.0, col)
		draw_string(b, Vector2(52, 28), str(t.get("name", "")), HORIZONTAL_ALIGNMENT_LEFT, size.x * 0.45, 16, AmTheme.col("TEXT"))
		var port := str(t.get("port", ""))
		var right := ("port %s" % port) if port != "" else "no health port"
		draw_string(f, Vector2(size.x - 220, 28), right, HORIZONTAL_ALIGNMENT_RIGHT, 200, 13, AmTheme.col("MUTED"))
		draw_string(b, Vector2(52, 50), hw[0], HORIZONTAL_ALIGNMENT_LEFT, 120, 12, col)
		var who := Service.kind_words(t)
		var key := Service.key_words(str(t.get("key", ""))) if t.has("key") else ""
		var ver := str(t.get("version", ""))
		var bits := PackedStringArray()
		for x in [who, key, str(t.get("tunnel", "")), ("tunnel-client " + ver) if ver != "" else ""]:
			if x != "":
				bits.append(x)
		var line := " · ".join(bits)
		draw_string(f, Vector2(172, 50), line, HORIZONTAL_ALIGNMENT_LEFT, size.x - 190, 12, AmTheme.col("MUTED"))
		var mcp := str(t.get("mcp", "")) if t.get("mcp") != null else ""
		var reason := str(t.get("reason", ""))
		var third := ("serves " + mcp) if mcp != "" else ""
		if reason != "" and hw[0] != "healthy":
			third = (third + " · " if third != "" else "") + reason
		if (t.get("missing", []) as Array).size() > 0:
			third += " · missing: " + ", ".join(PackedStringArray(t["missing"]))
		draw_string(f, Vector2(52, 74), third, HORIZONTAL_ALIGNMENT_LEFT, size.x - 70, 12, AmTheme.col("FAINT") if hw[0] == "healthy" else col)
