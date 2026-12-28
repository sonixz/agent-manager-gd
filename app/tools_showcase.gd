extends SceneTree
## The website screenshots (tools/showcase.sh): the real app on a private virtual display, with a fictional workspace
## (user « dev », projects in ~/code). Agent terminals replay recorded real screens (tools/showcase/bin/agent-replay).
## SHOW_STEP = measure | hero | … ; screenshots go to SHOW_OUT as webp.

const OnlineWidgetsRef := preload("res://scripts/online_widgets.gd")
const HostView := preload("res://scripts/host_view.gd")
const RepoView := preload("res://scripts/repo_view.gd")
const SandboxView := preload("res://scripts/sandbox_view.gd")
const McpViewRef := preload("res://scripts/mcp_view.gd")
var out := OS.get_environment("SHOW_OUT")
var report: Array[String] = []
var main: Control
var code := OS.get_environment("HOME").path_join("code")


func _initialize() -> void:
	_run.call_deferred()


func shot(name: String) -> void:
	for i in 3:
		await process_frame
	root.get_texture().get_image().save_webp(out.path_join(name + ".webp"), true, 0.86)
	report.append("capture " + name)


## A How-to step: the window at 1280×800, to public/assets/howto/<guide>/NN.webp.
## quality: lower for a guide whose pictures would take the website over its weight (tools/site.sh checks it).
func hshot(gid: String, n: int, quality := 0.88) -> void:
	for i in 3:
		await process_frame
	var dir := OS.get_environment("SHOW_HOWTO").path_join(gid)
	DirAccess.make_dir_recursive_absolute(dir)
	var img := root.get_texture().get_image()
	img.resize(1280, 800, Image.INTERPOLATE_LANCZOS)
	img.save_webp(dir.path_join("%02d.webp" % n), true, quality)
	report.append("howto %s %02d" % [gid, n])


func _sid(name: String) -> String:
	for x in main.sessions:
		if str(x["name"]) == name:
			return str(x["id"])
	return ""


## The gift card change in acme-store, for the Review view.
func _review_files() -> void:
	var repo := code.path_join("acme-store")
	_write(repo.path_join("src/checkout/giftcard.ts"), "export interface GiftCard { code: string; balance: number }\n\nexport function redeemGiftCard(total: number, card: GiftCard) {\n  const applied = Math.min(total, card.balance);\n  return { applied, remaining: total - applied, card: { ...card, balance: card.balance - applied } };\n}\n")
	_write(repo.path_join("tests/giftcard.test.ts"), "import { redeemGiftCard } from \"../src/checkout/giftcard\";\n\ntest(\"takes no more than the balance\", () => {\n  const r = redeemGiftCard(80, { code: \"GIFT-1234\", balance: 50 });\n  expect(r.applied).toBe(50);\n  expect(r.remaining).toBe(30);\n});\n")
	_write(repo.path_join("README.md"), "# Acme Store\nA small storefront: catalogue, cart and checkout.\n\nGift cards are redeemed at checkout, never for more than their balance.\n")


func _review_pick(part: String) -> void:
	for i in main.review_files.item_count:
		var t: String = main.review_files.get_item_text(i)
		if t.contains(part) and not (part == "giftcard.ts" and t.contains("test")):
			main.review_file = i
			main.review_files.select(i)
	main._render_review_file()


## The app run from a worktree shows that worktree's path in Connect other tools; a picture says the repository's
## usual path instead, as the app shows it when run from it (the other How-to pictures show that one).
func _plain_paths() -> void:
	var here := ProjectSettings.globalize_path("res://").trim_suffix("/").get_base_dir()
	var usual := here.get_base_dir().get_base_dir().path_join("agent-manager-gd") if here.contains("-worktrees/") else here
	if here == usual:
		return
	for n in main.find_children("*", "", true, false):
		if (n is Label or n is LineEdit or n is TextEdit) and str(n.text).contains(here):
			n.text = str(n.text).replace(here, usual)
		elif n is RichTextLabel and (n as RichTextLabel).text.contains(here):
			(n as RichTextLabel).text = (n as RichTextLabel).text.replace(here, usual)


func wait(s: float) -> void:
	await create_timer(s).timeout


## Hook events give each agent its live state, as Claude Code itself would report it.
func _state(sid: String, tool: String, ev: Dictionary) -> void:
	var data := OS.get_environment("AGMGD_HOME")
	var hook := ProjectSettings.globalize_path("res://").path_join("../engine/hook.py").simplify_path()
	var pf := FileAccess.open(data.path_join("payload.json"), FileAccess.WRITE)
	pf.store_string(JSON.stringify(ev))
	pf.close()
	OS.execute("bash", ["-c", "AGMGD_SESSION=%s AGMGD_HOME=%s python3 %s %s < %s" % [sid, data, hook, tool, data.path_join("payload.json")]])


const WORKING := {"hook_event_name": "UserPromptSubmit", "prompt": "x"}
const DONE := {"hook_event_name": "Stop"}
const NEEDS_OK := {"hook_event_name": "Notification", "message": "Claude needs your permission to use Bash"}
const CODEX_DONE := {"type": "agent-turn-complete", "last-assistant-message": "Updated README.md: cart, Quebec sales tax, shipping zones, free shipping from $75."}
const NEEDS_ANSWER := {"hook_event_name": "Notification", "message": "Claude is waiting for your input"}


## The fictional workspace: groups, sessions (name, tool, project, scene, state), shell sessions running real commands.
func _workspace() -> Dictionary:
	for g in ["Acme Store", "Orbit API", "Pixel Forge"]:
		await main.engine.call_api("POST", "/groups", {"name": g})
	var plan := [
		["Checkout flow", "claude", "acme-store", "Acme Store", "checkout-working", WORKING],
		["Flaky tests", "claude", "acme-store", "Acme Store", "flaky-ok", NEEDS_OK],
		["Docs refresh", "codex", "acme-store", "Acme Store", "docs-done", CODEX_DONE],
		["Rate limiter", "claude", "orbit-api", "Orbit API", "limiter-question", NEEDS_ANSWER],
		["Test runner", "shell", "orbit-api", "Orbit API", "", {}],
		["Sparks", "claude", "pixel-forge", "Pixel Forge", "sparks-done", DONE],
	]
	var made := {}
	var map := OS.get_environment("SHOWCASE_MAP")
	for p in plan:
		var r: Dictionary = await main.engine.call_api("POST", "/sessions", {"name": p[0], "tool": p[1], "cwd": code.path_join(p[2]), "group": p[3], "brain": p[1] != "shell", "document": p[0] in ["Checkout flow", "Sparks"]})
		var sid := str(r.get("id", ""))
		made[p[0]] = sid
		if p[4] != "":
			var f := FileAccess.open(map.path_join(sid), FileAccess.WRITE)
			f.store_string(p[4])
			f.close()
	await wait(2.0)
	for p in plan:
		if p[5]:
			_state(made[p[0]], p[1], p[5])
	await main.engine.call_api("POST", "/sessions/%s/send" % made["Test runner"], {"text": "clear; git log --oneline --decorate --color=always | head -5; python3 -m unittest -v 2>&1"})
	await wait(1.5)
	await main.refresh()
	return made


func _write(path: String, text: String) -> void:
	var f := FileAccess.open(path, FileAccess.WRITE)
	f.store_string(text)
	f.close()


func _map(sid: String, scene: String) -> void:
	var f := FileAccess.open(OS.get_environment("SHOWCASE_MAP").path_join(sid), FileAccess.WRITE)
	f.store_string(scene)
	f.close()


func _sizes() -> String:
	var o := []
	OS.execute("tmux", ["-L", OS.get_environment("AGMGD_TMUX_SOCKET"), "list-windows", "-a", "-F", "#{session_name} #{window_width}x#{window_height}"], o)
	return "".join(o).strip_edges().replace("\n", " | ")


