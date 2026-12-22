extends RefCounted
## Session Explorer (Loops 60–62): what the dense left panel shows, worked out here where the headless cases reach it
## (tools_setup_check.gd); the drawing is in explorer_panel.gd. Pure functions of the sessions the engine already
## gives (GET /sessions, GET /history): nothing new is asked of the engine, nothing is written there.
##
## Owner, 2026-12-22: « Session Explorer: panneau gauche Godot dense, groupes repo rétractables, standard/compact/
## ultra-compact, redimensionnable … organisation: recherche, filtres, tri, favoris, archives séparées, persistance non
## destructive; supervision: activité, modèle, progression loop et état MCP uniquement si données disponibles, inconnus
## explicites, alertes non intrusives. »
## Loaded with preload, not by a class name.

const DENSITIES := ["standard", "compact", "ultra"]
const ROW_H := {"standard": 40.0, "compact": 24.0, "ultra": 18.0}   # design: Fable 5.2's spec, 2026-12-22
const GROUP_H := {"standard": 26.0, "compact": 26.0, "ultra": 22.0}
const SORTS := {"attention": "Needs you first", "recent": "Most recent", "name": "Name", "state": "State"}
const FILTERS := {"all": "All", "attention": "Needs you", "working": "Working", "favorites": "★ Favourites", "ended": "Ended"}
const ATTENTION := ["approval", "waiting", "awaiting_trust"]
const BUSY := ["working", "starting", "wrapping"]
const ENDED := ["exited", "missing", "done"]
const NO_REPO := "Other folders"
const UNKNOWN := "—"
const STATE_RANK := {"approval": 0, "awaiting_trust": 0, "waiting": 1, "missing": 2, "working": 3, "wrapping": 3,
	"starting": 4, "done": 5, "idle": 6, "exited": 7}

const DEFAULT_PREFS := {"density": "compact", "sort": "attention", "filter": "all", "query": "", "tool": "",
	"folded": {}, "favorites": {}, "archives_open": false, "width": 312, "still": false}


## Prefs as saved, made whole and safe: an unknown value falls back to its default (never an error, never a loss).
static func clean_prefs(p: Variant) -> Dictionary:
	var out := DEFAULT_PREFS.duplicate(true)
	if not p is Dictionary:
		return out
	for k in DEFAULT_PREFS:
		if (p as Dictionary).has(k) and typeof(p[k]) == typeof(DEFAULT_PREFS[k]):
			out[k] = p[k]
	if not out["density"] in DENSITIES:
		out["density"] = "compact"
	if not SORTS.has(out["sort"]):
		out["sort"] = "attention"
	if not FILTERS.has(out["filter"]):
		out["filter"] = "all"
	out["width"] = clampi(int(out["width"]), 220, 560)
	return out


## The group a session goes in: its connected repository, else the last folder of its path, else « Other folders ».
static func repo_of(s: Dictionary) -> String:
	var r := str(s.get("repo_name", "")).strip_edges()
	if r != "":
		return r
	var cwd := str(s.get("cwd", "")).rstrip("/")
	if cwd == "" or cwd == "/work":
		return NO_REPO if cwd == "" else "Cloud sandbox"
	var base := cwd.get_file()
	# a worktree's folder (…-worktrees/<repo>-<branch>) is grouped under its repository
	var parent := cwd.get_base_dir().get_file()
	if parent.ends_with("-worktrees"):
		return parent.trim_suffix("-worktrees")
	return base if base != "" else NO_REPO


static func activity(s: Dictionary) -> String:
	return str(s.get("activity", s.get("state", "")))


static func needs_you(s: Dictionary) -> bool:
	return activity(s) in ATTENTION


## A loop's number, only when the session says it (its name or its last words): « Loop 57 », « loop-060 »…
## Otherwise "" — the panel then says it does not know, it never guesses.
static func loop_of(s: Dictionary) -> String:
	var re := RegEx.new()
	re.compile("(?i)\\bloops?[ _-]?0*(\\d{1,4}[a-z]?)(?:\\s*[–-]\\s*0*(\\d{1,4}))?")
	for text in [str(s.get("name", "")), str(s.get("message", ""))]:
		var m := re.search(text)
		if m:
			return m.get_string(1) + (("–" + m.get_string(2)) if m.get_string(2) != "" else "")
	return ""


