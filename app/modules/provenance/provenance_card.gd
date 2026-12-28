extends Control
## Loop 63: « What is running », drawn. One row each for the app, the engine and the MCP servers: a mark (same as its
## commit, differs, unknown), what it is (source or export, its version), its commit and when it started. A thin band
## says when the app and the engine run different commits. Only what was measured at their start; « unknown » when not.

const AppProvenance := preload("res://modules/provenance/app_provenance.gd")

var data := {}          # GET /provenance: {engine, app, mcp: [...], app_and_engine_same_commit}
var local_app := {}     # the app's own measure, shown even when the engine has not answered
const ROW_H := 46.0
const BAND_H := 30.0


func set_data(d: Dictionary, app_measure: Dictionary) -> void:
	data = d
	local_app = app_measure
	custom_minimum_size.y = _height()
	accessibility_name = "What is running: " + "; ".join(_rows().map(func(r: Dictionary) -> String:
		return "%s, %s" % [r["name"], r["line"]]))
	tooltip_text = "Measured when each started, never read later from the disk. Same as commit: the files it loaded are exactly that commit's."
	queue_redraw()


func _rows() -> Array:
	var app: Variant = data.get("app") if data.get("app") is Dictionary else local_app
	var eng: Variant = data.get("engine")
	var mcp: Array = data.get("mcp", []) if data.get("mcp") is Array else []
	var alive := mcp.filter(func(m: Variant) -> bool: return m is Dictionary and m.get("alive") == true)
	var commits := {}
	for m in alive:
		commits[str(m.get("commit", "unknown")).substr(0, 7)] = true
	var mline := "no record yet (servers started before this version write none)" if alive.is_empty() else \
		"%d running with a record · %s" % [alive.size(), ", ".join(commits.keys())]
	var mstate := "unknown"
	if not alive.is_empty():
		mstate = "same as commit" if alive.all(func(m: Dictionary) -> bool: return str(m.get("verified")) in ["same as commit", "same as build"]) else "differs from commit"
	return [
		{"name": "App", "line": AppProvenance.short(app), "state": str(app.get("verified", "unknown")) if app is Dictionary else "unknown",
			"when": str(app.get("started_iso", "")) if app is Dictionary else ""},
		{"name": "Engine", "line": AppProvenance.short(eng), "state": str(eng.get("verified", "unknown")) if eng is Dictionary else "unknown",
			"when": str(eng.get("started_iso", "")) if eng is Dictionary else ""},
		{"name": "MCP servers", "line": mline, "state": mstate, "when": ""},
	]


func _band() -> String:
	var same: Variant = data.get("app_and_engine_same_commit")
	if same == false:
		return "The app and the engine run different commits: the engine keeps the code it started with. See docs/UPDATE.md."
	return ""


func _height() -> float:
	return 3 * ROW_H + (BAND_H + 8 if _band() != "" else 0.0) + 4


func _color(state: String) -> Color:
	if state in ["same as commit", "same as build"]:
		return AmTheme.col("MINT")
	if state in ["differs from commit", "differs from build"]:
		return AmTheme.col("WARN")
	return AmTheme.col("MUTED")


func _draw() -> void:
	var f := AmTheme.ui_font(600)
	var fm := AmTheme.ui_font(400)
	var y := 0.0
	var band := _band()
	if band != "":
		draw_rect(Rect2(0, 0, size.x, BAND_H), Color(AmTheme.col("WARN"), 0.14))
		draw_rect(Rect2(0, 0, 3, BAND_H), AmTheme.col("WARN"))
		draw_string(fm, Vector2(12, 20), band, HORIZONTAL_ALIGNMENT_LEFT, size.x - 20, 13, AmTheme.col("TEXT"))
		y += BAND_H + 8
	for r in _rows():
		var c := _color(str(r["state"]))
		draw_rect(Rect2(0, y, size.x, ROW_H - 6), Color(AmTheme.col("TEXT"), 0.04))
		# the mark: a full disc (same as commit), a ring with a dot (differs), a thin hollow ring (unknown)
		var centre := Vector2(18, y + (ROW_H - 6) / 2)
		match str(r["state"]):
			"same as commit", "same as build":
				draw_circle(centre, 6, c)
			"differs from commit", "differs from build":
				draw_arc(centre, 6, 0, TAU, 20, c, 2.0)
				draw_circle(centre, 2.5, c)
			_:
				draw_arc(centre, 6, 0, TAU, 20, c, 1.5)
		draw_string(f, Vector2(34, y + 17), str(r["name"]), HORIZONTAL_ALIGNMENT_LEFT, 120, 14, AmTheme.col("TEXT"))
		draw_string(fm, Vector2(34, y + 34), str(r["line"]), HORIZONTAL_ALIGNMENT_LEFT, size.x - 230, 12, AmTheme.col("MUTED"))
		if str(r["when"]) != "":
			draw_string(fm, Vector2(size.x - 190, y + 17), "since " + str(r["when"]).substr(0, 16).replace("T", " "),
				HORIZONTAL_ALIGNMENT_RIGHT, 180, 12, AmTheme.col("MUTED"))
		y += ROW_H