func _run() -> void:
	DirAccess.make_dir_recursive_absolute(out)
	main = load("res://main.tscn").instantiate()
	main.setup_at_start = false  # the steps ask for the ground's reading themselves, with their own answers
	root.add_child(main)
	var t0 := Time.get_ticks_msec()
	while (main.engine == null or not main.engine.connected) and Time.get_ticks_msec() - t0 < 20000:
		await process_frame
	report.append("engine connected: %s" % (main.engine != null and main.engine.connected))
	await wait(1.0)
	var made := await _workspace()
	match OS.get_environment("SHOW_STEP"):
		"frames":  # frame times on the focus view, the same on any version (to compare versions)
			main.select(made["Checkout flow"])
			await wait(3.0)
			for label in ["focus", "focus again"]:
				var times := []
				var before := Time.get_ticks_usec()
				var until := Time.get_ticks_msec() + 8000
				while Time.get_ticks_msec() < until:
					await process_frame
					var now_us := Time.get_ticks_usec()
					times.append((now_us - before) / 1000.0)
					before = now_us
				times.sort()
				var avg := 0.0
				for t in times:
					avg += t
				avg /= maxf(times.size(), 1)
				report.append("frames: %s: %d frames, average %.1f ms, 95 %% under %.1f ms, longest %.1f ms" % [label, times.size(), avg, times[int(times.size() * 0.95)], times[-1]])
		"measure":
			main.select(made["Checkout flow"])
			await wait(3.0)
			report.append("focus: " + _sizes())
			await shot("measure-focus")
			main.grid_ids = [made["Checkout flow"], made["Flaky tests"], made["Rate limiter"], made["Test runner"]]
			main.set_view("grid")
			await wait(3.0)
			report.append("grid: " + _sizes())
			await shot("measure-grid")
		"sidebar-click":  # owner, 2026-11-15: « des latences, des sessions que je clique… il reste collé ». A click on a busy session whose card changes while the button is down, the list refreshing between the press and the release; then many refreshes asked at once
			var ck_busy: Dictionary = await main.engine.call_api("POST", "/sessions", {"name": "Busy", "tool": "shell", "cwd": "~", "group": "Orbit API"})
			var ck_calm: Dictionary = await main.engine.call_api("POST", "/sessions", {"name": "Calm", "tool": "shell", "cwd": "~", "group": "Orbit API"})
			var ck_bid := str(ck_busy["id"])
			OS.execute("tmux", ["-L", "agmgd-showcase", "send-keys", "-t", "am_" + ck_bid, "while true; do date +%N; sleep 0.2; done", "Enter"], [])
			await main.refresh()
			main.set_view("focus")
			await wait(2.0)
			var ck_hits := 0
			var ck_same := 0
			for k in 5:
				main.select(str(ck_calm["id"]))
				await wait(1.2)
				var ck_card: Control = main.cards[ck_bid]
				var ck_at: Vector2 = ck_card.get_global_rect().get_center()
				var ck_down := InputEventMouseButton.new()
				ck_down.button_index = MOUSE_BUTTON_LEFT
				ck_down.pressed = true
				ck_down.position = ck_at
				ck_down.global_position = ck_at
				get_root().push_input(ck_down)
				await wait(2.5)  # its screen changes: the list refreshes while the button is down
				await main.refresh()
				if main.cards.get(ck_bid) == ck_card:
					ck_same += 1
				var ck_up := ck_down.duplicate() as InputEventMouseButton
				ck_up.pressed = false
				get_root().push_input(ck_up)
				await wait(0.5)
				if main.selected == ck_bid:
					ck_hits += 1
			report.append("sidebar-click: 5 clicks on a busy session refreshed mid-click: %d selected it, its card kept %d time(s)" % [ck_hits, ck_same])
			# ten refreshes asked at once: how many questions reach the engine together
			var ck_asked_at := Time.get_ticks_msec()
			for i in 10:
				main.refresh()
			await main.refresh()
			report.append("sidebar-click: 11 refreshes asked at once were answered in %d ms (one question at a time)" % (Time.get_ticks_msec() - ck_asked_at))
			await shot("sidebar-click")
		"hero":
			main.grid_ids = [made["Checkout flow"], made["Flaky tests"], made["Rate limiter"], made["Test runner"]]
			main.selected = made["Checkout flow"]
			main.set_view("grid")
			await wait(4.0)
			await main.refresh()
			await shot("hero-grid")
			main.set_view("focus")
			main.select(made["Checkout flow"])
			await wait(3.0)
			await shot("focus-working")
			main.set_view("board")
			await wait(4.0)
			await main.refresh()
			await wait(1.0)
			await shot("board")
		"orchestrator":  # Loop 25: the panel on the right, its question to the owner, its sessions
			var map := OS.get_environment("SHOWCASE_MAP")
			var o: Dictionary = await main.engine.call_api("POST", "/orchestrator/start", {"cwd": code})
			var oid := str(o.get("id", ""))
			var f0 := FileAccess.open(map.path_join(oid), FileAccess.WRITE)
			f0.store_string("idle-claude")
			f0 = null
			var kid_ids := []
			for p in [["Gift cards", "acme-store", "Acme Store", "checkout-working", "opus"], ["Flaky cart test", "acme-store", "Acme Store", "flaky-ok", "sonnet"]]:
				var c: Dictionary = await main.engine.call_api("POST", "/sessions", {"name": p[0], "tool": "claude", "cwd": code.path_join(p[1]), "group": p[2], "parent": oid, "model": p[4], "brain": true})
				kid_ids.append(str(c.get("id", "")))
				var f1 := FileAccess.open(map.path_join(str(c.get("id", ""))), FileAccess.WRITE)
				f1.store_string(p[3])
			await main.engine.call_api("POST", "/orchestrator/plan", {"goal": "Gift cards and a steady test suite", "tasks": [
				{"title": "Gift cards at checkout", "repo": "acme-store", "tool": "claude", "model": "opus", "why": "touches the money path: the owner's rule « hard bugs » → Opus"},
				{"title": "Fix the flaky cart test", "repo": "acme-store", "tool": "claude", "model": "sonnet", "why": "everyday fix → Sonnet"},
				{"title": "Second opinion on the gift card diff", "repo": "acme-store", "tool": "codex", "why": "the owner's rule « code review » → Codex"}]})
			await main.engine.call_api("POST", "/orchestrator/tasks/t1/update", {"status": "running", "session": kid_ids[0]})
			await main.engine.call_api("POST", "/orchestrator/tasks/t2/update", {"status": "running", "session": kid_ids[1]})
			await main.engine.call_api("POST", "/orchestrator/budget", {"daily_tokens": 5000000})
			await main.engine.call_api("POST", "/sessions/%s/ask" % oid, {"question": "Plan for today: 1) gift cards at checkout (Claude Code, Opus, worktree), 2) the flaky cart test (Claude Code, Sonnet). Start both?", "options": ["Yes", "Only 1", "No"]})
			await main.refresh()
			main.set_view("focus")
			main.select(made["Checkout flow"])
			main.toggle_orchestrator()
			await wait(3.0)
			await main.refresh()
			await wait(1.0)
			await shot("orchestrator-panel")
			var sizes := []  # the panel's terminal must keep its size across refreshes (it used to jump every 2 s)
			for i in 6:
				await main.refresh()
				await main.refresh_orchestrator()
				await wait(0.05)
				sizes.append(main.terms[oid].size if main.terms.has(oid) else Vector2.ZERO)
			print("orchestrator terminal sizes: ", sizes)
			main._set_orch_tab("plan")
			await wait(0.5)
			await shot("orchestrator-plan")
			main._set_orch_tab("terminal")
			main._toggle_orch_min()
			await wait(0.6)
			await shot("orchestrator-min")
			main._toggle_orch_min()
			await wait(0.4)
			var was := AmTheme.current
			await main.set_theme_name("paper")   # its window follows the theme
			await wait(1.0)
			await shot("orchestrator-paper")
			await main.set_theme_name(was)
			await wait(0.5)
			await main._open_rules()
			await wait(0.6)
			await shot("routing-rules")
			main.rules_dialog.hide()
		"list":  # Loop 32: twenty sessions, one per line; then the same list as tiles
			var more := [
				["Cart totals", "claude", "acme-store", "Acme Store", WORKING, {}], ["Coupon codes", "claude", "acme-store", "Acme Store", DONE, {}],
				["Search index", "codex", "acme-store", "Acme Store", CODEX_DONE, {}], ["Image pipeline", "claude", "acme-store", "Acme Store", WORKING, {"level": "edits"}],
				["Auth tokens", "claude", "orbit-api", "Orbit API", NEEDS_ANSWER, {}], ["Pagination", "claude", "orbit-api", "Orbit API", DONE, {"access": "contained"}],
				["Webhooks", "codex", "orbit-api", "Orbit API", CODEX_DONE, {}], ["Load test", "shell", "orbit-api", "Orbit API", {}, {}],
				["Particles", "claude", "pixel-forge", "Pixel Forge", WORKING, {}], ["Shader cache", "claude", "pixel-forge", "Pixel Forge", NEEDS_OK, {"level": "ask"}],
				["Level editor", "claude", "pixel-forge", "Pixel Forge", DONE, {}], ["Save files", "codex", "pixel-forge", "Pixel Forge", CODEX_DONE, {}],
				["Gamepad input", "claude", "pixel-forge", "Pixel Forge", WORKING, {"level": "full", "access": "readonly"}], ["Build script", "shell", "pixel-forge", "Pixel Forge", {}, {}],
			]
			var ids := {}
			for p in more:
				var body := {"name": p[0], "tool": p[1], "cwd": code.path_join(p[2]), "group": p[3], "brain": p[1] != "shell"}
				body.merge(p[5])
				var r: Dictionary = await main.engine.call_api("POST", "/sessions", body)
				ids[p[0]] = str(r.get("id", ""))
			await wait(2.5)
			for p in more:
				if p[4]:
					_state(ids[p[0]], p[1], p[4])
			await main.refresh()
			main.set_view("focus")
			main.select(made["Checkout flow"])
			await wait(3.0)
			await main.refresh()
			main.set_list("line")
			await wait(0.8)
			report.append("list: %d sessions" % main.sessions.size())
			await shot("list-line")
			main.set_list("tile")
			await wait(0.8)
			await shot("list-tile")
			main.set_list("line")
		"voice-theme":  # a check: the voice panel (F8, F9) follows a theme change: neon first, then the green one
			main.select(made["Checkout flow"])
			await wait(2.5)
			await main.set_theme_name("neon")
			await wait(0.4)
			await main.set_theme_name("forest")
			await wait(0.6)
			_hold("command")
			main.voice_meter.value = 0.62
			await wait(0.6)
			var box: StyleBoxFlat = main.voice_overlay.get_theme_stylebox("panel")
			report.append("voice-theme: theme %s | the box's border is the theme's own: %s | its background too: %s" % [
				AmTheme.current, Color(box.border_color, 1.0).is_equal_approx(AmTheme.col("MINT")), Color(box.bg_color, 1.0).is_equal_approx(AmTheme.col("PANEL_2"))])
			await shot("voice-theme")
			main.dictation.recording = false
			main.voice_live.visible = false
			main.voice_overlay.visible = false
		"topbar":  # Loop 36: the top bar. One « View » button for the ways to look at the sessions, the managers beside it (a click opens, a second click comes back), the ground's button alive, and a narrow window
			main.select(made["Checkout flow"])
			await wait(1.5)
			report.append("topbar: at the start: %s" % _bar())
			main.view_btn.pressed.emit()
			await wait(0.3)
			var listed := []
			for x in main.SESSION_VIEWS:
				var row: Array = main.view_rows[x[0]]
				listed.append(("✓ " if (row[0] as Button).button_pressed else "") + (row[0] as Button).text + " · " + (row[1] as Label).text)
			var themes := []
			for t in AmTheme.THEMES:
				themes.append(("✓ " if (main.theme_chips[t] as Button).button_pressed else "") + (main.theme_chips[t] as Button).text)
			report.append("topbar: « View » opens: %s | themes: %s | the button still says the view: %s" % [" | ".join(listed), ", ".join(themes), main.view_btn.button_pressed])
			await shot("topbar-menu")
			# a theme: the window changes at once and the panel stays open for the next try
			var theme_was: String = AmTheme.current
			(main.theme_chips["paper"] as Button).pressed.emit()
			await wait(1.2)
			report.append("topbar: « Paper » clicked: theme « %s » | the panel is still open: %s | its mark moved: %s" % [AmTheme.current, main.view_panel.visible, (main.theme_chips["paper"] as Button).button_pressed and not (main.theme_chips[theme_was] as Button).button_pressed])
			await shot("topbar-menu-paper")
			(main.theme_chips["neon"] as Button).pressed.emit()
			await wait(1.2)
			var tried: String = AmTheme.current
			(main.theme_chips[theme_was] as Button).pressed.emit()
			await wait(1.2)
			report.append("topbar: then « Neon », then back: « %s », « %s » | the panel is still open: %s | the settings menu no longer lists themes: %s" % [tried, AmTheme.current, main.view_panel.visible,
				range(main.theme_menu.item_count).all(func(i: int) -> bool: return not AmTheme.LABELS.values().has(main.theme_menu.get_item_text(i)))])
			# a way to show the sessions: the panel closes and the sessions are shown that way
			(main.view_rows["grid"][0] as Button).pressed.emit()
			await wait(1.5)
			report.append("topbar: « Grid » chosen: view « %s » | the panel closed: %s | %s" % [main.view, not main.view_panel.visible, _bar()])
			main.view_buttons["sandboxes"].pressed.emit()
			await wait(0.8)
			report.append("topbar: « Sandboxes »: view « %s » | %s" % [main.view, _bar()])
			main.view_buttons["repos"].pressed.emit()
			await wait(0.8)
			var on_repos: String = main.view
			main.view_buttons["repos"].pressed.emit()
			await wait(1.0)
			report.append("topbar: « Repos » then « Repos » again: view « %s », then back to « %s » | %s" % [on_repos, main.view, _bar()])
			# the ground's button: first as this display's engine says, then with a made-up computer for the pictures
			await main._ground_poll()
			report.append("topbar: the ground's button, nothing read yet: level %s, a figure after its name: %s | « %s »" % [main.ground["level"], str(main.ground["text"]).length() > str(main.ground["short"]).length(), str(main.ground["tip"]).get_slice("\n", 0).left(12)])
			var rec := ProjectSettings.globalize_path("res://").path_join("../tools/setup/recorded")
			var win := FileAccess.get_file_as_string(rec.path_join("windows-en.txt"))
			var doc := FileAccess.get_file_as_string(rec.path_join("doctor.txt"))
			main.setup_probe.on_windows = true
			main.setup_probe.runner = func(a: Array) -> Dictionary:
				return {"code": 0, "out": win if str(a[0]) == "powershell.exe" else doc}
			main._setup_read()
			while main.setup_thread != null:
				await process_frame
			await wait(0.6)  # the engine's own answer, asked with the reading, has come: the made-up one replaces it
			var moment := int(Time.get_unix_time_from_datetime_string("2026-11-12T15:20:00"))
			main.setup_host = _made_up_host(moment)
			main._render_ground_button()
			await wait(0.3)
			report.append("topbar: a disk nearly full: « %s », level %s | it says why: %s" % [main.view_buttons["setup"].text, main.ground["level"], str(main.ground["tip"]).contains("! Disk, free on C:")])
			main.set_view("focus")
			await wait(1.5)
			await shot("topbar")
			main.view_buttons["setup"].pressed.emit()
			while main.setup_thread != null:
				await process_frame
			await wait(0.4)
			main.setup_dash._timer.stop()
			main.setup_dash.bias = 0
			main.setup_host = _made_up_host(moment)
			main.setup_hist = _made_up_hour(moment)
			main._layout_view()
			main._render_ground_button()
			await wait(0.3)
			report.append("topbar: the ground's button opens its page: view « %s », titled « %s » | %s" % [main.view, (main.content.find_children("*", "Label", true, false)[0] as Label).text, _bar()])
			await shot("topbar-wsl")
			# a narrow window (here the app's own frame is narrowed: this display's window keeps its size): the
			# managers show their sign alone, and nothing is cut
			main.set_anchors_preset(Control.PRESET_TOP_LEFT)
			main.size = Vector2(1150, 1200)
			await wait(0.6)
			report.append("topbar: the app %d wide: compact: %s | %s | the bar fits: %s" % [int(main.size.x), main.header_compact, _bar(), main.header_box.get_combined_minimum_size().x <= main.header_box.size.x + 0.5])
			await shot("topbar-narrow")
			main.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
			await wait(0.6)
			report.append("topbar: wide again: compact: %s | %s" % [main.header_compact, _bar()])
			main.view_buttons["setup"].pressed.emit()
			await wait(1.0)
			var engine_was: bool = main.engine.connected
			main.engine.connected = false
			main._render_ground_button()
			report.append("topbar: back to « %s » | the engine not answering: « %s », level %s" % [main.view, main.view_buttons["setup"].text, main.ground["level"]])
			main.engine.connected = engine_was
			main._render_ground_button()
		"typing":  # a check: keys pressed on the keyboard reach the selected session's terminal, the way the window receives them
			main.select(made["Test runner"])
			await wait(2.5)
			await main.engine.call_api("POST", "/sessions/%s/send" % made["Test runner"], {"text": "clear"})
			await wait(0.8)
			var holder := root.gui_get_focus_owner()
			report.append("typing: the keyboard is on: %s" % (holder.get_class() if holder else "nothing"))
			for ch in "echo typed-by-keys":
				var ev := InputEventKey.new()
				ev.pressed = true
				ev.unicode = ch.unicode_at(0)
				ev.keycode = KEY_SPACE if ch == " " else (KEY_MINUS if ch == "-" else OS.find_keycode_from_string(ch.to_upper()))
				ev.physical_keycode = ev.keycode
				Input.parse_input_event(ev)
				await process_frame
				var up: InputEventKey = ev.duplicate()
				up.pressed = false
				Input.parse_input_event(up)
				await process_frame
			await wait(1.2)
			var typed: Dictionary = await main.engine.call_api("GET", "/sessions/%s/preview?lines=14" % made["Test runner"])
			report.append("typing: the terminal shows what was typed: %s" % str(typed.get("text", "")).contains("echo typed-by-keys"))
			await shot("typing")
		"voice-box":  # Loop 34: the dictation box, from the first word to Enter. Run with AGMGD_VOICE_FAKE="one | two | three | four" (a small delay shows it writing)
			main.select(made["Test runner"])
			await wait(2.5)
			await main.engine.call_api("POST", "/sessions/%s/send" % made["Test runner"], {"text": "clear"})
			main.select(made["Checkout flow"])
			await wait(2.0)
			_hold("dictate")
			await _say(2.5)
			await _say(3.0)
			await wait(1.5)
			await _say(1.8, 0.0)  # the third phrase is still being said
			report.append("voice-box, while speaking: %d pieces given, under the text: « %s »" % [main.dictation.pieces, main.voice_live.text])
			await shot("voice-box-listening")
			await _say(0.6)
			await main._voice_stop()
			await wait(2.5)
			var held: String = main.voice_text.text
			report.append("voice-box, key released: the box holds « %s » | it has the keyboard: %s | saved on disk: %s | sent to the agent: no" % [
				held, main.voice_text.has_focus(), FileAccess.get_file_as_string(main.DRAFT_FILE) == held])
			await shot("voice-box-ready")
			# the box is moved by its top line, stays where it was put, and a double click sends it back
			var home: Vector2 = main.voice_overlay.position
			var press := InputEventMouseButton.new()
			press.button_index = MOUSE_BUTTON_LEFT
			press.pressed = true
			main._box_drag(press)
			var drag := InputEventMouseMotion.new()
			drag.relative = Vector2(-700, -640)
			main._box_drag(drag)
			var release := InputEventMouseButton.new()
			release.button_index = MOUSE_BUTTON_LEFT
			main._box_drag(release)
			await wait(0.4)
			var put: Vector2 = main.voice_overlay.position
			main._box_show(true)
			report.append("voice-box, dragged by its top line: from %s to %s | it stays there when shown again: %s | its place is remembered: %s" % [
				home, put, main.voice_overlay.position == put, main.voice_place == put])
			await shot("voice-box-moved")
			var twice := InputEventMouseButton.new()
			twice.button_index = MOUSE_BUTTON_LEFT
			twice.pressed = true
			twice.double_click = true
			main._box_drag(twice)
			report.append("voice-box, a double click on its top line: back to its own place: %s" % (main.voice_overlay.position.distance_to(home) < 2.0))
			# and with the mouse itself, as the window receives it: press on the top line, move, release
			var grip: Vector2 = main.voice_label.get_global_rect().get_center()
			var was: Vector2 = main.voice_overlay.position
			for step in [["down", Vector2.ZERO], ["move", Vector2(-120, -90)], ["move", Vector2(-240, -180)], ["up", Vector2(-240, -180)]]:
				var ev: InputEvent
				if step[0] == "move":
					ev = InputEventMouseMotion.new()
					ev.relative = Vector2(-120, -90)
					ev.button_mask = MOUSE_BUTTON_MASK_LEFT
				else:
					ev = InputEventMouseButton.new()
					ev.button_index = MOUSE_BUTTON_LEFT
					ev.pressed = step[0] == "down"
				ev.position = grip + step[1]
				ev.global_position = grip + step[1]
				Input.parse_input_event(ev)
				await process_frame
				await process_frame
			report.append("voice-box, dragged with the mouse itself: moved by %s | solid while it has the keyboard: %s" % [main.voice_overlay.position - was, main.voice_solid])
			# its bottom right corner makes it larger: pressed, moved, released with the mouse itself
			var corner: Vector2 = main.voice_grip.get_global_rect().get_center()
			var small: Vector2 = main.voice_overlay.size
			var stays: Vector2 = main.voice_overlay.position
			for step in [["down", Vector2.ZERO], ["move", Vector2(140, 110)], ["move", Vector2(280, 220)], ["up", Vector2(280, 220)]]:
				var ev: InputEvent
				if step[0] == "move":
					ev = InputEventMouseMotion.new()
					ev.relative = Vector2(140, 110)
					ev.button_mask = MOUSE_BUTTON_MASK_LEFT
				else:
					ev = InputEventMouseButton.new()
					ev.button_index = MOUSE_BUTTON_LEFT
					ev.pressed = step[0] == "down"
				ev.position = corner + step[1]
				ev.global_position = corner + step[1]
				Input.parse_input_event(ev)
				await process_frame
				await process_frame
			await wait(0.3)
			report.append("voice-box, its corner dragged with the mouse: from %s to %s | its top left corner did not move: %s | the size is remembered: %s" % [
				small, main.voice_overlay.size, main.voice_overlay.position == stays, main.voice_size != main.VOICE_SIZE])
			await shot("voice-box-large")
			var back := InputEventMouseButton.new()
			back.button_index = MOUSE_BUTTON_LEFT
			back.pressed = true
			back.double_click = true
			main._box_resize(back)
			await wait(0.2)
			report.append("voice-box, a double click on its corner: its own size again: %s" % (main.voice_overlay.size.distance_to(small) < 2.0))
			main._box_drag(twice)
			_hold("dictate")  # a second dictation adds to the first
			await _say(2.2)
			await main._voice_stop()
			await wait(2.0)
			report.append("voice-box, a second dictation: the box holds « %s »" % main.voice_text.text)
			var all: String = main.voice_text.text
			main.select(made["Test runner"])  # into a shell: written, never run
			await wait(1.5)
			await main._draft_send()
			await wait(1.5)
			var seen: Dictionary = await main.engine.call_api("GET", "/sessions/%s/preview?lines=14" % made["Test runner"])
			report.append("voice-box, Enter with a shell selected: its prompt holds the text: %s | the box is empty and hidden: %s | kept in Earlier: %s" % [
				str(seen.get("text", "")).replace("\n", "").contains(all.left(40)), main.voice_text.text == "" and not main.voice_overlay.visible, main.earlier.size()])
			await shot("voice-box-sent")
			main._draft_add(all)  # to an agent: sent
			main.select(made["Checkout flow"])
			await wait(1.5)
			await main._draft_send()
			await wait(1.0)
			report.append("voice-box, Enter with an agent selected: the box is empty and hidden: %s | kept in Earlier: %s | status line: « %s »" % [
				main.voice_text.text == "" and not main.voice_overlay.visible, main.earlier.size(), main.status_label.text])
		"voice-mute":  # a check: the key is held and the microphone gives nothing (Windows took the audio device away): the box must say so
			main.select(made["Checkout flow"])
			await wait(2.0)
			_hold("dictate")
			main.voice_mute = false
			var mic: Dictation = main.dictation
			mic._live = true
			mic._loudest = 0.0
			mic._fed_ms = Time.get_ticks_msec()
			mic._reopened = false
			mic._told = false
			await wait(4.5)
			report.append("voice-mute: after 4.5 s without a sound from the microphone: opened again once: %s | the box says: « %s » | status line: « %s »" % [
				mic._reopened, main.voice_label.text, main.status_label.text])
			await shot("voice-mute")
			await main._voice_stop()
		"voice-end":  # a check: the last words, short and said low, with the key released on them; and a piece that comes back late. Run with AGMGD_VOICE_FAKE="a first phrase" AGMGD_VOICE_FAKE_DELAY=6 AGMGD_VOICE_FAKE_WHOLE="A first phrase, and its last words." AGMGD_VOICE_FAKE_WHOLE_DELAY=0.5
			main.select(made["Checkout flow"])
			await wait(2.5)
			_hold("dictate")
			await _say(2.5)  # a phrase and its pause: a piece is cut there, and takes 6 s to be written down
			await _say(0.3, 0.0, 0.025)  # the last words: short, lower than what counts as speech
			var ear: Dictation = main.dictation
			var let_go := Time.get_ticks_usec()
			await main._voice_stop()
			report.append("voice-end: 3.7 s said, the key released on low last words: it listened %.2f s more | the whole recording holds %.2f s | its end, which no piece held: %.2f s | pieces shown: %d" % [
				_ms(let_go) / 1000.0, ear.whole.size() / 32000.0, ear.rest.size() / 32000.0, ear.pieces])
			await wait(1.5)
			report.append("voice-end, 1.5 s later, the piece still being written: the box holds « %s » | nothing is waited for: %s" % [
				main.voice_text.text, int(main.take.get("pending", 0)) == 0])
			await wait(6.5)
			report.append("voice-end, once the late piece is back: the box holds « %s » | kept for another try: %d | status line: « %s »" % [
				main.voice_text.text, main.voice_kept.size(), main.status_label.text])
			_hold("dictate")  # pressed again within the moment it still listens: the same dictation goes on
			await _say(1.0, 0.0)
			main._voice_stop()
			await wait(0.15)
			main._voice_start()
			await _say(1.0, 0.0)
			await main._voice_stop()
			report.append("voice-end, released and pressed again at once: one recording of %.2f s (2 s said)" % (ear.whole.size() / 32000.0))
			await wait(1.5)
			await shot("voice-end")
		"voice-long":  # a check: a long dictation whose writing is slow (AGMGD_VOICE_FAKE="a | b | c" AGMGD_VOICE_FAKE_DELAY=<s>): every phrase must arrive, in order
			main.select(made["Checkout flow"])
			await wait(2.5)
			var began := Time.get_ticks_msec()
			_hold("dictate")
			for i in 6:
				await _say(6.0)
			await main._voice_stop()
			while int(main.take.get("pending", 0)) > 0 and Time.get_ticks_msec() - began < 120000:
				await wait(0.5)
			await wait(1.0)
			report.append("voice-long: 6 phrases, 40 s of speech, all written after %.0f s | the box holds « %s » | kept for another try: %d" % [
				(Time.get_ticks_msec() - began) / 1000.0, main.voice_text.text, main.voice_kept.size()])
			await shot("voice-long")
		"sandbox-open":  # a check: « Deploy + agentic coding session » from the Sandboxes tab must end on the new session, opened
			var a: Dictionary = await main.engine.call_api("POST", "/sessions", {"name": "Load tests", "tool": "claude", "cwd": "~", "group": "Orbit API", "brain": false})
			var b: Dictionary = await main.engine.call_api("POST", "/sessions", {"name": "Asset bake", "tool": "shell", "cwd": "~", "group": "Pixel Forge"})
			OS.execute("python3", [ProjectSettings.globalize_path("res://").path_join("../tools/demo_sandboxes.py"), OS.get_environment("AGMGD_HOME"), str(a["id"]), str(b["id"])], [])
			await main.refresh()
			main.set_view("sandboxes")
			await wait(2.0)
			await main._open_new("sandbox", "claude")
			await wait(0.5)
			main.f_name.text = "Cloud check"
			main.new_dialog.hide()
			var began := Time.get_ticks_msec()
			await main._create()
			var took := (Time.get_ticks_msec() - began) / 1000.0
			await wait(2.0)
			var sid := _sid("Cloud check")
			var mounted: bool = sid != "" and main.terms.has(sid) and is_instance_valid(main.terms[sid]) and main.terms[sid].get_parent() != main.parking
			report.append("sandbox-open: creation answered after %.0f s | session made: %s | selected: %s | view: %s | its terminal on screen: %s | status line: « %s »" % [
				took, sid != "", sid != "" and main.selected == sid, main.view, mounted, main.status_label.text])
			await shot("sandbox-open")
			# here Fly is a fake one, so its terminal cannot connect: it must say so in plain words, try again, then
			# wait for Enter, and the session must stay alive (before: a traceback and « Pane is dead »)
			await wait(13.0)
			await main.refresh()
			report.append("sandbox-open, 15 s later: the session is « %s »" % str(main._session(sid).get("state", "?")))
			await shot("sandbox-open-later")
		"setup":  # Loop 36: the setup check read from the ground up. A check and its pictures: the Windows ladder from recorded outputs (there is no Windows on this display), read slowly on purpose; then WSL missing; then the engine down and started again
			var rec := ProjectSettings.globalize_path("res://").path_join("../tools/setup/recorded")
			var win := FileAccess.get_file_as_string(rec.path_join("windows-en.txt"))
			var doc := FileAccess.get_file_as_string(rec.path_join("doctor.txt"))
			main.setup_probe.on_windows = true
			main.setup_probe.runner = func(a: Array) -> Dictionary:
				OS.delay_msec(3000 if str(a[0]) == "powershell.exe" else 400)  # as slow as the real ones
				return {"code": 0, "out": win if str(a[0]) == "powershell.exe" else doc}
			var began := Time.get_ticks_msec()
			main.set_view("setup")
			var open_ms := Time.get_ticks_msec() - began
			var worst := 0
			var drawn := 0
			var before := Time.get_ticks_msec()
			var pictured := false
			while main.setup_thread != null:
				await process_frame
				var now := Time.get_ticks_msec()
				worst = maxi(worst, now - before)
				before = now
				drawn += 1
				if not pictured and now - began > 600:
					pictured = true
					report.append("setup: while reading: %s" % _setup_marks())
					await shot("setup-reading")
					before = Time.get_ticks_msec()
			report.append("setup: the page opened in %d ms; the reading took %.1f s, during which %d frames were drawn, the longest in %d ms" % [open_ms, (Time.get_ticks_msec() - began) / 1000.0, drawn, worst])
			await wait(0.2)
			report.append("setup: everything there: %s | « %s »" % [_setup_marks(), _setup_text("Everything needed")])
			# with everything standing, the ladder is one line of marks; « Show every line » brings the lines back
			var marks_line: bool = main.content.find_child("SetupMarks", true, false) != null
			_find_button(main.content, "Show every line").pressed.emit()
			await wait(0.2)
			report.append("setup: all standing: one line of marks: %s | « Show every line »: %d lines, « %s » offered" % [marks_line, _setup_marks().length(), "Show less" if _find_button(main.content, "Show less") != null else "?"])
			await shot("setup-lines")
			_find_button(main.content, "Show less").pressed.emit()
			await wait(0.2)
			# --- the engine room's dashboard. First the engine's own answers on this display: real readings (every
			# 2 seconds here, 30 in the app), only their shape is reported. Then a made-up hour and a made-up week for
			# the pictures.
			var real: Dictionary = await main.engine.call_api("GET", "/host")
			var hist_real := {}
			var readings := 0
			for i in 40:
				hist_real = await main.engine.call_api("GET", "/host/history?seconds=3600&points=60")
				readings = 0
				for c in hist_real.get("readings", []):
					readings += int(c)
				if readings >= 3:
					break
				await wait(0.5)
			real = await main.engine.call_api("GET", "/host")
			report.append("setup: the engine's figures: memory %s | disk %s | %d sessions weighed, the lightest above 1 MB: %s" % [int(real["memory"]["total"]) > 0, int(real["disk"]["total"]) > 0, real["sessions"].size(), real["sessions"].all(func(x: Dictionary) -> bool: return int(x["bytes"]) > 1048576)])
			report.append("setup: readings over time: every %d s here | at least 3 readings: %s | sessions named in them: %d of %d running | each session's age and processor share known: %s | the engine weighs itself: %s" % [
				int(real["history"]["interval"]), readings >= 3, hist_real["sessions"].size(), real["sessions"].size(),
				real["sessions"].all(func(x: Dictionary) -> bool: return float(x["created"]) > 0.0 and x["cpu"] != null), int(real["engine"]["bytes"]) > 1048576])
			await main._setup_ask_host()
			await main._setup_ask_history()
			await wait(0.3)
			var dash = main.setup_dash
			var on_page: bool = is_instance_valid(dash) and dash.is_visible_in_tree()
			report.append("setup: the dashboard is on the page: %s | tiles: %s | bars: %d, with a reading: %d | lines in the table: %d" % [on_page,
				", ".join(dash._tiles.items.map(func(t: Dictionary) -> String: return str(t["id"]))), dash._chart.bars.size(),
				dash._chart.bars.filter(func(x: Variant) -> bool: return x != null).size(), dash._table.rows.size()])
			# its tick asks the engine again without laying the page out again (the page would jump back to its top)
			var page_before: Node = main.content.get_child(0)
			var now_before := float(dash.host.get("now", 0.0))
			await wait(1.1)
			await main._setup_tick()
			await wait(0.3)
			report.append("setup: a tick: newer figures: %s | the page was not laid out again: %s" % [float(dash.host.get("now", 0.0)) > now_before, main.content.get_child(0) == page_before])
			# a click on a running session's line shows that session
			var first_id := str(dash._table.rows[0]["id"])
			var selected_was: String = main.selected
			var move := InputEventMouseMotion.new()
			move.position = Vector2(60, dash._table.HEAD + dash._table.ROW * 0.5)
			dash._table._gui_input(move)
			var click := InputEventMouseButton.new()
			click.position = move.position
			click.button_index = MOUSE_BUTTON_LEFT
			click.pressed = true
			dash._table._gui_input(click)
			await wait(0.4)
			report.append("setup: a click on a session's line: the view is « %s », on that session: %s" % [main.view, main.selected == first_id])
			main.selected = selected_was  # as it was (no session was selected in this step): the pictures' header stays plain
			main.tree_sig = ""
			main._render_list()
			main._render_header()
			main.setup_probe.runner = func(a: Array) -> Dictionary:
				return {"code": 0, "out": win if str(a[0]) == "powershell.exe" else doc}
			main.set_view("setup")
			while main.setup_thread != null:
				await process_frame
			await wait(0.3)
			report.append("setup: back on the page: the same dashboard is there: %s" % (main.setup_dash == dash and dash.is_visible_in_tree()))
			# another span: the engine is asked for it, and the choice is kept
			dash._buttons["7d"].button_pressed = true
			dash._buttons["7d"].pressed.emit()
			await wait(0.6)
			report.append("setup: « 7 days »: %d slices of %d s asked of the engine | kept as the chosen span: %s | shown at full strength again: %s" % [dash.hist.get("t", []).size(), int(dash.hist.get("step", 0)), main.setup_range == "7d", dash._chart.modulate.a == 1.0])
			dash._buttons["1h"].button_pressed = true
			dash._buttons["1h"].pressed.emit()
			await wait(0.6)
			# --- the pictures: a made-up hour, then a made-up week, at a made-up moment (so they do not change with the day they are taken)
			dash._timer.stop()
			dash.bias = 0
			dash._table.hover = -1
			var moment := int(Time.get_unix_time_from_datetime_string("2026-11-12T15:20:00"))
			main.setup_host = _made_up_host(moment)
			main.setup_hist = _made_up_hour(moment)
			main._layout_view()
			await wait(0.3)
			var tiles: Array = HostView.tiles(main.setup_facts, main.setup_host, main.setup_hist, true)
			report.append("setup: dashboard, a made-up hour: %s" % " | ".join(tiles.map(func(t: Dictionary) -> String: return "%s%s: %s (%s)" % ["! " if t["warn"] else "", t["label"], t["value"], t["note"]])))
			report.append("setup: under it: « %s » | « %s » | « %s »" % [_setup_text("work in a folder on the Windows disk"), _setup_text("No .wslconfig"), _setup_text("One reading every")])
			await shot("setup")
			# the pointer on a bar: the box says the slice's time and every piece of the pile
			var piece: Array = dash._chart.pieces(34)[1]
			var over := InputEventMouseMotion.new()
			over.position = (piece[0] as Rect2).get_center()
			dash._chart._gui_input(over)
			await wait(0.2)
			report.append("setup: the pointer on a bar: slice %d, on « %s »" % [dash._chart.hover, dash.name_of(str(piece[1]["id"]))])
			await shot("setup-hover")
			dash._chart.hover = -1
			# the same page on a light theme and on the palest dark one: the hues have their own steps there
			var theme_was: String = AmTheme.current
			for t in ["paper", "morning"]:
				await main.set_theme_name(t)
				await wait(0.3)
				report.append("setup: on « %s »: the same dashboard is there: %s, light hues: %s" % [t, main.setup_dash == dash and dash.is_visible_in_tree(), AmTheme.is_light()])
				await shot("setup-" + t)
			await main.set_theme_name(theme_was)
			await wait(0.3)
			main.setup_range = "7d"
			dash.set_range("7d")
			main.setup_hist = _made_up_week(moment)
			dash.set_history(main.setup_hist)
			await wait(0.3)
			var week: Dictionary = HostView.stack(main.setup_hist, dash.slots)
			report.append("setup: a made-up week: %d slices, %d without reading | hues given: %d, sessions drawn together as others: %d | the axis ends at %s of %s" % [week["bars"].size(),
				week["bars"].filter(func(x: Variant) -> bool: return x == null).size(), dash.slots.values().filter(func(v: int) -> bool: return v >= 0).size(),
				dash.slots.values().filter(func(v: int) -> bool: return v == HostView.OTHER).size(), HostView.mem(float(week["top"])), HostView.mem(float(main.setup_hist["total"]))])
			await shot("setup-week")
			main.setup_range = "1h"
			dash.set_range("1h")
			main.setup_hist = _made_up_hour(moment)
			dash.set_history(main.setup_hist)
			main._save("host_range", "1h")
			# « Restart WSL… »: nothing is run before the word is typed; a wrong word runs nothing
			var ran := []
			main.setup_probe.runner = func(a: Array) -> Dictionary:
				ran.append(" ".join(a.slice(0, 2)))
				return {"code": 0, "out": win if str(a[0]) == "powershell.exe" else doc}
			_find_button(main.content, "Restart WSL…").pressed.emit()
			await wait(0.4)
			report.append("setup: restart WSL asks first: « %s »" % str(main.confirm_dialog.dialog_text).replace("\n", " / "))
			await shot("setup-restart-wsl")
			main.confirm_dialog.hide()
			main.confirm_done.call()
			await wait(0.4)
			var asks: String = main.ask_dialog.title
			main.ask_dialog.hide()
			main.ask_done.call("yes")
			await wait(0.4)
			report.append("setup: then « %s »; a wrong word: commands run: %s | status line: « %s »" % [asks, ran.filter(func(c: String) -> bool: return c.begins_with("wsl.exe --")), main.status_label.text])
			_find_button(main.content, "Restart WSL…").pressed.emit()
			await wait(0.4)
			main.confirm_dialog.hide()
			main.confirm_done.call()
			await wait(0.4)
			main.ask_dialog.hide()
			main.ask_done.call("restart")
			await wait(0.2)
			while main.setup_restart != null or main.setup_thread != null:
				await process_frame
			await wait(0.5)
			report.append("setup: the word typed: commands run: %s | status line: « %s »" % [ran.filter(func(c: String) -> bool: return c.begins_with("wsl.exe --")), main.status_label.text])
			main.setup_probe.runner = func(a: Array) -> Dictionary:
				return {"code": 0, "out": win if str(a[0]) == "powershell.exe" else doc}
			# tmux and git are missing: the page offers to install them, shows the command, and runs it in a terminal here.
			# A stand-in plays the package manager: nothing is installed on this display.
			var installed := [false]
			main.setup_probe.runner = func(a: Array) -> Dictionary:
				return {"code": 0, "out": win if str(a[0]) == "powershell.exe" else (doc if installed[0] else doc.replace("tmux=/usr/bin/tmux|3.4", "tmux=|").replace("git=/usr/bin/git|2.43.0", "git=|"))}
			main.engine.connected = false
			main._setup_read()
			while main.setup_thread != null:
				await process_frame
			await wait(0.2)
			main._layout_view()
			await wait(0.2)
			report.append("setup: tmux and git missing: %s | offered: « %s » | shown: « %s »" % [_setup_marks(), _find_button(main.content, "Install tmux, git") != null, _setup_text("setup_install.sh")])
			await shot("setup-missing")
			main.setup_install_argv = func(packages: Array) -> Array:
				return ["bash", "-c", "echo '→ apt-get update'; sleep 0.6; echo 'Get:1 http://archive.ubuntu.com/ubuntu noble InRelease [256 kB]'; sleep 0.6; echo '→ apt-get install -y %s'; sleep 0.8; echo 'Setting up tmux (3.4-1ubuntu0.1) ...'; echo 'Setting up git (1:2.43.0-1ubuntu7.3) ...'; sleep 0.6; echo; echo 'Installed: %s'" % [" ".join(packages), " ".join(packages)]]
			main._layout_view()
			await wait(0.2)
			_find_button(main.content, "Install tmux, git").pressed.emit()
			await wait(1.6)
			var mid: String = main.setup_term.get_screen_text().strip_edges().replace("\n", " / ")
			report.append("setup: installing: the terminal is on the page: %s, running: %s | it shows: « %s »" % [main.setup_term.is_inside_tree() and main.setup_term.get_parent() != main.parking, main.setup_term.is_running(), mid.left(90)])
			await shot("setup-installing")
			installed[0] = true
			while main.setup_term.is_running():
				await process_frame
			await wait(0.6)
			while main.setup_thread != null:
				await process_frame
			await wait(1.0)
			report.append("setup: installed: %s | the terminal says: « %s » | status line: « %s » | engine answers: %s" % [_setup_marks(), str(main.setup_term.get_screen_text()).strip_edges().get_slice("\n", str(main.setup_term.get_screen_text()).strip_edges().get_slice_count("\n") - 1), main.status_label.text, main.engine.connected])
			_find_button(main.content, "Hide this terminal").pressed.emit()
			await wait(0.3)
			report.append("setup: the terminal hidden: %s" % (not is_instance_valid(main.setup_term)))
			main.setup_install_argv = Callable()
			# WSL is not installed: Windows answers, and nothing is asked of WSL
			var asked := []
			main.setup_probe.runner = func(a: Array) -> Dictionary:
				asked.append(str(a[0]))
				return {"code": 0, "out": "#windows 0\nbuild=26100\nvirt_firmware=True\nhypervisor=False\nservice=False\n#end 0\n"}
			main.engine.connected = false
			await main._setup_check_again()
			await wait(0.2)
			report.append("setup: WSL missing: %s | asked: %s | « %s »" % [_setup_marks(), ", ".join(asked), _setup_text("wsl --install")])
			await shot("setup-no-wsl")
			# the engine is down (its process is gone, its port closed): « Check again » starts it
			main.setup_probe.runner = func(a: Array) -> Dictionary:
				var here: bool = main.engine.connected
				return {"code": 0, "out": win if str(a[0]) == "powershell.exe" else (doc if here else doc.replace("engine-process=4242|", "engine-process=|").replace("engine-port=open|", "engine-port=|"))}
			main._setup_read()
			while main.setup_thread != null:
				await process_frame
			await wait(0.2)
			report.append("setup: engine down: %s | « %s »" % [_setup_marks(), _setup_text("not running")])
			await shot("setup-engine-down")
			await main._setup_check_again()
			while main.setup_thread != null:
				await process_frame
			await wait(0.3)
			report.append("setup: after « Check again »: %s | status line: « %s » | engine answers: %s" % [_setup_marks(), main.status_label.text, main.engine.connected])
		"speed":  # Loop 33: how long the common gestures take with 6, 12 and 20 sessions (numbers in the report, no picture)
			var ids: Array = made.values()
			await _speed(ids)
			for i in 14:
				var r: Dictionary = await main.engine.call_api("POST", "/sessions", {"name": "Task %02d" % (i + 1), "tool": "shell" if i % 4 == 3 else "claude",
					"cwd": code.path_join(["acme-store", "orbit-api", "pixel-forge"][i % 3]), "group": ["Acme Store", "Orbit API", "Pixel Forge"][i % 3], "brain": false})
				ids.append(str(r.get("id", "")))
				if ids.size() in [12, 20]:
					await wait(2.5)
					await main.refresh()
					await _speed(ids)
		"permissions":  # Loop 24: the level at creation, its confirmation, the badge on the card
			await main.engine.call_api("POST", "/sessions", {"name": "Night refactor", "tool": "claude", "cwd": code.path_join("pixel-forge"), "group": "Pixel Forge", "brain": true, "level": "full"})
			await main.engine.call_api("POST", "/sessions", {"name": "Careful fix", "tool": "claude", "cwd": code.path_join("orbit-api"), "group": "Orbit API", "brain": true, "level": "ask"})
			await main.refresh()
			main.set_view("focus")
			main.select(made["Checkout flow"])
			await wait(2.0)
			await main._open_new("", "claude")
			await wait(0.5)
			main.f_name.text = "Night refactor"
			main.f_level.select(3)
			await wait(0.4)
			await shot("level-form")
			main.new_dialog.hide()
			main._create()
			await wait(0.6)
			await shot("level-confirm")
			main.confirm_dialog.hide()
			await wait(0.4)
			await shot("level-badges")
		"permissions-change":  # Loop 27: an open agent's level, changed and applied on the same conversation
			var careful: Dictionary = await main.engine.call_api("POST", "/sessions", {"name": "Careful fix", "tool": "claude", "cwd": code.path_join("orbit-api"), "group": "Orbit API", "brain": true, "level": "ask", "access": "contained"})
			await main.refresh()
			main.set_view("focus")
			main.select(str(careful["id"]))
			await wait(2.0)
			main._open_permissions(str(careful["id"]))
			await wait(0.5)
			await shot("permissions-change")
			main.perm_dialog.hide()
		"permissions-overview":  # Loop 31: every agent and what it may do
			await main.engine.call_api("POST", "/sessions", {"name": "Careful fix", "tool": "claude", "cwd": code.path_join("orbit-api"), "group": "Orbit API", "brain": true, "level": "ask", "access": "contained"})
			await main.engine.call_api("POST", "/sessions", {"name": "Night refactor", "tool": "claude", "cwd": code.path_join("pixel-forge"), "group": "Pixel Forge", "brain": true, "level": "full", "access": "readonly"})
			await main.refresh()
			main.set_view("permissions")
			await wait(2.0)
			await shot("permissions-overview")
		"approvals":  # Loop 23: Approve answers at once and the card leaves; ✕ hides a request from the queue only
			main.set_view("focus")
			main.select(made["Checkout flow"])
			await wait(2.0)
			await shot("queue-before")
			var appr := _find_button(main.queue_box, "Approve")
			if appr:
				appr.pressed.emit()
			await wait(0.35)
			await shot("approve-feedback")
			await wait(2.5)
			var x := _find_button(main.queue_box, "✕")
			if x:
				x.pressed.emit()
			await wait(0.6)
			await shot("queue-dismissed")
		"approvals-site":  # the website: the agent that waits, its question in its terminal, then Approve from the list
			main.set_view("focus")
			main.select(made["Flaky tests"])
			await wait(3.0)
			await shot("approvals-wait")
			var ap := _find_button(main.queue_box, "Approve")
			if ap:
				ap.pressed.emit()
			await wait(0.35)
			await shot("approvals-done")
		"brain-visible":  # the Brain made visible: the badge, the ✦ lights, the header pill and the panel
			main.set_view("focus")
			main.select(made["Checkout flow"])
			await main.refresh_brain()
			await wait(2.0)
			await main.refresh_brain()
			await shot("brain-lights")
			await main._show_brain_panel()
			await wait(1.0)
			await shot("brain-panel")
			main._toggle_brain_panel()
		"new-session":
			main.select(made["Checkout flow"])
			await wait(2.0)
			await main._open_new("", "claude")
			await wait(0.6)
			main.f_name.text = "Checkout, second pass"
			main.f_cwd.text = "~/code/acme-store"
			main.f_brain.button_pressed = true
			main.f_document.button_pressed = true
			main.f_worktree.button_pressed = true
			await wait(0.6)
			await shot("new-session")
			main.new_dialog.hide()
		"agents":
			var lead: Dictionary = await main.engine.call_api("POST", "/sessions", {"name": "Release lead", "tool": "claude", "cwd": code.path_join("orbit-api"), "group": "Orbit API", "brain": true})
			_map(str(lead["id"]), "lead-done")
			# what the lead's start_session does through Agent Manager's MCP server
			var h1: Dictionary = await main.engine.call_api("POST", "/sessions", {"name": "Helper · tests", "tool": "shell", "cwd": code.path_join("orbit-api"), "group": "Orbit API", "parent": lead["id"]})
			var h2: Dictionary = await main.engine.call_api("POST", "/sessions", {"name": "Helper · changelog", "tool": "shell", "cwd": code.path_join("orbit-api"), "group": "Orbit API", "parent": lead["id"]})
			await wait(1.5)
			_state(str(lead["id"]), "claude", DONE)
			await main.engine.call_api("POST", "/sessions/%s/send" % h1["id"], {"text": "clear; python3 -m unittest -v 2>&1"})
			await main.engine.call_api("POST", "/sessions/%s/send" % h2["id"], {"text": "clear; git log --format='- %s (%h)' --color=always"})
			await wait(1.5)
			await main.refresh()
			main.grid_ids = [str(lead["id"]), str(h1["id"]), str(h2["id"]), made["Rate limiter"]]
			main.selected = str(lead["id"])
			main.set_view("grid")
			await wait(4.0)
			await main.refresh()
			await shot("agents")
		"trust":  # Loop 55: a session that waits for Claude Code's trust question, and the owner's policy in Repos
			var ids := {}
			for p in ["acme-store", "orbit-api"]:
				var r: Dictionary = await main.engine.call_api("POST", "/repos", {"url": "git@github.com:acme/%s.git" % p, "local_path": code.path_join(p)})
				await main.engine.call_api("POST", "/repos/%s/check" % r["id"], {})
				ids[p] = str(r["id"])
			var pol: Dictionary = await main.engine.call_api("POST", "/workspace-trust", {"repos": [ids["acme-store"]], "provisioned": true})
			report.append("trust: policy %s" % JSON.stringify(pol))
			await main.engine.call_api("POST", "/groups", {"name": "Orbit API"})
			var asks: Dictionary = await main.engine.call_api("POST", "/sessions", {"name": "First session", "tool": "claude", "repo": ids["orbit-api"], "group": "Orbit API", "brain": false})
			_map(str(asks["id"]), "trust-question")
			await wait(3.0)
			await main.refresh()
			var seen: Dictionary = await main.engine.call_api("GET", "/sessions/%s" % asks["id"])
			var tr: Dictionary = await main.engine.call_api("GET", "/sessions/%s/trust" % asks["id"])
			report.append("trust: activity « %s » · %s | launch %s" % [seen.get("activity", ""), seen.get("message", ""), JSON.stringify(tr.get("launch", {}))])
			main.set_view("focus")
			main.select(str(asks["id"]))
			await wait(6.0)
			await main.refresh()
			await wait(1.0)
			await shot("trust-asks")
			main.set_view("repos")
			await main._load_github()
			await wait(2.5)
			await shot("trust-repos")
		"repos":  # the Repos page as lines (2026-11-12): GitHub and Azure DevOps side by side, what needs a hand first and unfolded, the slow facts read aside, the form that says what an address will be
			var remotes := OS.get_environment("SHOWCASE_REMOTES")
			OS.execute("git", ["clone", "-q", "--bare", remotes.path_join("acme-store.git"), remotes.path_join("client-portal")])  # the stand-in ssh serves the fictional Azure DevOps repository from it
			var ids := {}
			for p in ["acme-store", "orbit-api"]:
				var r: Dictionary = await main.engine.call_api("POST", "/repos", {"url": "git@github.com:acme/%s.git" % p, "local_path": code.path_join(p)})
				await main.engine.call_api("POST", "/repos/%s/check" % r["id"], {})
				ids[p] = str(r["id"])
			var az: Dictionary = await main.engine.call_api("POST", "/repos", {"url": "git@ssh.dev.azure.com:v3/acme/Client%20Portal/client-portal", "local_path": ""})
			await main.engine.call_api("POST", "/repos/%s/check" % az["id"], {})
			var az_new: Dictionary = await main.engine.call_api("POST", "/repos", {"url": "git@ssh.dev.azure.com:v3/acme/Back%20Office/billing-api", "local_path": ""})
			var gh_new: Dictionary = await main.engine.call_api("POST", "/repos", {"url": "git@github.com:acme/pixel-forge.git", "local_path": code.path_join("pixel-forge")})
			report.append("repos: Azure DevOps: key « %s… », opens « %s », its page %s | checked through the stand-in: %s" % [str(az["public_key"]).left(7), az["key_scope"], az["key_page"], (await main.engine.call_api("GET", "/repos"))["repos"].filter(func(x: Dictionary) -> bool: return x["id"] == az["id"])[0]["status"]])
			# sessions on two of them, so the lines have their dots: an agent at work, an agent that waits, a shell
			# The two agents each work in a branch and a folder of their own (a worktree); the shell in the main folder.
			# Then some history for the map: commits in each branch, and one on main after they left it.
			for made_on in [["acme-store", "Gift cards", "claude", true], ["acme-store", "Tax rules", "claude", true], ["acme-store", "A look around", "shell", false], ["orbit-api", "Retry budget", "codex", false]]:
				await main.engine.call_api("POST", "/sessions", {"name": made_on[1], "tool": made_on[2], "repo": ids[made_on[0]], "group": "Repositories", "brain": false, "worktree": made_on[3]})
			# where each branch is checked out is asked of the engine; git is only ever run inside the fictional home
			var first_map: Dictionary = await main.engine.call_api("GET", "/repos/%s/branches" % ids["acme-store"])
			var commit := func(folder: String, message: String) -> void:
				if folder != "" and folder.begins_with(code.get_base_dir()) and DirAccess.dir_exists_absolute(folder):
					OS.execute("git", ["-C", folder, "-c", "user.name=dev", "-c", "user.email=dev@example.com", "commit", "-q", "--allow-empty", "-m", message])
			for br in first_map.get("branches", []):
				if str(br["name"]).contains("gift"):
					for i in 5:
						commit.call(str(br["worktree"]), "Gift card redemption, step %d" % (i + 1))
				elif str(br["name"]).contains("tax"):
					commit.call(str(br["worktree"]), "Tax rules per region")
			for m in ["Bump the test runner", "Fix a typo in the README"]:
				commit.call(code.path_join("acme-store"), m)
			if code.path_join("acme-store").begins_with(code.get_base_dir()):
				OS.execute("git", ["-C", code.path_join("acme-store"), "branch", "spike/checkout-v2", "HEAD~2"])
				OS.execute("git", ["-C", code.path_join("acme-store"), "-c", "user.name=dev", "-c", "user.email=dev@example.com", "commit", "-q", "--allow-empty", "-m", "Release notes"])
			await wait(2.5)
			await main.refresh()
			var asked_at := Time.get_ticks_msec()
			var listed: Dictionary = await main.engine.call_api("GET", "/repos")
			report.append("repos: the list of %d answered in %d ms" % [listed["repos"].size(), Time.get_ticks_msec() - asked_at])
			main.repos_open[str(gh_new["id"])] = false  # one of the two that wait is folded by hand, for the picture's length
			main.set_view("repos")
			for i in 60:  # the folders are read aside: the lines follow
				await wait(0.25)
				if not main.repos_cache.is_empty() and main.repos_cache.all(func(x: Dictionary) -> bool: return (x["busy"] as Array).is_empty()):
					break
			await wait(1.3)
			var now := Time.get_unix_time_from_system()
			var lines := []
			for x in RepoView.order(main.repos_cache):
				lines.append("%s %s | %s | %s | %s | %s" % [RepoView.mark(RepoView.level(x)), x["name"], RepoView.host_label(x), RepoView.key_cell(x, now)["text"].get_slice(" · ", 0), RepoView.opens_cell(x), RepoView.folder_cell(x)["text"]])
			report.append("repos: %s" % main.repos_summary.text)
			for l in lines:
				report.append("repos:   " + l)
			var head: Array = main.repos_list.find_child("RepoHead", true, false).get_children().filter(func(n: Node) -> bool: return n is Label).map(func(n: Node) -> String: return (n as Label).text)
			var by_id := {}
			for x in main.sessions:
				by_id[str(x["id"])] = x
			var pieces := {}
			for n in main.repos_list.find_children("*", "Control", true, false):
				var what: String = str(n.get_script().resource_path).get_file() if n.get_script() != null else ""
				if what == "repo_widgets.gd":
					pieces[n.get_class()] = int(pieces.get(n.get_class(), 0)) + 1
			var store: Dictionary = main.repos_cache.filter(func(x: Dictionary) -> bool: return x["name"] == "acme-store")[0]
			report.append("repos: tiles: %s" % " | ".join(RepoView.tiles(main.repos_cache, by_id).map(func(t: Dictionary) -> String: return "%s %s (%s)" % [t["label"], t["value"], t["note"]])))
			report.append("repos: drawn pieces on the page: %d | acme-store's dots: %s | started, 14 days: %s" % [main.repos_list.find_children("*", "Control", true, false).filter(func(n: Node) -> bool: return n.has_method("base")).size(),
				", ".join(RepoView.session_dots(store, by_id).map(func(d: Dictionary) -> String: return "%s:%s" % [d["name"], d["activity"]])), str(RepoView.started_days(store, now))])
			var unfolded := []
			for c in main.repos_list.get_children():
				if str(c.name).begins_with("Repo_") and c.find_children("*", "LineEdit", true, false).size() > 0:
					unfolded.append(main.repos_cache.filter(func(x: Dictionary) -> bool: return "Repo_" + str(x["id"]) == str(c.name))[0]["name"])
			report.append("repos: columns: %s | unfolded: %s | the form is folded away: %s | the bar: %s" % [", ".join(head), ", ".join(unfolded), not main.repos_form.visible, main.view_buttons["repos"].text])
			report.append("repos: the Azure DevOps line says where the key goes: « %s »" % _setup_text("SSH public keys › New Key").left(90))
			await shot("repos-lines")
			# a line is folded and unfolded by its name
			var name_btn: Button = null
			for b in main.repos_list.find_children("*", "Button", true, false):
				if (b as Button).text == "acme-store":
					name_btn = b
			name_btn.pressed.emit()
			for i in 40:  # the engine reads the branches from the folder: the map comes when it has
				await wait(0.25)
				if main.repos_branches.has(ids["acme-store"]):
					break
			await wait(0.5)
			report.append("repos: a click on « acme-store »: unfolded: %s | its public key is shown: %s" % [main.repos_open.get(ids["acme-store"], false), main.repos_list.find_child("Repo_" + ids["acme-store"], true, false).find_children("*", "LineEdit", true, false).size() == 1])
			var live := {}
			for x in main.sessions:
				live[str(x["id"])] = x
			var map: Dictionary = RepoView.metro(main.repos_branches[ids["acme-store"]], live)
			var drawn: Node = main.repos_list.find_child("Metro_" + ids["acme-store"], true, false)
			report.append("repos: the map of its branches is drawn: %s | base « %s » with %d session in its folder | lines: %s | merged, not drawn: %d" % [drawn != null, map["base"]["name"], map["base"]["dots"].size(),
				" ; ".join(map["lines"].map(func(l: Dictionary) -> String: return "%s ↑%d ↓%d%s%s" % [l["name"], l["ahead"], l["behind"], " folder" if l["worktree"] != "" else "", (" " + ",".join(l["dots"].map(func(d: Dictionary) -> String: return d["name"]))) if not l["dots"].is_empty() else ""])), map["merged"]])
			# a click on a line whose session runs shows that session
			var lane := InputEventMouseButton.new()
			lane.position = Vector2(200, drawn.lane_y(0))
			lane.button_index = MOUSE_BUTTON_LEFT
			lane.pressed = true
			var tip_words: String = drawn._get_tooltip(lane.position)
			report.append("repos: the pointer on the first line says: « %s »" % tip_words.replace("\n", " / ").left(150))
			await shot("repos")  # the website's picture: the lines, and one unfolded on the map of its branches
			# the form: an address being typed says what it will be; a web address is answered with its SSH form
			_find_button(main.content, "+ Connect a repository").pressed.emit()
			await wait(0.3)
			var address: LineEdit = main.content.find_child("RepoAddress", true, false)
			var hint: Label = main.content.find_child("RepoHint", true, false)
			address.text = "git@ssh.dev.azure.com:v3/acme/Design/handbook"
			address.text_changed.emit(address.text)
			await wait(0.2)
			report.append("repos: an Azure DevOps address typed: « %s »" % hint.text.left(110))
			await shot("repos-form")
			address.text = "https://dev.azure.com/acme/Design/_git/handbook"
			address.text_changed.emit(address.text)
			for o in main.content.find_children("*", "OptionButton", true, false):
				(o as OptionButton).select(1)
				(o as OptionButton).item_selected.emit(1)
			_find_button(main.content, "+ Add the repository").pressed.emit()
			await wait(0.8)
			report.append("repos: a web address given: nothing added (%d repositories) | the field now holds « %s »" % [main.repos_cache.size(), address.text])
			_find_button(main.content, "Check all").pressed.emit()
			await wait(0.3)
			var checking: int = main.repos_cache.filter(func(x: Dictionary) -> bool: return (x["busy"] as Array).has("key")).size()
			for i in 60:
				await wait(0.25)
				if main.repos_cache.all(func(x: Dictionary) -> bool: return (x["busy"] as Array).is_empty()):
					break
			report.append("repos: « Check all »: %d keys being checked at once (the two that wait are left alone) | afterwards: %s" % [checking, main.repos_summary.text])
		"brain-keys":
			# the Keys tab: the keys this computer keeps, then the Second Brain keys, one per agent session
			main.set_view("keys")
			await wait(3.0)
			await shot("brain-keys")
		"review":
			var repo := code.path_join("acme-store")
			_write(repo.path_join("src/checkout/giftcard.ts"), "export interface GiftCard { code: string; balance: number }\n\nexport function redeemGiftCard(total: number, card: GiftCard) {\n  const applied = Math.min(total, card.balance);\n  return { applied, remaining: total - applied, card: { ...card, balance: card.balance - applied } };\n}\n")
			_write(repo.path_join("tests/giftcard.test.ts"), "import { redeemGiftCard } from \"../src/checkout/giftcard\";\n\ntest(\"takes no more than the balance\", () => {\n  const r = redeemGiftCard(80, { code: \"GIFT-1234\", balance: 50 });\n  expect(r.applied).toBe(50);\n  expect(r.remaining).toBe(30);\n});\n")
			_write(repo.path_join("README.md"), "# Acme Store\nA small storefront: catalogue, cart and checkout.\n\nGift cards are redeemed at checkout, never for more than their balance.\n")
			var sid: String = made["Checkout flow"]
			main.select(sid)
			await wait(1.0)
			main.set_view("review")
			await wait(1.5)
			await main.engine.call_api("POST", "/sessions/%s/comments" % sid, {"path": "src/checkout/giftcard.ts", "line": 4, "code": "  const applied = Math.min(total, card.balance);", "text": "Round to cents: totals come in as floats"})
			await main.engine.call_api("POST", "/sessions/%s/comments" % sid, {"path": "src/checkout/giftcard.ts", "line": 5, "code": "  return { applied, remaining: total - applied, card: { ...card, balance: card.balance - applied } };", "text": "Also refuse an expired card"})
			await main._load_review()
			for i in main.review_files.item_count:
				if main.review_files.get_item_text(i).contains("giftcard.ts") and not main.review_files.get_item_text(i).contains("test"):
					main.review_file = i
					main.review_files.select(i)
			main._render_review_file()
			await wait(1.2)
			await shot("review")
		"voice":
			main.select(made["Checkout flow"])
			await wait(2.5)
			_hold("dictate")
			main.take["texts"] = ["Add a gift card to the checkout, redeemed at payment."]
			main._take_show(main.take)
			main.voice_meter.value = 0.62
			await wait(0.6)
			await shot("voice")
			main.dictation.recording = false
			main.voice_live.visible = false
			main.voice_overlay.visible = false
			await main.run_voice_command("approve Flaky tests")
			await wait(0.8)
			await shot("voice-confirm")
			main.confirm_dialog.hide()
		"sandboxes":
			var a: Dictionary = await main.engine.call_api("POST", "/sessions", {"name": "Load tests", "tool": "claude", "cwd": "~", "group": "Orbit API", "brain": false})
			var b: Dictionary = await main.engine.call_api("POST", "/sessions", {"name": "Asset bake", "tool": "shell", "cwd": "~", "group": "Pixel Forge"})
			_map(str(a["id"]), "limiter-question")
			var o := []
			OS.execute("python3", [ProjectSettings.globalize_path("res://").path_join("../tools/demo_sandboxes.py"), OS.get_environment("AGMGD_HOME"), str(a["id"]), str(b["id"])], o)
			await main.refresh()
			main.set_view("sandboxes")
			await wait(3.0)
			await main._load_sandboxes()
			await wait(2.5)
			var over: Dictionary = await main.engine.call_api("GET", "/sandboxes", null, true, 60.0)
			var inv: Dictionary = over["inventory"]
			var life: Node = main.sbx_box.find_child("Sandbox_old-5e21", true, false)
			report.append("sandboxes: one line per sandbox, the destroyed one too: %s | %s | at Fly.io: %s" % [life != null,
				" ; ".join(SandboxView.order(inv["sandboxes"]).map(func(x: Dictionary) -> String: return "%s: %s, %d runs, %s, %s" % [SandboxView.name_of(x), SandboxView.state_of(x)["text"], x["runs"].size(), HostView.span(float(x["run_seconds"])), SandboxView.money(float(x["cost_usd"]))])),
				" | ".join(SandboxView.tiles(inv).map(func(t: Dictionary) -> String: return "%s %s" % [t["label"], t["value"]]))])
			var cards: Node = main.sbx_box.find_child("SandboxSizes", true, false)
			report.append("sandboxes: sizes on the page: %s | %s" % [cards != null, " ; ".join(over["sizes"]["sizes"].map(func(x: Dictionary) -> String: return "%s $%.2f" % [x["id"], x["month"]]))])
			report.append("sandboxes: the destroyed one's line says: « %s »" % str((life.get_child(0).get_child(0).get_child(0) as Control).tooltip_text).replace("\n", " / ").left(170))
			await shot("sandboxes")
			# a size chosen on its card: the next sandboxes get it, and the estimate follows
			(main.sbx_box.find_child("SandboxSizes", true, false)).picked.emit("shared-cpu-2x-2048")
			await wait(2.0)
			var again: Dictionary = await main.engine.call_api("GET", "/sandboxes", null, true, 60.0)
			report.append("sandboxes: a card clicked: chosen « %s », estimate $%.2f a month | the region's caveat: « %s »" % [again["sizes"]["chosen"], again["estimate"]["per_month_on"], str(again["sizes"]["region_note"]).left(60)])
			var scroller: ScrollContainer = main.sbx_box.get_parent()
			scroller.scroll_vertical = int(maxf(0.0, (main.sbx_box.find_child("SandboxSizes", true, false) as Control).global_position.y - main.sbx_box.global_position.y - 400.0))
			await wait(0.5)
			await shot("sandbox-sizes")
			await main.engine.call_api("POST", "/sandboxes/size", {"size": "shared-cpu-1x-1024"})
		"sandbox-ports":  # Loop 38: a sandbox's port on localhost. Fly.io, ssh and the sandbox are stand-ins (nothing leaves this computer); the relay, its counting and the page are the real ones. A small web server here stands for a dashboard in the sandbox.
			var pa: Dictionary = await main.engine.call_api("POST", "/sessions", {"name": "Load tests", "tool": "claude", "cwd": "~", "group": "Orbit API", "brain": false})
			var pb: Dictionary = await main.engine.call_api("POST", "/sessions", {"name": "Asset bake", "tool": "shell", "cwd": "~", "group": "Pixel Forge"})
			OS.execute("python3", [ProjectSettings.globalize_path("res://").path_join("../tools/demo_sandboxes.py"), OS.get_environment("AGMGD_HOME"), str(pa["id"]), str(pb["id"])], [])
			var site := OS.get_environment("STANDIN_SS").get_base_dir().path_join("dashboard")
			DirAccess.make_dir_recursive_absolute(site)
			var page := FileAccess.open(site.path_join("index.html"), FileAccess.WRITE)
			page.store_string("<title>Sales, this week</title><h1>Sales, this week</h1>" + "<p>a line of the dashboard</p>".repeat(300))
			page.close()
			var inside := 18501
			var web := OS.create_process("python3", ["-m", "http.server", str(inside), "--bind", "127.0.0.1", "--directory", site])
			var ss := FileAccess.open(OS.get_environment("STANDIN_SS"), FileAccess.WRITE)
			ss.store_string("LISTEN 0 128 0.0.0.0:2222 0.0.0.0:* users:((\"sshd\",pid=41,fd=3))\nLISTEN 0 5 127.0.0.1:8765 0.0.0.0:* users:((\"sshd\",pid=77,fd=9))\nLISTEN 0 511 0.0.0.0:%d 0.0.0.0:* users:((\"streamlit\",pid=412,fd=6))\nLISTEN 0 5 127.0.0.1:8000 0.0.0.0:* users:((\"python3\",pid=500,fd=3))\n" % inside)
			ss.close()
			var hl := FileAccess.open(OS.get_environment("STANDIN_HEALTH"), FileAccess.WRITE)
			hl.store_string("MemTotal:        1009636 kB\nMemFree:          211208 kB\nMemAvailable:     604580 kB\n---\n0.42 0.31 0.12 1/97 2231\n---\n5123.40 9001.11\n---\nFilesystem      1-blocks       Used  Available Capacity Mounted on\n/dev/vdb     8350298112 2147483648 5771362304      28% /\n")
			hl.close()
			# the stand-in sandbox moves: its processors, memory, network and programs change every second, as a
			# real one at work would (only for the pictures: the reading and the drawing are the real ones)
			var mover := OS.create_process("python3", ["-c", """
import math, sys, time
path = sys.argv[1]
busy = idle = rx = tx = 0
for i in range(600):
    load = 0.35 + 0.3 * math.sin(i / 6.0) + (0.25 if 12 < i % 40 < 22 else 0.0)
    busy += int(200 * load); idle += int(200 * (1 - load))
    rx += int(40000 + 30000 * abs(math.sin(i / 4.0))); tx += int(6000 + 4000 * abs(math.cos(i / 5.0)))
    used = int(380000 + 60000 * math.sin(i / 9.0))
    text = (f"MemTotal: 1009636 kB\\nMemFree: 211208 kB\\nMemAvailable: {1009636 - used} kB\\n---\\n{load * 2:.2f} 0.31 0.12 1/97 2231\\n---\\n5123.40 9001.11\\n---\\n"
            "Filesystem 1-blocks Used Available Capacity Mounted on\\n/dev/vdb 8350298112 2147483648 5771362304 28% /\\n---\\n"
            f"cpu  {busy} 0 0 {idle} 0 0 0 0 0 0\\n---\\n  eth0: {rx} 1 0 0 0 0 0 0 {tx} 1 0 0 0 0 0 0\\n---\\n"
            f"    412 streamlit       {60 * load:.1f} 182340\\n    300 claude           {12 * load:.1f} 465788\\n    655 python3          3.1  48120\\n     41 sshd             0.0  7400\\n---\\n2\\n")
    open(path + ".tmp", "w").write(text)
    import os; os.replace(path + ".tmp", path)
    time.sleep(1.0)
""", OS.get_environment("STANDIN_HEALTH")])
			await main.refresh()
			main.sbx_open["a1c4e9f2"] = true   # its line unfolded: its card, with its tunnel and ports
			main.set_view("sandboxes")
			await wait(3.0)
			var sbid := "a1c4e9f2"
			report.append("ports: before: « %s » | a button to connect: %s" % [SandboxView.link_of(main.sbx_tunnels.get(sbid, {}))["text"], _find_button(main.content, "Connect") != null])
			await main._sbx_tunnel_do(sbid, "tunnel/connect")
			await wait(0.5)
			var seen: Array = SandboxView.port_rows(main.sbx_tunnels.get(sbid, {}))
			report.append("ports: connected: « %s » | what listens there: %s | how it is doing: %s" % [SandboxView.link_of(main.sbx_tunnels[sbid])["text"],
				" ; ".join(seen.map(func(x: Dictionary) -> String: return SandboxView.port_words(x))), ", ".join(SandboxView.health_words(main.sbx_tunnels[sbid].get("health", {})).map(func(f: Array) -> String: return "%s %s" % [f[0], f[1]]))])
			await wait(30.0)   # the curves fill: a reading every few seconds
			await main._sbx_tunnel_ask(sbid)
			var hh: Dictionary = main.sbx_tunnels[sbid].get("health", {})
			report.append("ports: health: %d readings in the curves | processors %s | in %s/s | busiest « %s » | drawn: %s" % [hh.get("history", []).size(), str(hh.get("cpu")), SandboxView.rate(float(hh.get("rx_rate", 0) if hh.get("rx_rate") != null else 0)),
				str(hh.get("procs", [{}])[0].get("name", "")), main.content.find_child("Health_" + sbid, true, false) != null])
			await main._sbx_tunnel_do(sbid, "ports/%d/open" % inside, {"label": "streamlit"})
			await wait(0.5)
			var brought: Dictionary = SandboxView.port_rows(main.sbx_tunnels[sbid])[0]
			report.append("ports: « Bind to a public URL » beside « Bring it to my localhost » (Loop 48): %s" % (_find_button(main.sbx_tunnel_boxes[sbid], "Bind to a public URL") != null))
			# the page is asked for a few times a second for a while, as a browser left on a dashboard would
			var fetch := OS.create_process("python3", ["-c", "import time, urllib.request\nfor i in range(60):\n    urllib.request.urlopen('%s/', timeout=5).read()\n    time.sleep(0.15)\n" % str(brought["address"])])
			await wait(4.0)
			await main._sbx_tunnel_ask(sbid)
			await wait(0.4)
			var now_row: Dictionary = SandboxView.port_rows(main.sbx_tunnels[sbid])[0]
			var got := []
			OS.execute("python3", ["-c", "import urllib.request; print(urllib.request.urlopen('%s/', timeout=5).read()[:30].decode())" % str(brought["address"])], got)
			report.append("ports: brought here: « %s » | the page through it starts with: « %s » | something passes: sent %s, received %s, rates above zero: %s | the wire is drawn: %s" % [SandboxView.port_words(now_row),
				"".join(got).strip_edges(), int(now_row["sent"]) > 0, int(now_row["received"]) > 5000, float(now_row["received_rate"]) > 0.0, main.content.find_child("Wire_" + sbid, true, false) != null])
			# a SOCKS proxy, and a rule: a program of this computer that the sandbox may reach
			await main._sbx_tunnel_do(sbid, "socks/open")
			var service := OS.create_process("python3", ["-m", "http.server", "18600", "--bind", "127.0.0.1", "--directory", site])
			await wait(0.6)
			await main.engine.call_api("POST", "/sandboxes/%s/back/18600/open" % sbid, {"there": 18601, "label": "my local service"})
			var from_inside := []
			OS.execute("python3", ["-c", "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:18601/', timeout=5).read()[:30].decode())"], from_inside)
			await main._sbx_tunnel_ask(sbid)
			await wait(0.4)
			report.append("ports: « %s » | %s | from inside the sandbox, this computer's program answers: « %s »" % [SandboxView.link_of(main.sbx_tunnels[sbid])["text"],
				" ; ".join(SandboxView.extra_rows(main.sbx_tunnels[sbid]).map(func(e: Dictionary) -> String: return str(e["words"]).left(70))), "".join(from_inside).strip_edges()])
			# the buttons stay the same while figures move: a click is never swallowed by a rebuild
			var a_button: Button = _find_button(main.sbx_tunnel_boxes[sbid], "Disconnect")
			var page_first: Node = main.sbx_box.get_child(0)
			await wait(8.0)
			report.append("ports: after eight seconds of new figures, the same buttons: %s, the same page: %s | the charts kept moving: %d readings" % [is_instance_valid(a_button) and a_button.is_inside_tree(),
				is_instance_valid(page_first) and page_first.is_inside_tree(), main.sbx_tunnels[sbid].get("health", {}).get("history", []).size()])
			var left_w: float = (main.sbx_box.find_child("SandboxLeft", true, false) as Control).size.x
			var right_w: float = (main.sbx_box.find_child("SandboxRight", true, false) as Control).size.x
			report.append("ports: the page in two columns: left %d px, right %d px, of %d | the page is no wider than its window: %s" % [int(left_w), int(right_w), int(main.sbx_box.size.x), main.sbx_box.get_combined_minimum_size().x <= main.sbx_box.size.x + 1.0])
			await wait(0.4)
			await shot("sandbox-ports")
			# the connection falls (its process is killed): it is said, and it comes back by itself with what it carried
			var master := int(FileAccess.get_file_as_string(OS.get_environment("AGMGD_HOME").path_join("runtime/carrier-%s.sock.pid" % sbid)))
			OS.kill(master)
			await wait(4.0)
			await main._sbx_tunnel_ask(sbid)
			var fell: String = SandboxView.link_of(main.sbx_tunnels[sbid])["text"]
			for i in 40:
				await wait(0.5)
				await main._sbx_tunnel_ask(sbid)
				if str(main.sbx_tunnels[sbid].get("state", "")) == "open":
					break
			await wait(1.5)  # what it carried is opened again just after the connection itself
			await main._sbx_tunnel_ask(sbid)
			var again := []
			OS.execute("python3", ["-c", "import urllib.request; print(len(urllib.request.urlopen('%s/', timeout=5).read()) > 1000)" % str(brought["address"])], again)
			report.append("ports: the connection fell: « %s » | back by itself: %s, with %d channels | the page comes again on the same address: %s" % [fell.left(80), str(main.sbx_tunnels[sbid].get("state", "")) == "open", main.sbx_tunnels[sbid].get("ports", []).size(), "".join(again).strip_edges()])
			OS.kill(service)
			await main._sbx_tunnel_do(sbid, "ports/%d/pause" % inside)
			await wait(0.4)
			var refused := []
			var code := OS.execute("python3", ["-c", "import urllib.request; urllib.request.urlopen('%s/', timeout=3).read()" % str(brought["address"])], refused, true)
			report.append("ports: paused: « %s » | the page no longer comes: %s" % [SandboxView.port_words(SandboxView.port_rows(main.sbx_tunnels[sbid])[0]), code != 0])
			await main._sbx_tunnel_do(sbid, "tunnel/disconnect")
			await wait(0.4)
			report.append("ports: disconnected: « %s »" % SandboxView.link_of(main.sbx_tunnels.get(sbid, {}))["text"])
			OS.kill(fetch)
			OS.kill(web)
			OS.kill(mover)
		"latency":  # how long a click waits before the page answers: first frame drawn, and until its content is in. The stand-in Fly.io answers after 1.5 s, as a real one may
			OS.execute("python3", [ProjectSettings.globalize_path("res://").path_join("../tools/demo_sandboxes.py"), OS.get_environment("AGMGD_HOME"), str(made["Checkout flow"]), str(made["Sparks"])], [])
			for p in ["acme-store", "orbit-api"]:
				await main.engine.call_api("POST", "/repos", {"url": "git@github.com:acme/%s.git" % p, "local_path": code.path_join(p)})
			await main.refresh()
			for pass_n in 2:
				for v in ["sandboxes", "repos", "setup", "usage", "keys", "permissions", "history", "board", "grid", "focus"]:
					var clicked := Time.get_ticks_msec()
					main.set_view(v)
					await process_frame
					var first := Time.get_ticks_msec() - clicked
					var filled := -1
					for i in 400:
						if main.content.get_child_count() > 0 and main.content.find_children("*", "Label", true, false).size() > 3:
							filled = Time.get_ticks_msec() - clicked
							break
						await process_frame
					report.append("latency: round %d · %s: first frame %d ms, content in %d ms" % [pass_n + 1, v, first, filled])
					await wait(2.5)
			for route in ["/sessions", "/permissions", "/repos", "/sandboxes", "/host", "/usage", "/history", "/keys"]:
				var a2 := Time.get_ticks_msec()
				await main.engine.call_api("GET", route, null, true, 60.0)
				report.append("latency: the engine answers %s in %d ms" % [route, Time.get_ticks_msec() - a2])
			# where the time goes: the drawing of each page alone, and the longest frame in the three seconds after
			for v in ["permissions", "board", "sandboxes", "board", "permissions"]:
				main.view = v
				var a := Time.get_ticks_usec()
				main._layout_view()
				var drawn_us := Time.get_ticks_usec() - a
				var worst := 0
				var before := Time.get_ticks_msec()
				var until := before + 3000
				while Time.get_ticks_msec() < until:
					await process_frame
					var now_ms := Time.get_ticks_msec()
					worst = maxi(worst, now_ms - before)
					before = now_ms
				report.append("latency: %s drawn in %d ms; longest frame after it: %d ms" % [v, drawn_us / 1000, worst])
			# a click on a session that has no terminal yet: the list and the header answer at once, a loader shows
			var fresh: Dictionary = await main.engine.call_api("POST", "/sessions", {"name": "Fresh one", "tool": "shell", "cwd": "~", "group": "Orbit API"})
			await main.refresh()
			await wait(1.0)
			var at := Time.get_ticks_msec()
			main.select(str(fresh["id"]))
			var header_ms := Time.get_ticks_msec() - at
			var loader: bool = main.content.get_children().any(func(n: Node) -> bool: return not n.is_queued_for_deletion() and "words" in n)   # the loader (an inner class: its script has no path of its own)
			var named: bool = main.header_name.text.contains("Fresh one")
			var shown := -1
			for i in 300:
				await process_frame
				if main.terms.has(str(fresh["id"])) and is_instance_valid(main.terms[str(fresh["id"])]) and main.terms[str(fresh["id"])].is_inside_tree():
					shown = Time.get_ticks_msec() - at
					break
			report.append("latency: a click on a session without a terminal: header named at once: %s (%d ms), a loader meanwhile: %s, the terminal in %d ms" % [named, header_ms, loader, shown])
			main.set_view("sandboxes")
			await wait(4.0)
			var line: Node = main.sbx_box.find_child("Sandbox_a1c4e9f2", true, false)
			var arrow: Button = null
			for b in line.find_children("*", "Button", true, false):
				if (b as Button).text == "▸":
					arrow = b
			var t1 := Time.get_ticks_msec()
			arrow.pressed.emit()
			await process_frame
			var unfolded: bool = main.sbx_box.find_child("Sandbox_a1c4e9f2", true, false).find_children("*", "Button", true, false).any(func(b: Node) -> bool: return (b as Button).text == "▾")
			report.append("latency: a sandbox's line unfolded in %d ms (unfolded: %s)" % [Time.get_ticks_msec() - t1, unfolded])
		"open-size":  # owner, 2026-11-14: « quand on les ouvre il y a comme une latence, puis… poup, ça change tout seul ». Every size a session's terminal takes, from its start until it is shown and settled: each change makes tmux and the agent draw everything again
			var one: Dictionary = await main.engine.call_api("POST", "/sessions", {"name": "First", "tool": "shell", "cwd": "~", "group": "Orbit API"})
			var two: Dictionary = await main.engine.call_api("POST", "/sessions", {"name": "Second", "tool": "shell", "cwd": "~", "group": "Orbit API"})
			await main.refresh()
			main.set_view("focus")
			await wait(1.0)
			for pass_n in 2:
				var sid := str(one["id"]) if pass_n == 0 else str(two["id"])
				var seen := []
				main.select(sid)
				for i in 300:
					await process_frame
					if main.terms.has(sid) and is_instance_valid(main.terms[sid]):
						break
				var t: Control = main.terms[sid]
				seen.append(t.size)
				t.resized.connect(func() -> void: seen.append(t.size))
				await wait(3.0)
				var cells := seen.map(func(v: Vector2) -> String: return "%dx%d" % [int(v.x), int(v.y)])
				report.append("open-size: « %s » opened: the terminal took %d size(s): %s" % ["First" if pass_n == 0 else "Second", seen.size(), " → ".join(cells)])
			# back and forth: a session shown again should not change size
			var back := []
			var t1: Control = main.terms[str(one["id"])]
			t1.resized.connect(func() -> void: back.append(t1.size))
			for k in 3:
				main.select(str(one["id"]))
				await wait(1.0)
				main.select(str(two["id"]))
				await wait(1.0)
			report.append("open-size: switching three times between them, « First » changed size %d time(s)" % back.size())
			await shot("open-size")
		"sandbox-sessions":  # Loop 40: several sessions on one cloud sandbox, each its own terminal in the machine
			var a: Dictionary = await main.engine.call_api("POST", "/sessions", {"name": "Backend", "tool": "claude", "cwd": "~", "group": "Orbit API", "brain": false})
			var b: Dictionary = await main.engine.call_api("POST", "/sessions", {"name": "Asset bake", "tool": "shell", "cwd": "~", "group": "Pixel Forge"})
			var c: Dictionary = await main.engine.call_api("POST", "/sessions", {"name": "Frontend", "tool": "codex", "cwd": "~", "group": "Orbit API", "brain": false})
			var d: Dictionary = await main.engine.call_api("POST", "/sessions", {"name": "Logs and psql", "tool": "shell", "cwd": "~", "group": "Orbit API"})
			_map(str(a["id"]), "limiter-question")
			var home := OS.get_environment("AGMGD_HOME")
			OS.execute("python3", [ProjectSettings.globalize_path("res://").path_join("../tools/demo_sandboxes.py"), home, str(a["id"]), str(b["id"]), str(c["id"]), str(d["id"])], [])
			await main.refresh()
			main.set_view("sandboxes")
			await wait(3.0)
			await main._load_sandboxes()
			await wait(2.0)
			var line: Node = main.sbx_box.find_child("Sandbox_a1c4e9f2", true, false)
			for btn in line.find_children("*", "Button", true, false):
				if (btn as Button).text == "▸":
					(btn as Button).pressed.emit()
			await wait(1.5)
			var over: Dictionary = await main.engine.call_api("GET", "/sandboxes", null, true, 60.0)
			var row: Dictionary = (over["sandboxes"] as Array).filter(func(x: Dictionary) -> bool: return str(x["id"]) == "a1c4e9f2")[0]
			var adds: Array = main.sbx_box.find_children("*", "Button", true, false).filter(func(x: Node) -> bool: return (x as Button).text.begins_with("+ "))
			var lst: Dictionary = await main.engine.call_api("GET", "/sessions")
			var hosts: Array = (lst["sessions"] as Array).filter(func(x: Dictionary) -> bool: return str(x.get("host", "")) == "sandbox").map(func(x: Dictionary) -> String: return "%s (%s)" % [x["name"], "first" if x["sandbox"]["first"] else "added"])
			report.append("sandbox-sessions: the engine lists %d sessions on a1c4e9f2 | in the session list as sandbox sessions: %s | add buttons: %s" % [
				(row["sessions"] as Array).size(), ", ".join(hosts), ", ".join(adds.map(func(x: Node) -> String: return (x as Button).text))])
			var head: Node = null
			for l in main.sbx_box.find_children("*", "Label", true, false):
				if (l as Label).text.begins_with("Sessions on this machine"):
					head = l
			report.append("sandbox-sessions: the card's block: %s" % (str((head as Label).text) if head else "MISSING"))
			if head:
				var scroller: ScrollContainer = main.sbx_box.get_parent()
				scroller.scroll_vertical = int(maxf(0.0, (head as Control).global_position.y - main.sbx_box.global_position.y - 330.0))
			await wait(0.8)
			await shot("sandbox-sessions")
		"cloud", "online":  # Loop 48: one ☁ Cloud page (sandboxes and Online machines), a public URL per machine bound on a port
			var a: Dictionary = await main.engine.call_api("POST", "/sessions", {"name": "Load tests", "tool": "claude", "cwd": "~", "group": "Orbit API", "brain": false})
			var b: Dictionary = await main.engine.call_api("POST", "/sessions", {"name": "Asset bake", "tool": "shell", "cwd": "~", "group": "Pixel Forge"})
			var c: Dictionary = await main.engine.call_api("POST", "/sessions", {"name": "Shop", "tool": "claude", "cwd": "~", "brain": false})
			var d: Dictionary = await main.engine.call_api("POST", "/sessions", {"name": "Blog", "tool": "codex", "cwd": "~", "brain": false})
			var e1: Dictionary = await main.engine.call_api("POST", "/sessions", {"name": "API", "tool": "claude", "cwd": "~", "brain": false})
			var e2: Dictionary = await main.engine.call_api("POST", "/sessions", {"name": "Status page", "tool": "shell", "cwd": "~"})
			_map(str(c["id"]), "limiter-question")
			var home := OS.get_environment("AGMGD_HOME")
			var tools := ProjectSettings.globalize_path("res://").path_join("../tools/")
			OS.execute("python3", [tools.path_join("demo_sandboxes.py"), home, str(a["id"]), str(b["id"])], [])
			OS.execute("python3", [tools.path_join("demo_online.py"), home, str(c["id"]), str(d["id"]), str(e1["id"]), str(e2["id"])], [])
			await main.engine.call_api("POST", "/secrets", {"name": "STRIPE_KEY", "value": "demo-not-a-key"})
			await main.engine.call_api("POST", "/secrets", {"name": "DATABASE_URL", "value": "demo-not-a-key"})
			await main.engine.call_api("POST", "/repos", {"url": "git@github.com:dev/shop.git", "local_path": ""})
			await main.refresh()
			main.set_view("online")   # the old page's name leads to ☁ Cloud
			await wait(3.0)
			await main._load_sandboxes()
			await wait(2.0)
			var names: Array = (main.sbx_box.find_children("Sandbox_*", "", true, false) as Array).map(func(x: Node) -> String: return str(x.name).trim_prefix("Sandbox_"))
			var labels: Array = main.sbx_box.find_children("*", "Label", true, false).map(func(x: Node) -> String: return (x as Label).text)
			report.append("cloud: the view is « %s », its button « %s » | one line per machine: %s | public badges: %s" % [main.view,
				str(main.MANAGERS.filter(func(m: Array) -> bool: return m[0] == "sandboxes")[0][1]), ", ".join(names),
				", ".join(labels.filter(func(t: String) -> bool: return t.begins_with("PUBLIC")))])
			report.append("cloud: no Online button any more: %s" % main.MANAGERS.all(func(m: Array) -> bool: return m[0] != "online"))
			await shot("cloud")
			main.sbx_open["c51e0a77"] = true   # the public one unfolded: its door drawn, port 3000 bound
			main._render_sandboxes(main.sbx_last)
			await wait(1.2)
			var card: Node = main.sbx_box.find_child("Online_c51e0a77", true, false)
			var doors: Array = main.sbx_box.find_children("*", "Control", true, false).filter(func(x: Node) -> bool: return x.get_script() == OnlineWidgetsRef.Door)
			report.append("cloud: shop's card: %s, doors drawn: %d, door relay: %s, Unbind offered: %s" % [card != null, doors.size(),
				doors.any(func(x: Node) -> bool: return bool(x.get("relay"))), _find_button(card, "Unbind the public URL") != null if card else false])
			if card:
				var scroller: ScrollContainer = main.sbx_box.get_parent()
				scroller.scroll_vertical = int(maxf(0.0, (card as Control).global_position.y - main.sbx_box.global_position.y - 120.0))
			await wait(0.8)
			await shot("cloud-door")
			main.sbx_open["c51e0a77"] = false
			main.sbx_open["d903b2f1"] = true   # the private one: its door barred, « Bind a port to the public URL… »
			main._render_sandboxes(main.sbx_last)
			await wait(1.2)
			var priv: Node = main.sbx_box.find_child("Online_d903b2f1", true, false)
			var bind: Button = _find_button(priv, "Bind a port to the public URL…") if priv else null
			report.append("cloud: blog's card: %s, Bind offered: %s" % [priv != null, bind != null])
			if priv:
				var scroller2: ScrollContainer = main.sbx_box.get_parent()
				scroller2.scroll_vertical = int(maxf(0.0, (priv as Control).global_position.y - main.sbx_box.global_position.y - 120.0))
			await wait(0.6)
			await shot("cloud-private")
			main._cloud_bind(main.sbx_last["sandboxes"].filter(func(x: Dictionary) -> bool: return str(x["id"]) == "d903b2f1")[0], 4000)
			await wait(0.8)
			report.append("cloud: binding asks first: %s" % main.confirm_dialog.visible)
			await shot("cloud-bind")
			main.confirm_dialog.hide()
			# the form: a machine with a name, a volume (or none), a repository, secrets
			main.sbx_open["d903b2f1"] = false
			main.online_form_open = true
			main._render_sandboxes(main.sbx_last)
			await wait(1.5)
			var mk: Node = main.sbx_box.find_child("OnlineMake", true, false)
			report.append("cloud: the new machine form in step 2: %s" % (mk != null))
			if mk:
				var scroller3: ScrollContainer = main.sbx_box.get_parent()
				scroller3.scroll_vertical = int(maxf(0.0, (mk as Control).global_position.y - main.sbx_box.global_position.y - 420.0))
			await wait(0.6)
			await shot("cloud-new")
			main.online_form_open = false
		"github":  # Loop 42: GitHub's CLI under Repos (a stand-in gh, always: AGMGD_GH and GH_STANDIN from tools/showcase.sh)
			var ghf := FileAccess.open(OS.get_environment("GH_STANDIN"), FileAccess.WRITE)
			ghf.store_string(JSON.stringify({"logged_in": true, "account": "dev", "where": "keyring", "scopes": ["repo", "read:org", "gist"], "repos": {"dev/shop": []}}))
			ghf.close()
			var r: Dictionary = await main.engine.call_api("POST", "/repos", {"url": "git@github.com:dev/shop.git", "local_path": ""})
			main.repos_open[str(r["id"])] = true
			main.set_view("repos")
			await wait(3.0)
			await main._load_github(true)
			main.repos_gh_form = true
			main._render_github()
			await wait(1.0)
			var band: Node = main.find_child("GitHubCLI", true, false)
			var texts: Array = band.find_children("*", "Label", true, false).map(func(x: Node) -> String: return (x as Label).text)
			var buttons: Array = main.content.find_children("*", "Button", true, false).map(func(x: Node) -> String: return (x as Button).text)
			report.append("github: band: %s | buttons: %s" % [" ; ".join(texts.filter(func(t: String) -> bool: return t.begins_with("●") or t.begins_with("○"))),
				", ".join(buttons.filter(func(t: String) -> bool: return t in ["Log out…", "Log in with gh…", "+ New repository on GitHub", "Create and connect", "Add it with gh"]))])
			await shot("github")
			var d: Dictionary = await main.engine.call_api("POST", "/repos/%s/deploy-key" % r["id"], {"write": true}, true, 60.0)
			report.append("github: Add it with gh: found %s, write %s" % [d.get("deploy_key", {}).get("found"), d.get("deploy_key", {}).get("write")])
		"experts":  # Loop 44: experts and their skills (a demo library: nothing is downloaded)
			OS.execute("python3", [ProjectSettings.globalize_path("res://").path_join("../tools/demo_experts.py"), OS.get_environment("AGMGD_HOME")], [])
			await main.engine.call_api("POST", "/secrets", {"name": "DISCORD_BOT_TOKEN", "value": "demo-not-a-key"})
			await main.engine.call_api("POST", "/repos", {"url": "git@github.com:dev/shop.git", "local_path": ""})
			await main.engine.call_api("POST", "/experts/starters", {})
			await main.engine.call_api("POST", "/experts", {"name": "discord", "title": "Discord", "glyph": "◎", "tool": "claude",
				"context": "You run our Discord bots: slash commands, roles, moderation. Test on the test server first, never on the community one.",
				"skills": ["own/discord-moderation", "anthropic/mcp-builder"], "secrets": ["DISCORD_BOT_TOKEN"]})
			main.set_view("experts")
			await wait(3.0)
			await main._load_experts()
			main.exp_launch = "discord"
			main._render_experts()
			await wait(1.2)
			var cards: Array = main.exp_box.find_children("Expert_*", "", true, false)
			report.append("experts: %d experts drawn, launch panel: %s, launch enabled: %s" % [cards.size(), main.exp_box.find_child("ExpertLaunch", true, false) != null,
				not (main.exp_box.find_child("ExpertGo", true, false) as Button).disabled])
			await shot("experts")
			main.exp_tab = "skills"
			main.exp_launch = ""
			main._render_experts()
			await wait(1.2)
			var faces: Array = main.exp_box.find_children("Skill_*", "", true, false)
			report.append("experts: skills tab: %d skill cards, source band: %s" % [faces.size(), main.exp_box.find_child("Source_anthropic", true, false) != null])
			await shot("experts-skills")
			main._read_skill("anthropic/pdf")
			await wait(1.0)
			report.append("experts: a skill read: %s" % (main.exp_reader != null and main.exp_reader.visible))
			main.exp_reader.hide()
		"clients":  # Loop 50: clients from outside (ChatGPT through OpenAI's tunnel), on the Connect page
			# Loop 51c: a connected repository, so a session in it can be lent
			await main.engine.call_api("POST", "/repos", {"url": "git@github.com:acme/pixel-forge.git", "local_path": code.path_join("pixel-forge")})
			var repos_r: Dictionary = await main.engine.call_api("GET", "/repos")
			var rids: Array = (repos_r.get("repos", []) as Array).map(func(x: Dictionary) -> String: return str(x["id"]))
			var gpt: Dictionary = await main.engine.call_api("POST", "/mcp-clients", {"name": "ChatGPT", "level": "drive", "cap": "edits", "repos": rids.slice(0, 1)})
			await main.engine.call_api("POST", "/mcp-clients", {"name": "Claude Desktop", "level": "read"})
			# one call, so its tunnel's dots travel in the picture
			var tok := FileAccess.get_file_as_string(OS.get_environment("AGMGD_HOME").path_join("mcp-clients/%s.token" % str(gpt.get("id", ""))))
			var http := HTTPRequest.new()
			main.add_child(http)
			http.request("http://127.0.0.1:%d/client/sessions" % main.engine.port, ["Authorization: Bearer " + tok])
			await http.request_completed
			# Loop 51c: a session lent to ChatGPT, which takes it (attach_session)
			var lent_s: Dictionary = await main.engine.call_api("POST", "/sessions", {"name": "Release notes", "tool": "claude",
				"repo": rids[0] if not rids.is_empty() else "", "level": "edits", "group": "Website"})
			if lent_s.has("id"):
				await main.engine.call_api("POST", "/mcp-clients/%s/lend" % str(gpt.get("id", "")), {"session": str(lent_s["id"])})
				http.request("http://127.0.0.1:%d/client/sessions/%s/attach" % [main.engine.port, str(lent_s["id"])],
					["Authorization: Bearer " + tok, "Content-Type: application/json"], HTTPClient.METHOD_POST, "{}")
				await http.request_completed
			http.queue_free()
			main.set_view("connect")
			await wait(2.0)
			var sc: ScrollContainer = main.clients_box.get_parent().get_parent()
			sc.scroll_vertical = 100000
			await wait(0.6)
			for c in main.clients_last.get("clients", []):
				report.append("clients: %s profile %s legacy %s lent %s" % [c["name"], JSON.stringify(c.get("profile", {})), c.get("profile_legacy", ""),
					JSON.stringify((c.get("lent", []) as Array).map(func(x: Dictionary) -> String: return "%s attached %s" % [x["session_id"], x["attached"]]))])
			report.append("clients: %d drawn: %s" % [main.clients_last.get("clients", []).size(),
				" | ".join((main.clients_last.get("clients", []) as Array).map(func(c: Dictionary) -> String: return "%s %s %s calls %d repos %d" % [c["name"], c["level"], c["cap"], int(c.get("calls", 0)), (c.get("repos", []) as Array).size()]))])
			await shot("clients")
		"stopped":  # Loop 51a: a session stopped, with who, when and why in its header (the owner's Stop here)
			await main.engine.call_api("POST", "/sessions/%s/stop" % made["Sparks"], {"reason": "paused for the review"})
			await main.refresh()
			main.select(made["Sparks"])
			await wait(1.5)
			report.append("stopped: state « %s »" % main.header_state.text)
			await shot("stopped")
		"mcp":  # Loop 49a: the owner's MCP servers (demo ones; a stand-in on this computer answers the live Test)
			var res_dir := ProjectSettings.globalize_path("res://")
			var fake := OS.create_process("python3", [res_dir.path_join("../tools/showcase/fake_mcp.py"), "18793"])
			OS.execute("python3", [res_dir.path_join("../tools/demo_mcp.py"), OS.get_environment("AGMGD_HOME")], [])
			await main.engine.call_api("POST", "/mcp", {"name": "notes", "url": "http://localhost:18793/mcp", "note": "my notes, on this computer"})
			await main.engine.call_api("POST", "/sessions/%s/mcps" % made["Checkout flow"], {"names": ["loop0", "notes"]})
			await main.engine.call_api("POST", "/sessions/%s/mcps" % made["Sparks"], {"names": ["loop0"]})
			await main.engine.call_api("POST", "/sessions/%s/mcps" % made["Docs refresh"], {"names": ["files"]})
			await main.refresh()
			main.set_view("mcp")
			await wait(2.5)
			main._mcp_test("notes", null)
			await wait(0.25)
			await main._load_mcp()
			await wait(2.5)
			var cards: Array = main.mcp_box.find_children("Mcp_*", "", true, false)
			var notes: Dictionary = main.mcp_last.filter(func(x: Dictionary) -> bool: return str(x["name"]) == "notes")[0]
			report.append("mcp: %d cards drawn; notes tested live: %s (%s)" % [cards.size(), McpViewRef.state(notes), McpViewRef.words(notes, Time.get_unix_time_from_system())])
			report.append("mcp: tiles: " + " | ".join(McpViewRef.tiles(main.mcp_last, main.sessions).map(func(t: Dictionary) -> String: return "%s %s" % [t["label"], t["value"]])))
			await shot("mcp")
			var loop0: Dictionary = main.mcp_last.filter(func(x: Dictionary) -> bool: return str(x["name"]) == "loop0")[0]
			await main._open_new("", "claude", "loop0", McpViewRef.first_prompt(loop0, "a habit tracker for my team"))
			await wait(1.5)
			var ticked: Array = main._ticked_mcps()
			report.append("mcp: New session from loop0: ticked %s, first message « %s », words « %s »" % [ticked, main.f_first.text, main.f_mcps_words.text])
			await shot("mcp-new-session")
			main.f_where.select(1)   # Loop 49b: on a cloud machine, those on the internet go
			main.f_where.item_selected.emit(1)
			for c in main.f_mcps.get_children():
				if c is CheckBox and str(c.text) == "notes":
					c.button_pressed = true
			await wait(0.8)
			report.append("mcp: New session on a cloud machine: words « %s », first message editable: %s" % [main.f_mcps_words.text, main.f_first.editable])
			await shot("mcp-cloud")
			main.new_dialog.hide()
			# Loop 49c: the Loop 0 expert, made of the loop0 server, starts with it connected
			var st: Dictionary = await main.engine.call_api("POST", "/experts/starters", {})
			main.set_view("experts")
			await wait(2.5)
			await main._load_experts()
			main.exp_launch = "loop0"
			main._render_experts()
			await wait(1.2)
			report.append("mcp: starters made: %s; Loop 0 expert drawn: %s" % [st.get("made", []), main.exp_box.find_child("Expert_loop0", true, false) != null])
			await shot("experts-loop0")
			OS.kill(fake)
		"machine-request":  # Loop 46: an agent asks for a cloud machine; the owner decides in « They wait for you »
			var a: Dictionary = await main.engine.call_api("POST", "/sessions", {"name": "Load tests", "tool": "claude", "cwd": "~", "group": "Orbit API", "brain": false})
			var b: Dictionary = await main.engine.call_api("POST", "/sessions", {"name": "Asset bake", "tool": "shell", "cwd": "~", "group": "Pixel Forge"})
			var lead: Dictionary = await main.engine.call_api("POST", "/sessions", {"name": "loop0", "tool": "shell", "cwd": "~", "group": "Orbit API"})
			OS.execute("python3", [ProjectSettings.globalize_path("res://").path_join("../tools/demo_sandboxes.py"), OS.get_environment("AGMGD_HOME"), str(a["id"]), str(b["id"])], [])
			var req: Dictionary = await main.engine.call_api("POST", "/sessions/%s/machine-requests" % lead["id"], {"kind": "create",
				"params": {"kind": "online", "online_name": "loop0", "name": "loop0", "port": 8080, "tool": "claude"}})
			await main.refresh()
			await wait(2.5)
			var yes: Node = main.find_child("MachineApprove", true, false)
			report.append("machine-request: asked: %s · in the queue with Approve: %s" % [str(req.get("what", req.get("error", ""))).left(120), yes != null])
			await shot("machine-request")
		"smooth":  # is the app still fluid: frame times on each page, what a few clicks leave behind (nodes, reload loops), with a running sandbox connected and a dashboard in it
			var pa: Dictionary = await main.engine.call_api("POST", "/sessions", {"name": "Load tests", "tool": "shell", "cwd": "~", "group": "Orbit API", "brain": false})
			var pb: Dictionary = await main.engine.call_api("POST", "/sessions", {"name": "Asset bake", "tool": "shell", "cwd": "~", "group": "Pixel Forge"})
			OS.execute("python3", [ProjectSettings.globalize_path("res://").path_join("../tools/demo_sandboxes.py"), OS.get_environment("AGMGD_HOME"), str(pa["id"]), str(pb["id"])], [])
			var hl := FileAccess.open(OS.get_environment("STANDIN_HEALTH"), FileAccess.WRITE)
			hl.store_string("MemTotal: 1009636 kB\nMemAvailable: 604580 kB\n---\n0.42 0.31 0.12 1/97 2231\n---\n5123.40 9001.11\n---\nF\n/dev/vdb 8350298112 2147483648 5771362304 28% /\n---\ncpu  1000 0 500 8500 0 0 0 0 0 0\n---\n  eth0: 1000 1 0 0 0 0 0 0 500 1 0 0 0 0 0 0\n---\n    412 streamlit 38.5 182340\n---\n2\n")
			hl.close()
			var ss := FileAccess.open(OS.get_environment("STANDIN_SS"), FileAccess.WRITE)
			ss.store_string("LISTEN 0 5 127.0.0.1:8000 0.0.0.0:* users:((\"python3\",pid=500,fd=3))\n")
			ss.close()
			await main.refresh()
			var frames := func(label: String, secs: float) -> void:
				var times := []
				var before := Time.get_ticks_usec()
				var until := Time.get_ticks_msec() + int(secs * 1000)
				while Time.get_ticks_msec() < until:
					await process_frame
					var now_us := Time.get_ticks_usec()
					times.append((now_us - before) / 1000.0)
					before = now_us
				times.sort()
				var avg := 0.0
				for t in times:
					avg += t
				avg /= maxf(times.size(), 1)
				report.append("smooth: %s: %d frames, average %.1f ms, 95 %% under %.1f ms, longest %.1f ms | nodes %d, orphans %d" % [label, times.size(), avg,
					times[int(times.size() * 0.95)], times[-1], int(Performance.get_monitor(Performance.OBJECT_NODE_COUNT)), int(Performance.get_monitor(Performance.OBJECT_ORPHAN_NODE_COUNT))])
			main.select(made["Checkout flow"])
			await wait(2.0)
			await frames.call("focus, before anything", 6.0)
			main.set_view("sandboxes")
			await wait(3.0)
			await frames.call("sandboxes, nothing open", 6.0)
			main.sbx_open["a1c4e9f2"] = true
			main._render_sandboxes(main.sbx_last)
			await main._sbx_tunnel_do("a1c4e9f2", "tunnel/connect")
			await wait(2.0)
			await frames.call("sandboxes, a sandbox unfolded and connected", 8.0)
			var reloads0: int = main.sbx_reloads
			for i in 8:
				main.sbx_open["b07d3e55"] = i % 2 == 0
				main._render_sandboxes(main.sbx_last)
				await wait(0.3)
			await wait(31.0)
			report.append("smooth: after eight clicks and 31 s, the page asked the engine %d times (one is expected)" % (main.sbx_reloads - reloads0))
			await frames.call("sandboxes, after the clicks", 6.0)
			main.set_view("focus")
			await wait(2.0)
			await frames.call("focus, after the sandboxes", 6.0)
		# ---- the showcase video (video-production/): steps filmed with SHOW_MOVIE, each mark is « mark <name> <frame> [x y w h] »
		"film-control":  # the control room: six sessions at work, in Grid, then Board, then Focus
			main.grid_ids = [made["Checkout flow"], made["Flaky tests"], made["Rate limiter"], made["Test runner"]]
			main.selected = made["Checkout flow"]
			main.set_view("grid")
			await wait(2.0)
			await main.refresh()
			_mark("grid")
			await wait(5.0)
			main.set_view("board")
			await wait(0.6)
			await main.refresh()
			_mark("board")
			await wait(4.0)
			main.set_view("focus")
			main.select(made["Checkout flow"])
			_mark("focus")
			await wait(4.0)
			_mark("end")
		"film-wsl":  # the computer's page: memory held by WSL and each session, the pointer goes over the bars
			main.select(made["Checkout flow"])
			await wait(1.0)
			var rec := ProjectSettings.globalize_path("res://").path_join("../tools/setup/recorded")
			var win := FileAccess.get_file_as_string(rec.path_join("windows-en.txt"))
			var doc := FileAccess.get_file_as_string(rec.path_join("doctor.txt"))
			main.setup_probe.on_windows = true
			main.setup_probe.runner = func(a: Array) -> Dictionary:
				return {"code": 0, "out": win if str(a[0]) == "powershell.exe" else doc}
			main._setup_read()
			while main.setup_thread != null:
				await process_frame
			await wait(0.6)
			var moment := int(Time.get_unix_time_from_system())
			main.setup_host = _made_up_host(moment)
			main._render_ground_button()
			await wait(1.0)
			_mark("focus", main.view_buttons["setup"])
			await wait(1.5)
			main.view_buttons["setup"].pressed.emit()
			while main.setup_thread != null:
				await process_frame
			await wait(0.3)
			main.setup_dash._timer.stop()
			main.setup_dash.bias = 0
			main.setup_host = _made_up_host(moment)
			main.setup_hist = _made_up_hour(moment)
			main._layout_view()
			main._render_ground_button()
			await wait(0.2)
			_mark("page")
			await wait(2.0)
			var chart: Control = null
			for n in main.content.find_children("*", "Control", true, false):
				if "hover_seg" in n:
					chart = n
			if chart != null:
				_mark("chart", chart)
				var r: Rect2 = chart.plot()
				var steps := 75
				for i in steps:  # the pointer slides along the bars, a little above their middle
					var mm := InputEventMouseMotion.new()
					var x: float = r.position.x + r.size.x * (0.35 + 0.55 * float(i) / steps)
					var col := int(floor((x - r.position.x) / (r.size.x / maxf(1.0, chart.bars.size()))))
					var list: Array = chart.pieces(clampi(col, 0, chart.bars.size() - 1))
					var y: float = r.end.y - 20.0
					if list.size() > 1:
						var box: Rect2 = list[1][0]
						y = box.get_center().y
					mm.position = Vector2(x, y)
					chart._gui_input(mm)
					await process_frame
				_mark("hovered", chart)
				await wait(2.0)
			_mark("end")
		"film-repos":  # repositories: GitHub and Azure DevOps, keys, branches in worktrees drawn as a metro map
			var remotes := OS.get_environment("SHOWCASE_REMOTES")
			OS.execute("git", ["clone", "-q", "--bare", remotes.path_join("acme-store.git"), remotes.path_join("client-portal")])
			var ids := {}
			for p in ["acme-store", "orbit-api"]:
				var r: Dictionary = await main.engine.call_api("POST", "/repos", {"url": "git@github.com:acme/%s.git" % p, "local_path": code.path_join(p)})
				await main.engine.call_api("POST", "/repos/%s/check" % r["id"], {})
				ids[p] = str(r["id"])
			var az: Dictionary = await main.engine.call_api("POST", "/repos", {"url": "git@ssh.dev.azure.com:v3/acme/Client%20Portal/client-portal", "local_path": ""})
			await main.engine.call_api("POST", "/repos/%s/check" % az["id"], {})
			await main.engine.call_api("POST", "/repos", {"url": "git@ssh.dev.azure.com:v3/acme/Back%20Office/billing-api", "local_path": ""})
			var gh_new: Dictionary = await main.engine.call_api("POST", "/repos", {"url": "git@github.com:acme/pixel-forge.git", "local_path": code.path_join("pixel-forge")})
			for made_on in [["acme-store", "Gift cards", "claude", true], ["acme-store", "Tax rules", "claude", true], ["acme-store", "A look around", "shell", false], ["orbit-api", "Retry budget", "codex", false]]:
				await main.engine.call_api("POST", "/sessions", {"name": made_on[1], "tool": made_on[2], "repo": ids[made_on[0]], "group": "Repositories", "brain": false, "worktree": made_on[3]})
			var first_map: Dictionary = await main.engine.call_api("GET", "/repos/%s/branches" % ids["acme-store"])
			var commit := func(folder: String, message: String) -> void:
				if folder != "" and folder.begins_with(code.get_base_dir()) and DirAccess.dir_exists_absolute(folder):
					OS.execute("git", ["-C", folder, "-c", "user.name=dev", "-c", "user.email=dev@example.com", "commit", "-q", "--allow-empty", "-m", message])
			for br in first_map.get("branches", []):
				if str(br["name"]).contains("gift"):
					for i in 5:
						commit.call(str(br["worktree"]), "Gift card redemption, step %d" % (i + 1))
				elif str(br["name"]).contains("tax"):
					commit.call(str(br["worktree"]), "Tax rules per region")
			for m in ["Bump the test runner", "Fix a typo in the README"]:
				commit.call(code.path_join("acme-store"), m)
			OS.execute("git", ["-C", code.path_join("acme-store"), "branch", "spike/checkout-v2", "HEAD~2"])
			OS.execute("git", ["-C", code.path_join("acme-store"), "-c", "user.name=dev", "-c", "user.email=dev@example.com", "commit", "-q", "--allow-empty", "-m", "Release notes"])
			await wait(2.0)
			await main.refresh()
			main.repos_open[str(gh_new["id"])] = false
			main.select(made["Checkout flow"])
			await wait(1.0)
			_mark("before", main.view_buttons["repos"])
			main.view_buttons["repos"].pressed.emit()
			for i in 60:
				await wait(0.25)
				if not main.repos_cache.is_empty() and main.repos_cache.all(func(x: Dictionary) -> bool: return (x["busy"] as Array).is_empty()):
					break
			await wait(0.5)
			_mark("list")
			await wait(3.0)
			var name_btn: Button = null
			for b in main.repos_list.find_children("*", "Button", true, false):
				if (b as Button).text == "acme-store":
					name_btn = b
			name_btn.pressed.emit()
			for i in 40:
				await wait(0.25)
				if main.repos_branches.has(ids["acme-store"]):
					break
			await wait(0.3)
			var row: Control = main.repos_list.find_child("Repo_" + ids["acme-store"], true, false)
			_mark("unfolded", row)
			var metro: Control = main.repos_list.find_child("Metro_" + ids["acme-store"], true, false)
			if metro != null:
				_mark("metro", metro)
			await wait(4.0)
			_mark("end")
		"film-sandbox":  # cloud sandboxes (Fly.io and the sandboxes are stand-ins: nothing is deployed, nothing is billed)
			var a: Dictionary = await main.engine.call_api("POST", "/sessions", {"name": "Load tests", "tool": "claude", "cwd": "~", "group": "Orbit API", "brain": false})
			var b: Dictionary = await main.engine.call_api("POST", "/sessions", {"name": "Asset bake", "tool": "shell", "cwd": "~", "group": "Pixel Forge"})
			_map(str(a["id"]), "limiter-question")
			OS.execute("python3", [ProjectSettings.globalize_path("res://").path_join("../tools/demo_sandboxes.py"), OS.get_environment("AGMGD_HOME"), str(a["id"]), str(b["id"])], [])
			await main.refresh()
			main.select(made["Checkout flow"])
			await wait(1.0)
			_mark("before", main.view_buttons["sandboxes"])
			main.view_buttons["sandboxes"].pressed.emit()
			await wait(1.0)
			await main._load_sandboxes()
			await wait(0.5)
			_mark("page")
			await wait(2.5)
			var cards: Control = main.sbx_box.find_child("SandboxSizes", true, false)
			_mark("sizes", cards)
			await wait(1.0)
			cards.picked.emit("shared-cpu-2x-2048")
			await wait(0.3)
			_mark("picked", cards)
			await wait(2.0)
			var deploy: Button = _find_button(main.content, "Deploy + agentic coding session")
			if deploy == null:
				deploy = _find_button(main.content, "☁ Deploy + agentic coding session")
			_mark("deploy", deploy)
			await wait(1.0)
			await main.engine.call_api("POST", "/sandboxes/size", {"size": "shared-cpu-1x-1024"})
			_mark("end")
		"film-brain":  # video V5: New session with the Second Brain, the REAL Claude Code (SHOWCASE_REAL_AGENT) documents its work to a real demo Second Brain (SHOW_BRAIN_HOME), approvals from the list
			main.set_view("focus")
			main.select(made["Checkout flow"])
			await main.refresh_brain()
			await wait(1.5)
			_mark("start")
			await main._open_new("", "claude")
			await wait(0.8)
			main.f_name.text = "Gift cards"
			main.f_cwd.text = "~/code/acme-store"
			main.f_brain.button_pressed = true
			main.f_document.button_pressed = true
			main.f_remote.button_pressed = false   # nothing goes to a Claude account's Remote Control from a demo
			await wait(1.2)
			_mark("dialog", main.new_dialog)
			var before := {}
			for s in main.sessions:
				before[str(s["id"])] = true
			main.new_dialog.get_ok_button().pressed.emit()
			var sid := ""
			for i in 80:
				await wait(0.1)
				await main.refresh()
				for s in main.sessions:
					if not before.has(str(s["id"])):
						sid = str(s["id"])
				if sid != "":
					break
			_map(sid, "real")
			report.append("film-brain: session %s" % sid)
			main.select(sid)
			# a folder Claude Code has not seen asks to be trusted first, with « No, exit » highlighted: Down, Enter
			for i in 60:
				await wait(0.5)
				var pv: Dictionary = await main.engine.call_api("GET", "/sessions/%s/preview?lines=40" % sid)
				var txt := str(pv.get("text", ""))
				if txt.contains("trust this folder"):
					await main.engine.call_api("POST", "/sessions/%s/keys" % sid, {"keys": ["Down", "Enter"]})
					await wait(2.0)
					break
				if txt.contains("? for shortcuts") or txt.contains("for shortcuts"):
					break
			await wait(3.0)
			_mark("ready")
			var pv0: Dictionary = await main.engine.call_api("GET", "/sessions/%s/preview?lines=30" % sid)
			report.append("film-brain: screen at ready:\n" + str(pv0.get("text", "")))
			await main.engine.call_api("POST", "/sessions/%s/send" % sid, {"text": "In README.md, add a short « Gift cards » section: a gift card never pays more than its balance, and what is left stays on the card. Then propose this decision to the Second Brain (propose_item) with your reason, and stop."})
			_mark("sent")
			var approvals := 0
			var proposed := false
			for i in int(OS.get_environment("FILM_WAIT") if OS.get_environment("FILM_WAIT") != "" else "600"):
				await wait(0.5)
				await main.refresh()
				var s: Dictionary = main._session(sid)
				var act := str(s.get("activity", ""))
				if act == "approval":
					var ap := _find_button(main.queue_box, "Approve")
					await wait(1.2)
					if ap:
						approvals += 1
						_mark("approve-%d" % approvals, ap)
						ap.pressed.emit()
						await wait(1.5)
				var pv2: Dictionary = await main.engine.call_api("GET", "/sessions/%s/preview?lines=60" % sid)
				if not proposed and (str(pv2.get("text", "")).contains("propose_item (MCP)") or (i > 4 and str(pv2.get("text", "")).contains("Called second-brain"))):
					proposed = true
					_mark("propose")
				if (act == "done" or (proposed and act in ["ready", "idle"])) and i > 20:
					break
				if i % 40 == 39:
					report.append("film-brain: t=%ds activity=%s\n%s" % [i / 2, act, str(pv2.get("text", "")).right(1500)])
			_mark("done")
			var pv3: Dictionary = await main.engine.call_api("GET", "/sessions/%s/preview?lines=80" % sid)
			report.append("film-brain: screen at done (%s):\n%s" % [str(main._session(sid).get("activity", "")), str(pv3.get("text", ""))])
			await wait(2.0)
			await main.refresh_brain()
			await main._show_brain_panel()
			await wait(3.0)
			_mark("panel")
			await wait(2.0)
			main._toggle_brain_panel()
			_mark("end")
		"film-approvals":  # video V5: an agent waits for an OK, its question in its terminal, Approve from the list
			main.set_view("focus")
			main.select(made["Checkout flow"])
			await wait(2.5)
			_mark("start")
			await wait(1.0)
			main.select(made["Flaky tests"])
			await wait(1.8)
			_mark("wait", main.queue_box)
			await wait(2.2)
			var fa := _find_button(main.queue_box, "Approve")
			_mark("approve", fa)
			if fa:
				fa.pressed.emit()
			await wait(2.5)
			_mark("end")
		"film-keys":  # video V5: Keys › Secrets with demonstration secrets (made-up values, a made-up journal of handovers)
			var gk := {"ELEVENLABS_API_KEY": ["Sparks"], "GITHUB_TOKEN": ["Checkout flow", "Flaky tests"], "DOTENV_PRIVATE_KEY": ["Rate limiter"], "STRIPE_TEST_KEY": []}
			var nk := {"ELEVENLABS_API_KEY": "voice for the demo video", "GITHUB_TOKEN": "read-only, acme-store", "DOTENV_PRIVATE_KEY": "orbit-api's .env.keys", "STRIPE_TEST_KEY": "test mode only"}
			for name in gk:
				await main.engine.call_api("POST", "/secrets", {"name": name, "value": "demo-%s-not-a-real-key" % name.to_lower(), "note": nk[name]})
			for name in gk:
				for who in gk[name]:
					var hk: Array = (main._session(made[who]).get("secrets", []) as Array).duplicate()
					hk.append(name)
					await main.engine.call_api("POST", "/sessions/%s/secrets" % made[who], {"names": hk})
			var jk := FileAccess.open(OS.get_environment("AGMGD_HOME").path_join("keys/secrets/journal.jsonl"), FileAccess.READ_WRITE)
			if jk != null:
				jk.seek_end()
				var nowk := Time.get_unix_time_from_system()
				var rk := RandomNumberGenerator.new()
				rk.seed = 39
				var lk := []
				for name in gk:
					for who in gk[name]:
						for day in 14:
							for k in rk.randi_range(0, 1 if day > 2 else 2):
								lk.append({"ts": nowk - day * 86400 - rk.randi_range(600, 80000), "name": name, "event": "given", "sid": made[who], "session": who})
				lk.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return float(a["ts"]) < float(b["ts"]))
				for e in lk.slice(maxi(0, lk.size() - 46)):
					jk.store_line(JSON.stringify(e))
				jk.close()
			await main.refresh()
			main.set_view("focus")
			main.select(made["Checkout flow"])
			await wait(2.0)
			_mark("before")
			main.set_view("keys")
			await wait(1.5)
			_mark("page", main.keys_list)
			await wait(4.0)
			_mark("end")
		"film-tunnel":  # a running sandbox's health, its tunnel: a port brought to localhost, a SOCKS proxy, a way back (stand-ins for Fly.io, ssh and the sandbox; the relay is the real one)
			var pa: Dictionary = await main.engine.call_api("POST", "/sessions", {"name": "Load tests", "tool": "claude", "cwd": "~", "group": "Orbit API", "brain": false})
			var pb: Dictionary = await main.engine.call_api("POST", "/sessions", {"name": "Asset bake", "tool": "shell", "cwd": "~", "group": "Pixel Forge"})
			OS.execute("python3", [ProjectSettings.globalize_path("res://").path_join("../tools/demo_sandboxes.py"), OS.get_environment("AGMGD_HOME"), str(pa["id"]), str(pb["id"])], [])
			var site := OS.get_environment("STANDIN_SS").get_base_dir().path_join("dashboard")
			DirAccess.make_dir_recursive_absolute(site)
			var page := FileAccess.open(site.path_join("index.html"), FileAccess.WRITE)
			page.store_string("<title>Sales, this week</title><h1>Sales, this week</h1>" + "<p>a line of the dashboard</p>".repeat(300))
			page.close()
			var inside := 18501
			var web := OS.create_process("python3", ["-m", "http.server", str(inside), "--bind", "127.0.0.1", "--directory", site])
			var ss := FileAccess.open(OS.get_environment("STANDIN_SS"), FileAccess.WRITE)
			ss.store_string("LISTEN 0 128 0.0.0.0:2222 0.0.0.0:* users:((\"sshd\",pid=41,fd=3))\nLISTEN 0 5 127.0.0.1:8765 0.0.0.0:* users:((\"sshd\",pid=77,fd=9))\nLISTEN 0 511 0.0.0.0:%d 0.0.0.0:* users:((\"streamlit\",pid=412,fd=6))\nLISTEN 0 5 127.0.0.1:8000 0.0.0.0:* users:((\"python3\",pid=500,fd=3))\n" % inside)
			ss.close()
			var mover := OS.create_process("python3", [ProjectSettings.globalize_path("res://").path_join("../video-production/scripts/standin_health.py"), OS.get_environment("STANDIN_HEALTH")])
			await wait(1.0)
			await main.refresh()
			main.sbx_open["a1c4e9f2"] = true
			main.set_view("sandboxes")
			await wait(2.0)
			var sbid := "a1c4e9f2"
			await main._sbx_tunnel_do(sbid, "tunnel/connect")
			await wait(12.0)   # the curves fill (game seconds; the stand-in moves in real seconds)
			await main._sbx_tunnel_ask(sbid)
			await wait(0.5)
			_mark("health", main.content.find_child("Health_" + sbid, true, false))
			await wait(3.0)
			await main._sbx_tunnel_do(sbid, "ports/%d/open" % inside, {"label": "streamlit"})
			await wait(0.5)
			var brought: Dictionary = SandboxView.port_rows(main.sbx_tunnels[sbid])[0]
			report.append("ports: « Bind to a public URL » beside « Bring it to my localhost » (Loop 48): %s" % (_find_button(main.sbx_tunnel_boxes[sbid], "Bind to a public URL") != null))
			var fetch := OS.create_process("python3", ["-c", "import time, urllib.request\nfor i in range(400):\n    urllib.request.urlopen('%s/', timeout=5).read()\n    time.sleep(0.15)\n" % str(brought["address"])])
			await wait(1.0)
			await main._sbx_tunnel_ask(sbid)
			_mark("port", main.sbx_tunnel_boxes.get(sbid))
			await wait(2.5)
			await main._sbx_tunnel_do(sbid, "socks/open")
			var service := OS.create_process("python3", ["-m", "http.server", "18600", "--bind", "127.0.0.1", "--directory", site])
			await wait(0.6)
			await main.engine.call_api("POST", "/sandboxes/%s/back/18600/open" % sbid, {"there": 18601, "label": "my local service"})
			await main._sbx_tunnel_ask(sbid)
			await wait(0.4)
			_mark("socks", main.sbx_tunnel_boxes.get(sbid))
			var wire: Control = main.content.find_child("Wire_" + sbid, true, false)
			if wire != null:
				_mark("wire", wire)
			for i in 10:
				await wait(0.5)
				await main._sbx_tunnel_ask(sbid)
			_mark("end")
			for pid in [fetch, web, mover, service]:
				OS.kill(pid)
		"keys-secrets":  # Loop 39: Keys › Secrets. Demonstration secrets (made-up values, never real keys) and a made-up journal of handovers over fourteen days
			var given := {"ELEVENLABS_API_KEY": ["Sparks"], "GITHUB_TOKEN": ["Checkout flow", "Flaky tests"], "DOTENV_PRIVATE_KEY": ["Rate limiter"], "STRIPE_TEST_KEY": []}
			var notes := {"ELEVENLABS_API_KEY": "voice for the demo video", "GITHUB_TOKEN": "read-only, acme-store", "DOTENV_PRIVATE_KEY": "orbit-api's .env.keys", "STRIPE_TEST_KEY": "test mode only"}
			for name in given:
				await main.engine.call_api("POST", "/secrets", {"name": name, "value": "demo-%s-not-a-real-key" % name.to_lower(), "note": notes[name]})
			for name in given:
				for who in given[name]:
					var held: Array = (main._session(made[who]).get("secrets", []) as Array).duplicate()
					held.append(name)
					await main.engine.call_api("POST", "/sessions/%s/secrets" % made[who], {"names": held})
			var jf := FileAccess.open(OS.get_environment("AGMGD_HOME").path_join("keys/secrets/journal.jsonl"), FileAccess.READ_WRITE)
			if jf != null:
				jf.seek_end()
				var now := Time.get_unix_time_from_system()
				var rng := RandomNumberGenerator.new()
				rng.seed = 39
				var lines := []   # the page reads the latest 50 lines: about forty, oldest first, as the vault writes them
				for name in given:
					for who in given[name]:
						for day in 14:
							for k in rng.randi_range(0, 1 if day > 2 else 2):
								lines.append({"ts": now - day * 86400 - rng.randi_range(600, 80000), "name": name, "event": "given", "sid": made[who], "session": who})
				lines.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return float(a["ts"]) < float(b["ts"]))
				for e in lines.slice(maxi(0, lines.size() - 46)):
					jf.store_line(JSON.stringify(e))
				jf.close()
			await main.refresh()
			main.set_view("keys")
			await wait(3.0)
			await shot("keys-secrets")
			# the page scrolls down to the vault's « Give to a session… » (owner, 2026-12-09: « je peux pas scroller down »)
			var ks: ScrollContainer = main.content.find_child("KeysScroll", true, false)
			var reach := "no KeysScroll"
			if ks != null:
				ks.scroll_vertical = 100000
				await wait(0.8)
				var gives: Array = main.keys_list.find_children("*", "OptionButton", true, false).filter(func(o: OptionButton) -> bool: return o.item_count > 0 and o.get_item_text(0).begins_with("Give to a session"))
				var view_r := Rect2(ks.global_position, ks.size)
				var seen := gives.filter(func(o: OptionButton) -> bool: return view_r.encloses(o.get_global_rect()))
				reach = "scrolled %d px of %d; %d « Give to a session… », %d inside the window" % [ks.scroll_vertical, int(ks.get_v_scroll_bar().max_value), gives.size(), seen.size()]
			report.append("keys: " + reach)
			await shot("keys-scrolled")
			# New session from a connected repository: its folder and its key come with it, a secret ticked, the Brain, a branch of its own
			var rp: Dictionary = await main.engine.call_api("POST", "/repos", {"url": "git@github.com:acme/acme-store.git", "local_path": code.path_join("acme-store")})
			await main.engine.call_api("POST", "/repos/%s/check" % rp["id"], {})
			await main.refresh()
			main.select(made["Checkout flow"])
			main.set_view("focus")
			await wait(1.5)
			await main._open_new("", "claude")
			await wait(1.0)
			main.f_name.text = "Gift cards, second pass"
			for i in main.f_repo.item_count:
				if str(main.f_repo.get_item_metadata(i)) == str(rp["id"]):
					main.f_repo.select(i)
					main.f_repo.item_selected.emit(i)
			main.f_cwd.text = "~/code/acme-store"   # the same folder, written as the user would see it (not the capture's temporary home)
			main.f_brain.button_pressed = true
			main.f_document.button_pressed = true
			main.f_worktree.button_pressed = true
			for c in main.f_secrets.get_children():
				if c is CheckBox and (c as CheckBox).text == "GITHUB_TOKEN":
					(c as CheckBox).button_pressed = true
			await wait(0.8)
			await shot("new-session-lab")
			main.new_dialog.hide()
		"palette":
			main.select(made["Sparks"])
			await wait(2.0)
			main.open_palette()
			main.palette.edit.text = "gr"
			main.palette._filter("gr")
			await wait(0.6)
			await shot("palette")
			main.palette.hide()
			for t in ["terminal", "neon", "paper"]:
				await main.set_theme_name(t)
				main.grid_ids = [made["Checkout flow"], made["Flaky tests"], made["Rate limiter"], made["Test runner"]]
				main.set_view("grid")
				await wait(2.5)
				await shot("theme-%s" % t)
			await main.set_theme_name("focus")
		# ---------------------------------------------------------------- How-to guides (tools/howto/guides.py)
		"howto-first-minutes":
			var g := "first-minutes"
			main.select(made["Checkout flow"])  # the new session goes into the selected session's group
			await wait(2.0)
			await main._open_new("", "claude")
			await wait(0.6)
			main.f_name.text = "Gift card"
			main.f_cwd.text = "~/code/acme-store"
			await wait(0.4)
			await hshot(g, 1)
			main.new_dialog.hide()
			main.f_cwd.text = code.path_join("acme-store")
			await main._create()
			var sid := _sid("Gift card")
			_map(sid, "idle-claude")
			_state(sid, "claude", {"hook_event_name": "SessionStart"})  # as Claude Code says when it starts
			await wait(3.0)
			await main.refresh()
			await hshot(g, 2)
			_map(sid, "checkout-working")
			_state(sid, "claude", WORKING)
			await wait(2.0)
			await main.refresh()
			await hshot(g, 3)
			main.select(made["Checkout flow"])
			await wait(1.5)
			main._toast("Flaky tests waits for your OK")
			await main.refresh()
			await hshot(g, 4)
			_state(sid, "claude", DONE)
			await main.refresh()
			main.select(made["Sparks"])
			await wait(2.0)
			main._toast("Gift card is done")
			await hshot(g, 5)
		"howto-answer-fast":
			var g := "answer-fast"
			main.select(made["Checkout flow"])
			await wait(2.5)
			await hshot(g, 1)
			_state(made["Flaky tests"], "claude", WORKING)
			await main.refresh()
			main._toast("Approved: Flaky tests carries on")
			await wait(0.8)
			await hshot(g, 2)
			main._quick_reply(made["Rate limiter"])
			main.ask_edit.text = "Per API key, with the client IP as a fallback"
			await wait(0.6)
			await hshot(g, 3)
			main.ask_dialog.hide()
			main.select(made["Rate limiter"])
			await wait(2.5)
			await hshot(g, 4)
		"howto-views":
			var g := "views"
			main.select(made["Checkout flow"])
			await wait(2.5)
			await hshot(g, 1)
			main.grid_ids = [made["Checkout flow"], made["Flaky tests"], made["Rate limiter"], made["Test runner"]]
			main.set_view("grid")
			await wait(3.5)
			await main.refresh()
			await hshot(g, 2)
			main.set_view("board")
			await wait(3.5)
			await main.refresh()
			await wait(1.0)
			await hshot(g, 3)
			main.set_view("focus")
			main.select(made["Sparks"])
			await wait(2.0)
			main.open_palette()
			main.palette.edit.text = "gr"
			main.palette._filter("gr")
			await wait(0.6)
			await hshot(g, 4)
			main.palette.hide()
		"howto-review":
			var g := "review"
			_review_files()
			var sid: String = made["Checkout flow"]
			main.select(sid)
			await wait(1.0)
			main.set_view("review")
			await wait(1.5)
			await main._load_review()
			await wait(0.8)
			await hshot(g, 1)
			_review_pick("giftcard.ts")
			await wait(0.8)
			await hshot(g, 2)
			await main.engine.call_api("POST", "/sessions/%s/comments" % sid, {"path": "src/checkout/giftcard.ts", "line": 4, "code": "  const applied = Math.min(total, card.balance);", "text": "Round to cents: totals come in as floats"})
			await main.engine.call_api("POST", "/sessions/%s/comments" % sid, {"path": "src/checkout/giftcard.ts", "line": 5, "code": "  return { applied, remaining: total - applied, card: { ...card, balance: card.balance - applied } };", "text": "Also refuse an expired card"})
			await main._load_review()
			_review_pick("giftcard.ts")
			await wait(0.8)
			await hshot(g, 3)
			await main._send_review()
			await wait(0.8)
			await hshot(g, 4)
		"howto-history":
			var g := "history"
			main.set_view("history")
			await wait(2.5)
			await hshot(g, 1)
			main.history_search.text = "acme"
			await main._load_history()
			await wait(1.5)
			await hshot(g, 2)
			main.set_view("focus")
			main._fork(made["Checkout flow"])
			await wait(0.5)
			main.ask_dialog.hide()
			var fk: Dictionary = await main.engine.call_api("POST", "/sessions/%s/fork" % made["Checkout flow"], {"name": "Checkout flow (fork)"})
			_map(str(fk.get("id", "")), "checkout-working")
			_state(str(fk.get("id", "")), "claude", WORKING)
			await wait(1.0)
			await main.refresh()
			main.select(str(fk.get("id", "")))
			await wait(3.0)
			await hshot(g, 3)
			var wt: Dictionary = await main.engine.call_api("POST", "/sessions", {"name": "Tax rules", "tool": "claude", "cwd": code.path_join("acme-store"), "group": "Acme Store", "brain": true, "worktree": true})
			_map(str(wt.get("id", "")), "idle-claude")
			_state(str(wt.get("id", "")), "claude", {"hook_event_name": "SessionStart"})
			await wait(2.0)
			await main.refresh()
			main.select(str(wt.get("id", "")))
			await wait(2.5)
			await hshot(g, 4)
		"howto-connect-repo":
			var g := "connect-repo"
			main.set_view("repos")
			await wait(2.0)
			await hshot(g, 1)
			for le in main.find_children("*", "LineEdit", true, false):
				if (le as LineEdit).placeholder_text.begins_with("git@github.com"):
					le.text = "git@github.com:acme/acme-store.git"
				elif (le as LineEdit).placeholder_text.begins_with("your folder"):
					le.text = "~/code/acme-store"
			await wait(0.5)
			await hshot(g, 2)
			var r: Dictionary = await main.engine.call_api("POST", "/repos", {"url": "git@github.com:acme/acme-store.git", "local_path": code.path_join("acme-store")})
			await main.engine.call_api("POST", "/repos/%s/check" % r["id"], {})
			await main.refresh()
			main.repos_open[str(r["id"])] = true  # the step tells to unfold the line: the picture shows it unfolded
			main.set_view("repos")
			await wait(3.0)
			await hshot(g, 3)
			main.set_view("focus")
			main.select(made["Checkout flow"])
			await wait(1.5)
			await main._open_new("", "claude")
			await wait(0.5)
			for i in main.f_repo.item_count:
				if str(main.f_repo.get_item_text(i)).contains("acme-store"):
					main.f_repo.select(i)
					main.f_repo.item_selected.emit(i)
			main.f_name.text = "Release notes"
			main.f_cwd.text = "~/code/acme-store"  # the app shows the full path; the demo's lives in a temporary folder
			await wait(0.6)
			await hshot(g, 4)
			main.new_dialog.hide()
		"howto-voice":
			var g := "voice"
			main.set_view("keys")
			await wait(2.5)
			await hshot(g, 1)
			main.set_view("focus")
			main.select(made["Checkout flow"])
			await wait(2.5)
			_hold("dictate")
			main.take["texts"] = ["Add a gift card to the checkout, redeemed at payment."]
			main._take_show(main.take)
			main.voice_meter.value = 0.58
			await wait(0.6)
			await hshot(g, 2)
			main.dictation.recording = false
			main.voice_live.visible = false
			main.voice_overlay.visible = false
			await main.run_voice_command("approve Flaky tests")
			await wait(0.8)
			await hshot(g, 3)
			main.confirm_dialog.hide()
			_state(made["Flaky tests"], "claude", WORKING)
			await main.refresh()
			main._toast("Approved: Flaky tests carries on")
			await wait(0.8)
			await hshot(g, 4)
		"howto-chatgpt":  # Loop 50: ChatGPT through OpenAI's tunnel (the tunnel itself is OpenAI's: here one call stands for it)
			var g := "chatgpt"
			await main.engine.call_api("POST", "/repos", {"url": "git@github.com:acme/acme-store.git", "local_path": code.path_join("acme-store")})
			var gpt: Dictionary = await main.engine.call_api("POST", "/mcp-clients", {"name": "ChatGPT", "level": "read"})
			var gid := str(gpt.get("id", ""))
			main.set_view("connect")
			await wait(2.0)
			var sc: ScrollContainer = main.clients_box.get_parent().get_parent()
			sc.scroll_vertical = 100000
			await wait(0.6)
			await hshot(g, 1)
			main._toast("Copied: paste it for the tunnel")
			await wait(0.4)
			await hshot(g, 2)
			await wait(6.5)   # the toast of step 2 has gone (it stays 6 s); then the calls, so the dots run in the picture
			var tok := FileAccess.get_file_as_string(OS.get_environment("AGMGD_HOME").path_join("mcp-clients/%s.token" % gid))
			var http := HTTPRequest.new()
			main.add_child(http)
			for path in ["/client/whoami", "/client/sessions", "/client/sessions"]:
				http.request("http://127.0.0.1:%d%s" % [main.engine.port, path], ["Authorization: Bearer " + tok])
				await http.request_completed
			http.queue_free()
			await main._load_clients()
			await wait(0.3)
			sc.scroll_vertical = 100000
			await wait(0.9)
			await hshot(g, 3)
			var repos_r: Dictionary = await main.engine.call_api("GET", "/repos")
			var rids: Array = (repos_r.get("repos", []) as Array).map(func(x: Dictionary) -> String: return str(x["id"]))
			await main.engine.call_api("POST", "/mcp-clients/%s/set" % gid, {"level": "drive", "cap": "edits", "repos": rids.slice(0, 1)})
			await main._load_clients()
			await wait(0.5)
			sc.scroll_vertical = 100000
			await wait(0.6)
			var c0: Dictionary = (main.clients_last.get("clients", []) as Array)[0]
			report.append("howto chatgpt: %s %s cap %s calls %d repos %d" % [c0["name"], c0["level"], c0["cap"], int(c0.get("calls", 0)), (c0.get("repos", []) as Array).size()])
			await hshot(g, 4)
		"howto-chatgpt-strict":  # Loop 54: what ChatGPT's sessions start with, and one started with all four required
			var g := "chatgpt-strict"
			var repo: Dictionary = await main.engine.call_api("POST", "/repos", {"url": "git@github.com:acme/acme-store.git", "local_path": code.path_join("acme-store")})
			# loop0 in ⌁ MCP: an address only (never called here: nothing is tested in a capture)
			await main.engine.call_api("POST", "/mcp", {"name": "loop0", "url": "https://loop0.example.com/mcp", "note": "the loop method"})
			var gpt: Dictionary = await main.engine.call_api("POST", "/mcp-clients", {"name": "ChatGPT", "level": "drive", "cap": "auto", "repos": [str(repo["id"])]})
			var gid := str(gpt.get("id", ""))
			await main.engine.call_api("POST", "/mcp-clients/%s/set" % gid, {"profile": {"brain": true, "document": true, "remote": true, "mcps": ["loop0"]}})
			main.set_view("connect")
			await wait(2.0)
			await main._load_clients()
			await wait(0.4)
			var sc: ScrollContainer = main.clients_box.get_parent().get_parent()
			sc.scroll_vertical = 100000
			await wait(0.8)
			_plain_paths()
			await wait(0.2)
			await hshot(g, 1, 0.45)
			# ChatGPT's call, as the tunnel would pass it: start_session with the four launch options required
			var tok := FileAccess.get_file_as_string(OS.get_environment("AGMGD_HOME").path_join("mcp-clients/%s.token" % gid)).strip_edges()
			var http := HTTPRequest.new()
			main.add_child(http)
			var body := JSON.stringify({"name": "Gift cards at checkout", "tool": "claude", "repo": str(repo["id"]), "loop0": true,
				"require": ["remote", "brain", "document", "loop0"]})
			http.request("http://127.0.0.1:%d/client/sessions" % main.engine.port, ["Authorization: Bearer " + tok, "Content-Type: application/json"], HTTPClient.METHOD_POST, body)
			var res: Array = await http.request_completed
			http.queue_free()
			var got: Dictionary = JSON.parse_string((res[3] as PackedByteArray).get_string_from_utf8())
			var launch: Dictionary = got.get("launch", {})
			report.append("howto chatgpt-strict: %s differences %s applied %s" % [str(got.get("id", got.get("error", "?"))), str(launch.get("differences", "?")), str(launch.get("applied", {}))])
			if got.has("id"):
				_map(str(got["id"]), "checkout-working")   # a recorded Claude Code screen, as in the other guides
				_state(str(got["id"]), "claude", WORKING)
			await wait(1.5)
			await main.refresh()
			main.set_view("focus")
			if got.has("id"):
				main.select(str(got["id"]))
			await wait(2.5)
			await hshot(g, 2, 0.45)
		"howto-chatgpt-provision":  # Loop 54: where clients may make projects, and the permission on the card (no project is made here)
			var g := "chatgpt-provision"
			# gh stands in (tests/python/standins/gh): logged in as « dev »; nothing reaches GitHub
			var ghf := FileAccess.open(OS.get_environment("GH_STANDIN"), FileAccess.WRITE)
			ghf.store_string(JSON.stringify({"logged_in": true, "account": "dev", "scopes": ["repo", "read:org", "admin:public_key"]}))
			ghf.close()
			await main.engine.call_api("POST", "/provisioning", {"policy": {"roots": [code], "public": false, "write": true}})
			var gpt: Dictionary = await main.engine.call_api("POST", "/mcp-clients", {"name": "ChatGPT", "level": "drive", "cap": "auto"})
			main.set_view("repos")
			await wait(1.0)
			await main._load_github(true)
			await wait(1.5)
			# the root is the demo's temporary ~/code: the band says it as the owner would read it
			for l in main.find_children("*", "Label", true, false):
				if (l as Label).text.begins_with("in " + code):
					(l as Label).text = (l as Label).text.replace(code, "~/code")
			for le in main.find_children("*", "LineEdit", true, false):
				if (le as LineEdit).text == code:
					(le as LineEdit).text = "~/code"
			await wait(0.5)
			await hshot(g, 1, 0.45)
			main.set_view("connect")
			await wait(2.0)
			await main._load_clients()
			await wait(0.4)
			var sc: ScrollContainer = main.clients_box.get_parent().get_parent()
			sc.scroll_vertical = 100000
			await wait(0.6)
			for cb in main.clients_box.find_children("*", "CheckBox", true, false):
				if (cb as CheckBox).text == "provisions repositories":
					(cb as CheckBox).button_pressed = true   # the owner's tick: the confirmation opens
			await wait(1.0)
			_plain_paths()
			report.append("howto chatgpt-provision: client %s, policy roots set" % str(gpt.get("id", "?")))
			await hshot(g, 2, 0.45)
		"loop56-terminal":  # Loop 56: a governed terminal opened by ChatGPT, the owner's policy and the client's tick
			var r: Dictionary = await main.engine.call_api("POST", "/repos", {"url": "git@github.com:acme/acme-store.git", "local_path": code.path_join("acme-store")})
			var rid := str(r.get("id", ""))
			var gpt: Dictionary = await main.engine.call_api("POST", "/mcp-clients", {"name": "ChatGPT", "level": "drive", "cap": "auto", "repos": [rid]})
			var cid := str(gpt.get("id", ""))
			# a stand-in dashboard (curses) in ~/tools: the real MCP Tunnel Manager is run in the loop's isolated demo
			var tools := OS.get_environment("HOME").path_join("tools")
			DirAccess.make_dir_recursive_absolute(tools)
			var tui := tools.path_join("tunnels-tui")
			_write(tui, "#!/usr/bin/env python3\nimport curses\nROWS = [(\"docs-search\", \"running\", \"8 tools\"), (\"agent-manager\", \"running\", \"21 tools\"), (\"second-brain\", \"stopped\", \"-\")]\ndef main(w):\n    curses.curs_set(0)\n    sel = 0\n    while True:\n        w.erase()\n        w.addstr(0, 0, \" Tunnels · stand-in dashboard          q quits \", curses.A_REVERSE)\n        for i, (n, st, t) in enumerate(ROWS):\n            w.addstr(2 + i, 1, (\"> \" if i == sel else \"  \") + n.ljust(18) + st.ljust(10) + t, curses.A_BOLD if i == sel else 0)\n        w.refresh()\n        k = w.getch()\n        if k == ord(\"q\"):\n            return\n        sel = (sel + (k == curses.KEY_DOWN) - (k == curses.KEY_UP)) % len(ROWS)\ncurses.wrapper(main)\n")
			OS.execute("chmod", ["755", tui])
			await main.engine.call_api("POST", "/terminal-policy", {"policy": {"programs": [{"name": "tunnels", "path": tui, "interactive": true}], "basics": true, "repos": [rid]}})
			await main.engine.call_api("POST", "/mcp-clients/%s/set" % cid, {"profile": {"terminal": true}})
			var said := []
			OS.execute("python3", [ProjectSettings.globalize_path("res://").path_join("../tools/showcase/terminal_client.py"), cid, rid], said, true)
			report.append("loop56 terminal client: " + "".join(said).strip_edges())
			main.set_view("repos")
			await wait(1.0)
			await main._load_terminals()
			await wait(1.0)
			for l in main.find_children("*", "Label", true, false):
				(l as Label).text = (l as Label).text.replace(OS.get_environment("HOME"), "~")
			await shot("terminals-band")
			main.set_view("focus")
			await wait(1.0)
			await main.refresh()
			var sid := _sid("Tunnels")
			main.select(sid)
			await wait(3.0)
			await shot("terminal-session")
			main.set_view("connect")
			await wait(2.0)
			await main._load_clients()
			await wait(0.6)
			var sc: ScrollContainer = main.clients_box.get_parent().get_parent()
			sc.scroll_vertical = 100000
			await wait(0.6)
			_plain_paths()
			await shot("client-card")
		"loop57-cleanup":  # Loop 57: History › Clean up, a plan that changes nothing, then the client card's Lifecycle
			for l57_g in ["Orbit API", "Acme Store", "Online"]:
				await main.engine.call_api("POST", "/groups", {"name": l57_g})
			var l57_made := [["Fix login bug", "Orbit API"], ["Docs pass", "Orbit API"], ["Old spike: GraphQL", "Orbit API"],
				["Checkout tests", "Acme Store"], ["Prototype maps", "Acme Store"], ["Release 0.9", "Acme Store"],
				["OpenAI tunnel · health", "Online"], ["Second Brain watcher", "Online"], ["Remote demo", ""], ["Scratch", ""]]
			for l57_it in l57_made:
				await main.engine.call_api("POST", "/sessions", {"name": l57_it[0], "tool": "shell", "cwd": code, "group": l57_it[1]})
			var l57_ages := {"Fix login bug": {"created_h": 30, "idle_h": 0.3}, "Docs pass": {"created_h": 200, "idle_h": 120},
				"Old spike: GraphQL": {"created_h": 900, "idle_h": 860}, "Checkout tests": {"created_h": 100, "idle_h": 80},
				"Prototype maps": {"created_h": 600, "idle_h": 400}, "Release 0.9": {"created_h": 700, "idle_h": 300, "keep": 1},
				"OpenAI tunnel · health": {"created_h": 900, "idle_h": 500}, "Second Brain watcher": {"created_h": 800, "idle_h": 200},
				"Remote demo": {"created_h": 300, "idle_h": 150, "remote": 1}, "Scratch": {"created_h": 5, "idle_h": 4}}
			var l57_said := []
			var l57_file := OS.get_environment("AGMGD_HOME").path_join("ages.json")
			_write(l57_file, JSON.stringify(l57_ages))
			OS.execute("python3", [ProjectSettings.globalize_path("res://").path_join("../tools/showcase/age_sessions.py"), l57_file], l57_said, true)
			report.append("loop57 aged: " + "".join(l57_said).strip_edges())
			await main.refresh()
			for l57_nm in ["Old spike: GraphQL", "Prototype maps", "Docs pass"]:
				await main.engine.call_api("POST", "/sessions/%s/stop" % _sid(l57_nm), {})
			await main.refresh()
			main.set_view("history")
			await wait(2.0)
			main.cleanup_states["running"] = true   # the idle ones too: the protected ones show why they stay
			await main._load_lifecycle()
			await wait(0.6)
			await main._cleanup_plan()
			await wait(1.0)
			_plain_paths()
			await shot("cleanup-plan")
			report.append("loop57 plan: %d to close, %d left alone" % [(main.cleanup_plan.get("would_close", []) as Array).size(), (main.cleanup_plan.get("left_alone", []) as Array).size()])
			await main._cleanup_apply()
			await wait(2.0)
			main.history_search.text = ""
			await main._load_history()
			await wait(1.0)
			await shot("cleanup-done")
			var l57_gpt: Dictionary = await main.engine.call_api("POST", "/mcp-clients", {"name": "ChatGPT", "level": "drive", "cap": "auto"})
			await main.engine.call_api("POST", "/mcp-clients/%s/set" % str(l57_gpt.get("id", "")), {"profile": {"lifecycle": "own"}})
			main.set_view("connect")
			await wait(2.0)
			await main._load_clients()
			await wait(0.6)
			var l57_sc: ScrollContainer = main.clients_box.get_parent().get_parent()
			l57_sc.scroll_vertical = 100000
			await wait(0.6)
			_plain_paths()
			await shot("client-lifecycle")
		"loop63-provenance":   # Loop 63: « What is running », as this isolated engine and this app measured themselves
			main.set_view("setup")
			for l63_i in 40:
				await wait(0.5)
				if main.setup_prov.get("engine") is Dictionary and str(main.setup_prov["engine"].get("verified", "measuring")) != "measuring" \
						and main.setup_prov.get("app") is Dictionary:
					break
				main._setup_ask_provenance()
			await wait(1.0)
			await shot("what-is-running")
			# the same page when the engine still runs an older commit than the app (simulated here: the commit is changed)
			var l63_p: Dictionary = main.setup_prov.duplicate(true)
			if l63_p.get("engine") is Dictionary:
				l63_p["engine"]["commit"] = "aae331a" + "0".repeat(33)
				l63_p["engine"]["verified"] = "unknown"
			l63_p["app_and_engine_same_commit"] = false
			main.setup_prov = l63_p
			main._layout_view()
			await wait(0.8)
			await shot("what-is-running-mismatch")
		"loop60-explorer", "loop61-organise", "loop62-supervise":   # Loops 60–62: fifty synthetic sessions, no engine data
			var l60_now := Time.get_unix_time_from_system()
			main.explorer_fake = main.ExplorerModel.synthetic(50, l60_now)
			main.explorer_archived = [{"id": "old1", "name": "Release 0.8 notes", "tool": "claude", "cwd": "/home/me/code/docs-site", "archived": 1},
				{"id": "old2", "name": "Spike: websockets", "tool": "codex", "cwd": "/home/me/code/orbit-api", "archived": 1}]
			main.explorer_archived_at = Time.get_ticks_msec() / 1000.0 + 1e6   # the fake archives stay
			main.set_side_mode("explorer", false)
			main.selected = "syn004"
			var l60_p: Dictionary = main.ExplorerModel.clean_prefs({})
			if OS.get_environment("SHOW_STEP") == "loop60-explorer":
				for l60_d in ["standard", "compact", "ultra"]:
					l60_p["density"] = l60_d
					main.explorer.set_prefs(l60_p)
					main._feed_explorer()
					await wait(0.8)
					await shot("explorer-" + l60_d)
				l60_p["density"] = "compact"
				l60_p["folded"] = {"pixel-forge": true, "notes-brain": true}
				main.explorer.set_prefs(l60_p)
				main._set_side_width(470.0, false)
				main._feed_explorer()
				await wait(0.8)
				await shot("explorer-wide-folded")
				main._set_side_width(236.0, false)
				await wait(0.8)
				await shot("explorer-narrow")
				main._set_side_width(312.0, false)
			elif OS.get_environment("SHOW_STEP") == "loop61-organise":
				l60_p["density"] = "compact"
				l60_p["query"] = "loop"
				l60_p["favorites"] = {"syn004": true, "syn011": true, "syn030": true}
				l60_p["archives_open"] = true
				main.explorer.set_prefs(l60_p)
				main._feed_explorer()
				await wait(0.8)
				await shot("explorer-search-archives")
				l60_p["query"] = ""
				l60_p["filter"] = "attention"
				l60_p["sort"] = "recent"
				main.explorer.set_prefs(l60_p)
				main._feed_explorer()
				await wait(0.8)
				await shot("explorer-needs-you")
			else:
				l60_p["density"] = "standard"
				l60_p["favorites"] = {"syn004": true}
				main.explorer.set_prefs(l60_p)
				main._set_side_width(430.0, false)
				main._feed_explorer()
				await wait(0.8)
				main.explorer.canvas.grab_focus()
				main.explorer.canvas.move(3)
				await wait(0.4)
				await shot("explorer-supervision")
			report.append(OS.get_environment("SHOW_STEP") + " explorer on 50 synthetic sessions")
		"loop59-tunnels":  # Loop 59: the Tunnels panel on a stand-in of MCP Tunnel Manager (fictional tunnels, nothing started)
			var l59_root := ProjectSettings.globalize_path("res://").path_join("..").simplify_path()
			var l59_fake := l59_root.path_join("tools/showcase/fake_tunnel_manager.py")
			await main.engine.call_api("POST", "/tunnels/policy", {"cli": l59_fake, "allowed": ["docs-site", "recipes-api"]})
			main.set_view("tunnels")
			await wait(3.0)
			_plain_paths()
			await shot("tunnels-panel")
			main._ask_name("Restart the tunnel « docs-site » through MCP Tunnel Manager? Type its name to confirm.", "docs-site", func(_t: String) -> void: pass)
			await wait(0.8)
			await shot("tunnels-confirm")
			report.append("loop59 tunnels panel and confirmation")
		"loop58-credentials":  # Loop 58: the client card lists the vault's names; a value never leaves the vault
			await main.engine.call_api("POST", "/secrets", {"name": "STRIPE_TEST_KEY", "value": "sk_test_showcase_not_real", "note": "test mode"})
			await main.engine.call_api("POST", "/secrets", {"name": "SENTRY_DSN", "value": "https://showcase.invalid/1", "note": "error reports"})
			var l58_gpt: Dictionary = await main.engine.call_api("POST", "/mcp-clients", {"name": "ChatGPT", "level": "drive", "cap": "auto"})
			await main.engine.call_api("POST", "/mcp-clients/%s/set" % str(l58_gpt.get("id", "")), {"profile": {"secrets": ["STRIPE_TEST_KEY"], "lifecycle": "own"}})
			main.set_view("connect")
			await wait(2.0)
			await main._load_clients()
			await wait(0.6)
			var l58_sc: ScrollContainer = main.clients_box.get_parent().get_parent()
			l58_sc.scroll_vertical = 100000
			await wait(0.6)
			_plain_paths()
			await shot("client-secrets")
			report.append("loop58 client card with secrets by name")
		"howto-agents":
			var g := "agents"
			var lead: Dictionary = await main.engine.call_api("POST", "/sessions", {"name": "Release lead", "tool": "claude", "cwd": code.path_join("orbit-api"), "group": "Orbit API", "brain": true})
			_map(str(lead["id"]), "lead-done")
			_state(str(lead["id"]), "claude", WORKING)
			await wait(1.5)
			await main.refresh()
			main.select(str(lead["id"]))
			await wait(2.5)
			await hshot(g, 1)
			var h1: Dictionary = await main.engine.call_api("POST", "/sessions", {"name": "Helper · tests", "tool": "shell", "cwd": code.path_join("orbit-api"), "group": "Orbit API", "parent": lead["id"]})
			var h2: Dictionary = await main.engine.call_api("POST", "/sessions", {"name": "Helper · changelog", "tool": "shell", "cwd": code.path_join("orbit-api"), "group": "Orbit API", "parent": lead["id"]})
			await wait(1.2)
			await main.engine.call_api("POST", "/sessions/%s/send" % h1["id"], {"text": "clear; python3 -m unittest -v 2>&1"})
			await main.engine.call_api("POST", "/sessions/%s/send" % h2["id"], {"text": "clear; git log --format='- %s (%h)' --color=always"})
			await wait(1.5)
			await main.refresh()
			main.select(str(h1["id"]))
			await wait(2.0)
			await hshot(g, 2)
			_state(str(lead["id"]), "claude", DONE)
			main.grid_ids = [str(lead["id"]), str(h1["id"]), str(h2["id"]), made["Rate limiter"]]
			main.selected = str(lead["id"])
			main.set_view("grid")
			await wait(3.5)
			await main.refresh()
			await hshot(g, 3)
		"howto-brain-document":
			var g := "brain-document"
			main.select(made["Checkout flow"])
			await wait(1.5)
			await main._open_new("", "claude")
			await wait(0.5)
			main.f_name.text = "Shipping zones"
			main.f_cwd.text = "~/code/acme-store"
			main.f_brain.button_pressed = true
			main.f_document.button_pressed = true
			await wait(0.6)
			await hshot(g, 1)
			main.new_dialog.hide()
			var d: Dictionary = await main.engine.call_api("POST", "/sessions", {"name": "Shipping zones", "tool": "claude", "cwd": code.path_join("acme-store"), "group": "Acme Store", "brain": true, "document": true})
			_map(str(d["id"]), "checkout-working")
			_state(str(d["id"]), "claude", WORKING)
			await wait(1.5)
			await main.refresh()
			main.select(str(d["id"]))
			await wait(2.5)
			await hshot(g, 2)
			main.set_view("keys")
			await wait(3.0)
			await hshot(g, 3)
			# the Brain's side: Second Brain's own screenshot (from its website), the same size as a step
			var img := Image.load_from_file(ProjectSettings.globalize_path("res://").path_join("../public/assets/brain/mcp-proposals.webp"))
			img.resize(1280, 800, Image.INTERPOLATE_LANCZOS)
			img.save_webp(OS.get_environment("SHOW_HOWTO").path_join(g).path_join("04.webp"), true, 0.88)
			report.append("howto %s 04 (Second Brain's own screenshot)" % g)
		"howto-remote-control":
			var g := "remote-control"
			main.select(made["Checkout flow"])
			await wait(1.5)
			await main._open_new("", "claude")
			await wait(0.5)
			main.f_name.text = "Night run"
			main.f_cwd.text = "~/code/orbit-api"
			await wait(0.6)
			await hshot(g, 1)
			main.new_dialog.hide()
			var rc: Dictionary = await main.engine.call_api("POST", "/sessions", {"name": "Night run", "tool": "claude", "cwd": code.path_join("orbit-api"), "group": "Orbit API", "brain": true, "remote": true})
			_map(str(rc["id"]), "lead-done")
			_state(str(rc["id"]), "claude", DONE)
			await wait(1.5)
			await main.refresh()
			main.select(str(rc["id"]))
			await wait(2.5)
			await hshot(g, 2)
		"howto-sandbox":
			var g := "sandbox"
			var a: Dictionary = await main.engine.call_api("POST", "/sessions", {"name": "Load tests", "tool": "claude", "cwd": "~", "group": "Orbit API", "brain": false})
			var b: Dictionary = await main.engine.call_api("POST", "/sessions", {"name": "Asset bake", "tool": "shell", "cwd": "~", "group": "Pixel Forge"})
			_map(str(a["id"]), "limiter-question")
			OS.execute("python3", [ProjectSettings.globalize_path("res://").path_join("../tools/demo_sandboxes.py"), OS.get_environment("AGMGD_HOME"), str(a["id"]), str(b["id"])], [])
			await main.refresh()
			main.set_view("sandboxes")
			await wait(3.0)
			await main._load_sandboxes()
			await wait(2.5)
			await hshot(g, 1)
			main.set_view("focus")
			main.select(made["Checkout flow"])
			await wait(1.5)
			await main._open_new("", "claude")
			await wait(0.5)
			for i in main.f_where.item_count:
				if str(main.f_where.get_item_text(i)).contains("cloud"):
					main.f_where.select(i)
					main.f_where.item_selected.emit(i)
			main.f_name.text = "Load tests, round 2"
			await wait(0.6)
			await hshot(g, 2)
			main.new_dialog.hide()
		"howto-make-it-yours":
			var g := "make-it-yours"
			main.grid_ids = [made["Checkout flow"], made["Flaky tests"], made["Rate limiter"], made["Test runner"]]
			main.set_view("grid")
			await wait(3.0)
			main.view_btn.pressed.emit()  # the panel the step tells to open, then a theme picked in it: the panel stays
			await wait(0.3)
			(main.theme_chips["neon"] as Button).pressed.emit()
			await wait(1.5)
			report.append("howto make-it-yours: theme « %s », the panel open: %s" % [AmTheme.current, main.view_panel.visible])
			await hshot(g, 1)
			main.view_panel.hide()
			await main.set_theme_name("focus")
			main.set_view("shortcuts")
			await wait(2.0)
			await hshot(g, 2)
	for x in main.sessions.duplicate():
		await main.engine.call_api("DELETE", "/sessions/%s" % x["id"])
	var f := FileAccess.open(OS.get_environment("SHOW_REPORTS").path_join("report-%s.txt" % OS.get_environment("SHOW_STEP")), FileAccess.WRITE)
	f.store_string("\n".join(report) + "\n")
	f.close()
	print("\n".join(report))
	quit()