## What the panel may say about a session, each value known or explicitly unknown (never invented).
static func supervise(s: Dictionary) -> Dictionary:
	var model := str(s.get("model", "")).strip_edges()
	var mcps: Array = s.get("mcps", []) if s.get("mcps") is Array else []
	var plain := str(s.get("tool", "")) in ["shell", "terminal"]
	var mcp := ""
	if plain:
		mcp = "no MCP (a terminal)"
	elif mcps.is_empty():
		mcp = "no MCP server given"
	else:
		mcp = "%d MCP (%s) · health not reported" % [mcps.size(), ", ".join(PackedStringArray(mcps.map(func(m) -> String: return str(m.get("name", m)) if m is Dictionary else str(m))))]
	var loop := loop_of(s)
	return {"activity": activity(s), "model": model if model != "" else ("not an agent" if plain else UNKNOWN),
		"model_known": model != "", "loop": loop if loop != "" else UNKNOWN, "loop_known": loop != "",
		"mcp": mcp, "brain": bool(s.get("brain", false)), "remote": bool(s.get("remote_control", false))}


## Non-intrusive alerts: a word and a colour role per session that needs a look; nothing pops up, nothing sounds.
static func alert(s: Dictionary, now: float) -> Array:
	var a := activity(s)
	if a in ["approval", "awaiting_trust"]:
		return ["waits for your OK", "WARM"]
	if a == "waiting":
		return ["asks you something", "WARN"]
	if a == "missing":
		return ["gone: Resume brings it back", "ERROR"]
	if a == "working" and now - float(s.get("since", now)) > 3600.0:
		return ["working for over an hour", "INFO"]
	return []


static func matches(s: Dictionary, words: PackedStringArray) -> bool:
	if words.is_empty():
		return true
	var hay := " ".join(PackedStringArray([s.get("name", ""), repo_of(s), s.get("branch", ""), s.get("tool", ""),
		s.get("tool_label", ""), s.get("model", ""), s.get("message", ""), activity(s), loop_of(s)])).to_lower()
	for w in words:
		if not hay.contains(w):
			return false
	return true


static func keep(s: Dictionary, p: Dictionary) -> bool:
	var a := activity(s)
	match str(p["filter"]):
		"attention": if not (a in ATTENTION or a == "missing"): return false
		"working": if not a in BUSY: return false
		"favorites": if not (p["favorites"] as Dictionary).has(str(s.get("id", ""))): return false
		"ended": if not a in ENDED: return false
	if str(p["tool"]) != "" and str(s.get("tool", "")) != str(p["tool"]):
		return false
	return true


static func _key(s: Dictionary, p: Dictionary) -> Array:
	var fav := 0 if (p["favorites"] as Dictionary).has(str(s.get("id", ""))) else 1
	var name := str(s.get("name", "")).to_lower()
	match str(p["sort"]):
		"recent": return [fav, -float(s.get("since", 0)), name]
		"name": return [fav, name, 0]
		"state": return [fav, int(STATE_RANK.get(activity(s), 9)), name]
	return [fav, 0 if needs_you(s) else (1 if activity(s) == "missing" else 2), -float(s.get("since", 0))]


static func _before(a: Array, b: Array) -> bool:
	for i in a.size():
		if a[i] != b[i]:
			return a[i] < b[i]
	return false


## The rows the panel draws, in order. Kinds: group, session, archives (the separate section), archived, empty.
## Each session row carries its group; a folded group keeps its counts but not its rows.
static func rows(sessions: Array, archived: Array, prefs: Dictionary, now: float) -> Array:
	var p := clean_prefs(prefs)
	var words := str(p["query"]).to_lower().split(" ", false)
	var groups := {}
	for s in sessions:
		if not s is Dictionary or activity(s) == "archived":
			continue
		if not (matches(s, words) and keep(s, p)):
			continue
		var g := repo_of(s)
		if not groups.has(g):
			groups[g] = []
		groups[g].append(s)
	var names := groups.keys()
	var gkey := func(g: String) -> Array:
		var list: Array = groups[g]
		var att := list.filter(func(x): return needs_you(x)).size()
		var last := 0.0
		for x in list:
			last = maxf(last, float(x.get("since", 0)))
		return [0 if att > 0 else 1, 1 if g == NO_REPO else 0, -last if p["sort"] != "name" else 0.0, g.to_lower()]
	names.sort_custom(func(a, b) -> bool: return _before(gkey.call(a), gkey.call(b)))
	var out: Array = []
	for g in names:
		var list: Array = groups[g]
		list.sort_custom(func(a, b) -> bool: return _before(_key(a, p), _key(b, p)))
		var folded := bool((p["folded"] as Dictionary).get(g, false))
		var att := list.filter(func(x): return needs_you(x)).size()
		var alerts := list.filter(func(x): return not alert(x, now).is_empty()).size()
		out.append({"kind": "group", "key": "g:" + g, "group": g, "count": list.size(), "attention": att,
			"alerts": alerts, "working": list.filter(func(x): return activity(x) in BUSY).size(), "folded": folded})
		if folded:
			continue
		for s in list:
			out.append({"kind": "session", "key": "s:" + str(s.get("id", "")), "group": g, "s": s,
				"favorite": (p["favorites"] as Dictionary).has(str(s.get("id", ""))), "alert": alert(s, now),
				"sup": supervise(s)})
	if out.is_empty():
		out.append({"kind": "empty", "key": "empty", "text": ("No session matches « %s »" % p["query"]) if str(p["query"]) != ""
			else ("No session in « %s »" % FILTERS[p["filter"]]) if p["filter"] != "all" else "No session yet"})
	var arch := archived.filter(func(x): return x is Dictionary and matches(x, words))
	out.append({"kind": "archives", "key": "archives", "count": arch.size(), "open": bool(p["archives_open"])})
	if bool(p["archives_open"]):
		for x in arch.slice(0, 200):
			out.append({"kind": "archived", "key": "a:" + str(x.get("id", "")), "s": x, "group": repo_of(x)})
	return out


