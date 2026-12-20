extends RefCounted
## Tunnels (Loop 59): the service of the tunnels panel. It asks the engine (GET /tunnels, POST /tunnels/policy,
## POST /tunnels/<name>/<start|stop|restart>), which reads MCP Tunnel Manager through its own command line; and it
## works out, here where headless checks reach it, what each tunnel says in words and colour. Nothing here knows a
## path or a version: the engine finds the manager. A key is never shown, only where it lives (keyring, env, file).
##
## Standalone on purpose (owner, 2026-12-20): the panel needs only an object with
## `call_api(method, path, body) -> Dictionary` (Agent Manager's EngineClient), so it can be lifted later; today it is
## part of Agent Manager only. Loaded with preload, not by a class name.

var api   # an object with call_api(method: String, path: String, body: Variant = null) -> Dictionary
var last: Dictionary = {}


func _init(engine_like) -> void:
	api = engine_like


func load(fresh := false) -> Dictionary:
	last = await api.call_api("GET", "/tunnels" + ("?fresh=1" if fresh else ""))
	return last


func allow(name: String, on: bool) -> Dictionary:
	var names: Array = (last.get("policy", {}) as Dictionary).get("allowed", []).duplicate()
	if on and not names.has(name):
		names.append(name)
	if not on:
		names.erase(name)
	return await api.call_api("POST", "/tunnels/policy", {"allowed": names})


func choose_program(path: String) -> Dictionary:
	return await api.call_api("POST", "/tunnels/policy", {"cli": path})


func act(name: String, action: String, typed: String) -> Dictionary:
	return await api.call_api("POST", "/tunnels/%s/%s" % [name.uri_encode(), action], {"confirm": typed})


## Health in one word and its colour role (AmTheme), from the manager's verdict.
static func health(t: Dictionary) -> Array:
	var v := str(t.get("verdict", ""))
	if v == "healthy" or (t.get("live") == true and t.get("ready") == true):
		return ["healthy", "MINT"]
	if v in ["stopped", ""] and not t.get("live", false) and int(t.get("instances", 0)) == 0:
		return ["stopped", "FAINT"]
	if v in ["needs_action", "mcp_down", "degraded", "starting"]:
		return [v.replace("_", " "), "WARN"]
	return [v.replace("_", " ") if v != "" else "unknown", "ERROR"]


## Who runs it, in words: managed here, watched, adopted (read-only), or not registered.
static func kind_words(t: Dictionary) -> String:
	if t.get("managed", false):
		return "managed by MCP Tunnel Manager"
	var k := str(t.get("kind", ""))
	return {"watched": "watched (read-only)", "adopted": "adopted (read-only)"}.get(k, k if k != "" else "registered")


static func key_words(kind: String) -> String:
	return {"keyring": "key in the keyring", "ask": "key asked at start", "env": "key from a variable",
		"file": "key from a file"}.get(kind, "no key source")


## Why the buttons are what they are: the first reason found, said plainly.
static func why_not(t: Dictionary) -> String:
	if not t.get("managed", false):
		return "Read-only here: MCP Tunnel Manager watches or adopted it, it does not manage it."
	if not t.get("allowed", false):
		return "Tick « may be started and stopped here » to drive it from Agent Manager."
	if (t.get("actions", []) as Array).is_empty():
		return "Nothing to do now."
	return ""


static func summary(s: Dictionary) -> String:
	var ts: Array = s.get("tunnels", [])
	var up := ts.filter(func(t: Dictionary) -> bool: return health(t)[0] == "healthy").size()
	var ext: Array = s.get("external", [])
	return "%d tunnel%s registered, %d healthy%s" % [ts.size(), "" if ts.size() == 1 else "s", up,
		(", %d other running here (not registered)" % ext.size()) if ext.size() > 0 else ""]