## The voice key goes down, as far as the app can tell: there is no microphone on the virtual display.
func _hold(mode: String) -> void:
	main.voice_mode = mode
	main.take = {"mode": mode, "texts": [], "pending": 0, "ended": false, "failed": [], "cost": 0.0}
	var d: Dictation = main.dictation
	d.frames = PackedVector2Array()
	d.whole = PackedByteArray()
	d.rest = PackedByteArray()
	d.closing = false
	d.capture.clear_buffer()  # as start() does: the silence the bus gave before the key went down is not part of it
	d.pieces = 0
	d._heard = false
	d._ever = false
	d._quiet = 0.0
	d.recording = true
	d.started_ms = Time.get_ticks_msec()
	main.voice_live.text = "…"
	main.voice_live.visible = true
	main._box_show(false)


## Someone speaks for `seconds`, then pauses: a tone loud enough to count as speech, then quiet, given to the
## dictation in 20 ms chunks as the microphone would. A pause of 0 leaves the phrase unfinished.
func _say(seconds: float, pause := 0.9, loud := 0.2) -> void:
	var rate := AudioServer.get_mix_rate()
	for part in [[seconds, loud], [pause, 0.0]]:
		var left := int(rate * float(part[0]))
		while left > 0:
			var chunk := PackedVector2Array()
			chunk.resize(mini(int(rate / 50), left))
			for i in chunk.size():
				var v := float(part[1]) * sin(i * 0.2)
				chunk[i] = Vector2(v, v)
			main.dictation.feed(chunk)
			left -= chunk.size()
		await process_frame