## Where each row sits (y and height), for drawing only what shows and for hit tests: 50 or 500 rows cost the same.
static func layout(rs: Array, density: String) -> Array:
	var y := 0.0
	var out: Array = []
	for r in rs:
		var h: float = GROUP_H[density] if r["kind"] in ["group", "archives"] else (ROW_H[density] if r["kind"] in ["session", "archived"] else 34.0)
		out.append([y, h])
		y += h
	return out


static func counts(sessions: Array) -> Dictionary:
	var c := {"all": 0, "attention": 0, "working": 0, "ended": 0}
	for s in sessions:
		if not s is Dictionary or activity(s) == "archived":
			continue
		c["all"] += 1
		var a := activity(s)
		if a in ATTENTION or a == "missing":
			c["attention"] += 1
		if a in BUSY:
			c["working"] += 1
		if a in ENDED:
			c["ended"] += 1
	return c


## « 12 of 50 »: how many a search or a filter shows, of all the live ones ("" when nothing narrows the list).
static func result_line(rs: Array, sessions: Array, p: Dictionary) -> String:
	if str(p.get("query", "")) == "" and str(p.get("filter", "all")) == "all" and str(p.get("tool", "")) == "":
		return ""
	var shown := 0
	for r in rs:
		if r["kind"] == "group":
			shown += int(r["count"])
	return "%d of %d · Esc clears" % [shown, int(counts(sessions)["all"])]


## The state also as a shape, never by colour alone: filled (working), diamond (your OK), triangle (asks you),
## half ring (starting, summary), check (done), ring (ready), dash (ended), cross (gone).
static func shape_of(a: String) -> String:
	return {"working": "dot", "approval": "diamond", "awaiting_trust": "diamond", "waiting": "triangle", "starting": "half",
		"wrapping": "half", "done": "check", "idle": "ring", "exited": "dash", "missing": "cross", "archived": "ring"}.get(a, "ring")


## Fifty (or n) sessions that look real and are not: for the headless cases, the captures and the prototype.
static func synthetic(n: int, now: float) -> Array:
	var repos := ["acme-store", "orbit-api", "pixel-forge", "notes-brain", "", "docs-site", "ledger-core"]
	var acts := ["working", "idle", "done", "approval", "working", "waiting", "exited", "idle", "starting", "missing", "awaiting_trust", "wrapping"]
	var tools := ["claude", "claude", "codex", "shell", "claude", "terminal"]
	var models := ["claude-opus-5-5", "", "claude-sonnet-5-5", "gpt-5.3-codex", "", "claude-fable-5-2"]
	var words := ["Checkout flow", "Flaky tests", "Docs refresh", "Rate limiter", "Loop 60 explorer", "Release notes",
		"Migrate db", "Loop 61 search", "Sparks", "Auth tokens", "Perf budget", "Loop 62 alerts", "Onboarding", "Billing"]
	var out: Array = []
	for i in n:
		var repo: String = repos[i % repos.size()]
		var tool: String = tools[(i * 7) % tools.size()]
		out.append({"id": "syn%03d" % i, "name": "%s %d" % [words[i % words.size()], i / words.size() + 1] if i >= words.size() else words[i],
			"tool": tool, "activity": acts[(i * 5) % acts.size()], "state": "running", "since": now - 60.0 * ((i * 37) % 400),
			"repo_name": repo, "cwd": "/home/me/code/" + (repo if repo != "" else "scratch-%d" % (i % 3)),
			"branch": "main" if i % 3 == 0 else "am/feature-%d" % i, "model": "" if tool in ["shell", "terminal"] else models[i % models.size()],
			"mcps": [] if i % 4 else [{"name": "loop0"}, {"name": "second-brain"}], "brain": i % 2 == 0,
			"message": "Loop %d: tests green" % (55 + i % 8) if i % 5 == 0 else ""})
	return out