func _ms(t0: int) -> float:
	return (Time.get_ticks_usec() - t0) / 1000.0


func _med(a: Array) -> float:
	var b := a.duplicate()
	b.sort()
	return b[b.size() / 2] if not b.is_empty() else 0.0


## Times, in milliseconds, of what the owner does all day: the engine's answer to « the whole tree », redrawing the
## list, a refresh that found a change, opening a session for the first time and again, changing view. On the virtual
## display a frame is drawn by the processor, so « frame » is given too: gestures cannot be faster than one frame.
func _speed(ids: Array) -> void:
	var n: int = main.sessions.size()
	var frame := []
	for i in 10:
		var t0 := Time.get_ticks_usec()
		await process_frame
		frame.append(_ms(t0))
	var api := []
	for i in 8:
		var t0 := Time.get_ticks_usec()
		await main.engine.call_api("GET", "/tree")
		api.append(_ms(t0))
	var list := []
	for i in 8:
		var t0 := Time.get_ticks_usec()
		main._render_list()
		list.append(_ms(t0))
		await process_frame
	var changed := []
	for i in 6:
		main.tree_sig = ""  # as when a state changed
		var t0 := Time.get_ticks_usec()
		await main.refresh()
		changed.append(_ms(t0))
	var same := []
	for i in 6:
		var t0 := Time.get_ticks_usec()
		await main.refresh()
		same.append(_ms(t0))
	main.set_view("focus")
	await wait(0.5)
	var cold := []
	for id in ids:
		if not main.terms.has(id) and cold.size() < 4:
			var t0 := Time.get_ticks_usec()
			await main.select(id)
			cold.append(_ms(t0))
			await wait(0.4)
	var warm := []
	for i in 12:
		var id: String = ids[(i * 5) % ids.size()]
		if not main.terms.has(id):
			await main.select(id)
			await wait(0.4)
		var t0 := Time.get_ticks_usec()
		await main.select(id)
		warm.append(_ms(t0))
		await process_frame
	var views := {}
	for v in ["grid", "focus", "board", "focus"]:
		var t0 := Time.get_ticks_usec()
		await main.set_view(v)
		views[v + ("2" if views.has(v) else "")] = _ms(t0)
		await wait(0.5)
	report.append("speed %2d sessions, %2d terminals | frame %.0f | tree from the engine %.0f (max %.0f) | list redrawn %.1f | refresh, changed %.0f, unchanged %.0f | open first time %.0f | open again %.1f (max %.1f) | to grid %.0f, to focus %.0f, to board %.0f" % [
		n, main.terms.size(), _med(frame), _med(api), api.max(), _med(list), _med(changed), _med(same), _med(cold), _med(warm), warm.max(), views.get("grid", 0.0), views.get("focus", 0.0), views.get("board", 0.0)])
	# where the list's time goes: a font, the queue, a group's header, one session
	var parts := {}
	var t1 := Time.get_ticks_usec()
	for i in 20:
		AmTheme.ui_font(600)
	parts["font"] = _ms(t1) / 20.0
	t1 = Time.get_ticks_usec()
	for i in 5:
		main._render_queue()
	parts["queue"] = _ms(t1) / 5.0
	t1 = Time.get_ticks_usec()
	for i in 10:
		main._group_header(main.tree[1]).free()
	parts["header"] = _ms(t1) / 10.0
	t1 = Time.get_ticks_usec()
	for s in main.sessions:
		main._card(s).free()
	parts["session"] = _ms(t1) / maxf(1.0, n)
	main.tree_sig = ""
	await main.refresh()
	t1 = Time.get_ticks_usec()
	main._render_header()
	parts["top"] = _ms(t1)
	t1 = Time.get_ticks_usec()
	main._layout_view()
	parts["layout"] = _ms(t1)
	report.append("      where it goes | a font %.2f | the queue %.1f | a group's header %.2f | one session %.2f | the header %.1f | laying out the view %.1f" % [
		parts["font"], parts["queue"], parts["header"], parts["session"], parts["top"], parts["layout"]])
	# the gestures on groups: how long until the list shows the change, and until the engine has confirmed it
	var first: String = ids[0]
	var home_group := str(main._session(first).get("grp", ""))
	var other := "Pixel Forge" if home_group != "Pixel Forge" else "Orbit API"
	var seen := []
	var done := []
	for target in [other, home_group, other, home_group]:
		var t2 := Time.get_ticks_usec()
		main.call("_move", first, target, 0)  # returns when it first waits: what is on screen then is what the owner sees at once
		seen.append(_ms(t2) if str(main._session(first).get("grp", "")) == target else -1.0)
		while str(main._session(first).get("grp", "")) != target or int(main.get("local_wait") if main.get("local_wait") != null else 0) > 0:
			await process_frame
		await process_frame
		done.append(_ms(t2))
	var gname := "Speed %d" % n
	var t3 := Time.get_ticks_usec()
	if main.has_method("_new_group"):
		main.call("_new_group", gname)
	else:
		main.engine.call("call_api", "POST", "/groups", {"name": gname})
	var g_seen := _ms(t3) if main.tree.any(func(g): return str(g["name"]) == gname) else -1.0
	if not main.has_method("_new_group"):
		await wait(0.3)
		await main.refresh()
	while not main.tree.any(func(g): return str(g["name"]) == gname):
		await process_frame
	var g_done := _ms(t3)
	# a group folded by a click on its header, after a refresh has brought new data (the row itself is kept)
	await main.refresh()
	await wait(0.3)
	var folds := []
	for turn in 4:
		var head: Button = null
		for row in main.rows:
			if row[0] == "group" and row[1] == "Acme Store":
				head = row[3]
		var was: bool = main._group("Acme Store")["folded"]
		var shown: int = main.rows.size()
		var t4 := Time.get_ticks_usec()
		head.pressed.emit()
		folds.append(_ms(t4) if main._group("Acme Store")["folded"] != was and main.rows.size() != shown else -1.0)
		while main.local_wait > 0 or main._group("Acme Store")["folded"] == was:
			await process_frame
		await main.refresh()
		await wait(0.2)
	report.append("      groups | a group folded or opened by a click: on screen after %s" % (("%.1f" % _med(folds)) if folds.min() >= 0.0 else "the engine's answer"))
	report.append("      groups | a session moved to another group: on screen after %s, confirmed after %.0f | a group created: on screen after %s, confirmed after %.0f" % [
		("%.1f" % _med(seen)) if _med(seen) >= 0.0 else "the engine's answer", _med(done), ("%.1f" % g_seen) if g_seen >= 0.0 else "the engine's answer", g_done])


## The top bar as it is: the « View » button, then each manager's button; a pressed one is in brackets.
func _bar() -> String:
	var o := []
	for b in [main.view_btn] + main.MANAGERS.map(func(m: Array) -> Button: return main.view_buttons[m[0]]):
		o.append(("[%s]" if (b as Button).button_pressed else "%s") % (b as Button).text)
	return "  ".join(o)


## The setup check as it is on screen: the marks of its lines in order, its last sentence, a line that holds a word.
func _setup_marks() -> String:
	var o := ""
	var line: Node = main.content.find_child("SetupMarks", true, false)  # all standing: one line of marks
	if line != null:
		for pair in line.get_children():
			o += (pair.get_child(0) as Label).text
		return o
	for g in main.content.find_children("*", "GridContainer", true, false):
		if (g as GridContainer).columns == 4:  # the ladder; the engine room's lines are in a grid of two
			for i in range(0, g.get_child_count(), 4):
				o += (g.get_child(i) as Label).text
	return o


func _setup_last() -> String:
	var labels: Array = main.content.find_children("*", "Label", true, false)
	return (labels[labels.size() - 1] as Label).text if labels.size() > 0 else ""


func _setup_text(part: String) -> String:
	for l in main.content.find_children("*", "Label", true, false):
		if (l as Label).text.contains(part):
			return (l as Label).text
	return ""


func _find_button(root: Node, text: String) -> Button:
	for n in root.find_children("*", "Button", true, false):
		if (n as Button).text == text:
			return n
	return null

## The engine's answer to /host for the pictures: five sessions of the fictional workspace at a made-up moment.
func _made_up_host(now: int) -> Dictionary:
	var gib := 1073741824
	var mib := 1048576
	return {"wsl": true, "distro": "Ubuntu-24.04", "now": float(now), "uptime": 26100.0, "load": 0.62, "processors": 16, "cpu": 0.07,
		"memory": {"total": 16 * gib, "available": 13.4 * gib, "used": 2.6 * gib, "held": 4.9 * gib, "swap_total": 4 * gib, "swap_used": 0},
		"disk": {"total": 1007 * gib, "free": 918 * gib}, "drives": [{"letter": "c", "total": 931 * gib, "free": 68 * gib}],
		"sessions": [
			{"id": "b", "name": "Flaky tests", "tool": "codex", "bytes": 612 * mib, "created": now - 24300, "activity": now - 4, "attached": 1, "drive": "c", "cpu": 0.41},
			{"id": "a", "name": "Checkout flow", "tool": "claude", "bytes": 548 * mib, "created": now - 25200, "activity": now - 95, "attached": 1, "drive": "c", "cpu": 0.06},
			{"id": "c", "name": "Rate limiter", "tool": "claude", "bytes": 402 * mib, "created": now - 2280, "activity": now - 610, "attached": 0, "drive": "", "cpu": 0.0},
			{"id": "d", "name": "Sparks", "tool": "claude", "bytes": 371 * mib, "created": now - 19800, "activity": now - 3900, "attached": 0, "drive": "", "cpu": 0.0}],
		"sessions_bytes": 1933 * mib, "on_windows_disk": [{"id": "a", "name": "Checkout flow", "drive": "c"}, {"id": "b", "name": "Flaky tests", "drive": "c"}],
		"engine": {"bytes": 31 * mib, "cpu": 0.0004}, "history": {"interval": 30, "keep": 604800, "since": now - 6 * 86400 - 7 * 3600, "readings": 9800, "error": ""}}


## One made-up series: `shape` gives the megabytes at a slice, or a negative figure where the session was not there.
func _made_up_series(id: String, name: String, n: int, read: Array, first: int, last: int, shape: Callable) -> Dictionary:
	var bytes := []
	var peak := 0.0
	for i in n:
		if not read[i]:
			bytes.append(null)
			continue
		var v := maxf(0.0, float(shape.call(i))) * 1048576.0
		bytes.append(v)
		peak = maxf(peak, v)
	return {"id": id, "name": name, "bytes": bytes, "cpu": [], "peak": peak * 1.06, "first": first, "last": last}


## What /host/history would answer, from made-up sessions: the slices that were read, what was in use (the sessions
## and about 650 MB beside them), the marks.
func _made_up_span(range_id: String, now: int, read: Array, sessions: Array, marks: Array) -> Dictionary:
	var r: Dictionary = HostView.range_of(range_id)
	var n: int = r["points"]
	var step: int = int(r["seconds"]) / n
	var b0 := (now - int(r["seconds"])) / step + 1
	var t := []
	var used := []
	var peak := []
	var cpu := []
	var counts := []
	var rng := RandomNumberGenerator.new()
	rng.seed = 36
	for i in n:
		t.append((b0 + i) * step)
		counts.append((step / 30) if read[i] else 0)
		if not read[i]:
			used.append(null)
			peak.append(null)
			cpu.append(null)
			continue
		var sum := (640.0 + 40.0 * sin(i * 0.31)) * 1048576.0
		for s in sessions:
			sum += float(s["bytes"][i])
		used.append(sum)
		peak.append(sum * (1.0 + 0.12 * rng.randf()))
		cpu.append(0.03 + 0.2 * rng.randf())
	return {"interval": 30, "keep": 604800, "step": step, "from": b0 * step, "to": now, "t": t, "readings": counts, "total": 16 * 1073741824,
		"used": used, "used_peak": peak, "held": used, "cpu": cpu, "load": cpu, "engine_bytes": [], "engine_cpu": [],
		"sessions": sessions, "marks": marks, "since": now - 6 * 86400 - 7 * 3600}


## A made-up hour: four sessions run, one of them started 38 minutes ago, one ran its tests a while (a bump), and
## « Docs refresh » ended 20 minutes ago.
func _made_up_hour(now: int) -> Dictionary:
	var n := 60
	var read := []
	read.resize(n)
	read.fill(true)
	var sessions := [
		_made_up_series("a", "Checkout flow", n, read, now - 25200, now, func(i: int) -> float: return 430.0 + i * 2.0 + 14.0 * sin(i * 0.7)),
		_made_up_series("b", "Flaky tests", n, read, now - 24300, now, func(i: int) -> float: return 410.0 + (520.0 * sin((i - 28) * PI / 12.0) if i >= 28 and i <= 40 else 0.0) + (200.0 if i > 52 else 0.0) + 10.0 * cos(i * 0.9)),
		_made_up_series("c", "Rate limiter", n, read, now - 2280, now, func(i: int) -> float: return (-1.0 if i < 22 else 300.0 + minf(100.0, (i - 22) * 9.0))),
		_made_up_series("d", "Sparks", n, read, now - 19800, now, func(i: int) -> float: return 368.0 + 6.0 * sin(i * 0.4)),
		_made_up_series("e", "Docs refresh", n, read, now - 9000, now - 1200, func(i: int) -> float: return (96.0 + 8.0 * sin(i * 0.5)) if i < 40 else -1.0)]
	return _made_up_span("1h", now, read, sessions, [])


## A made-up week, hour by hour: the computer is on from 8 to 19 on working days (elsewhere there is no reading,
## and WSL starts anew each morning); the four sessions of today were resumed each day; seven others came and went,
## so three of them are drawn together as « other sessions »; on Tuesday afternoon « Flaky tests » grew to 9 GB.
func _made_up_week(now: int) -> Dictionary:
	var n := 168
	var step := 3600
	var b0 := (now - 604800) / step + 1
	var read := []
	var marks := []
	var day_of := []  # for each slice: the day's number when it was read, -1 otherwise
	var was := false
	for i in n:
		var d := Time.get_datetime_dict_from_unix_time((b0 + i) * step)
		var on := int(d["weekday"]) >= 1 and int(d["weekday"]) <= 5 and int(d["hour"]) >= 8 and int(d["hour"]) < 19 and (b0 + i) * step <= now
		read.append(on)
		day_of.append(int(d["weekday"]) if on else -1)
		if on and not was:
			marks.append({"ts": (b0 + i) * step + 120, "kind": "boot"})
			marks.append({"ts": (b0 + i) * step + 180, "kind": "engine"})
		was = on
	var first := b0 * step
	var daily := func(base: float, days: Array, grow := 0.0) -> Callable:
		return func(i: int) -> float: return (base + grow * (i % 24) + 12.0 * sin(i * 0.8)) if day_of[i] in days else -1.0
	var sessions := [
		_made_up_series("a", "Checkout flow", n, read, first, now, daily.call(440.0, [1, 2, 3, 4, 5], 6.0)),
		_made_up_series("b", "Flaky tests", n, read, first, now, func(i: int) -> float:
			if day_of[i] < 0:
				return -1.0
			var hour := int(Time.get_datetime_dict_from_unix_time((b0 + i) * step)["hour"])
			return 420.0 + (1750.0 * (hour - 11) if day_of[i] == 2 and hour >= 12 and hour <= 16 else 0.0)),
		_made_up_series("c", "Rate limiter", n, read, now - 2280, now, daily.call(390.0, [4])),
		_made_up_series("d", "Sparks", n, read, first + 86400, now, daily.call(365.0, [2, 3, 4])),
		_made_up_series("e", "Docs refresh", n, read, first, now - 1200, daily.call(98.0, [1, 3, 4])),
		_made_up_series("f", "Login form", n, read, first + 3600, first + 2 * 86400, daily.call(510.0, [5, 1])),
		_made_up_series("g", "Image cache", n, read, first + 7200, first + 4 * 86400, daily.call(330.0, [5, 1, 2])),
		_made_up_series("h", "Billing export", n, read, first + 3 * 86400, first + 5 * 86400, daily.call(610.0, [1, 2])),
		_made_up_series("i", "Search index", n, read, first + 4 * 86400, first + 6 * 86400, daily.call(280.0, [2, 3])),
		_made_up_series("j", "Onboarding", n, read, first + 5 * 86400, first + 6 * 86400, daily.call(240.0, [3])),
		_made_up_series("k", "Changelog", n, read, first + 5 * 86400 + 3600, first + 6 * 86400, daily.call(120.0, [3]))]
	return _made_up_span("7d", now, read, sessions, marks)


## A mark for the showcase video's cutting: the frame drawn now, and where a node is on the screen (video-production/).
func _mark(name: String, node: Variant = null) -> void:
	var line := "mark %s %d" % [name, Engine.get_frames_drawn()]
	if node is Control and is_instance_valid(node):
		var r: Rect2 = (node as Control).get_global_rect()
		line += " %d %d %d %d" % [int(r.position.x), int(r.position.y), int(r.size.x), int(r.size.y)]
	report.append(line)
	print(line)
