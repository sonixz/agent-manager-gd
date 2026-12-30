extends Control
## Agent Manager GD. Sidebar: waiting queue + project tree of live session cards. Main area: three views of the
## sessions' real terminals: Focus (one), Grid (up to four side by side), Board (tiles with live previews).
## Sessions live in tmux through the engine: closing the app leaves them running; reopening attaches again.

signal list_refreshed  # a refresh of the list is over (refresh(): one question to the engine at a time)

const SETTINGS := "user://settings.cfg"
const SetupProbe := preload("res://scripts/setup_probe.gd")  # by its path: a new class name is unknown until Godot scans the project again
const HostView := preload("res://scripts/host_view.gd")
const HostDash := preload("res://scripts/host_dash.gd")
const RepoView := preload("res://scripts/repo_view.gd")
const RepoWidgets := preload("res://scripts/repo_widgets.gd")
const SandboxView := preload("res://scripts/sandbox_view.gd")
const SandboxWidgets := preload("res://scripts/sandbox_widgets.gd")
const OnlineWidgets := preload("res://scripts/online_widgets.gd")
const ExpertWidgets := preload("res://scripts/expert_widgets.gd")
const SecretView := preload("res://scripts/secret_view.gd")
const SecretWidgets := preload("res://scripts/secret_widgets.gd")
const KeyWidgets := preload("res://scripts/key_widgets.gd")
const McpView := preload("res://scripts/mcp_view.gd")
const TunnelsService := preload("res://modules/tunnels/tunnels_service.gd")   # Loop 59: a module of its own
const TunnelsPanel := preload("res://modules/tunnels/tunnels_panel.gd")
const ExplorerModel := preload("res://modules/explorer/explorer_model.gd")   # Loops 60–62: the Session Explorer
const ExplorerPanel := preload("res://modules/explorer/explorer_panel.gd")
const AppProvenance := preload("res://modules/provenance/app_provenance.gd")   # Loop 63: what runs, measured at start
const ProvenanceCard := preload("res://modules/provenance/provenance_card.gd")
const McpWidgets := preload("res://scripts/mcp_widgets.gd")
const ClientWidgets := preload("res://scripts/client_widgets.gd")
const ACT_KEYS := ["working", "approval", "waiting", "done", "idle", "exited", "missing"]

var engine: EngineClient
var font: Font
var sessions: Array = []
var tree: Array = []          # [{name, folded, sessions}], "" = no group
var tree_sig := ""
var terms := {}               # session id -> VtTerminal (kept alive while hidden)
var selected := ""
var view := "focus"
var density := "line"         # the session list: "line" (one session per line) or "tile" (tiles that say more)
var list_item := -1           # its check mark in the ◐ menu
var side_panel: PanelContainer  # Loop 60: the left column, its width the owner's (dragged, remembered)
var side_mode := "groups"       # Loop 60: "groups" (the list as before) or "explorer" (by repository, dense)
var list_scroll: ScrollContainer
var explorer = null
var explorer_mode_btns := {}
var explorer_archived: Array = []
var explorer_archived_at := -1e9
var explorer_fake: Array = []   # the prototype and the captures: synthetic sessions instead of the engine's (never saved)
var grid_ids: Array = []      # sessions shown in the grid, selected first
var last_activity := {}
var dismissed := {}         # session id -> the request (its « since ») you closed with ✕: off the queue, still on its card
var notified := {}          # session id -> the request already announced: one toast, one flash, one chime per request
var sound_on := true
var chime: AudioStreamPlayer
var blip_done: AudioStreamPlayer
var sound_btn: Button
var cards := {}               # id -> SessionCard
var rows: Array = []          # the list as drawn: [kind, key, signature, node], to draw again only what changed
var local_wait := 0           # changes shown at once and not yet confirmed by the engine
var local_stamp := 0          # grows at each change shown at once: an older answer from the engine is not drawn over it
var refreshing := false       # a question for the list is on its way to the engine
var refresh_again := false    # another was asked meanwhile: asked once more when the answer comes
var queue_sig := ""           # « They wait for you » as drawn

var side_box: VBoxContainer
var queue_box: VBoxContainer
var list_box: VBoxContainer
var status_label: Label
var header_name: Label
var header_meta: Label
var header_state: Label
var view_buttons := {}      # the managers' buttons, by the view each opens
var view_btn: Button        # « Focus ▾ »: the way the sessions are shown, and the door to the others
var view_panel: PopupPanel  # what « Focus ▾ » opens: the ways to show the sessions, then the themes
var view_rows := {}         # a way to show the sessions -> [its button in that panel, the label of its shortcut]
var theme_chips := {}       # a theme -> its chip in that panel, drawn in the theme's own colours
var session_view := "focus" # the last way the sessions were shown: where a manager's second click comes back to
var header_box: HBoxContainer
var header_fitting := false
var header_compact := false # the bar is narrow: the managers show their sign alone
var ground := {}            # what the ground's button says (HostView.button)
var setup_at_start := true  # the ground is read once, a few seconds after the start, so its button tells the truth
var content: Control
var parking: Control          # hidden home of terminals not on screen
var empty_label: Label
var toast: PanelContainer
var toast_label: Label
var new_dialog: AcceptDialog
var f_name: LineEdit
var f_tool: OptionButton
var f_group: OptionButton
var f_cwd: LineEdit
var row_menu: PopupMenu
var group_menu: PopupMenu
var move_menu: PopupMenu
var theme_menu: PopupMenu
var menu_target := ""
var ask_dialog: ConfirmationDialog
var ask_edit: LineEdit
var ask_done: Callable
var palette: CommandPalette
var bg_rect: ColorRect
var board_previews := {}      # id -> Label (Board view)
var f_worktree: CheckBox
var f_brain: CheckBox
var f_remote: CheckBox
var f_level: OptionButton
var f_access: OptionButton   # Loop 29: file access (open, contained, read only)
const ACCESS := {  # [menu label, card badge, what it means]
	"open": ["Open (reads anywhere, writes in its folder)", "", "Claude Code's default: its file tools read anywhere except your keys, and ask or follow the level to write outside its folder"],
	"contained": ["Contained (its folder only)", "▣ contained", "Its file tools neither read nor write outside its folder and the extra folders (Claude Code's own setting). Shell commands are not contained: a guard rail, not a sandbox"],
	"readonly": ["Read only (its folder only, no edits)", "▣ read only", "Reads its folder only and edits nothing (Codex: its read-only sandbox). Shell commands are not contained"],
}
var level_menu: PopupMenu
var perm_dialog: ConfirmationDialog   # Loop 27: an open agent's permission level, applied on the same conversation
var perm_level: OptionButton
var perm_info: Label
var finish_warn: Label     # the note in the Finish dialog (a member so a theme change can colour it again)
var perm_push: CheckBox    # Loop 28: lifts the git push deny rules for this session
var perm_merge: CheckBox   # and git merge / rebase
var perm_git := {}
var perm_access: OptionButton
var perm_rw: LineEdit      # extra folders, read and write (« ; » between)
var perm_ro: LineEdit      # extra folders, read only
var perm_was := {}
var perm_machines: CheckBox   # Loop 46: its cloud-machine requests without asking
var perm_os: CheckBox      # Loop 30: Claude Code's own sandbox for its shell commands (bubblewrap)         # access and folders when the dialog opened         # its git rights when the dialog opened (only a change is sent)
const LEVELS := {  # Loop 24: [menu label, card badge, what it means]
	"ask": ["Ask before acting", "asks first", "Asks before editing files or running commands"],
	"edits": ["Auto edits (asks for commands)", "auto edits", "Edits files without asking; asks before other commands"],
	"auto": ["Auto (Claude Code decides, its default)", "", "Claude Code's own judgment decides what needs your OK (Codex: works in its folder without asking)"],
	"full": ["No permission (skips every prompt)", "⚠ no permission", "Never asks: runs everything. Your keys, ~/.ssh and .env files stay out of reach of its file tools"],
	"config": ["Per my config (Agent Manager sets no level)", "your config", "Agent Manager passes no permission option: your own Claude Code or Codex settings decide. Only for sessions you start; an agent's child gets a known level"],
}
var f_document: CheckBox
var f_browse: Button
var folder_dialog: FileDialog
var setup_probe = SetupProbe.new()
var setup_facts := {}       # what the last reading of the ground gave (Setup check); {} before the first one
var setup_thread: Thread    # the reading on its way: it takes seconds and never runs while a frame is drawn
var setup_again := false    # a reading was asked while one was on its way
var setup_host := {}        # the engine's own figures (memory, disk, what each session weighs); {} when it does not answer
var app_prov := {}          # Loop 63: what this app loaded, measured in _ready (AppProvenance.measure)
var setup_prov := {}        # GET /provenance: the engine, the app as the engine checked it, the MCP servers
var setup_hist := {}        # the same over time (/host/history), for the span chosen; {} until the engine told it
var setup_range := "1h"     # the span the dashboard shows
var setup_dash: Control     # the engine room's dashboard: kept from one layout to the next, so the page does not jump
var setup_ticks := 0        # the dashboard's 5-second ticks: the history is asked again every sixth
var setup_details := false  # every line of the ladder is shown though nothing is wrong
var setup_restart: Thread   # « Restart WSL » on its way
var setup_term: Control     # the terminal an installation runs in: what it does is seen, never done behind the page
var setup_term_what := ""   # the command it runs, as it was shown before the click
var setup_install_argv := Callable()  # the checks put their own command here, in place of the package manager
var f_brief: CheckBox
var dictation: Dictation
var voice_mode := "dictate"     # F8 dictate, F9 command
var spoken := false
var last_spoken := ""
var voice_overlay: PanelContainer
var voice_label: Label
var voice_meter: ProgressBar
var voice_kept: Array = []      # pieces of a recording that could not be written down, kept to be tried again: speech is never lost
var voice_text: TextEdit        # the dictation box: what was said, put together; Enter sends all of it
var voice_live: Label           # the phrase being heard or written
var voice_hint: Label
var earlier_menu: PopupMenu
var take := {}                  # the dictation being heard or written: mode, texts (one per piece), pending, ended, failed, cost
var earlier: Array = []         # what was sent or emptied before, newest first (kept on this computer)
var send_when_written := false  # Enter was pressed while the last words were still being written
var draft_cost := 0.0           # what the writing of the box's text cost so far (shown in its title)
const NO_PLACE := Vector2(-1, -1)
var voice_place := NO_PLACE     # where the owner put the box (its top left corner in the window); NO_PLACE: its own place
var voice_drag := ""            # "held" then "moved" while the mouse drags the box by its top line
var voice_area: Control         # the main area, whose bottom centre is the box's own place
const VOICE_SIZE := Vector2(720, 104)
const VOICE_SMALLEST := Vector2(420, 60)
var voice_size := VOICE_SIZE    # the size of the box's text area: changed by the box's bottom right corner
var voice_grip: Label
var voice_looks: Array = []     # the box's two looks: see-through while it waits, solid while it is used
var voice_mute := false         # the key is held and the microphone gives nothing: said in the box
var voice_solid := false
const DRAFT_FILE := "user://dictation-draft.txt"
const EARLIER_FILE := "user://dictation-earlier.json"
const VOICE_MAX_SECONDS := 300  # a key release that got lost (the window lost the focus) must not record for ever
var keys_list: VBoxContainer
var f_secrets: HFlowContainer   # New session: a box per secret of the vault (Loop 39)
var f_secrets_words: Label
var f_mcps: HFlowContainer      # New session: a box per MCP server of yours (Loop 49a)
var f_mcps_words: Label
var f_first: LineEdit           # New session: its first message (an MCP server's prompt, like /mcp__loop0__start)
var mcp_box: VBoxContainer      # the ⌁ MCP page (Loop 49a)
var mcp_last: Array = []        # the servers as last read
var clients_box: VBoxContainer  # Loop 50: clients from outside (ChatGPT…), on the Connect page
var clients_last: Dictionary = {}
var mcp_testing := {}           # name -> true while its Test runs
var mcp_form_servers: Array = []  # the servers New session's boxes were made from
var usage_box: VBoxContainer
var perms_box: VBoxContainer   # Loop 31: the Agent Permissions view
var access_menu: PopupMenu     # a group's default file access
var sbx_box: VBoxContainer
var f_where: OptionButton
var repos_list: VBoxContainer
var repos_cache: Array = []
var repos_summary: Label       # the sentence above the lines
var repos_form: Control        # the form to connect one: folded away once there is a repository
var repos_form_open := false
var repos_open := {}           # a repository -> its line is unfolded (asked for; the ones that need a hand unfold by themselves)
var repos_ticks := 0
var repos_unfolding := ""      # the line a click just unfolded: its details fade in
var repos_sig := ""            # what the lines were built from
var repos_branches := {}       # a repository -> its branches as the engine last read them (the map of an unfolded line)
var repos_branches_at := {}    # a repository -> when that was asked
var f_repo: OptionButton
var confirm_dialog: ConfirmationDialog
var confirm_done: Callable
var review_data := {}
var review_mode := "uncommitted"
var review_file := 0
var review_files: ItemList
var review_lines: VBoxContainer
var review_send: Button
var review_info: Label
var read_dialog: AcceptDialog
var read_text: RichTextLabel
var brain_ok := false
var brain := {}             # GET /brain/activity: the Brain, each session's key and what it did with it (never a key)
var brain_seen := {}        # session id -> calls + proposals at the last check, to make its ✦ glow when it used the Brain
var brain_badge: Button
var brain_panel: PanelContainer
var brain_glyph: Label
var brain_line1: Label
var brain_line2: Label
var header_brain: Button
var orch_btn: Button
var orch_panel: PanelContainer   # Loop 25: the orchestrator, on the right (Ctrl+O): its terminal, its question, its sessions
var orch_head: Label
var orch_state: Label
var orch_start: Button
var orch_stop: Button
var orch_term_box: VBoxContainer
var orch_hint: Label
var orch_list: VBoxContainer
var orch_plan: VBoxContainer
var orch_brain: Label
var orch_sig := ""
var orch_min := false
var orch_tab := "terminal"   # what fills the window: its terminal, its plan or its sessions
var orch_tabs := {}          # tab name -> its button
var orch_lists: ScrollContainer
var orch_beta: Label
var orch_grip: Label
var orch_sub: Label        # minimised: only its title bar shows
var orch_body: Array = []    # what hides when it is minimised
var orch_drag := ""          # "move" or "size" while the mouse drags its title bar or its corner          # what the panel shows: rebuilt only when it changes (a rebuild resized the terminal: it jumped)
var orch_foot: Label
var orch_data := {}          # GET /orchestrator: its plan, the routing rules, the budget and today's tokens
var rules_dialog: AcceptDialog
var rules_rows: VBoxContainer
var history_search: LineEdit
var history_list: VBoxContainer
var cleanup_box: VBoxContainer   # Loop 57: Clean up (plan, then close), above History
var cleanup_data := {}
var cleanup_plan := {}
var cleanup_idle_h := 72.0
var cleanup_states := {"ended": true, "missing": true, "running": false}
var cleanup_rc := false
var finish_dialog: ConfirmationDialog
var finish_info: Label
var finish_merge: CheckBox
var finish_delete: CheckBox


func activity_of(s: Dictionary) -> Array:
	var a := str(s.get("activity", s.get("state", "")))
	match a:
		"working": return [AmTheme.col("INFO"), "working"]
		"approval": return [approval_color(), "waits for your OK"]
		"awaiting_trust": return [approval_color(), "asks to trust its folder"]
		"starting": return [AmTheme.col("FAINT"), "starting"]
		"waiting": return [AmTheme.col("WARN"), "asks you something"]
		"done": return [AmTheme.col("MINT") if not AmTheme.is_light() else AmTheme.col("FOREST_LIGHT"), "done"]
		"idle": return [AmTheme.col("FAINT"), "ready"]
		"exited": return [AmTheme.col("WARM").darkened(0.2), "ended"]
		"missing": return [AmTheme.col("ERROR"), "gone · Resume brings it back"]
		"wrapping": return [AmTheme.col("WARM"), "writing its summary"]
	return [AmTheme.col("MUTED"), a]


func approval_color() -> Color:
	return Color("b4521a") if AmTheme.is_light() else Color("ff9e64")


func _ready() -> void:
	app_prov = AppProvenance.measure()   # first: what this app loaded, before anything can move the checkout
	var cfg := ConfigFile.new()
	cfg.load(SETTINGS)
	AmTheme.apply(str(cfg.get_value("ui", "theme", OS.get_environment("AGMGD_THEME") if OS.get_environment("AGMGD_THEME") != "" else "focus")))
	view = str(cfg.get_value("ui", "view", "focus"))
	session_view = str(cfg.get_value("ui", "session_view", view if _is_session_view(view) else "focus"))
	if not _is_session_view(session_view):
		session_view = "focus"
	if view in ["setup", "shortcuts", "connect"]:  # settings pages are not reopened at startup
		view = "focus"
	density = str(cfg.get_value("ui", "list", OS.get_environment("AGMGD_LIST") if OS.get_environment("AGMGD_LIST") != "" else "line"))
	if density not in ["line", "tile"]:
		density = "line"
	spoken = bool(cfg.get_value("ui", "spoken", false))
	sound_on = bool(cfg.get_value("ui", "sound", true))
	setup_range = str(HostView.range_of(str(cfg.get_value("ui", "host_range", "1h")))["id"])
	_load_keymap()
	theme = AmTheme.build()
	font = TermFont.make()
	_build()
	_build_orch_panel()
	explorer.set_prefs(cfg.get_value("ui", "explorer", {}))
	_set_side_width(float(cfg.get_value("ui", "side_width", 312)), false)
	set_side_mode(str(cfg.get_value("ui", "side_mode", OS.get_environment("AGMGD_SIDE") if OS.get_environment("AGMGD_SIDE") != "" else "groups")), false)
	engine = EngineClient.new()
	add_child(engine)
	status_label.text = "Starting the engine…"
	if not await engine.connect_engine():
		status_label.text = "The engine did not start: see the setup check."
		_render_ground_button()
		set_view("setup")
		return
	status_label.text = "%s for commands" % key_text("palette")
	_send_app_provenance()
	await refresh_brain()
	var brain_timer := Timer.new()  # the Brain is checked again every 10 s: the badge and the ✦ lights always tell the truth
	brain_timer.wait_time = 10.0
	brain_timer.autostart = true
	brain_timer.timeout.connect(refresh_brain)
	brain_timer.timeout.connect(refresh_orchestrator)
	add_child(brain_timer)
	await refresh()
	if sessions.size() > 0:
		select(str(sessions[0]["id"]))
	var timer := Timer.new()
	timer.wait_time = 2.0
	timer.autostart = true
	timer.timeout.connect(refresh)
	add_child(timer)
	var ground_timer := Timer.new()  # the bar's button for the ground says the truth: asked again every 30 s
	ground_timer.wait_time = 30.0
	ground_timer.autostart = true
	ground_timer.timeout.connect(_ground_poll)
	add_child(ground_timer)
	_ground_poll()
	_load_sandboxes()  # aside, at start: Fly.io is asked once now, so the Sandboxes page shows at once when opened
	# and the ground itself is read once, aside, a few seconds after the start (on Windows it takes three seconds
	# of PowerShell): a disk nearly full or a missing program shows on the button without opening its page
	get_tree().create_timer(5.0).timeout.connect(func() -> void:
		if setup_at_start and setup_facts.is_empty() and setup_thread == null:
			_setup_read())


func _notification(what: int) -> void:
	if what == NOTIFICATION_WM_CLOSE_REQUEST and engine:
		engine.stop_engine()  # the sessions stay in tmux


func _exit_tree() -> void:
	if setup_thread != null:
		setup_thread.wait_to_finish()  # a thread must be joined before it is freed; at most the few seconds of a reading
	if setup_restart != null:
		setup_restart.wait_to_finish()


# ------------------------------------------------------------------ shortcuts
## The top bar (Loop 36). The ways to look at the sessions are one « View » button that names the one in use and
## opens their list. The managers stand beside it, one button each: a click opens a manager's page, a second click
## comes back to the sessions. More managers will come (SSH, MCP): each is one line here and its page.
const SESSION_VIEWS := [["focus", "Focus"], ["grid", "Grid"], ["board", "Board"], ["history", "History"], ["review", "Review"]]
const MANAGERS := [
	["setup", "", "", ""],  # the ground: WSL on Windows, the computer on Linux. Its button is alive: see _render_ground_button
	["keys", "⚷ Keys", "⚷", "Your keys, step by step: the voice (OpenAI), cloud sandboxes (Fly.io), your projects' secrets (dotenvx)"],
	["sandboxes", "☁ Cloud", "☁", "Cloud machines on Fly.io: private sandboxes, and services bound to a public URL"],
	["experts", "✦ Experts", "✦", "Experts: skills (the open Agent Skills standard) and the experts made of them, launched in Claude Code or Codex"],
	["repos", "⎇ Repos", "⎇", "Connected repositories and their deploy keys"],
	["mcp", "⌁ MCP", "⌁", "Your MCP servers: add one by its address, test it, give it to the sessions you choose, start a session with it"],
	["tunnels", "⇄ Tunnels", "⇄", "Your tunnels, as MCP Tunnel Manager sees them: health, port, errors; start or stop only the ones you tick"],
]

const DEFAULT_KEYS := {"palette": "Ctrl+K", "new": "Ctrl+N", "focus": "Ctrl+F", "grid": "Ctrl+G", "board": "Ctrl+B",
	"history": "Ctrl+H", "review": "Ctrl+R", "next": "Ctrl+Down", "prev": "Ctrl+Up", "approve": "Ctrl+A",
	"dictate": "F8", "command": "F9", "orchestrator": "Ctrl+O"}
const KEY_LABELS := {"palette": "Command palette", "new": "New session", "focus": "Focus view", "grid": "Grid view",
	"board": "Board view", "history": "History", "review": "Review", "next": "Next session", "prev": "Previous session",
	"approve": "Approve the first session waiting for an OK", "dictate": "Hold to dictate (voice)",
	"command": "Hold for a voice command", "orchestrator": "Show or hide the orchestrator"}
var keymap := DEFAULT_KEYS.duplicate()
var key_capture := ""  # the action waiting for its new key (Shortcuts screen)


func _load_keymap() -> void:
	var cfg := ConfigFile.new()
	cfg.load(SETTINGS)
	for a in DEFAULT_KEYS:
		keymap[a] = str(cfg.get_value("keys", a, DEFAULT_KEYS[a]))


func _save_key(action: String, binding: String) -> void:
	keymap[action] = binding
	var cfg := ConfigFile.new()
	cfg.load(SETTINGS)
	cfg.set_value("keys", action, binding)
	cfg.save(SETTINGS)


func key_text(action: String) -> String:
	return str(keymap.get(action, ""))


func _run_action(a: String) -> void:
	match a:
		"palette": open_palette()
		"new": _open_new()
		"focus", "grid", "board", "history", "review": set_view(a)
		"next": _step(1)
		"prev": _step(-1)
		"approve": _approve_first()
		"orchestrator": toggle_orchestrator()


func _input(e: InputEvent) -> void:
	if not (e is InputEventKey):
		return
	var k := e as InputEventKey
	if key_capture != "" and k.pressed and not k.echo:
		if k.keycode not in [KEY_CTRL, KEY_SHIFT, KEY_ALT, KEY_META]:
			if k.keycode != KEY_ESCAPE:
				var t := k.as_text_keycode()
				if key_capture in ["dictate", "command"]:
					t = OS.get_keycode_string(k.keycode)  # a key you hold: no modifiers
				_save_key(key_capture, t)
			key_capture = ""
			if view == "shortcuts":
				_layout_view()
		get_viewport().set_input_as_handled()
		return
	# the voice keys: hold to talk (works even when the terminal has the focus)
	var single := OS.get_keycode_string(k.keycode)
	if not k.echo and (single == keymap["dictate"] or single == keymap["command"]):
		if k.pressed:
			voice_mode = "dictate" if single == keymap["dictate"] else "command"
			_voice_start()
		else:
			_voice_stop()
		get_viewport().set_input_as_handled()
		return
	if not (k.pressed and not k.echo):
		return
	var in_terminal := get_viewport().gui_get_focus_owner() != null and get_viewport().gui_get_focus_owner().is_class("VtTerminal")
	var t := k.as_text_keycode()
	# a terminal keeps its keys: there, only Ctrl+Shift shortcuts (or a Ctrl binding typed with Shift) and F-keys act
	var without_shift := t.replace("Shift+", "") if k.ctrl_pressed and k.shift_pressed else ""
	for a in keymap:
		if a in ["dictate", "command"]:
			continue
		var b := str(keymap[a])
		var ok := false
		if b == t:
			ok = not in_terminal or b.begins_with("Ctrl+Shift+") or (not b.contains("Ctrl+") and not b.contains("Alt+") and t.begins_with("F"))
		elif without_shift != "" and b == without_shift:
			ok = true
		if ok:
			_run_action(a)
			get_viewport().set_input_as_handled()
			return


func _step(d: int) -> void:
	if sessions.is_empty():
		return
	var ids := sessions.map(func(x): return str(x["id"]))
	var i := ids.find(selected)
	select(ids[(i + d + ids.size()) % ids.size()])


func _approve_first() -> void:
	for x in sessions:
		if str(x.get("activity", "")) == "approval":
			await _keys(str(x["id"]), ["Enter"])
			return


# ------------------------------------------------------------------ layout
func _build() -> void:
	bg_rect = ColorRect.new()
	bg_rect.set_anchors_preset(PRESET_FULL_RECT)
	add_child(bg_rect)
	var root := HBoxContainer.new()
	root.name = "Root"
	root.set_anchors_preset(PRESET_FULL_RECT)
	root.add_theme_constant_override("separation", 0)
	add_child(root)
	var side := PanelContainer.new()
	side.name = "Side"
	side.custom_minimum_size = Vector2(312, 0)
	side_panel = side
	root.add_child(side)
	side_box = VBoxContainer.new()
	side_box.add_theme_constant_override("separation", 10)
	side.add_child(side_box)
	var brand := HBoxContainer.new()
	side_box.add_child(brand)
	var logo := Label.new()
	logo.name = "Logo"
	logo.text = "◆ AGENT MANAGER"
	logo.add_theme_font_size_override("font_size", 13)
	logo.size_flags_horizontal = SIZE_EXPAND_FILL
	brand.add_child(logo)
	var gd := Label.new()
	gd.name = "Gd"
	gd.text = "GD"
	gd.add_theme_font_size_override("font_size", 13)
	brand.add_child(gd)
	var top := HBoxContainer.new()
	top.add_theme_constant_override("separation", 6)
	side_box.add_child(top)
	var new_btn := Button.new()
	new_btn.text = "+  New session"
	new_btn.tooltip_text = "Ctrl+Shift+N"
	new_btn.size_flags_horizontal = SIZE_EXPAND_FILL
	new_btn.pressed.connect(_open_new)
	top.add_child(new_btn)
	var grp_btn := Button.new()
	grp_btn.text = "+ Group"
	grp_btn.pressed.connect(func() -> void: _ask("New group", "", _new_group))
	top.add_child(grp_btn)
	queue_box = VBoxContainer.new()
	queue_box.add_theme_constant_override("separation", 6)
	side_box.add_child(queue_box)
	# Loop 60: two ways to see the sessions, the owner's choice, remembered: the groups as before, or the Explorer
	var modes := HBoxContainer.new()
	modes.add_theme_constant_override("separation", 4)
	side_box.add_child(modes)
	for m in [["groups", "Groups", "Your groups, as you arranged them (drag to reorder)"],
			["explorer", "Explorer", "By repository, dense: search, filters, sort, favourites, archives apart"]]:
		var mb := Button.new()
		mb.text = m[1]
		mb.toggle_mode = true
		mb.tooltip_text = m[2]
		mb.size_flags_horizontal = SIZE_EXPAND_FILL
		mb.add_theme_font_size_override("font_size", 12)
		mb.pressed.connect(set_side_mode.bind(m[0]))
		modes.add_child(mb)
		explorer_mode_btns[m[0]] = mb
	var scroll := ScrollContainer.new()
	scroll.size_flags_vertical = SIZE_EXPAND_FILL
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	side_box.add_child(scroll)
	list_scroll = scroll
	explorer = ExplorerPanel.new()
	explorer.visible = false
	side_box.add_child(explorer)
	explorer.picked.connect(select)
	explorer.restore.connect(func(id: String) -> void: _restore(id))
	explorer.menu.connect(func(sid: String, at: Vector2) -> void:
		menu_target = sid
		row_menu.popup(Rect2i(Vector2i(at), Vector2i.ZERO)))
	explorer.prefs_changed.connect(func(p: Dictionary) -> void:
		if bool(p.get("archives_open", false)):
			_explorer_archives()
		_save("explorer", p))
	list_box = VBoxContainer.new()
	list_box.size_flags_horizontal = SIZE_EXPAND_FILL
	list_box.add_theme_constant_override("separation", 6)
	scroll.add_child(list_box)
	brain_badge = Button.new()
	brain_badge.custom_minimum_size = Vector2(0, 54)
	brain_badge.tooltip_text = "The Second Brain: who holds a key, what the sessions proposed"
	brain_badge.pressed.connect(_toggle_brain_panel)
	side_box.add_child(brain_badge)
	var bh := HBoxContainer.new()
	bh.set_anchors_and_offsets_preset(PRESET_FULL_RECT, PRESET_MODE_MINSIZE, 10)
	bh.add_theme_constant_override("separation", 10)
	bh.mouse_filter = MOUSE_FILTER_IGNORE
	brain_badge.add_child(bh)
	brain_glyph = Label.new()
	brain_glyph.text = "✦"
	brain_glyph.add_theme_font_size_override("font_size", 24)
	brain_glyph.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
	brain_glyph.pivot_offset = Vector2(9, 16)
	bh.add_child(brain_glyph)
	var bv := VBoxContainer.new()
	bv.alignment = BoxContainer.ALIGNMENT_CENTER
	bv.add_theme_constant_override("separation", 0)
	bv.mouse_filter = MOUSE_FILTER_IGNORE
	bh.add_child(bv)
	brain_line1 = Label.new()
	brain_line1.text = "Second Brain · checking…"
	brain_line1.add_theme_font_size_override("font_size", 13)
	brain_line1.add_theme_font_override("font", AmTheme.ui_font(650))
	bv.add_child(brain_line1)
	brain_line2 = Label.new()
	brain_line2.add_theme_font_size_override("font_size", 11)
	bv.add_child(brain_line2)
	status_label = Label.new()
	status_label.add_theme_font_size_override("font_size", 11)
	status_label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	side_box.add_child(status_label)
	# main area: header + content
	var main := VBoxContainer.new()
	main.name = "MainCol"
	main.size_flags_horizontal = SIZE_EXPAND_FILL
	main.add_theme_constant_override("separation", 0)
	root.add_child(_side_handle())
	root.add_child(main)
	var header := PanelContainer.new()
	header.name = "Header"
	main.add_child(header)
	var hb := HBoxContainer.new()
	hb.add_theme_constant_override("separation", 10)
	header.add_child(hb)
	var titles := VBoxContainer.new()
	titles.size_flags_horizontal = SIZE_EXPAND_FILL
	titles.add_theme_constant_override("separation", 0)
	hb.add_child(titles)
	header_name = Label.new()
	header_name.add_theme_font_size_override("font_size", 17)
	header_name.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	titles.add_child(header_name)
	header_meta = Label.new()
	header_meta.add_theme_font_size_override("font_size", 12)
	header_meta.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	titles.add_child(header_meta)
	header_brain = Button.new()
	header_brain.flat = true
	header_brain.add_theme_font_size_override("font_size", 12)
	header_brain.pressed.connect(_toggle_brain_panel)
	hb.add_child(header_brain)
	header_state = Label.new()
	header_state.add_theme_font_size_override("font_size", 13)
	header_state.mouse_filter = Control.MOUSE_FILTER_PASS   # Loop 51a: its tooltip says why a session was stopped
	hb.add_child(header_state)
	view_btn = Button.new()
	view_btn.name = "ViewBtn"
	view_btn.toggle_mode = true
	view_btn.tooltip_text = "How the sessions are shown (Focus, Grid, Board, History, Review), and the theme"
	view_btn.pressed.connect(_open_view_panel)
	hb.add_child(view_btn)
	_build_view_panel()
	var resume_btn := Button.new()
	resume_btn.name = "ResumeBtn"
	resume_btn.text = "↻ Resume"
	resume_btn.tooltip_text = "Start it again on its own conversation"
	resume_btn.visible = false
	resume_btn.pressed.connect(func() -> void: _resume(selected, ""))
	hb.add_child(resume_btn)
	hb.add_child(VSeparator.new())
	for m in MANAGERS:
		var b := Button.new()
		b.name = "Manager_" + str(m[0])
		b.text = str(m[1])
		b.tooltip_text = str(m[3])
		b.toggle_mode = true
		b.pressed.connect(_toggle_manager.bind(str(m[0])))
		hb.add_child(b)
		view_buttons[m[0]] = b
	hb.add_child(VSeparator.new())
	orch_btn = Button.new()  # Loop 25: shows or hides the orchestrator's panel on the right
	orch_btn.text = "◆ Orchestrator · beta"
	orch_btn.tooltip_text = "The orchestrator: it plans, starts sessions and hands you their work (%s)" % key_text("orchestrator")
	orch_btn.toggle_mode = true
	orch_btn.pressed.connect(toggle_orchestrator)
	hb.add_child(orch_btn)
	header_box = hb
	hb.resized.connect(_fit_header)
	sound_btn = Button.new()  # the small sounds, on or muted (there is no spoken notice any more)
	sound_btn.text = "♪" if sound_on else "♪ off"
	sound_btn.toggle_mode = true
	sound_btn.button_pressed = not sound_on
	sound_btn.tooltip_text = "Small sounds: a soft blip when an agent waits for you, a quieter tick when one finishes. Click to mute or unmute"
	sound_btn.pressed.connect(func() -> void: set_sound(not sound_on))
	hb.add_child(sound_btn)
	var theme_btn := Button.new()
	theme_btn.text = "◐"
	theme_btn.tooltip_text = "Settings: the list, usage, agent permissions, keys, shortcuts, connections, setup check"
	theme_btn.pressed.connect(func() -> void: theme_menu.popup(Rect2i(Vector2i(theme_btn.get_screen_position() + Vector2(0, theme_btn.size.y)), Vector2i.ZERO)))
	hb.add_child(theme_btn)
	var more := Button.new()
	more.text = "⋯"
	more.tooltip_text = "Restart, stop, remove…"
	more.pressed.connect(func() -> void:
		menu_target = selected
		row_menu.popup(Rect2i(Vector2i(more.get_screen_position() + Vector2(0, more.size.y)), Vector2i.ZERO)))
	hb.add_child(more)
	var area := Control.new()
	area.size_flags_vertical = SIZE_EXPAND_FILL
	area.clip_contents = true
	main.add_child(area)
	content = MarginContainer.new()
	content.set_anchors_preset(PRESET_FULL_RECT)
	for side_name in ["left", "right", "top", "bottom"]:
		content.add_theme_constant_override("margin_" + side_name, 10)
	area.add_child(content)
	parking = Control.new()
	parking.visible = false
	area.add_child(parking)
	empty_label = Label.new()
	empty_label.text = "No session yet.\nStart one with « + New session »: Claude Code, Codex or a shell, in the folder you choose."
	empty_label.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	empty_label.set_anchors_preset(PRESET_CENTER)
	empty_label.grow_horizontal = GROW_DIRECTION_BOTH
	area.add_child(empty_label)
	toast = PanelContainer.new()
	toast.z_index = 10  # above the floating orchestrator
	toast.set_anchors_preset(PRESET_BOTTOM_RIGHT)
	toast.grow_horizontal = GROW_DIRECTION_BEGIN
	toast.grow_vertical = GROW_DIRECTION_BEGIN
	toast.position = Vector2(-24, -24)
	toast.visible = false
	toast_label = Label.new()
	toast.add_child(toast_label)
	area.add_child(toast)
	_build_new_dialog()
	_build_menus()
	palette = CommandPalette.new()
	add_child(palette)
	dictation = Dictation.new()
	add_child(dictation)
	_build_voice_overlay(area)
	_restyle()


## Colours that are not in the Theme resource (panels, labels), applied again when the theme changes.
func _restyle() -> void:
	bg_rect.color = AmTheme.col("BG")
	(get_node("Root/Side") as PanelContainer).add_theme_stylebox_override("panel", AmTheme.box(AmTheme.col("BG_2"), 0, AmTheme.col("BORDER"), 0, 14))
	(get_node("Root/MainCol/Header") as PanelContainer).add_theme_stylebox_override("panel", AmTheme.box(AmTheme.col("BG_2"), 0, AmTheme.col("BORDER"), 0, 12))
	var logo: Label = side_box.get_child(0).get_node("Logo")
	logo.add_theme_color_override("font_color", AmTheme.col("MINT"))
	logo.add_theme_font_override("font", AmTheme.ui_font(700))
	var gd: Label = side_box.get_child(0).get_node("Gd")
	gd.add_theme_color_override("font_color", AmTheme.col("WARM"))
	gd.add_theme_font_override("font", AmTheme.ui_font(700))
	status_label.add_theme_color_override("font_color", AmTheme.col("FAINT"))
	header_meta.add_theme_color_override("font_color", AmTheme.col("MUTED"))
	header_name.add_theme_font_override("font", AmTheme.ui_font(650))
	empty_label.add_theme_color_override("font_color", AmTheme.col("MUTED"))
	toast.add_theme_stylebox_override("panel", AmTheme.box(AmTheme.col("PANEL_2"), 10, approval_color(), 1, 12))
	# Coloured once when the window was built, these kept the theme the app had started with: the voice panel (F8, F9)
	# stayed neon on the green theme, and three dialog texts kept the old text colour.
	if voice_overlay:
		_style_voice_box()
	if read_text:
		read_text.add_theme_color_override("default_color", AmTheme.col("TEXT"))
	if perm_info:
		perm_info.add_theme_color_override("font_color", AmTheme.col("MUTED"))
	if finish_warn:
		finish_warn.add_theme_color_override("font_color", AmTheme.col("MUTED"))
	for t in terms.values():
		_style_terminal(t)
	if orch_panel:
		_style_orch_panel()
	if brain_badge and brain_glyph:
		_render_brain_badge(false)


func _style_terminal(t: Control) -> void:
	t.background = AmTheme.col("BG")
	t.foreground = AmTheme.col("TEXT")
	t.palette = AmTheme.ansi()


func set_theme_name(name: String) -> void:
	AmTheme.apply(name)
	theme = AmTheme.build()
	_save("theme", name)
	_restyle()
	tree_sig = ""
	await refresh()
	_layout_view()


## Loop 60: the left column shows the groups (as before) or the Session Explorer. Remembered; nothing else changes.
func set_side_mode(m: String, save := true) -> void:
	side_mode = m if m in ["groups", "explorer"] else "groups"
	for k in explorer_mode_btns:
		explorer_mode_btns[k].button_pressed = k == side_mode
	list_scroll.visible = side_mode == "groups"
	explorer.visible = side_mode == "explorer"
	if save:
		_save("side_mode", side_mode)
	if side_mode == "explorer":
		_feed_explorer()
		if bool(explorer.prefs.get("archives_open", false)):
			_explorer_archives()


func _feed_explorer() -> void:
	if explorer != null and explorer.visible:
		explorer.set_data(sessions if explorer_fake.is_empty() else explorer_fake, explorer_archived, selected)


## The closed sessions for the Explorer's archives: read from History when the section is open, at most every 30 s.
func _explorer_archives(force := false) -> void:
	if not force and Time.get_ticks_msec() / 1000.0 - explorer_archived_at < 30.0:
		return
	explorer_archived_at = Time.get_ticks_msec() / 1000.0
	var r := await engine.call_api("GET", "/history")
	if not r.has("error"):
		explorer_archived = (r.get("sessions", []) as Array).filter(func(x): return x is Dictionary and bool(x.get("archived", false))).map(func(x: Dictionary) -> Dictionary:
			var y := x.duplicate()
			y.erase("conversations")   # the archives list needs names, repositories and dates, not every conversation
			y.erase("summaries")
			return y)
		_feed_explorer()


## Loop 60: the left column is as wide as the owner drags it (220 to 560, 45 % of the window at most), a double
## click or Enter on the handle brings back 312; ← → move it by 8 (Shift: 32). Saved when the drag ends.
func _set_side_width(w: float, save := true) -> void:
	var most := minf(560.0, maxf(220.0, get_viewport_rect().size.x * 0.45)) if is_inside_tree() else 560.0
	var v := clampf(w, 220.0, most)
	side_panel.custom_minimum_size.x = v
	explorer.prefs["width"] = int(v)
	if save:
		_save("side_width", v)


func _side_handle() -> Control:
	var h := Control.new()
	h.name = "SideHandle"
	h.custom_minimum_size = Vector2(6, 0)
	h.mouse_default_cursor_shape = Control.CURSOR_HSIZE
	h.focus_mode = Control.FOCUS_ALL
	h.tooltip_text = "Drag to widen or narrow the sessions' column · double click: back to its usual width"
	var state := {"drag": false, "hover": false}
	h.draw.connect(func() -> void:
		var col := AmTheme.col("MINT") if state["drag"] else (AmTheme.col("FOREST_LIGHT") if state["hover"] or h.has_focus() else AmTheme.col("BORDER"))
		var bw := 2.0 if state["drag"] or state["hover"] or h.has_focus() else 1.0
		h.draw_rect(Rect2(h.size.x * 0.5 - bw * 0.5, 0, bw, h.size.y), col))
	h.mouse_entered.connect(func() -> void:
		state["hover"] = true
		h.queue_redraw())
	h.mouse_exited.connect(func() -> void:
		state["hover"] = false
		h.queue_redraw())
	h.gui_input.connect(func(e: InputEvent) -> void:
		if e is InputEventMouseButton and e.button_index == MOUSE_BUTTON_LEFT:
			if e.double_click:
				_set_side_width(312.0)
			elif e.pressed:
				state["drag"] = true
			else:
				if state["drag"]:
					_set_side_width(side_panel.custom_minimum_size.x)   # saved when the drag ends, not at every move
				state["drag"] = false
			h.queue_redraw()
		elif e is InputEventMouseMotion and state["drag"]:
			_set_side_width(side_panel.custom_minimum_size.x + e.relative.x, false)
		elif e is InputEventKey and e.pressed:
			var step := 32.0 if e.shift_pressed else 8.0
			if e.keycode == KEY_LEFT:
				_set_side_width(side_panel.custom_minimum_size.x - step)
			elif e.keycode == KEY_RIGHT:
				_set_side_width(side_panel.custom_minimum_size.x + step)
			elif e.keycode in [KEY_ENTER, KEY_KP_ENTER]:
				_set_side_width(312.0)
			else:
				return
			h.accept_event())
	return h


## The session list: one session per line ("line"), or tiles that say more ("tile"). Remembered.
func set_list(d: String) -> void:
	density = d
	_save("list", d)
	if list_item >= 0:
		theme_menu.set_item_checked(list_item, d == "line")
	tree_sig = ""
	_render_list()


func _save(key: String, value: Variant) -> void:
	var cfg := ConfigFile.new()
	cfg.load(SETTINGS)
	cfg.set_value("ui", key, value)
	cfg.save(SETTINGS)


func _build_new_dialog() -> void:
	new_dialog = AcceptDialog.new()
	new_dialog.title = "New session"
	new_dialog.ok_button_text = "Start"
	add_child(new_dialog)
	var g := GridContainer.new()
	g.columns = 2
	g.add_theme_constant_override("h_separation", 12)
	g.add_theme_constant_override("v_separation", 10)
	new_dialog.add_child(g)
	g.add_child(_muted("Name"))
	f_name = LineEdit.new()
	f_name.custom_minimum_size = Vector2(380, 0)
	f_name.placeholder_text = "for example: Brain themes"
	g.add_child(f_name)
	g.add_child(_muted("Tool"))
	f_tool = OptionButton.new()
	for t in [["claude", "✻  Claude Code"], ["codex", "◎  Codex"], ["shell", "❯  Shell"]]:
		f_tool.add_item(t[1])
		f_tool.set_item_metadata(f_tool.item_count - 1, t[0])
	g.add_child(f_tool)
	g.add_child(_muted("Group"))
	f_group = OptionButton.new()
	g.add_child(f_group)
	g.add_child(_muted("Where"))
	f_where = OptionButton.new()
	f_where.add_item("This computer")
	f_where.set_item_metadata(0, "local")
	f_where.add_item("☁ A cloud sandbox (Fly.io)")
	f_where.set_item_metadata(1, "sandbox")
	f_where.tooltip_text = "A throw-away machine on Fly.io for this session; you destroy it yourself in Sandboxes"
	g.add_child(f_where)
	g.add_child(_muted("Repository"))
	f_repo = OptionButton.new()
	f_repo.tooltip_text = "A connected repository: the session works in its folder and git uses its deploy key"
	f_repo.item_selected.connect(func(_i: int) -> void:
		var on := str(f_repo.get_selected_metadata()) != ""
		f_cwd.editable = not on
		f_browse.disabled = on  # a connected repository has its own folder
		if on:
			for r in repos_cache:
				if str(r["id"]) == str(f_repo.get_selected_metadata()):
					f_cwd.text = str(r["local_path"]) if str(r["local_path"]) != "" else "(cloned on first use)"
		_check_brief())
	g.add_child(f_repo)
	g.add_child(_muted("Folder"))
	var cwd_row := HBoxContainer.new()
	cwd_row.add_theme_constant_override("separation", 6)
	f_cwd = LineEdit.new()
	f_cwd.text = "~"
	f_cwd.placeholder_text = "C:\\git-2026\\my-project or ~/my-project"
	f_cwd.size_flags_horizontal = SIZE_EXPAND_FILL
	cwd_row.add_child(f_cwd)
	f_browse = Button.new()
	f_browse.text = "Browse…"
	f_browse.tooltip_text = "Pick the folder (a Windows folder, or one in WSL through \\\\wsl.localhost)"
	f_browse.pressed.connect(_pick_folder)
	cwd_row.add_child(f_browse)
	g.add_child(cwd_row)
	g.add_child(Control.new())
	f_worktree = CheckBox.new()
	f_worktree.text = "In its own git branch (a worktree beside the repository)"
	f_worktree.tooltip_text = "The session works in <repository>-worktrees/<name> on branch am/<name>; Finish merges it back."
	g.add_child(f_worktree)
	var lv_label := Label.new()
	lv_label.text = "Permissions"
	g.add_child(lv_label)
	f_level = OptionButton.new()
	for k in LEVELS:
		f_level.add_item(LEVELS[k][0])
		f_level.set_item_metadata(f_level.item_count - 1, k)
		f_level.set_item_tooltip(f_level.item_count - 1, LEVELS[k][2])
	f_level.select(2)
	f_level.tooltip_text = "What the agent may do without asking you. Paths with your keys are refused at every level. A session started by an agent never gets more than its parent."
	g.add_child(f_level)
	var ac_label := Label.new()
	ac_label.text = "File access"
	g.add_child(ac_label)
	f_access = OptionButton.new()
	for k in ACCESS:
		f_access.add_item(ACCESS[k][0])
		f_access.set_item_metadata(f_access.item_count - 1, k)
		f_access.set_item_tooltip(f_access.item_count - 1, ACCESS[k][2])
	f_access.tooltip_text = "Where the agent's file tools may read and write. A guard rail on Claude's own tools, not a sandbox for shell commands."
	g.add_child(f_access)
	g.add_child(Control.new())
	f_brain = CheckBox.new()
	f_brain.text = "Share the Second Brain (a key of its own, proposals wait for your OK)"
	f_brain.toggled.connect(func(_on: bool) -> void: _check_document())
	g.add_child(f_brain)
	g.add_child(Control.new())
	f_document = CheckBox.new()  # under the Brain: the agent orients in the Brain first and documents as it works
	f_document.text = "↳ Document this session in the Brain as it works"
	g.add_child(f_document)
	g.add_child(Control.new())
	f_brief = CheckBox.new()
	f_brief.text = "Brief it with the latest summary of this folder"
	g.add_child(f_brief)
	g.add_child(Control.new())
	f_remote = CheckBox.new()  # Claude Code's Remote Control: on by default, untick to keep the session here only
	f_remote.text = "Remote Control: also on claude.ai/code and the Claude app"
	f_remote.button_pressed = true
	f_remote.tooltip_text = "The session appears in claude.ai/code under « Group · Name »; Claude Code only"
	g.add_child(f_remote)
	var sec_label := Label.new()
	sec_label.text = "Secrets"
	g.add_child(sec_label)
	var sec_box := VBoxContainer.new()
	f_secrets = HFlowContainer.new()
	f_secrets.add_theme_constant_override("h_separation", 10)
	sec_box.add_child(f_secrets)
	f_secrets_words = _muted("")
	f_secrets_words.add_theme_font_size_override("font_size", 11)
	f_secrets_words.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	f_secrets_words.custom_minimum_size = Vector2(420, 0)
	sec_box.add_child(f_secrets_words)
	g.add_child(sec_box)
	var mcp_label := Label.new()   # Loop 49a: the owner's MCP servers, ticked for this session
	mcp_label.text = "MCP servers"
	g.add_child(mcp_label)
	var mcp_col := VBoxContainer.new()
	f_mcps = HFlowContainer.new()
	f_mcps.add_theme_constant_override("h_separation", 10)
	mcp_col.add_child(f_mcps)
	f_mcps_words = _muted("")
	f_mcps_words.add_theme_font_size_override("font_size", 11)
	f_mcps_words.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	f_mcps_words.custom_minimum_size = Vector2(420, 0)
	mcp_col.add_child(f_mcps_words)
	g.add_child(mcp_col)
	var first_label := Label.new()
	first_label.text = "First message"
	g.add_child(first_label)
	f_first = LineEdit.new()
	f_first.placeholder_text = "optional: what the agent starts with, like /mcp__loop0__start \"my idea\""
	f_first.tooltip_text = "Sent as the agent's first message (Claude Code or Codex). An MCP server's prompt is called /mcp__<server>__<prompt>."
	g.add_child(f_first)
	f_cwd.text_changed.connect(func(_t: String) -> void: _check_brief())
	f_tool.item_selected.connect(func(_i: int) -> void: _check_brief())
	f_where.item_selected.connect(func(_i: int) -> void:
		_check_remote()
		_mcp_words())
	f_group.item_selected.connect(func(_i: int) -> void: _group_level_default())
	new_dialog.confirmed.connect(_create)


func _muted(t: String) -> Label:
	var l := Label.new()
	l.text = t
	l.add_theme_color_override("font_color", AmTheme.col("MUTED"))
	return l


## The folder picker (Windows' own dialog when available): it opens on the last folder chosen.
var folder_target: Callable


func _pick_folder() -> void:
	_pick_folder_then(f_cwd.text, func(dir: String) -> void:
		f_cwd.text = dir
		_check_brief())


## Opens the picker at `near` (or the last folder chosen) and gives the chosen folder (Windows form on Windows).
func _pick_folder_then(near: String, done: Callable) -> void:
	folder_target = done
	if folder_dialog == null:
		folder_dialog = FileDialog.new()
		folder_dialog.file_mode = FileDialog.FILE_MODE_OPEN_DIR
		folder_dialog.access = FileDialog.ACCESS_FILESYSTEM
		folder_dialog.use_native_dialog = true
		folder_dialog.title = "Choose a folder"
		folder_dialog.dir_selected.connect(func(dir: String) -> void:
			_save("last_folder", dir)
			if folder_target.is_valid():
				folder_target.call(dir.replace("/", "\\") if engine.on_windows else dir))
		add_child(folder_dialog)
	var cfg := ConfigFile.new()
	cfg.load(SETTINGS)
	var start := str(cfg.get_value("ui", "last_folder", ""))
	var typed := near.strip_edges()
	if typed.length() > 2 and (typed[1] == ":" or typed.begins_with("\\\\")):
		start = typed
	if start != "":
		folder_dialog.current_dir = start
	folder_dialog.popup_centered_ratio(0.6)


func _check_remote() -> void:
	var claude := str(f_tool.get_selected_metadata()) == "claude"
	var local := str(f_where.get_selected_metadata()) != "sandbox"
	f_remote.disabled = not (claude and local)
	f_remote.tooltip_text = "The session appears in claude.ai/code under « Group · Name »" if not f_remote.disabled else ("Claude Code only" if not claude else "Not in cloud sandboxes yet")
	_check_document()


func _check_document() -> void:
	var claude := str(f_tool.get_selected_metadata()) == "claude"
	var local := str(f_where.get_selected_metadata()) != "sandbox"
	f_document.disabled = not (f_brain.button_pressed and not f_brain.disabled and claude and local)
	if f_document.disabled:
		f_document.button_pressed = false
	f_document.tooltip_text = ("The agent first reads where the project stands in the Brain (its card, the last session, open questions), then proposes decisions, your words and a session journal at each milestone; proposals still go through the archivist" if not f_document.disabled
		else ("Share the Second Brain first" if not f_brain.button_pressed or f_brain.disabled else ("Claude Code only for now" if not claude else "Not in cloud sandboxes yet")))


func _check_brief() -> void:
	_check_remote()
	f_brief.disabled = true
	f_brief.button_pressed = false
	f_brief.text = "Brief it with the latest summary of this folder (none yet)"
	if str(f_tool.get_selected_metadata()) == "shell" or f_cwd.text.strip_edges() == "":
		return
	var cwd := f_cwd.text.strip_edges()
	var r := await engine.call_api("GET", "/summaries?cwd=" + cwd.uri_encode())
	if f_cwd.text.strip_edges() != cwd:
		return  # the folder changed while we asked
	var list: Array = r.get("summaries", [])
	if list.is_empty():
		return
	f_brief.disabled = false
	f_brief.button_pressed = true
	f_brief.text = "Brief it with the latest summary of this folder (%s, a short first message)" % _date(float(list[0]["created"]))


func _open_new(where := "", tool := "", mcp := "", first := "") -> void:
	f_name.text = ""
	if f_first != null:
		f_first.text = first
	f_cwd.editable = true
	f_browse.disabled = false
	f_repo.clear()
	f_repo.add_item("(none: a folder)")
	f_repo.set_item_metadata(0, "")
	var rr := await engine.call_api("GET", "/repos")
	repos_cache = rr.get("repos", [])
	for r in repos_cache:
		if str(r["status"]) == "connected":
			f_repo.add_item("⎇ " + str(r["name"]))
			f_repo.set_item_metadata(f_repo.item_count - 1, str(r["id"]))
	f_worktree.button_pressed = false
	f_brain.disabled = not brain_ok
	f_brain.button_pressed = brain_ok
	f_brain.tooltip_text = "" if brain_ok else "The Second Brain is not running on this computer"
	f_document.button_pressed = false
	_check_brief()
	f_group.clear()
	f_group.add_item("(no group)")
	f_group.set_item_metadata(0, "")
	for g in tree:
		if str(g["name"]) != "":
			f_group.add_item(str(g["name"]))
			f_group.set_item_metadata(f_group.item_count - 1, str(g["name"]))
	var cur := str(_session(selected).get("grp", ""))
	for i in f_group.item_count:
		if str(f_group.get_item_metadata(i)) == cur:
			f_group.select(i)
	_group_level_default()
	for i in f_where.item_count:  # Loop 16: « Deploy » from the Sandboxes tab opens it ready for the cloud
		if where != "" and str(f_where.get_item_metadata(i)) == where:
			f_where.select(i)
	for i in f_tool.item_count:
		if tool != "" and str(f_tool.get_item_metadata(i)) == tool:
			f_tool.select(i)
	f_remote.button_pressed = true
	_check_remote()
	await _fill_secret_boxes()
	await _fill_mcp_boxes(mcp)
	new_dialog.popup_centered()
	f_name.grab_focus()


# ------------------------------------------------------------------ data
## One question to the engine at a time (owner, 2026-11-15: « des latences »). The 2-second timer asked again even
## when the last answer had not come: slow answers piled up, and an older one arriving last drew the list as it was
## before. Now a refresh asked while one is on its way is done once, right after it.
func refresh() -> void:
	if refreshing:
		refresh_again = true
		await list_refreshed  # who waits for it (« await refresh() » after a change) gets the answer asked after it
		return
	refreshing = true
	await _refresh_once()
	while refresh_again:
		refresh_again = false
		await _refresh_once()
	refreshing = false
	list_refreshed.emit()


func _refresh_once() -> void:
	if local_wait > 0:  # a change shown at once is being told to the engine: its own refresh comes right after
		return
	var stamp := local_stamp
	var r := await engine.call_api("GET", "/tree")
	if local_wait > 0 or stamp != local_stamp:  # a change was shown meanwhile: this answer is older than the screen
		return
	if r.has("error"):
		status_label.text = "Engine: " + str(r["error"])
		return
	tree = r["groups"]
	sessions = []
	for g in tree:
		sessions.append_array(g["sessions"])
	var names := {}
	for x in sessions:
		names[str(x["id"])] = str(x["name"])
	for x in sessions:  # a session started by an agent shows who started it
		x["parent_name"] = names.get(str(x.get("parent", "")), "")
	var changed := _watch_transitions()
	var sig := JSON.stringify(tree) + selected + AmTheme.current
	if sig != tree_sig and not get_viewport().gui_is_dragging():
		tree_sig = sig
		_render_list()
		for id in changed:
			if cards.has(id):
				cards[id].flash(activity_of(_session(id))[0])
	_render_header()
	_render_orchestrator()
	if view == "board":
		_refresh_previews()
	elif view == "grid":
		_update_grid_titles()


# ---------------------------------------------------------------- the orchestrator (Loop 25)
func orchestrator_session() -> Dictionary:
	for s in sessions:
		if str(s.get("role", "")) == "orchestrator":
			return s
	return {}


## Every session under the orchestrator (its children and their helpers), from the parent links.
func orchestrated() -> Array:
	var o := orchestrator_session()
	if o.is_empty():
		return []
	var ids := {str(o["id"]): true}
	var out := []
	var grew := true
	while grew:
		grew = false
		for s in sessions:
			if not ids.has(str(s["id"])) and ids.has(str(s.get("parent", ""))):
				ids[str(s["id"])] = true
				out.append(s)
				grew = true
	return out


func _build_orch_panel() -> void:
	orch_panel = PanelContainer.new()
	orch_panel.name = "Orchestrator"
	orch_panel.visible = false
	# a floating, slightly translucent window over the app (Loop 26c): it never squeezes the views; move it by its
	# title bar, resize it by its corner, minimise it to its title bar
	add_child(orch_panel)
	var vp := get_viewport_rect().size
	var cfg := ConfigFile.new()
	cfg.load(SETTINGS)
	var rr: Rect2 = cfg.get_value("orchestrator", "rect", Rect2(vp.x - 640, 64, 600, vp.y - 110))
	orch_panel.position = rr.position
	orch_panel.size = rr.size
	var v := VBoxContainer.new()
	v.add_theme_constant_override("separation", 8)
	orch_panel.add_child(v)
	var top := HBoxContainer.new()
	top.add_theme_constant_override("separation", 6)
	top.mouse_filter = MOUSE_FILTER_STOP
	top.mouse_default_cursor_shape = CURSOR_MOVE
	top.tooltip_text = "Drag to move it"
	top.gui_input.connect(func(e: InputEvent) -> void: _orch_drag_input(e, "move"))
	v.add_child(top)
	orch_head = Label.new()
	orch_head.text = "◆ Orchestrator"
	orch_head.add_theme_font_override("font", AmTheme.ui_font(700))
	orch_head.add_theme_font_size_override("font_size", 16)
	orch_head.add_theme_color_override("font_color", AmTheme.col("MINT"))
	top.add_child(orch_head)
	var beta := Label.new()
	orch_beta = beta
	beta.text = " BETA "
	beta.add_theme_font_size_override("font_size", 10)
	beta.mouse_filter = MOUSE_FILTER_PASS
	beta.tooltip_text = "Powerful, still being tuned: watch what it does, and say what goes wrong"
	beta.size_flags_vertical = SIZE_SHRINK_CENTER
	top.add_child(beta)
	orch_state = Label.new()
	orch_state.size_flags_horizontal = SIZE_EXPAND_FILL
	orch_state.add_theme_font_size_override("font_size", 12)
	top.add_child(orch_state)
	orch_start = _small("Start", _start_orchestrator, "One orchestrator for all your connected repositories: it proposes a plan and waits for your OK")
	top.add_child(orch_start)
	orch_stop = _small("Stop all", func() -> void:
		_confirm("Stop the orchestrator and every session under it?\n\nThey stay in the list, ended; nothing is deleted.", func() -> void:
			await engine.call_api("POST", "/orchestrator/stop", {"confirmed": true})
			await refresh()), "Stops the orchestrator and every session it started")
	top.add_child(orch_stop)
	top.add_child(_small("⤢", func() -> void:
		var o := orchestrator_session()
		if not o.is_empty():
			set_view("focus")
			select(str(o["id"])), "Open it in the main area"))
	top.add_child(_small("—", _toggle_orch_min, "Minimise to its title bar"))
	top.add_child(_small("✕", toggle_orchestrator, "Hide (%s)" % key_text("orchestrator")))
	orch_brain = Label.new()
	orch_body.append(orch_brain)
	orch_brain.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	orch_brain.add_theme_font_size_override("font_size", 13)
	orch_brain.add_theme_font_override("font", AmTheme.ui_font(600))
	orch_brain.mouse_filter = MOUSE_FILTER_PASS
	v.add_child(orch_brain)
	orch_hint = _wrap("")
	v.add_child(orch_hint)
	# tabs: its terminal takes the whole window; its plan and its sessions each have their own tab
	var tabs := HBoxContainer.new()
	tabs.add_theme_constant_override("separation", 0)
	v.add_child(tabs)
	orch_body.append(tabs)
	for t in [["terminal", "Terminal"], ["plan", "Plan"], ["sessions", "Sessions"]]:
		var b := Button.new()
		b.text = t[1]
		b.toggle_mode = true
		b.add_theme_font_size_override("font_size", 12)
		b.pressed.connect(_set_orch_tab.bind(t[0]))
		tabs.add_child(b)
		orch_tabs[t[0]] = b
	orch_term_box = VBoxContainer.new()
	orch_term_box.size_flags_vertical = SIZE_EXPAND_FILL
	v.add_child(orch_term_box)
	var lists_scroll := ScrollContainer.new()
	lists_scroll.size_flags_vertical = SIZE_EXPAND_FILL
	lists_scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	v.add_child(lists_scroll)
	orch_lists = lists_scroll
	var lists := VBoxContainer.new()
	lists.size_flags_horizontal = SIZE_EXPAND_FILL
	lists.add_theme_constant_override("separation", 6)
	lists_scroll.add_child(lists)
	orch_plan = VBoxContainer.new()
	orch_plan.add_theme_constant_override("separation", 3)
	lists.add_child(orch_plan)
	var sub := Label.new()
	sub.text = "ITS SESSIONS"
	sub.name = "SubTitle"
	sub.add_theme_font_size_override("font_size", 11)
	sub.add_theme_color_override("font_color", AmTheme.col("MINT"))
	lists.add_child(sub)
	orch_sub = sub
	orch_list = VBoxContainer.new()
	orch_list.add_theme_constant_override("separation", 4)
	lists.add_child(orch_list)
	var foot := HBoxContainer.new()
	foot.add_theme_constant_override("separation", 6)
	v.add_child(foot)
	orch_body.append(foot)
	orch_foot = Label.new()
	orch_foot.size_flags_horizontal = SIZE_EXPAND_FILL
	orch_foot.add_theme_font_size_override("font_size", 12)
	orch_foot.add_theme_color_override("font_color", AmTheme.col("MUTED"))
	foot.add_child(orch_foot)
	foot.add_child(_small("Routing rules…", _open_rules, "Which tool and model for which kind of task: the orchestrator follows them"))
	foot.add_child(_small("Budget…", func() -> void:
		var cur := int((orch_data.get("budget", {}) as Dictionary).get("daily_tokens", 0))
		_ask("Daily token budget for the orchestrator and its sessions (millions of tokens, 0 = none)", str(cur / 1000000.0) if cur else "0", func(t: String) -> void:
			var r := await engine.call_api("POST", "/orchestrator/budget", {"daily_tokens": int(float(t.strip_edges().replace(",", ".")) * 1000000)})
			if r.has("error"):
				status_label.text = str(r["error"])
			await refresh_orchestrator()), "Once today's tokens reach it, the orchestrator cannot start sessions"))
	var grip := Label.new()
	orch_grip = grip
	grip.text = "◢"
	grip.mouse_filter = MOUSE_FILTER_STOP
	grip.mouse_default_cursor_shape = CURSOR_FDIAGSIZE
	grip.tooltip_text = "Drag to resize"
	grip.gui_input.connect(func(e: InputEvent) -> void: _orch_drag_input(e, "size"))
	foot.add_child(grip)
	# a little see-through when the mouse is elsewhere, solid under the mouse
	var fade := Timer.new()
	fade.wait_time = 0.15
	fade.autostart = true
	fade.timeout.connect(func() -> void:
		if orch_panel.visible:
			var over := orch_panel.get_global_rect().has_point(get_global_mouse_position()) or orch_drag != ""
			var want := 1.0 if over else 0.86
			if absf(orch_panel.modulate.a - want) > 0.01:
				create_tween().tween_property(orch_panel, "modulate:a", want, 0.2))
	add_child(fade)
	_build_rules_dialog()
	_set_orch_tab("terminal")
	_style_orch_panel()


## Its colours follow the theme: called when it is built and when the theme changes.
func _style_orch_panel() -> void:
	var st := AmTheme.box(Color(AmTheme.col("BG_2"), 0.94), 14, Color(AmTheme.col("MINT"), 0.45), 1, 12)
	st.shadow_color = Color(0, 0, 0, 0.45 if not AmTheme.is_light() else 0.18)
	st.shadow_size = 18
	orch_panel.add_theme_stylebox_override("panel", st)
	orch_head.add_theme_color_override("font_color", AmTheme.col("MINT"))
	orch_head.add_theme_font_override("font", AmTheme.ui_font(700))
	orch_beta.add_theme_font_override("font", AmTheme.ui_font(700))
	orch_beta.add_theme_color_override("font_color", AmTheme.col("ON_ACCENT"))
	var bs := AmTheme.box(AmTheme.col("WARN"), 5, AmTheme.col("WARN"), 0, 0)
	bs.content_margin_left = 6
	bs.content_margin_right = 6
	orch_beta.add_theme_stylebox_override("normal", bs)
	orch_sub.add_theme_color_override("font_color", AmTheme.col("MINT"))
	orch_foot.add_theme_color_override("font_color", AmTheme.col("MUTED"))
	orch_grip.add_theme_color_override("font_color", AmTheme.col("FAINT"))
	orch_hint.add_theme_color_override("font_color", AmTheme.col("MUTED"))
	orch_sig = ""   # its plan, sessions and Brain line are drawn again in the new colours
	_render_orchestrator()


func _set_orch_tab(tab: String) -> void:
	orch_tab = tab
	for k in orch_tabs:
		orch_tabs[k].set_pressed_no_signal(k == tab)
	orch_term_box.visible = tab == "terminal" and not orch_min
	orch_lists.visible = tab != "terminal" and not orch_min
	orch_plan.visible = tab == "plan"
	orch_sub.visible = tab == "sessions"
	orch_list.visible = tab == "sessions"


func _orch_drag_input(e: InputEvent, what: String) -> void:
	if e is InputEventMouseButton and e.button_index == MOUSE_BUTTON_LEFT:
		orch_drag = what if e.pressed else ""
		if not e.pressed:
			_save_orch_rect()
	elif e is InputEventMouseMotion and orch_drag == what:
		var vp := get_viewport_rect().size
		if what == "move":
			orch_panel.position = (orch_panel.position + e.relative).clamp(Vector2(-orch_panel.size.x + 120, 0), vp - Vector2(120, 40))
		else:
			orch_panel.size = (orch_panel.size + e.relative).clamp(Vector2(420, 260), vp - orch_panel.position)


func _save_orch_rect() -> void:
	var cfg := ConfigFile.new()
	cfg.load(SETTINGS)
	cfg.set_value("orchestrator", "rect", Rect2(orch_panel.position, orch_panel.size if not orch_min else cfg.get_value("orchestrator", "rect", Rect2(0, 0, 600, 700)).size))
	cfg.save(SETTINGS)


var _orch_full := Vector2.ZERO
func _toggle_orch_min() -> void:
	orch_min = not orch_min
	for n in orch_body:
		n.visible = not orch_min
	orch_hint.visible = not orch_min and orch_hint.text != ""
	_set_orch_tab(orch_tab)
	if orch_min:
		_orch_full = orch_panel.size
		orch_panel.size = Vector2(orch_panel.size.x, 0)
		orch_panel.reset_size()
	else:
		orch_panel.size = _orch_full if _orch_full != Vector2.ZERO else Vector2(600, get_viewport_rect().size.y - 110)
		_mount_orchestrator()


func toggle_orchestrator() -> void:
	orch_panel.visible = not orch_panel.visible
	if orch_panel.visible:  # the screen may be smaller than when it was placed: keep it whole and in view
		var vp := get_viewport_rect().size
		orch_panel.size = orch_panel.size.clamp(Vector2(420, 260), vp - Vector2(16, 72))
		orch_panel.position = orch_panel.position.clamp(Vector2(0, 56), vp - orch_panel.size - Vector2(8, 8))
	orch_btn.set_pressed_no_signal(orch_panel.visible)
	if orch_panel.visible:
		await refresh_orchestrator()
		var o := orchestrator_session()
		if not o.is_empty() and str(o.get("state", "")) == "running":
			await _ensure_terminal(str(o["id"]))
	_layout_view()


## It works with the Second Brain from its first step: said at the top of its panel, in the Brain's violet.
func _render_brain_line(o: Dictionary) -> void:
	var info := brain_info(str(o.get("id", "")))
	if not brain_ok:
		orch_brain.text = "✦ Second Brain not connected: it would work without the project's memory"
		orch_brain.add_theme_color_override("font_color", AmTheme.col("WARN"))
	elif o.is_empty():
		orch_brain.text = "✦ Starts connected to your Second Brain: it reads the project cards first, then records its plan, its routing choices and its journal"
		orch_brain.add_theme_color_override("font_color", AmTheme.brain())
	elif info.is_empty() or str(info.get("problem", "")) != "":
		orch_brain.text = "✦ Second Brain: " + (str(info.get("problem", "")) if not info.is_empty() else "no key for it (start it again to get one)")
		orch_brain.add_theme_color_override("font_color", AmTheme.col("WARN"))
	else:
		orch_brain.text = "✦ Connected to your Second Brain%s · %d calls · %d proposals" % [" · it documents" if info.get("document", false) else "", int(info.get("calls", 0)), int(info.get("proposals", 0))]
		orch_brain.add_theme_color_override("font_color", AmTheme.brain())
	orch_brain.tooltip_text = SessionCard.brain_look(info, true)[2] if not info.is_empty() else ""
	var c: Color = orch_brain.get_theme_color("font_color")
	orch_brain.add_theme_stylebox_override("normal", AmTheme.box(Color(c, 0.09), 9, Color(c, 0.55), 1, 9))


## Its plan, live: each task with its state, tool and model, and its session's state; a click opens the session.
func _render_plan() -> void:
	for c in orch_plan.get_children():
		orch_plan.remove_child(c)
		c.queue_free()
	var plan: Dictionary = orch_data.get("plan", {})
	var tasks: Array = plan.get("tasks", [])
	if tasks.is_empty():
		orch_plan.add_child(_wrap("No plan yet: it proposes one, waits for your OK, then writes it here and keeps it current."))
		return
	var h := Label.new()
	h.text = str(plan.get("goal", "")) if str(plan.get("goal", "")) != "" else "Its plan"
	h.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	h.add_theme_font_size_override("font_size", 11)
	h.add_theme_color_override("font_color", AmTheme.col("MINT"))
	orch_plan.add_child(h)
	var icons := {"planned": "○", "running": "●", "review": "◐", "done": "✓", "dropped": "✕"}
	for t in tasks:
		var st := str(t.get("status", "planned"))
		var sess := _session(str(t.get("session", "")))
		var colour: Color = activity_of(sess)[0] if not sess.is_empty() and st == "running" else ({"done": activity_of({"activity": "done"})[0], "review": AmTheme.col("WARN"), "dropped": AmTheme.col("FAINT")}.get(st, AmTheme.col("MUTED")))
		var b := Button.new()
		b.flat = true
		b.alignment = HORIZONTAL_ALIGNMENT_LEFT
		b.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
		var who := str(t.get("tool", "claude")).replace("claude", "Claude Code").replace("codex", "Codex") + ((" · " + str(t["model"])) if str(t.get("model", "")) != "" else "")
		b.text = "%s  %s   ·  %s%s" % [icons.get(st, "○"), t.get("title", ""), who, ("  ·  " + str(activity_of(sess)[1])) if not sess.is_empty() and st == "running" else ("  ·  " + st if st != "planned" else "")]
		b.add_theme_color_override("font_color", colour)
		b.add_theme_font_size_override("font_size", 12)
		b.tooltip_text = ("Why: " + str(t.get("why", ""))) if str(t.get("why", "")) != "" else ""
		var sid := str(t.get("session", ""))
		if sid != "":
			b.pressed.connect(func() -> void:
				set_view("focus")
				select(sid))
		orch_plan.add_child(b)


## The owner's routing rules: « when » (a kind of task), the tool, the model; the orchestrator reads them live.
func _build_rules_dialog() -> void:
	rules_dialog = AcceptDialog.new()
	rules_dialog.title = "Routing rules"
	rules_dialog.ok_button_text = "Save"
	rules_dialog.min_size = Vector2i(720, 0)
	var v := VBoxContainer.new()
	v.add_theme_constant_override("separation", 8)
	rules_dialog.add_child(v)
	var intro := _wrap("Which tool and model for which kind of task. The orchestrator reads these before choosing, and says why when it departs from them. A model is a name its tool knows (opus, sonnet, haiku for Claude Code); empty means the tool's default.")
	intro.custom_minimum_size = Vector2(680, 0)
	v.add_child(intro)
	rules_rows = VBoxContainer.new()
	rules_rows.add_theme_constant_override("separation", 6)
	v.add_child(rules_rows)
	v.add_child(_small("+ Add a rule", func() -> void: _rule_row({"when": "", "tool": "claude", "model": ""})))
	rules_dialog.confirmed.connect(func() -> void:
		var out := []
		for row in rules_rows.get_children():
			if row.is_queued_for_deletion():
				continue
			var w: LineEdit = row.get_child(0)
			var tool: OptionButton = row.get_child(1)
			var m: LineEdit = row.get_child(2)
			out.append({"when": w.text, "tool": str(tool.get_selected_metadata()), "model": m.text.strip_edges()})
		var r := await engine.call_api("POST", "/orchestrator/rules", {"rules": out})
		if r.has("error"):
			status_label.text = "Routing rules: " + str(r["error"])
		else:
			_toast("Routing rules saved: the orchestrator reads them before its next choice")
		await refresh_orchestrator())
	add_child(rules_dialog)


func _rule_row(rule: Dictionary) -> void:
	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 6)
	var w := LineEdit.new()
	w.text = str(rule.get("when", ""))
	w.placeholder_text = "a kind of task, e.g. hard bugs"
	w.size_flags_horizontal = SIZE_EXPAND_FILL
	row.add_child(w)
	var tool := OptionButton.new()
	for k in [["claude", "Claude Code"], ["codex", "Codex"], ["shell", "Shell"]]:
		tool.add_item(k[1])
		tool.set_item_metadata(tool.item_count - 1, k[0])
		if k[0] == str(rule.get("tool", "claude")):
			tool.select(tool.item_count - 1)
	row.add_child(tool)
	var m := LineEdit.new()
	m.text = str(rule.get("model", ""))
	m.placeholder_text = "model (default)"
	m.custom_minimum_size = Vector2(150, 0)
	row.add_child(m)
	row.add_child(_small("✕", func() -> void: row.queue_free(), "Remove this rule"))
	rules_rows.add_child(row)


func _open_rules() -> void:
	await refresh_orchestrator()
	for c in rules_rows.get_children():
		c.queue_free()
	for r in orch_data.get("rules", []):
		_rule_row(r)
	rules_dialog.popup_centered()


func _start_orchestrator() -> void:
	_toast("Starting the orchestrator…")
	var r := await engine.call_api("POST", "/orchestrator/start", {"cwd": "~"}, true, 60.0)
	if r.has("error"):
		status_label.text = "Orchestrator: " + str(r["error"])
		return
	await refresh()
	await _ensure_terminal(str(r["id"]))
	_layout_view()


## Its terminal goes in the panel, unless the main area shows it already (Focus or Grid on the orchestrator).
func _mount_orchestrator() -> void:
	if orch_panel == null or not orch_panel.visible:
		return
	var id := str(orchestrator_session().get("id", ""))
	if id == "" or not terms.has(id) or not is_instance_valid(terms[id]):
		return
	if (view == "focus" and selected == id) or (view == "grid" and grid_ids.has(id)):
		return
	var t: Control = terms[id]
	if t.get_parent() != orch_term_box:
		t.reparent(orch_term_box, false)
	t.size_flags_vertical = SIZE_EXPAND_FILL
	t.size_flags_horizontal = SIZE_EXPAND_FILL


func refresh_orchestrator() -> void:
	if orch_panel == null or not orch_panel.visible:
		return
	var r := await engine.call_api("GET", "/orchestrator", null, true, 30.0)
	if not r.has("error"):
		orch_data = r
	_render_orchestrator()


static func _tokens(n: int) -> String:
	return ("%.1fM" % (n / 1000000.0)) if n >= 1000000 else (("%dk" % (n / 1000)) if n >= 1000 else str(n))


func _render_orchestrator() -> void:
	if orch_panel == null or not orch_panel.visible:
		return
	var o := orchestrator_session()
	var sig := JSON.stringify([o.get("id", ""), o.get("state", ""), o.get("activity", ""), o.get("message", ""), orch_data.get("plan", {}),
		orch_data.get("budget", {}), brain_ok, brain_info(str(o.get("id", ""))),
		orchestrated().map(func(k): return [k["id"], k.get("activity", ""), k.get("state", ""), k.get("branch", ""), k.get("message", "")]),
		sessions.map(func(k): return [k["id"], k.get("activity", "")])])
	if sig == orch_sig:
		return
	orch_sig = sig
	_render_brain_line(o)
	_render_plan()
	var running := not o.is_empty() and str(o.get("state", "")) == "running"
	orch_start.visible = not running
	orch_start.text = "Start" if o.is_empty() else "Resume"
	orch_stop.visible = running
	if o.is_empty():
		orch_state.text = ""
		orch_hint.text = "One orchestrator for all your connected repositories. It reads the Second Brain, proposes a plan and waits for your OK, then starts sessions in worktrees, follows them and hands you each result to review. It never pushes nor merges; at most 4 of its sessions run at once."
	else:
		var act := activity_of(o)
		orch_state.text = "● " + str(act[1])
		orch_state.add_theme_color_override("font_color", act[0])
		var msg := str(o.get("message", ""))
		orch_hint.text = ("It asks you: " + msg + "\n(answer in its terminal below, or with Reply… in the queue)") if str(o.get("activity", "")) == "waiting" and msg != "" else ""
		if running and not terms.has(str(o["id"])):
			_ensure_terminal(str(o["id"]))
	orch_hint.visible = orch_hint.text != "" and not orch_min
	for c in orch_list.get_children():
		orch_list.remove_child(c)
		c.queue_free()
	var kids := orchestrated()
	var live := kids.filter(func(x): return str(x.get("state", "")) == "running").size()
	(orch_panel.find_child("SubTitle", true, false) as Label).text = ("%d running, 4 at most" % live) if not kids.is_empty() else "None yet: it starts sessions after your OK"
	var tasks: Array = (orch_data.get("plan", {}) as Dictionary).get("tasks", [])
	var done := tasks.filter(func(t): return str(t.get("status", "")) in ["done", "dropped"]).size()
	orch_tabs["plan"].text = ("Plan  %d/%d" % [done, tasks.size()]) if not tasks.is_empty() else "Plan"
	orch_tabs["sessions"].text = ("Sessions  %d" % kids.size()) if not kids.is_empty() else "Sessions"
	var b0: Dictionary = orch_data.get("budget", {})
	var used := int(b0.get("used_today", 0))
	var cap := int(b0.get("daily_tokens", 0))
	orch_foot.text = "Today: %s tokens%s" % [_tokens(used), (" of %s" % _tokens(cap)) if cap else " · no budget"]
	orch_foot.add_theme_color_override("font_color", AmTheme.col("WARN") if cap and used >= cap * 0.8 else AmTheme.col("MUTED"))
	for k in kids:
		var b := Button.new()
		b.flat = true
		b.alignment = HORIZONTAL_ALIGNMENT_LEFT
		b.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
		var act := activity_of(k)
		var tool := str(k.get("tool_label", ""))
		if str(k.get("model", "")) != "":
			tool += " · " + str(k["model"])
		b.text = "%s●  %s  ·  %s  ·  %s%s" % ["      " if str(k.get("parent", "")) != str(o.get("id", "")) else "", k["name"], tool, act[1], ("  ·  ⎇ " + str(k["branch"])) if str(k.get("branch", "")) != "" else ""]
		b.add_theme_color_override("font_color", act[0])
		b.add_theme_font_size_override("font_size", 12)
		b.tooltip_text = str(k.get("message", ""))
		var kid := str(k["id"])
		b.pressed.connect(func() -> void:
			set_view("focus")
			select(kid))
		orch_list.add_child(b)


# ---------------------------------------------------------------- the Second Brain, visible
func brain_info(id: String) -> Dictionary:
	return (brain.get("sessions", {}) as Dictionary).get(id, {})


func _brain_mark(l: Label, s: Dictionary) -> void:
	var look := SessionCard.brain_look(brain_info(str(s.get("id", ""))), not SessionCard.plain(str(s.get("tool", ""))))
	l.text = look[0]
	l.tooltip_text = look[2]
	l.add_theme_color_override("font_color", look[1])


func refresh_brain() -> void:
	var r := await engine.call_api("GET", "/brain/activity", null, true, 30.0)
	if r.has("error"):
		return
	brain = r
	brain_ok = bool(r.get("connected", false))
	var any_glow := false
	var per: Dictionary = r.get("sessions", {})
	for id in per:
		var n := int(per[id].get("calls", 0)) + int(per[id].get("proposals", 0))
		var glow: bool = brain_seen.has(id) and n > int(brain_seen[id])
		brain_seen[id] = n
		any_glow = any_glow or glow
		if cards.has(id) and is_instance_valid(cards[id]):
			cards[id].set_brain(per[id], glow)
	for id in cards:  # sessions without a key (or that lost it) too
		if not per.has(id) and is_instance_valid(cards[id]):
			cards[id].set_brain({}, false)
	_render_brain_badge(any_glow)
	_render_header()
	if view == "grid":
		_update_grid_titles()


func _render_brain_badge(glow: bool) -> void:
	var v := AmTheme.brain()
	var per: Dictionary = brain.get("sessions", {})
	var linked := per.values().filter(func(x): return str(x.get("problem", "")) == "").size()
	var trouble := per.size() - linked
	var colour := v
	if brain_ok:
		brain_line1.text = "Second Brain  ● connected"
		brain_line2.text = "%d of %d agents linked  ·  %d proposal%s today" % [linked, int(brain.get("agents", 0)), int(brain.get("today", 0)), "" if int(brain.get("today", 0)) == 1 else "s"]
	else:
		colour = AmTheme.col("FAINT")
		brain_line1.text = "Second Brain  ○ " + ("off" if str(brain.get("reason", "")).begins_with("off") else "not running")
		brain_line2.text = ("%d session%s count%s on it" % [trouble, "" if trouble == 1 else "s", "s" if trouble == 1 else ""]) if trouble > 0 else "Click for details"
	brain_glyph.add_theme_color_override("font_color", colour)
	brain_line1.add_theme_color_override("font_color", colour if not brain_ok else AmTheme.col("TEXT"))
	brain_line2.add_theme_color_override("font_color", AmTheme.col("MUTED"))

	for st in ["normal", "hover", "pressed", "focus"]:
		var a := 0.07 if st == "normal" else 0.14
		brain_badge.add_theme_stylebox_override(st, AmTheme.box(Color(colour, a), 10, Color(colour, 0.45 if brain_ok else 0.25), 1, 9))
	if glow:
		var t := create_tween()
		for i in 2:
			t.tween_property(brain_glyph, "scale", Vector2(1.4, 1.4), 0.35).set_trans(Tween.TRANS_SINE)
			t.tween_property(brain_glyph, "scale", Vector2.ONE, 0.5).set_trans(Tween.TRANS_SINE)


## The small Brain panel (from the badge or the header): the connection, each session's light, the latest proposals.
func _toggle_brain_panel() -> void:
	if brain_panel and brain_panel.visible:
		brain_panel.queue_free()
		brain_panel = null
	else:
		_show_brain_panel()


func _show_brain_panel() -> void:
	if brain_panel:
		brain_panel.queue_free()
	brain_panel = PanelContainer.new()
	brain_panel.top_level = true
	brain_panel.add_theme_stylebox_override("panel", AmTheme.box(AmTheme.col("PANEL"), 12, Color(AmTheme.brain(), 0.6), 1, 14))
	var v := VBoxContainer.new()
	v.custom_minimum_size = Vector2(420, 0)
	v.add_theme_constant_override("separation", 6)
	brain_panel.add_child(v)
	var title := Label.new()
	title.text = "✦ Second Brain"
	title.add_theme_font_override("font", AmTheme.ui_font(700))
	title.add_theme_font_size_override("font_size", 16)
	title.add_theme_color_override("font_color", AmTheme.brain())
	v.add_child(title)
	var sub := _wrap(("Connected on this computer. Each session holds a key of its own, read-and-propose only: the Brain's archivist files what they propose, with your rules." if brain_ok
		else "Not connected: " + str(brain.get("reason", "")) + ". Sessions that count on it cannot read or propose until it runs again."))
	v.add_child(sub)
	sub.custom_minimum_size = Vector2(400, 0)
	var head := Label.new()
	head.text = "SESSIONS"
	head.add_theme_font_size_override("font_size", 11)
	head.add_theme_color_override("font_color", AmTheme.col("MINT"))
	v.add_child(head)
	for s in sessions:
		if SessionCard.plain(str(s.get("tool", ""))):
			continue
		var info := brain_info(str(s["id"]))
		var look := SessionCard.brain_look(info, true)
		var row := HBoxContainer.new()
		var g := Label.new()
		g.text = look[0]
		g.add_theme_color_override("font_color", look[1])
		row.add_child(g)
		var n := Label.new()
		n.text = str(s["name"])
		n.size_flags_horizontal = SIZE_EXPAND_FILL
		n.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
		row.add_child(n)
		var d := Label.new()
		d.text = ("no Brain" if info.is_empty() else (str(info["problem"]) if str(info.get("problem", "")) != "" else
			"%s%d call%s · %d proposal%s" % ["documents · " if info.get("document", false) else "", int(info.get("calls", 0)), "" if int(info.get("calls", 0)) == 1 else "s", int(info.get("proposals", 0)), "" if int(info.get("proposals", 0)) == 1 else "s"]))
		d.add_theme_font_size_override("font_size", 12)
		d.add_theme_color_override("font_color", AmTheme.col("MUTED"))
		row.add_child(d)
		row.tooltip_text = look[2]
		row.mouse_filter = Control.MOUSE_FILTER_PASS
		v.add_child(row)
	var recent: Array = brain.get("recent", [])
	if recent.size() > 0:
		var h2 := head.duplicate() as Label
		h2.text = "LATEST PROPOSALS"
		v.add_child(h2)
		for p in recent:
			var l := Label.new()
			var mark: String = {"applied": "✓", "pending": "…", "rejected": "✕", "failed": "✕"}.get(str(p["status"]), "·")
			l.text = "%s  %s  ·  %s  ·  %s" % [mark, str(p["title"]), str(p["session"]), SessionCard._ago(float(p["at"]))]
			l.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
			l.custom_minimum_size = Vector2(10, 0)
			l.add_theme_font_size_override("font_size", 12)
			l.add_theme_color_override("font_color", AmTheme.col("TEXT") if str(p["status"]) != "pending" else AmTheme.col("WARN"))
			v.add_child(l)
	var btns := HBoxContainer.new()
	btns.add_theme_constant_override("separation", 8)
	v.add_child(btns)
	btns.add_child(_small("Brain keys…", func() -> void:
		_toggle_brain_panel()
		set_view("keys"), "Every key Agent Manager made; unused ones can be revoked"))
	btns.add_child(_small("Check now", func() -> void:
		await refresh_brain()
		_show_brain_panel()))
	btns.add_child(_small("Close", _toggle_brain_panel))
	add_child(brain_panel)
	await get_tree().process_frame
	brain_panel.reset_size()  # once the text knows its width, the panel takes the height it needs
	await get_tree().process_frame
	brain_panel.reset_size()
	var at := brain_badge.get_global_rect()
	brain_panel.position = Vector2(at.position.x, at.position.y - brain_panel.size.y - 8)


func _watch_transitions() -> Array:
	var changed := []
	for x in sessions:
		var id := str(x["id"])
		var act := str(x.get("activity", ""))
		var before := str(last_activity.get(id, ""))
		if before != "" and act != before:
			changed.append(id)
			if act == "done" and before == "working" and sound_on:
				_blip(false)   # finished: an even quieter, lower tick
			if act in ["approval", "waiting", "awaiting_trust"] and str(notified.get(id, "")) != str(x.get("since", "")):
				notified[id] = str(x.get("since", ""))
				_toast("%s %s" % [x["name"], activity_of(x)[1]])
				if not get_window().has_focus():
					DisplayServer.window_request_attention()
				if sound_on:
					_blip(true)
		last_activity[id] = act
	var n := sessions.filter(func(y): return str(y.get("activity", "")) in ["approval", "waiting", "awaiting_trust"]).size()
	get_window().title = ("(%d) " % n if n > 0 else "") + "Agent Manager GD"
	return changed


## Small sounds, never a voice (two short files made once with ElevenLabs, a tone made here if they are missing): a soft short blip when an agent waits for you, an even
## quieter lower tick when one finishes. The ♪ button at the top right mutes them.
func _blip(waits: bool) -> void:
	var p := chime if waits else blip_done
	var made := "res://assets/audio/%s.mp3" % ("waits" if waits else "done")  # generated once (tools/sounds.sh)
	if p == null and ResourceLoader.exists(made):
		p = AudioStreamPlayer.new()
		p.stream = load(made)
		p.volume_db = -14.0 if waits else -20.0
		add_child(p)
		if waits:
			chime = p
		else:
			blip_done = p
	if p == null:  # the files are missing: a soft tone made here
		var rate := 22050
		var f := 740.0 if waits else 494.0
		var data := PackedByteArray()
		for i in int(rate * 0.12):
			var t := float(i) / rate
			var env := minf(1.0, t / 0.006) * exp(-38.0 * t) * 0.5   # 6 ms soft attack, then a quick fade: no « ding »
			var v := int(clamp(sin(TAU * f * t) * env, -1.0, 1.0) * 32767)
			data.append(v & 0xff)
			data.append((v >> 8) & 0xff)
		var w := AudioStreamWAV.new()
		w.format = AudioStreamWAV.FORMAT_16_BITS
		w.mix_rate = rate
		w.data = data
		p = AudioStreamPlayer.new()
		p.stream = w
		p.volume_db = -16.0 if waits else -22.0
		add_child(p)
		if waits:
			chime = p
		else:
			blip_done = p
	p.play()


func set_sound(on: bool) -> void:
	sound_on = on
	_save("sound", on)
	if sound_btn:
		sound_btn.text = "♪" if on else "♪ off"
		sound_btn.set_pressed_no_signal(not on)
	_toast("Chime " + ("on: a soft sound when an agent waits for you" if on else "off"))


func _toast(text: String) -> void:
	toast_label.text = text
	toast.visible = true
	toast.reset_size()
	toast.modulate.a = 0.0
	create_tween().tween_property(toast, "modulate:a", 1.0, 0.25)
	get_tree().create_timer(6.0).timeout.connect(func() -> void:
		if toast_label.text == text:
			var t := create_tween()
			t.tween_property(toast, "modulate:a", 0.0, 0.4)
			t.tween_callback(func() -> void: toast.visible = false))


func _session(id: String) -> Dictionary:
	for s in sessions:
		if str(s["id"]) == id:
			return s
	return {}


# ------------------------------------------------------------------ sidebar
## The list on the left. Only what changed is drawn again (Loop 33): picking a session redraws two rows, not all of
## them, and a refresh redraws the rows whose session changed. Everything is rebuilt only when the rows themselves
## change (a session added, removed, moved, a group folded).
func _render_list() -> void:
	_feed_explorer()   # Loop 60: the Explorer draws the same sessions (only when it is shown)
	var asking := func(x): return str(x.get("activity", "")) in ["approval", "waiting", "awaiting_trust"]
	var qs := JSON.stringify(sessions.filter(asking)) + JSON.stringify(dismissed) + AmTheme.current + density
	if qs != queue_sig:
		queue_sig = qs
		_render_queue()
	# what the list must show: [kind, key, a signature of all that row draws, then what builds it]
	var look := density + AmTheme.current
	var want: Array = []
	for g in tree:
		var gname := str(g["name"])
		var in_group: Array = g["sessions"]
		if gname != "":
			want.append(["group", gname, "%s|%s|%d|%d|%s" % [gname, g["folded"], in_group.size(), in_group.filter(asking).size(), look], g])
		if bool(g["folded"]):
			continue
		var i := 0
		for s in in_group:
			var id := str(s["id"])
			want.append(["session", id, "%s|%s|%s|%s" % [JSON.stringify(s), id == selected, look, SessionCard._ago(float(s.get("since", 0)))], s])
			i += 1
		if gname != "" and in_group.is_empty():
			want.append(["hint", gname, look])
	list_box.add_theme_constant_override("separation", 2 if density == "line" else 6)
	# a row that is still wanted with the same content is kept, wherever it goes now; only the others are made
	var have := {}
	for r in rows:
		if is_instance_valid(r[3]) and r[3].get_parent() == list_box:
			have[str(r[0]) + ":" + str(r[1])] = r
	var next: Array = []
	for k in want.size():
		var w: Array = want[k]
		var key := str(w[0]) + ":" + str(w[1])
		var node: Control
		if have.has(key) and have[key][2] == w[2]:
			node = have[key][3]
			have.erase(key)
		elif have.has(key) and w[0] == "session" and have[key][3] is SessionCard:
			# a session whose card changed (its state, its time, picked): the same card drawn again, not a new one,
			# so a click begun on it is not lost when the list refreshes between the press and the release
			node = have[key][3]
			have.erase(key)
			var s: Dictionary = w[3]
			var sid := str(s["id"])
			(node as SessionCard).refill(s, sid == selected, activity_of(s), density == "line")
			(node as SessionCard).set_brain(brain_info(sid), false)
			cards[sid] = node
		else:
			node = _row(w)
			list_box.add_child(node)
		list_box.move_child(node, k)
		next.append([w[0], w[1], w[2], node])
	for r in have.values():  # no longer wanted, or replaced: out of the layout at once, freed after this frame (it may be the row being clicked)
		r[3].visible = false
		r[3].queue_free()
		if r[0] == "session" and cards.get(r[1]) == r[3]:
			cards.erase(r[1])
	rows = next
	empty_label.visible = sessions.is_empty() and view not in ["history", "repos", "keys", "usage", "sandboxes", "online", "experts", "setup", "shortcuts", "connect", "permissions", "mcp", "tunnels"]


func _row(w: Array) -> Control:
	match w[0]:
		"group":
			return _group_header(w[3])
		"session":
			return _card(w[3])
	var hint := Label.new()
	hint.text = "    drop a session here"
	hint.add_theme_color_override("font_color", AmTheme.col("FAINT"))
	hint.add_theme_font_size_override("font_size", 12)
	return hint


func _card(s: Dictionary) -> SessionCard:
	var id := str(s["id"])
	var card := SessionCard.new()
	card.setup(s, id == selected, activity_of(s), density == "line")
	card.set_brain(brain_info(id), false)
	card.picked.connect(select)
	card.rename.connect(_rename_session)
	card.menu.connect(func(sid: String) -> void:
		menu_target = sid
		row_menu.popup(Rect2i(Vector2i(get_global_mouse_position()), Vector2i.ZERO)))
	card.set_drag_forwarding(
		func(_at: Vector2) -> Variant:
			var prev := Label.new()
			prev.text = "  " + str(card.data.get("name", s["name"]))
			card.set_drag_preview(prev)
			return {"type": "session", "id": id},
		func(_at: Vector2, d: Variant) -> bool: return d is Dictionary and d.get("type") == "session" and d.get("id") != id,
		func(at: Vector2, d: Variant) -> void:
			var place := _place_of(id)  # where this row is now: it may have moved since it was made
			_move(str(d["id"]), place[0], int(place[1]) + (1 if at.y > card.size.y / 2 else 0)))
	cards[id] = card
	return card


## A group as the list holds it now (null when it is gone).
func _group(gname: String) -> Variant:
	for g in tree:
		if str(g["name"]) == gname:
			return g
	return null


## A session's group and its rank in it, as the list shows them now.
func _place_of(id: String) -> Array:
	for g in tree:
		var in_group: Array = g["sessions"]
		for i in in_group.size():
			if str(in_group[i]["id"]) == id:
				return [str(g["name"]), i]
	return ["", 0]


func _group_header(g: Dictionary) -> Button:
	var gname := str(g["name"])
	var b := Button.new()
	b.flat = true
	b.alignment = HORIZONTAL_ALIGNMENT_LEFT
	var n := (g["sessions"] as Array).size()
	var waiting := (g["sessions"] as Array).filter(func(x): return str(x.get("activity", "")) in ["approval", "waiting", "awaiting_trust"]).size()
	b.text = "%s  %s   %d%s" % ["▸" if bool(g["folded"]) else "▾", gname.to_upper(), n, ("  · %d waiting" % waiting) if waiting else ""]
	b.add_theme_color_override("font_color", AmTheme.col("MINT") if not AmTheme.is_light() else AmTheme.col("FOREST_LIGHT"))
	b.add_theme_color_override("font_hover_color", AmTheme.col("TEXT"))
	b.add_theme_font_size_override("font_size", 12)
	b.add_theme_font_override("font", AmTheme.ui_font(700))
	b.tooltip_text = "Click to fold · drag to reorder · right click for more"
	b.pressed.connect(func() -> void:
		# The group as the list holds it now, not as it was when this row was made: a row whose content did not
		# change is kept across refreshes, and each refresh brings new data. Folding the old copy changed nothing on
		# screen until the engine had answered (the owner, 2026-11-11: « ça prend une demi-seconde, puis ça réduit »).
		var now: Variant = _group(gname)
		if now == null:
			return
		now["folded"] = not bool(now["folded"])  # folded on screen at once; the engine is told after
		_show_now()
		await _tell_engine("POST", "/groups/%s/fold" % gname.uri_encode(), {"folded": bool(now["folded"])}))
	b.gui_input.connect(func(e: InputEvent) -> void:
		if e is InputEventMouseButton and e.pressed and e.button_index == MOUSE_BUTTON_RIGHT:
			menu_target = gname
			group_menu.popup(Rect2i(Vector2i(get_global_mouse_position()), Vector2i.ZERO)))
	b.set_drag_forwarding(
		func(_at: Vector2) -> Variant:
			var prev := Label.new()
			prev.text = gname
			b.set_drag_preview(prev)
			return {"type": "group", "name": gname},
		func(_at: Vector2, d: Variant) -> bool: return d is Dictionary and d.get("type") in ["group", "session"],
		func(_at: Vector2, d: Variant) -> void: _drop_on_group(gname, d))
	return b


func _render_queue() -> void:
	for c in queue_box.get_children():
		c.queue_free()
	var all_waiting := sessions.filter(func(x): return str(x.get("activity", "")) in ["approval", "waiting", "awaiting_trust"])
	var waiting := all_waiting.filter(func(x): return str(dismissed.get(str(x["id"]), "-")) != str(x.get("since", "")))
	var hidden := all_waiting.size() - waiting.size()
	if waiting.is_empty() and hidden == 0:
		return
	if waiting.is_empty():
		queue_box.add_child(_small("%d request%s hidden · show" % [hidden, "" if hidden == 1 else "s"], func() -> void:
			dismissed.clear()
			_render_queue(), "Requests you closed with ✕ (they are still on the agents' cards)"))
		return
	var title := Label.new()
	title.text = "THEY WAIT FOR YOU   %d" % waiting.size() + ("   · %d hidden" % hidden if hidden else "")
	title.add_theme_color_override("font_color", approval_color())
	title.add_theme_font_size_override("font_size", 12)
	title.add_theme_font_override("font", AmTheme.ui_font(700))
	queue_box.add_child(title)
	var line := density == "line"  # one request per line, like the list below it
	var shown := 8 if line else 4
	queue_box.add_theme_constant_override("separation", 3 if line else 6)
	for x in waiting.slice(0, shown):
		var id := str(x["id"])
		var act := activity_of(x)
		var card := PanelContainer.new()
		var since := str(x.get("since", ""))
		var msg := str(x.get("message", ""))
		var close := Button.new()
		close.text = "✕"
		close.flat = true
		close.tooltip_text = "Hide it here: the request stays on the agent's card and comes back if it asks again"
		close.add_theme_font_size_override("font_size", 12)
		close.add_theme_color_override("font_color", AmTheme.col("MUTED"))
		close.pressed.connect(func() -> void:
			dismissed[id] = since
			_render_queue())
		if line:
			var sb := AmTheme.box(Color(act[0], 0.10), 6, Color(act[0], 0.7), 1, 0)
			sb.content_margin_left = 4
			sb.content_margin_right = 2
			sb.content_margin_top = 2
			sb.content_margin_bottom = 2
			card.add_theme_stylebox_override("panel", sb)
			var row := HBoxContainer.new()
			row.add_theme_constant_override("separation", 4)
			card.add_child(row)
			var who := Button.new()  # its name opens it; what it asks is in the tooltip
			who.text = str(x["name"])
			who.flat = true
			who.alignment = HORIZONTAL_ALIGNMENT_LEFT
			who.clip_text = true
			who.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
			who.size_flags_horizontal = SIZE_EXPAND_FILL
			who.add_theme_font_size_override("font_size", 13)
			who.add_theme_font_override("font", AmTheme.ui_font(600))
			who.tooltip_text = "%s · %s%s\nClick to open it" % [x["name"], act[1], ("\n" + msg.left(300)) if msg != "" else ""]
			who.pressed.connect(func() -> void: select(id))
			row.add_child(who)
			if x.get("machine_request") is Dictionary:   # Loop 46: a cloud machine asked for: the owner decides here
				for b in _machine_request_buttons(x):
					row.add_child(b)
			elif str(x["activity"]) == "awaiting_trust":   # Loop 55: Claude Code asks to trust its folder; the owner answers
				row.add_child(_small("Trust this folder", func() -> void: _trust(id, card, x["name"]), (msg + "\n" if msg != "" else "") + "Answers « Yes, I trust this folder » for this session's folder only (Enter would choose « No, exit »)"))
			elif str(x["activity"]) == "approval":
				row.add_child(_small("Approve", func() -> void: _answer(id, ["Enter"], card, "✓  Approved · %s carries on" % x["name"]), (msg + "\n" if msg != "" else "") + "Enter: the agent's highlighted choice (Yes) · Ctrl+Shift+A"))
				row.add_child(_small("Refuse", func() -> void: _answer(id, ["Escape"], card, "✕  Refused · %s stops this step" % x["name"]), "Escape"))
			else:
				row.add_child(_small("Reply…", func() -> void: _quick_reply(id), (msg.left(300) + "\n" if msg != "" else "") + "Write to the agent without opening its terminal"))
			row.add_child(close)
			queue_box.add_child(card)
			continue
		card.add_theme_stylebox_override("panel", AmTheme.box(Color(act[0], 0.10), 10, Color(act[0], 0.7), 1, 9))
		var v := VBoxContainer.new()
		card.add_child(v)
		var top := HBoxContainer.new()
		v.add_child(top)
		var l := Label.new()
		l.text = "%s · %s" % [x["name"], act[1]]
		l.add_theme_font_size_override("font_size", 13)
		l.add_theme_font_override("font", AmTheme.ui_font(600))
		l.size_flags_horizontal = SIZE_EXPAND_FILL
		l.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
		top.add_child(l)
		top.add_child(close)
		if msg != "":
			var m := Label.new()
			m.text = msg.left(110)
			m.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
			m.add_theme_color_override("font_color", AmTheme.col("MUTED"))
			m.add_theme_font_size_override("font_size", 12)
			v.add_child(m)
		var h := HBoxContainer.new()
		h.add_theme_constant_override("separation", 6)
		v.add_child(h)
		if x.get("machine_request") is Dictionary:
			for b in _machine_request_buttons(x):
				h.add_child(b)
		elif str(x["activity"]) == "awaiting_trust":   # Loop 55
			h.add_child(_small("Trust this folder", func() -> void: _trust(id, card, x["name"]), "Answers « Yes, I trust this folder » for this session's folder only"))
		elif str(x["activity"]) == "approval":
			h.add_child(_small("Approve", func() -> void: _answer(id, ["Enter"], card, "✓  Approved · %s carries on" % x["name"]), "Enter: the agent's highlighted choice (Yes) · Ctrl+Shift+A"))
			h.add_child(_small("Refuse", func() -> void: _answer(id, ["Escape"], card, "✕  Refused · %s stops this step" % x["name"]), "Escape"))
		else:
			h.add_child(_small("Reply…", func() -> void: _quick_reply(id), "Write to the agent without opening its terminal"))
		h.add_child(_small("Open", func() -> void: select(id)))
		queue_box.add_child(card)
	if waiting.size() > shown:
		var more := Label.new()
		more.text = "+ %d more in the list below" % (waiting.size() - shown)
		more.add_theme_color_override("font_color", AmTheme.col("FAINT"))
		more.add_theme_font_size_override("font_size", 12)
		queue_box.add_child(more)


## Loop 46: an agent asked for a cloud machine (create, destroy, expose). It costs money or faces the internet:
## the owner reads what exactly, then approves (the engine does it) or refuses (the agent is told).
func _machine_request_buttons(x: Dictionary) -> Array:
	var mr: Dictionary = x["machine_request"]
	var rid := str(mr.get("id", ""))
	var what := str(mr.get("what", ""))
	var yes := _small("Approve…", func() -> void:
		_confirm("%s asks you to %s.\n\nApprove? Agent Manager does it now; the agent is told when it is done." % [x["name"], what], func() -> void:
			var d := await engine.call_api("POST", "/machine-requests/%s/decide" % rid, {"approve": true}, true, 30.0)
			_toast(str(d.get("error", "Approved: Agent Manager is doing it (about a minute)")))
			await refresh()), "%s asks you to %s" % [x["name"], what])
	yes.name = "MachineApprove"
	var no := _small("Refuse", func() -> void:
		var d := await engine.call_api("POST", "/machine-requests/%s/decide" % rid, {"approve": false}, true, 30.0)
		_toast(str(d.get("error", "Refused: %s is told" % x["name"])))
		await refresh(), "Nothing is made; the agent is told it was refused")
	return [yes, no]


func _small(text: String, cb: Callable, tip := "") -> Button:
	var b := Button.new()
	b.text = text
	b.tooltip_text = tip
	b.add_theme_font_size_override("font_size", 12)
	b.pressed.connect(cb)
	return b


## A folder under the home folder is shown as ~/… (Linux, where the app and the engine share HOME).
func short_path(p: String) -> String:
	var home := OS.get_environment("HOME") if OS.get_name() != "Windows" else ""
	if home != "" and home != "/" and (p == home or p.begins_with(home + "/")):
		return "~" + p.substr(home.length())
	return p


func _render_header() -> void:
	if voice_overlay and voice_overlay.visible and not dictation.recording:
		_box_title()  # the box says for which session it is: it follows the selection
	var s := _session(selected)
	header_name.text = str(s.get("name", "Agent Manager GD"))
	var meta := ""
	if s:
		meta = "%s  ·  %s" % [s["tool_label"], short_path(str(s["cwd"]))]
		if str(s.get("branch", "")) != "":
			meta += "  ·  ⎇ " + str(s["branch"])
		if not SessionCard.plain(str(s.get("tool", ""))):
			meta += "  ·  " + str(LEVELS.get(str(s.get("level", "auto")), LEVELS["auto"])[0]).get_slice(" (", 0).to_lower()
	if s and s.get("revived") is Dictionary:   # restart_session: which session brought it back, and when
		var rv: Dictionary = s["revived"]
		meta += "  ·  ↻ brought back by « %s » at %s" % [str(rv.get("by_name", "a session")), Time.get_time_string_from_unix_time(int(float(rv.get("at", 0))) + int(Time.get_time_zone_from_system().get("bias", 0)) * 60).left(5)]
	if s and s.get("lent") is Dictionary:   # Loop 51c: lent to a client from outside
		var ln: Dictionary = s["lent"]
		meta += "  ·  ⇄ lent to %s%s" % [str(ln.get("name", "a client")), " (it holds it)" if bool(ln.get("attached", false)) else ""]
	header_meta.text = meta
	var look := SessionCard.brain_look(brain_info(str(s.get("id", ""))), s and not SessionCard.plain(str(s.get("tool", ""))))
	header_brain.visible = s and look[0] != ""
	if header_brain.visible:
		var info := brain_info(str(s["id"]))
		header_brain.text = look[0] + (" Brain · documents" if info.get("document", false) else (" Brain" if not info.is_empty() else " no Brain"))
		header_brain.tooltip_text = look[2]
		header_brain.add_theme_color_override("font_color", look[1])
		header_brain.add_theme_color_override("font_hover_color", look[1].lightened(0.2))
	var act := activity_of(s) if s else [AmTheme.col("MUTED"), ""]
	var msg := str(s.get("message", ""))
	var asks := str(s.get("activity", "")) == "waiting" and msg != ""
	header_state.text = ("● asks you: " + msg.left(70)) if asks else (("● " + str(act[1]) if s else "") + (("  ·  " + msg.left(60)) if msg != "" and str(s.get("activity", "")) == "approval" else ""))
	header_state.tooltip_text = ""
	if s and s.get("stopped") is Dictionary:   # Loop 51a: who stopped it, when and why (resume brings it back)
		var st: Dictionary = s["stopped"]
		var when := Time.get_time_string_from_unix_time(int(float(st.get("at", 0))) + int(Time.get_time_zone_from_system().get("bias", 0)) * 60).left(5)
		var why := str(st.get("reason", ""))
		var by := str(st.get("by_name", ""))
		header_state.text = "■ stopped by %s at %s%s" % [by.left(16) + ("…" if by.length() > 16 else ""), when, (": " + why.left(22) + ("…" if why.length() > 22 else "")) if why != "" else ""]
		header_state.tooltip_text = "Stopped by %s at %s.%s\nNothing was deleted: its conversation, its record and its Second Brain key stay." % [str(st.get("by_name", "")), when, (" Why: " + why) if why != "" else ""]
	header_state.add_theme_color_override("font_color", act[0])
	_sync_view_buttons()
	var rb: Button = get_node("Root/MainCol/Header").find_child("ResumeBtn", true, false)
	if rb:
		rb.visible = s and not SessionCard.plain(str(s.get("tool", ""))) and str(s.get("state", "")) in ["exited", "missing"]


# ------------------------------------------------------------------ views
func select(id: String) -> void:
	selected = id
	if not grid_ids.has(id):
		grid_ids.push_front(id)
	grid_ids = grid_ids.slice(0, 4)
	if view in ["board", "history", "repos", "keys", "usage", "sandboxes", "online", "experts", "permissions", "mcp"]:
		view = "focus"  # picking a session opens it (Review follows the selected session)
	if view == "review":
		review_file = 0
	# The click is answered at once: the list marks the session and the header names it; where its terminal will be,
	# a loader shows while the terminal starts (wsl.exe takes a second or two on Windows). Before, nothing moved
	# until the terminal had started (owner, 2026-11-12: « Quand je clique les sessions, ça switch pas tout de suite »).
	tree_sig = ""
	_render_list()
	_render_header()
	var ready: bool = terms.has(id) and is_instance_valid(terms[id]) and terms[id].is_running()
	if not ready:
		_layout_view()
	await _ensure_terminal(id)
	if selected != id:
		return  # another session was clicked meanwhile: that one is shown
	_layout_view()
	if terms.has(id):
		terms[id].grab_focus()


func _is_session_view(v: String) -> bool:
	return SESSION_VIEWS.any(func(x: Array) -> bool: return x[0] == v)


## The top bar says where one is: the « View » button names the way the sessions are shown (pressed while they are
## shown), each manager's button is pressed while its page is.
func _sync_view_buttons() -> void:
	for k in view_buttons:
		view_buttons[k].set_pressed_no_signal(k == view)
	if view_btn == null:
		return
	for x in SESSION_VIEWS:
		if x[0] == session_view:
			view_btn.text = "%s ▾" % str(x[1])
	view_btn.set_pressed_no_signal(_is_session_view(view))


## What the « View » button opens (Loop 36): the five ways to show the sessions, each with its shortcut, then the
## seven themes, each chip drawn in its own colours. A way closes the panel and shows the sessions that way. A theme
## changes the window at once and leaves the panel open, so several can be tried one after the other (owner,
## 2026-11-12: « on le laisse très interactif »).
func _build_view_panel() -> void:
	view_panel = PopupPanel.new()
	var box := VBoxContainer.new()
	box.add_theme_constant_override("separation", 4)
	view_panel.add_child(box)
	box.add_child(_panel_heading("Show the sessions as"))
	for x in SESSION_VIEWS:
		var id := str(x[0])
		var b := Button.new()
		b.name = "View_" + id
		b.text = str(x[1])
		b.toggle_mode = true
		b.alignment = HORIZONTAL_ALIGNMENT_LEFT
		b.custom_minimum_size = Vector2(264, 0)
		b.pressed.connect(func() -> void:
			view_panel.hide()
			set_view(id))
		var keys := Label.new()  # the shortcut, at the right of the line; a click there is a click on the line
		keys.mouse_filter = Control.MOUSE_FILTER_IGNORE
		keys.add_theme_font_size_override("font_size", 12)
		keys.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
		keys.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
		keys.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
		keys.offset_right = -12
		b.add_child(keys)
		box.add_child(b)
		view_rows[id] = [b, keys]
	var gap := Control.new()
	gap.custom_minimum_size.y = 6
	box.add_child(gap)
	box.add_child(_panel_heading("Theme"))
	var chips := GridContainer.new()
	chips.columns = 2
	chips.add_theme_constant_override("h_separation", 6)
	chips.add_theme_constant_override("v_separation", 6)
	box.add_child(chips)
	for t in AmTheme.THEMES:
		var pal: Dictionary = AmTheme.PALETTES[t]
		var c := Button.new()
		c.name = "Theme_" + str(t)
		c.text = str(AmTheme.LABELS[t])
		c.toggle_mode = true
		c.alignment = HORIZONTAL_ALIGNMENT_LEFT
		c.size_flags_horizontal = SIZE_EXPAND_FILL
		c.tooltip_text = "The « %s » theme: click to try it, the list stays open" % str(AmTheme.LABELS[t])
		# the chip wears the theme it stands for, whatever the theme in use: its background, its ink, its accent
		c.add_theme_stylebox_override("normal", AmTheme.box(Color(str(pal["BG"])), 8, Color(str(pal["BORDER"])), 1, 9))
		c.add_theme_stylebox_override("hover", AmTheme.box(Color(str(pal["BG"])).lightened(0.05), 8, Color(str(pal["FOREST_LIGHT"])), 1, 9))
		for st in ["pressed", "hover_pressed", "focus"]:
			c.add_theme_stylebox_override(st, AmTheme.box(Color(str(pal["BG"])), 8, Color(str(pal["MINT"])), 2, 9))
		for fc in ["font_color", "font_hover_color", "font_pressed_color", "font_hover_pressed_color", "font_focus_color"]:
			c.add_theme_color_override(fc, Color(str(pal["TEXT"])))
		var dot := Label.new()
		dot.text = "●"
		dot.mouse_filter = Control.MOUSE_FILTER_IGNORE
		dot.add_theme_color_override("font_color", Color(str(pal["MINT"])))
		dot.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
		dot.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
		dot.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
		dot.offset_right = -10
		c.add_child(dot)
		c.pressed.connect(_pick_theme.bind(str(t)))
		chips.add_child(c)
		theme_chips[t] = c
	add_child(view_panel)


func _panel_heading(t: String) -> Label:
	var l := Label.new()
	l.text = t
	l.add_theme_font_size_override("font_size", 11)
	l.add_theme_color_override("font_color", AmTheme.col("MUTED"))
	return l


## The panel says what is in use: the way the sessions are shown, the theme, and each way's shortcut as it is set now.
func _sync_view_panel() -> void:
	for id in view_rows:
		(view_rows[id][0] as Button).set_pressed_no_signal(view == id)
		(view_rows[id][1] as Label).text = key_text(str(id))
		(view_rows[id][1] as Label).add_theme_color_override("font_color", AmTheme.col("MUTED"))
	for t in theme_chips:
		(theme_chips[t] as Button).set_pressed_no_signal(AmTheme.current == t)
	for l in view_panel.get_child(0).get_children():
		if l is Label:
			l.add_theme_color_override("font_color", AmTheme.col("MUTED"))  # the headings follow the theme in use


func _open_view_panel() -> void:
	_sync_view_buttons()  # the click flipped the button: it says the view, not the click
	_sync_view_panel()
	view_panel.popup(Rect2i(Vector2i(view_btn.get_screen_position() + Vector2(0, view_btn.size.y + 4)), Vector2i.ZERO))


## A theme chosen in the panel: the window changes at once, and the panel stays for the next try.
func _pick_theme(t: String) -> void:
	await set_theme_name(t)
	_sync_view_panel()


## A manager's button: its page, or back to the sessions when its page is already there.
func _toggle_manager(id: String) -> void:
	set_view(session_view if view == id else id)


## The ground's name: WSL where the engine runs in WSL, the computer itself on Linux.
func ground_name(short := true) -> String:
	if setup_probe.on_windows:
		return "WSL"
	return "Computer" if short else "This computer"


## The ground's button is alive: a mark (● all stands, ! something deserves a look, ✗ something is missing or the
## engine does not answer), the name, the memory in use. Its tooltip says why.
func _render_ground_button() -> void:
	if not view_buttons.has("setup"):
		return
	var rungs: Array = [] if setup_facts.is_empty() else SetupProbe.ladder(setup_facts, engine.connected, setup_probe.on_windows)
	ground = HostView.button(ground_name(), setup_facts, setup_host, engine.connected, rungs, setup_probe.on_windows)
	var b: Button = view_buttons["setup"]
	b.tooltip_text = str(ground["tip"])
	var tint: Variant = {"warn": AmTheme.col("WARN"), "bad": AmTheme.col("ERROR")}.get(ground["level"])
	for c in ["font_color", "font_hover_color", "font_pressed_color", "font_hover_pressed_color", "font_focus_color"]:
		if tint == null:
			b.remove_theme_color_override(c)
		else:
			b.add_theme_color_override(c, tint)
	_fit_header()


## When the bar is too narrow for everything, the managers show their sign alone (their names stay in the
## tooltips); the session's title keeps some room.
func _fit_header() -> void:
	if header_fitting or header_box == null:
		return
	header_fitting = true
	_label_managers(false)
	header_compact = header_box.size.x > 0.0 and header_box.size.x < header_box.get_combined_minimum_size().x + 220.0
	if header_compact:
		_label_managers(true)
	header_fitting = false


func _label_managers(compact: bool) -> void:
	for m in MANAGERS:
		var b: Button = view_buttons[m[0]]
		if m[0] == "setup":
			b.text = str(ground.get("short" if compact else "text", ground_name()))
		else:
			var mark := str(RepoView.button(repos_cache)["mark"]) if m[0] == "repos" else ""
			b.text = (mark + " " if mark != "" else "") + str(m[2] if compact else m[1])


## Every 30 seconds, the engine is asked how the ground is doing, for the bar's button. On the ground's own page
## the dashboard asks every 5 seconds already.
func _ground_poll() -> void:
	if engine.connected and view != "setup":
		var r := await engine.call_api("GET", "/host")
		if not r.has("error"):
			setup_host = r
	if engine.connected and view != "repos":  # the list runs no git command (7 ms): what is known, not a new check
		var rp := await engine.call_api("GET", "/repos")
		if not rp.has("error"):
			repos_cache = rp["repos"]
			_render_repos_button()
	_render_ground_button()


func set_view(v: String) -> void:
	if v == "online":   # Loop 48: Online and Sandboxes are one page, ☁ Cloud
		v = "sandboxes"
	view = v
	if _is_session_view(v):
		session_view = v
	_save("view", v)
	if _is_session_view(v):
		_save("session_view", v)
	if v == "grid":
		# fill the grid with the selected session and the most recent others
		for x in sessions:
			if grid_ids.size() >= 4:
				break
			if not grid_ids.has(str(x["id"])) and str(x["state"]) != "missing":
				grid_ids.append(str(x["id"]))
		for id in grid_ids:
			await _ensure_terminal(id)
	if v == "setup":
		_setup_read()
	content.modulate.a = 0.6  # the new view is there at once, a little soft, then sharp: it was 0.18 s from nothing, read as a delay
	empty_label.visible = sessions.is_empty() and v not in ["history", "repos", "keys", "usage", "sandboxes", "online", "experts", "setup", "shortcuts", "connect", "permissions", "mcp", "tunnels"]
	_layout_view()
	create_tween().tween_property(content, "modulate:a", 1.0, 0.08)
	_render_header()
	if v == "board":
		_refresh_previews()


func _ensure_terminal(id: String) -> void:
	if terms.has(id) and is_instance_valid(terms[id]) and terms[id].is_running():
		return
	if terms.has(id) and is_instance_valid(terms[id]):
		terms[id].queue_free()
	var r := await engine.call_api("GET", "/sessions/%s/attach" % id)
	if r.has("error"):
		status_label.text = str(r["error"])
		return
	var t = ClassDB.instantiate("VtTerminal")
	t.font = font
	t.font_size = 15
	_style_terminal(t)
	t.size_flags_horizontal = SIZE_EXPAND_FILL
	t.size_flags_vertical = SIZE_EXPAND_FILL
	parking.add_child(t)
	terms[id] = t
	t.size = _term_size()   # started at the size it will be shown at: no redraw when it is (see _term_size)
	await get_tree().process_frame
	var cmd: Array = engine.host_command(r["command"])
	t.start(cmd[0], PackedStringArray(cmd.slice(1)), "", PackedStringArray(["TERM=xterm-256color", "COLORTERM=truecolor"]))
	t.exited.connect(func(_c: int) -> void: refresh())


func _park_all() -> void:
	if is_instance_valid(setup_term) and setup_term.get_parent() != parking:
		setup_term.reparent(parking, false)  # an installation goes on while another view is shown
	if is_instance_valid(setup_dash) and setup_dash.get_parent() != parking:
		setup_dash.reparent(parking, false)  # kept: its colours, its span and what it shows come back as they were
	for t in terms.values():
		if is_instance_valid(t) and t.get_parent() != parking:
			t.reparent(parking, false)
			if content.size.x > 200:  # off screen, the size it is shown at (tmux follows it): shown again, nothing moves
				t.size = _term_size()
	for c in content.get_children():
		c.queue_free()
	board_previews.clear()


func _layout_view() -> void:
	_park_all()
	_mount_orchestrator.call_deferred()
	if sessions.is_empty() and view not in ["history", "repos", "keys", "usage", "sandboxes", "online", "experts", "setup", "shortcuts", "connect", "permissions", "mcp", "tunnels"]:
		return
	match view:
		"focus":
			if terms.has(selected) and is_instance_valid(terms[selected]):
				var frame := _frame(selected, false)
				content.add_child(frame)
			elif selected != "":
				content.add_child(SandboxWidgets.Loading.new("Opening %s…" % str(_session(selected).get("name", "the session"))))
		"grid":
			var g := GridContainer.new()
			g.columns = 1 if grid_ids.size() <= 1 else 2
			g.add_theme_constant_override("h_separation", 10)
			g.add_theme_constant_override("v_separation", 10)
			content.add_child(g)
			for id in grid_ids:
				if terms.has(id) and is_instance_valid(terms[id]):
					var f := _frame(id, true)
					f.size_flags_horizontal = SIZE_EXPAND_FILL
					f.size_flags_vertical = SIZE_EXPAND_FILL
					g.add_child(f)
		"history":
			content.add_child(_history_view())
			_load_history()
		"review":
			content.add_child(_review_view())
			_load_review()
		"repos":
			content.add_child(_repos_view())
			_repos_opened()
		"keys":
			content.add_child(_keys_view())
			_load_keys()
		"mcp":
			content.add_child(_mcp_view())
			if not mcp_last.is_empty():
				_render_mcp.call_deferred()
			_load_mcp()
		"tunnels":
			content.add_child(_tunnels_view())
		"usage":
			content.add_child(_usage_view())
			_load_usage()
		"permissions":
			content.add_child(_permissions_view())
			_load_permissions()
		"setup":
			content.add_child(_page(_setup_rows()))
		"shortcuts":
			content.add_child(_page(_shortcut_rows()))
		"connect":
			content.add_child(_page(_connect_rows()))
			_load_clients()
		"experts":
			content.add_child(_experts_view())
			if not exp_last.is_empty():
				_render_experts.call_deferred()
			_load_experts()
		"sandboxes":
			content.add_child(_sandboxes_view())
			if not sbx_last.is_empty():
				_render_sandboxes.call_deferred(sbx_last)  # what was known shows at once; the engine's answer follows
			_load_sandboxes()
		"board":
			var scroll := ScrollContainer.new()
			scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
			content.add_child(scroll)
			var g := GridContainer.new()
			g.columns = 3
			g.size_flags_horizontal = SIZE_EXPAND_FILL
			g.add_theme_constant_override("h_separation", 12)
			g.add_theme_constant_override("v_separation", 12)
			scroll.add_child(g)
			for s in sessions:
				g.add_child(_tile(s))


## A terminal in a frame; in the grid, a title bar shows which session it is.
func _frame(id: String, titled: bool) -> Control:
	var s := _session(id)
	var outer := PanelContainer.new()
	var focused := id == selected
	outer.add_theme_stylebox_override("panel", AmTheme.box(AmTheme.col("BG"), 10, AmTheme.col("MINT") if focused and titled else AmTheme.col("BORDER"), 1, 8))
	var v := VBoxContainer.new()
	v.add_theme_constant_override("separation", 6)
	outer.add_child(v)
	if titled:
		var bar := HBoxContainer.new()
		bar.name = "Bar"
		var act := activity_of(s)
		var dot := Label.new()
		dot.name = "Dot"
		dot.text = "●"
		dot.add_theme_color_override("font_color", act[0])
		bar.add_child(dot)
		var t := Label.new()
		t.name = "Title"
		t.text = "%s  ·  %s" % [s.get("name", ""), act[1]]
		t.add_theme_font_size_override("font_size", 13)
		t.size_flags_horizontal = SIZE_EXPAND_FILL
		bar.add_child(t)
		var bm := Label.new()
		bm.name = "Brain"
		bm.mouse_filter = MOUSE_FILTER_PASS
		_brain_mark(bm, s)
		bar.add_child(bm)
		var focus_btn := _small("⤢", func() -> void:
			selected = id
			set_view("focus"), "Open alone")
		bar.add_child(focus_btn)
		bar.set_meta("id", id)
		v.add_child(bar)
	# the terminal comes in once the frame has its size (_place_term): put in at once, it was given 0×0 first by the
	# container not laid out yet, that is 2 columns and 1 line for tmux, then the real size: everything drawn three times
	var hole := Control.new()
	hole.size_flags_vertical = SIZE_EXPAND_FILL
	hole.size_flags_horizontal = SIZE_EXPAND_FILL
	v.add_child(hole)
	_place_term(id, v, hole, titled)
	return outer


## Owner, 2026-11-14: « quand on les ouvre il y a comme une latence, puis… poup, ça change tout seul ». A terminal
## took three sizes when it was opened (1000×700 where it started, 0×0 in its frame not laid out yet, then its own),
## and changed size at every switch between sessions: each change made tmux and the agent draw it all again. Now it
## starts, waits off screen and comes in at the size of its frame, measured where it was last shown.
var term_shown := Vector2.ZERO


func _term_size() -> Vector2:
	if term_shown.x > 200:
		return term_shown
	return content.size - Vector2(36, 36) if content and content.size.x > 200 else Vector2(1000, 700)   # a focus frame: its border and margins


func _place_term(id: String, v: VBoxContainer, hole: Control, titled: bool) -> void:
	await get_tree().process_frame   # the frame is laid out: the terminal gets its size in one step
	if not is_instance_valid(v) or not is_instance_valid(hole) or not terms.has(id) or not is_instance_valid(terms[id]):
		return
	var t2: Control = terms[id]
	var at := hole.get_index()
	if hole.size.x > 200:
		t2.size = hole.size   # still off screen: already the size it gets in the frame
		if not titled:
			term_shown = hole.size
	v.remove_child(hole)
	hole.queue_free()
	t2.reparent(v, false)
	v.move_child(t2, at)
	t2.size_flags_vertical = SIZE_EXPAND_FILL
	t2.size_flags_horizontal = SIZE_EXPAND_FILL
	if not t2.has_meta("measured"):   # a window made larger or smaller: the next ones open at the new size
		t2.set_meta("measured", true)
		t2.resized.connect(func() -> void:
			if view == "focus" and t2.get_parent() != parking and t2.size.x > 200:
				term_shown = t2.size)
	t2.focus_entered.connect(func() -> void:
		if selected != id:
			selected = id
			tree_sig = ""
			_render_list()
			_render_header(), CONNECT_ONE_SHOT)
	if id == selected and view == "focus":
		t2.grab_focus()


func _update_grid_titles() -> void:
	for f in content.get_children():
		for cell in (f.get_children() if f is GridContainer else []):
			var bar: Node = cell.get_child(0).get_node_or_null("Bar")
			if bar:
				var s := _session(str(bar.get_meta("id")))
				var act := activity_of(s)
				(bar.get_node("Dot") as Label).add_theme_color_override("font_color", act[0])
				(bar.get_node("Title") as Label).text = "%s  ·  %s" % [s.get("name", ""), act[1]]
				_brain_mark(bar.get_node("Brain") as Label, s)


func _tile(s: Dictionary) -> Control:
	var id := str(s["id"])
	var act := activity_of(s)
	var tile := PanelContainer.new()
	tile.custom_minimum_size = Vector2(0, 250)
	tile.size_flags_horizontal = SIZE_EXPAND_FILL
	var attention := str(s.get("activity", "")) in ["approval", "waiting", "awaiting_trust"]
	tile.add_theme_stylebox_override("panel", AmTheme.box(AmTheme.col("PANEL"), 12, act[0] if attention else AmTheme.col("BORDER"), 1, 12))
	tile.mouse_filter = MOUSE_FILTER_STOP
	tile.gui_input.connect(func(e: InputEvent) -> void:
		if e is InputEventMouseButton and e.pressed and e.button_index == MOUSE_BUTTON_LEFT:
			view = "focus"
			select(id))
	var v := VBoxContainer.new()
	v.mouse_filter = MOUSE_FILTER_IGNORE
	v.add_theme_constant_override("separation", 6)
	tile.add_child(v)
	var h := HBoxContainer.new()
	h.mouse_filter = MOUSE_FILTER_IGNORE
	v.add_child(h)
	var tb: Array = SessionCard.TOOL_BADGE.get(str(s["tool"]), ["•", AmTheme.col("MUTED")])
	var g := Label.new()
	g.text = tb[0]
	g.add_theme_color_override("font_color", tb[1])
	g.add_theme_font_size_override("font_size", 18)
	h.add_child(g)
	var n := Label.new()
	n.text = str(s["name"])
	n.add_theme_font_size_override("font_size", 15)
	n.add_theme_font_override("font", AmTheme.ui_font(650))
	n.size_flags_horizontal = SIZE_EXPAND_FILL
	n.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	h.add_child(n)
	var st := Label.new()
	st.text = "● " + str(act[1])
	st.add_theme_color_override("font_color", act[0])
	st.add_theme_font_size_override("font_size", 12)
	h.add_child(st)
	var meta := Label.new()
	meta.text = "%s%s" % [str(s["cwd"]).get_file(), ("  ·  ⎇ " + str(s["branch"])) if str(s.get("branch", "")) != "" else ""]
	meta.add_theme_color_override("font_color", AmTheme.col("FAINT"))
	meta.add_theme_font_size_override("font_size", 11)
	v.add_child(meta)
	var pv := PanelContainer.new()
	pv.size_flags_vertical = SIZE_EXPAND_FILL
	pv.mouse_filter = MOUSE_FILTER_IGNORE
	pv.add_theme_stylebox_override("panel", AmTheme.box(AmTheme.col("BG"), 8, Color(0, 0, 0, 0), 0, 8))
	v.add_child(pv)
	var pl := Label.new()
	pl.add_theme_font_override("font", font)
	pl.add_theme_font_size_override("font_size", 10)
	pl.add_theme_color_override("font_color", AmTheme.col("MUTED"))
	pl.clip_text = true
	pl.vertical_alignment = VERTICAL_ALIGNMENT_BOTTOM
	pl.size_flags_vertical = SIZE_EXPAND_FILL
	pl.mouse_filter = MOUSE_FILTER_IGNORE
	pv.add_child(pl)
	board_previews[id] = pl
	return tile


func _refresh_previews() -> void:
	for id in board_previews.keys():
		var r := await engine.call_api("GET", "/sessions/%s/preview?lines=14" % id)
		if board_previews.has(id) and is_instance_valid(board_previews[id]) and not r.has("error"):
			var lines := str(r.get("text", "")).rstrip("\n").split("\n")
			var keep: Array = []
			for line in lines.slice(maxi(0, lines.size() - 12)):
				keep.append(line.left(90))
			board_previews[id].text = "\n".join(keep)


# ------------------------------------------------------------------ history (Loop 5): nothing is ever lost
func _history_view() -> Control:
	var v := VBoxContainer.new()
	v.add_theme_constant_override("separation", 10)
	var top := HBoxContainer.new()
	v.add_child(top)
	var title := Label.new()
	title.text = "Every session, every conversation"
	title.add_theme_font_size_override("font_size", 18)
	title.add_theme_font_override("font", AmTheme.ui_font(650))
	title.size_flags_horizontal = SIZE_EXPAND_FILL
	top.add_child(title)
	history_search = LineEdit.new()
	history_search.placeholder_text = "Search a name, folder, group or conversation id…"
	history_search.custom_minimum_size = Vector2(380, 0)
	history_search.text_changed.connect(func(_t: String) -> void: _load_history())
	top.add_child(history_search)
	var scroll := ScrollContainer.new()
	scroll.size_flags_vertical = SIZE_EXPAND_FILL
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	v.add_child(scroll)
	var inner := VBoxContainer.new()
	inner.size_flags_horizontal = SIZE_EXPAND_FILL
	inner.add_theme_constant_override("separation", 10)
	scroll.add_child(inner)
	cleanup_box = VBoxContainer.new()   # Loop 57
	cleanup_box.name = "CleanUp"
	cleanup_box.add_theme_constant_override("separation", 6)
	inner.add_child(cleanup_box)
	_load_lifecycle()
	history_list = VBoxContainer.new()
	history_list.size_flags_horizontal = SIZE_EXPAND_FILL
	history_list.add_theme_constant_override("separation", 8)
	inner.add_child(history_list)
	return v


func _load_history() -> void:
	if history_list == null or not is_instance_valid(history_list):
		return
	var q := history_search.text.strip_edges() if is_instance_valid(history_search) else ""
	var r := await engine.call_api("GET", "/history?q=" + q.uri_encode(), null, true, 30.0)
	if r.has("error") or not is_instance_valid(history_list):
		return
	for c in history_list.get_children():
		c.queue_free()
	for h in r["sessions"]:
		history_list.add_child(_history_row(h))
	if (r["sessions"] as Array).is_empty():
		var none := Label.new()
		none.text = "Nothing matches."
		none.add_theme_color_override("font_color", AmTheme.col("MUTED"))
		history_list.add_child(none)


# ------------------------------------------------------------------ Loop 57: Clean up (a plan first, then close; never delete)
func _restore(id: String) -> void:
	var r := await engine.call_api("POST", "/sessions/%s/restore" % id, {})
	_toast(str(r["error"]) if r.has("error") else "Back in the sidebar: resume it when you want")
	await refresh()
	_load_history()
	_load_lifecycle()


func _load_lifecycle() -> void:
	var r := await engine.call_api("GET", "/lifecycle?states=running,ended,missing", null, true, 30.0)
	if r.has("error"):
		return
	cleanup_data = r
	_render_cleanup()


const IDLE_BUCKETS := [["< 1 h", 0.0, 1.0], ["1–24 h", 1.0, 24.0], ["1–7 days", 24.0, 168.0], ["7–30 days", 168.0, 720.0], ["> 30 days", 720.0, 1e12]]


## How idle the sessions are (real activity, not merely alive), each bar split: closable (mint) and protected (warm).
func _idle_histogram(rows: Array) -> Control:
	var counts := []
	for b in IDLE_BUCKETS:
		counts.append([0, 0])
	for s in rows:
		var lc: Dictionary = s.get("lifecycle", {})
		var idle := float(lc.get("idle_h", 0))
		for i in IDLE_BUCKETS.size():
			if idle >= float(IDLE_BUCKETS[i][1]) and idle < float(IDLE_BUCKETS[i][2]):
				counts[i][0 if (lc.get("protected", []) as Array).is_empty() else 1] += 1
	var most := 1
	for c in counts:
		most = maxi(most, c[0] + c[1])
	var h := HBoxContainer.new()
	h.add_theme_constant_override("separation", 14)
	for i in IDLE_BUCKETS.size():
		var col := VBoxContainer.new()
		col.alignment = BoxContainer.ALIGNMENT_END
		col.custom_minimum_size = Vector2(86, 92)
		col.add_theme_constant_override("separation", 0)
		var n := Label.new()
		n.text = str(counts[i][0] + counts[i][1])
		n.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
		n.add_theme_font_size_override("font_size", 12)
		col.add_child(n)
		for part in [[counts[i][1], AmTheme.col("WARM")], [counts[i][0], AmTheme.col("MINT")]]:
			if int(part[0]) == 0:
				continue
			var bar := ColorRect.new()
			bar.color = Color(part[1], 0.85)
			bar.custom_minimum_size = Vector2(86, 60.0 * float(part[0]) / float(most))
			col.add_child(bar)
		var cap := Label.new()
		cap.text = str(IDLE_BUCKETS[i][0])
		cap.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
		cap.add_theme_font_size_override("font_size", 11)
		cap.add_theme_color_override("font_color", AmTheme.col("MUTED"))
		col.add_child(cap)
		h.add_child(col)
	var key := VBoxContainer.new()
	key.alignment = BoxContainer.ALIGNMENT_END
	key.add_child(_chip("closable", true))
	var pl := _chip("protected", "warn")
	pl.add_theme_color_override("font_color", AmTheme.col("WARM"))
	key.add_child(pl)
	h.add_child(key)
	return h


func _render_cleanup() -> void:
	if cleanup_box == null or not is_instance_valid(cleanup_box):
		return
	for c in cleanup_box.get_children():
		cleanup_box.remove_child(c)
		c.queue_free()
	var rows: Array = cleanup_data.get("sessions", [])
	var protected_n := 0
	for s in rows:
		if not (s.get("lifecycle", {}).get("protected", []) as Array).is_empty():
			protected_n += 1
	var panel := PanelContainer.new()
	panel.add_theme_stylebox_override("panel", AmTheme.box(AmTheme.col("PANEL"), 10, Color(AmTheme.col("MINT"), 0.35), 1, 12))
	cleanup_box.add_child(panel)
	var v := VBoxContainer.new()
	v.add_theme_constant_override("separation", 8)
	panel.add_child(v)
	var head := HBoxContainer.new()
	head.add_theme_constant_override("separation", 12)
	v.add_child(head)
	var t := Label.new()
	t.text = "⌫ Clean up"
	t.add_theme_font_size_override("font_size", 16)
	t.add_theme_font_override("font", AmTheme.ui_font(650))
	head.add_child(t)
	head.add_child(_chip("%d sessions · %d protected" % [rows.size(), protected_n], null))
	var note := _wrap("Closing stops a session and puts it in History: nothing is deleted, its conversation stays and Restore brings it back (with a new Brain key). A plan comes first and changes nothing; busy sessions, services (tunnels, Second Brain…), Remote Control, uncommitted, unpushed or unmerged work, cloud machines, loans and the sessions you keep are never in it.")
	note.add_theme_font_size_override("font_size", 12)
	note.add_theme_color_override("font_color", AmTheme.col("FAINT"))
	v.add_child(note)
	v.add_child(_idle_histogram(rows))
	var f := HFlowContainer.new()
	f.add_theme_constant_override("h_separation", 12)
	v.add_child(f)
	f.add_child(_muted("Idle for more than"))
	var idle := OptionButton.new()
	for it in [["1 day", 24.0], ["3 days", 72.0], ["7 days", 168.0], ["30 days", 720.0]]:
		idle.add_item(it[0])
		idle.set_item_metadata(idle.item_count - 1, it[1])
		if is_equal_approx(float(it[1]), cleanup_idle_h):
			idle.select(idle.item_count - 1)
	idle.item_selected.connect(func(i: int) -> void: cleanup_idle_h = float(idle.get_item_metadata(i)))
	f.add_child(idle)
	for st in [["ended", "ended"], ["missing", "terminal gone"], ["running", "running, idle"]]:
		var cb := CheckBox.new()
		cb.text = st[1]
		cb.button_pressed = bool(cleanup_states.get(st[0], false))
		var key: String = st[0]
		cb.toggled.connect(func(b: bool) -> void: cleanup_states[key] = b)
		f.add_child(cb)
	var rc := CheckBox.new()
	rc.text = "include Remote Control"
	rc.tooltip_text = "Sessions with Remote Control on are left alone unless you include them here"
	rc.button_pressed = cleanup_rc
	rc.toggled.connect(func(b: bool) -> void: cleanup_rc = b)
	f.add_child(rc)
	f.add_child(_small("Plan (changes nothing)", func() -> void: _cleanup_plan(), "Lists what would be closed and what is left alone, with why"))
	if not cleanup_plan.is_empty():
		v.add_child(_cleanup_plan_view())
	var audit: Array = cleanup_data.get("audit", [])
	for e in audit.slice(maxi(0, audit.size() - 3)):
		var l := _muted("%s · %s · %s%s" % [_date(float(e.get("time", 0))), str(e.get("event", "")), str(e.get("by", "")),
			(" · " + str(e.get("name", e.get("session", e.get("plan", ""))))) if e.has("name") or e.has("session") or e.has("plan") else ""])
		l.add_theme_font_size_override("font_size", 11)
		v.add_child(l)


func _cleanup_plan() -> void:
	var states := []
	for k in cleanup_states:
		if cleanup_states[k]:
			states.append(k)
	if states.is_empty():
		_toast("Tick at least one: ended, terminal gone or running")
		return
	var r := await engine.call_api("POST", "/lifecycle/plan", {"idle_more_than_h": cleanup_idle_h, "states": states,
		"include_remote_control": cleanup_rc}, true, 60.0)
	if r.has("error"):
		_toast(str(r["error"]))
		return
	cleanup_plan = r
	_render_cleanup()


func _cleanup_plan_view() -> Control:
	var p := cleanup_plan
	var box := VBoxContainer.new()
	box.add_theme_constant_override("separation", 4)
	var would: Array = p.get("would_close", [])
	var left: Array = p.get("left_alone", [])
	var h := HBoxContainer.new()
	h.add_theme_constant_override("separation", 10)
	box.add_child(h)
	var tl := Label.new()
	tl.text = "Plan · %d to close · %d left alone · valid ten minutes" % [would.size(), left.size()]
	tl.add_theme_font_override("font", AmTheme.ui_font(650))
	tl.size_flags_horizontal = SIZE_EXPAND_FILL
	h.add_child(tl)
	if not would.is_empty():
		var go := _small("Close %d sessions…" % would.size(), func() -> void:
			_confirm("Close these %d sessions? Each is stopped and put in History, nothing is deleted; each is checked again now and skipped if it changed." % would.size(),
				func() -> void: _cleanup_apply()), "Stops them and puts them in History")
		h.add_child(go)
	h.add_child(_small("✕", func() -> void:
		cleanup_plan = {}
		_render_cleanup(), "Forget this plan"))
	for it in would:
		var row := HBoxContainer.new()
		row.add_theme_constant_override("separation", 10)
		var ok := _chip(str(it.get("name", "")), true)
		ok.size_flags_horizontal = SIZE_EXPAND_FILL
		row.add_child(ok)
		row.add_child(_muted("%s · idle %s · %s" % [str(it.get("group", "")) if str(it.get("group", "")) != "" else "no group",
			_hours(float(it.get("idle_h", 0))), str(it.get("state", ""))]))
		var sid := str(it.get("id", ""))
		row.add_child(_small("Keep", func() -> void:
			await engine.call_api("POST", "/sessions/%s/keep" % sid, {"on": true})
			_toast("Kept: never cleaned up")
			await _cleanup_plan(), "Pin it: no cleanup and no client closes it"))
		box.add_child(row)
	for it in left.slice(0, 12):
		var row := HBoxContainer.new()
		row.add_theme_constant_override("separation", 10)
		var lk := _chip(str(it.get("name", "")), "warn")
		lk.add_theme_color_override("font_color", AmTheme.col("WARM"))
		row.add_child(lk)
		var why := _muted(" · ".join((it.get("why", []) as Array).slice(0, 2)))
		why.add_theme_font_size_override("font_size", 11)
		why.size_flags_horizontal = SIZE_EXPAND_FILL
		why.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		row.add_child(why)
		box.add_child(row)
	if left.size() > 12:
		box.add_child(_muted("…and %d more left alone" % (left.size() - 12)))
	return box


static func _hours(h: float) -> String:
	if h < 1.0:
		return "%d min" % int(h * 60.0)
	if h < 48.0:
		return "%d h" % int(h)
	return "%d days" % int(h / 24.0)


func _cleanup_apply() -> void:
	var p := cleanup_plan
	var r := await engine.call_api("POST", "/lifecycle/apply", {"plan_id": str(p.get("plan_id", "")), "hash": str(p.get("hash", "")),
		"confirm": str(p.get("confirm", ""))}, true, 120.0)
	if r.has("error"):
		_toast(str(r["error"]))
		return
	var skipped: Array = r.get("skipped", [])
	_toast("Closed %d, in History%s" % [(r.get("closed", []) as Array).size(), (" · %d skipped (they changed or are protected now)" % skipped.size()) if not skipped.is_empty() else ""])
	cleanup_plan = {}
	await refresh()
	_load_history()
	_load_lifecycle()


func _history_row(h: Dictionary) -> Control:
	var id := str(h["id"])
	var archived := int(h.get("archived", 0)) == 1
	var row := PanelContainer.new()
	row.add_theme_stylebox_override("panel", AmTheme.box(AmTheme.col("PANEL"), 10, AmTheme.col("BORDER"), 1, 12))
	var v := VBoxContainer.new()
	v.add_theme_constant_override("separation", 4)
	row.add_child(v)
	var top := HBoxContainer.new()
	top.add_theme_constant_override("separation", 10)
	v.add_child(top)
	var tb: Array = SessionCard.TOOL_BADGE.get(str(h["tool"]), ["•", AmTheme.col("MUTED")])
	var g := Label.new()
	g.text = tb[0]
	g.add_theme_color_override("font_color", tb[1])
	g.add_theme_font_size_override("font_size", 18)
	top.add_child(g)
	var n := Label.new()
	n.text = str(h["name"])
	n.add_theme_font_size_override("font_size", 15)
	n.add_theme_font_override("font", AmTheme.ui_font(650))
	top.add_child(n)
	var st := Label.new()
	st.text = "archived " + _date(float(h.get("archived_at", 0))) if archived else "in the sidebar"
	st.add_theme_color_override("font_color", AmTheme.col("FAINT") if archived else AmTheme.col("MINT"))
	st.add_theme_font_size_override("font_size", 12)
	st.size_flags_horizontal = SIZE_EXPAND_FILL
	top.add_child(st)
	if archived and not SessionCard.plain(str(h["tool"])):   # Loop 57: back in the sidebar, not started (a new Brain key if it documented)
		top.add_child(_small("Restore", func() -> void: _restore(id), "Back in the sidebar, not started; resume it when you want"))
	if not SessionCard.plain(str(h["tool"])):
		top.add_child(_small("Resume", func() -> void: _resume(id, ""), "Starts it again on its latest conversation"))
		top.add_child(_small("Fork…", func() -> void: _fork(id), "A new session on a copy of the conversation"))
	elif archived:
		top.add_child(_small("Restore", func() -> void: _resume(id, ""), "Back to the sidebar, a fresh shell"))
	var meta := Label.new()
	meta.text = "%s  ·  %s%s  ·  made %s%s" % [h["tool_label"], short_path(str(h["cwd"])), ("  ·  " + str(h["grp"])) if str(h["grp"]) != "" else "", _date(float(h["created"])), ("  ·  fork of " + str(h["parent"])) if str(h.get("parent", "")) != "" else ""]
	meta.add_theme_color_override("font_color", AmTheme.col("MUTED"))
	meta.add_theme_font_size_override("font_size", 12)
	v.add_child(meta)
	var sums: Array = h.get("summaries", [])
	if not sums.is_empty():
		var sp := PanelContainer.new()
		sp.add_theme_stylebox_override("panel", AmTheme.box(Color(AmTheme.col("WARM"), 0.08), 8, Color(AmTheme.col("WARM"), 0.35), 1, 10))
		var sv := VBoxContainer.new()
		sp.add_child(sv)
		var sh := HBoxContainer.new()
		sv.add_child(sh)
		var stl := Label.new()
		stl.text = "Summary · %s%s" % [_date(float(sums[0]["created"])), ("   (%d earlier)" % (sums.size() - 1)) if sums.size() > 1 else ""]
		stl.add_theme_color_override("font_color", AmTheme.col("WARM"))
		stl.add_theme_font_size_override("font_size", 12)
		stl.size_flags_horizontal = SIZE_EXPAND_FILL
		sh.add_child(stl)
		var full := str(sums[0]["text"])
		sh.add_child(_small("Read", func() -> void: _read(str(h["name"]), full)))
		var ex := Label.new()
		var lines := full.split("\n")
		ex.text = "\n".join(lines.slice(0, 5)) + ("\n…" if lines.size() > 5 else "")
		ex.add_theme_color_override("font_color", AmTheme.col("MUTED"))
		ex.add_theme_font_size_override("font_size", 12)
		ex.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		sv.add_child(ex)
		v.add_child(sp)
	for c in (h["conversations"] as Array).slice(0, 6):
		var cr := HBoxContainer.new()
		cr.add_theme_constant_override("separation", 8)
		var cl := Label.new()
		cl.text = "   ↳ %s   last seen %s" % [c["conversation"], _date(float(c["last_seen"]))]
		cl.add_theme_font_override("font", font)
		cl.add_theme_font_size_override("font_size", 12)
		cl.add_theme_color_override("font_color", AmTheme.col("FAINT"))
		cl.size_flags_horizontal = SIZE_EXPAND_FILL
		cr.add_child(cl)
		var conv := str(c["conversation"])
		cr.add_child(_small("Resume this one", func() -> void: _resume(id, conv)))
		cr.add_child(_small("Copy id", func() -> void:
			DisplayServer.clipboard_set(conv)
			_toast("Conversation id copied")))
		v.add_child(cr)
	return row


static func _date(t: float) -> String:
	if t <= 0:
		return ""
	var bias := int(Time.get_time_zone_from_system().get("bias", 0)) * 60
	return Time.get_datetime_string_from_unix_time(int(t) + bias, true).left(16)


func _read(title: String, text: String) -> void:
	read_dialog.title = "Summary · " + title
	read_text.text = text
	read_dialog.popup_centered(Vector2i(760, 560))


func _wrap_up(id: String) -> void:
	var r := await engine.call_api("POST", "/sessions/%s/wrapup" % id, {"archive": true})
	if r.has("error"):
		status_label.text = str(r["error"])
		return
	_toast("%s is writing its summary; it goes to History when done" % _session(id).get("name", ""))
	await refresh()


func _resume(id: String, conversation: String) -> void:
	var r := await engine.call_api("POST", "/sessions/%s/resume" % id, {"conversation": conversation})
	if r.has("error"):
		status_label.text = str(r["error"])
		return
	if terms.has(id):
		terms[id].queue_free()
		terms.erase(id)
	view = "focus"
	await refresh()
	await select(id)


func _fork(id: String) -> void:
	_ask("Fork " + str(_session(id).get("name", "")), str(_session(id).get("name", "session")) + " (fork)", func(n: String) -> void:
		var r := await engine.call_api("POST", "/sessions/%s/fork" % id, {"name": n})
		if r.has("error"):
			status_label.text = str(r["error"])
			return
		view = "focus"
		await refresh()
		await select(str(r["id"])))


func _archive(id: String) -> void:
	var r := await engine.call_api("POST", "/sessions/%s/archive" % id)
	if _refused(r, id):
		return
	if terms.has(id):
		terms[id].queue_free()
		terms.erase(id)
	grid_ids.erase(id)
	if selected == id:
		selected = ""
	await refresh()
	_toast("Archived: kept in History with its conversations")
	if selected == "" and sessions.size() > 0:
		await select(str(sessions[0]["id"]))
	else:
		_layout_view()


## Loop 27: change an open agent's permission level. A level is set at launch, so it applies when the session starts
## again on its own conversation (nothing is lost): at once when it is idle, else at the end of its turn.
func _open_permissions(id: String) -> void:
	var s := _session(id)
	if s.is_empty():
		return
	menu_target = id
	var has_parent := str(s.get("parent", "")) != ""
	var cap := ""
	if has_parent:
		cap = str(_session(str(s["parent"])).get("level", "auto"))
		if cap == "config" or cap == "":
			cap = "auto"
	var order := ["ask", "edits", "auto", "full"]
	perm_level.clear()
	for k in LEVELS:
		if k == "config" and has_parent:
			continue
		perm_level.add_item(LEVELS[k][0])
		var i := perm_level.item_count - 1
		perm_level.set_item_metadata(i, k)
		perm_level.set_item_tooltip(i, LEVELS[k][2])
		if has_parent and k != "config" and order.find(k) > order.find(cap):
			perm_level.set_item_disabled(i, true)
		if k == str(s.get("level", "auto")):
			perm_level.select(i)
	perm_git = s.get("git_rights", {"push": true, "merge": true, "default": true})
	var acc := str(s.get("access", "open"))
	var floor := str(_session(str(s.get("parent", ""))).get("access", "open")) if has_parent else "open"
	var aorder := ["open", "contained", "readonly"]
	for i in perm_access.item_count:
		var k := str(perm_access.get_item_metadata(i))
		perm_access.set_item_disabled(i, aorder.find(k) < aorder.find(floor))
		if k == acc:
			perm_access.select(i)
	var rw: Array = []
	var ro: Array = []
	for d in s.get("extra_dirs", []):
		(rw if bool(d.get("write", true)) else ro).append(str(d["path"]))
	perm_rw.text = "; ".join(rw)
	perm_ro.text = "; ".join(ro)
	perm_was = {"access": acc, "rw": perm_rw.text, "ro": perm_ro.text, "os": bool(s.get("os_sandbox", false))}
	perm_machines.set_meta("loading", true)
	perm_machines.button_pressed = bool(s.get("machines_auto", false))
	perm_machines.remove_meta("loading")
	perm_os.button_pressed = bool(s.get("os_sandbox", false))
	perm_os.disabled = true
	perm_os.tooltip_text = "Claude Code only."
	var os_note := ""
	if str(s.get("tool", "")) == "claude":
		var nat := await engine.call_api("GET", "/claude-sandbox")
		var locked := has_parent and bool(_session(str(s.get("parent", ""))).get("os_sandbox", false))
		if bool(nat.get("available", false)):
			perm_os.disabled = locked
			perm_os.tooltip_text = "The operating system (bubblewrap) refuses what its file access says, scripts included. If the sandbox cannot start, Claude Code stops: never a silent fallback." + ("\nIts parent is contained: it stays contained." if locked else "")
		else:
			perm_os.disabled = not perm_os.button_pressed
			os_note = "Claude Code's sandbox: needs %s (%s), installed by you." % [" and ".join(nat.get("missing", [])), str(nat.get("install", ""))]
			perm_os.tooltip_text = "Needs %s, which take administrator rights to install:\n%s\nAgent Manager never installs them for you." % [" and ".join(nat.get("missing", [])), str(nat.get("install", ""))]
	var claude := str(s.get("tool", "")) == "claude"
	perm_push.button_pressed = bool(perm_git.get("push", true))
	perm_merge.button_pressed = bool(perm_git.get("merge", true))
	perm_push.disabled = not claude
	perm_merge.disabled = not claude
	var busy := str(s.get("activity", "")) in ["working", "approval", "wrapping"]
	var running := str(s.get("state", "")) == "running"
	var lines := ["A level is set when the agent starts: it starts again", "on its own conversation, nothing is lost."]
	if has_parent:
		lines.append("Started by « %s »: never more than its level" % str(_session(str(s["parent"])).get("name", "its parent")))
		lines.append("(%s)." % str(LEVELS[cap][0]).get_slice(" (", 0).to_lower())
	if running and busy:
		lines.append("It is working: the change applies at the end of its turn.")
	elif not running:
		lines.append("It is not running: the change applies at its next start.")
	lines.append("Its sessions above the new level come down to it.")
	if claude:
		lines.append("Git: by default the orchestrator's sessions may not push nor merge; yours may.")
	lines.append("Your keys, ~/.ssh and .env stay refused at every level.")
	if os_note != "":
		lines.append(os_note)
	perm_info.text = "\n".join(lines)
	perm_dialog.title = "Permissions · " + str(s.get("name", ""))
	perm_dialog.ok_button_text = ("Apply at the end of its turn" if busy else "Apply and restart") if running else "Save"
	perm_dialog.reset_size()
	perm_dialog.popup_centered()


func _apply_permissions(when: String) -> void:
	var id := menu_target
	var lv := str(perm_level.get_selected_metadata())
	var body := {"level": lv, "when": when}
	if not perm_push.disabled and perm_push.button_pressed != bool(perm_git.get("push", true)):
		body["git_push"] = perm_push.button_pressed
	if not perm_merge.disabled and perm_merge.button_pressed != bool(perm_git.get("merge", true)):
		body["git_merge"] = perm_merge.button_pressed
	if perm_os.button_pressed != bool(perm_was.get("os", false)):
		body["os_sandbox"] = perm_os.button_pressed
	if str(perm_access.get_selected_metadata()) != str(perm_was.get("access", "open")):
		body["access"] = str(perm_access.get_selected_metadata())
	if perm_rw.text != str(perm_was.get("rw", "")) or perm_ro.text != str(perm_was.get("ro", "")):
		var dirs: Array = []
		for pair in [[perm_rw.text, true], [perm_ro.text, false]]:
			for p in str(pair[0]).split(";", false):
				if p.strip_edges() != "":
					dirs.append({"path": p.strip_edges(), "write": pair[1]})
		body["extra_dirs"] = dirs
	var r := await engine.call_api("POST", "/sessions/%s/permissions" % id, body)
	if r.has("error"):
		status_label.text = str(r["error"])
		return
	var more := ("  ·  %d of its sessions came down to it" % (r["lowered"] as Array).size()) if (r["lowered"] as Array).size() > 0 else ""
	if body.has("os_sandbox"):
		more += "  ·  shell commands " + ("contained by the system" if body["os_sandbox"] else "not contained")
	if body.has("access"):
		more += "  ·  files: " + str(ACCESS[body["access"]][0]).get_slice(" (", 0).to_lower()
	if body.has("git_push") or body.has("git_merge"):
		more += "  ·  git push %s, merge %s" % ["on" if perm_push.button_pressed else "off", "on" if perm_merge.button_pressed else "off"]
	_toast("%s: %s, %s%s" % [str(_session(id).get("name", "")), str(LEVELS.get(lv, [lv])[0]).get_slice(" (", 0), str(r["applied"]), more])
	await refresh()
	if view == "permissions":
		_load_permissions()


func _open_finish(id: String) -> void:
	var r := await engine.call_api("GET", "/sessions/%s/worktree" % id)
	if r.has("error") or str(r.get("worktree", "")) == "":
		status_label.text = "This session has no git branch of its own."
		return
	menu_target = id
	finish_info.text = "Branch %s · %d commit(s) not in %s · %d uncommitted change(s)\n%s" % [r["branch"], r["commits_ahead"], r["target"], r["uncommitted"], r["worktree"]]
	finish_merge.text = "Merge %s into %s first" % [r["branch"], r["target"]]
	finish_merge.button_pressed = int(r["commits_ahead"]) > 0
	finish_merge.disabled = int(r["commits_ahead"]) == 0
	finish_dialog.get_ok_button().disabled = int(r["uncommitted"]) > 0
	finish_dialog.popup_centered()


# ------------------------------------------------------------------ voice (Loop 10)
## The dictation box (Loop 34): a small see-through panel at the bottom. While the key is held, what is said appears
## in it phrase by phrase; on release it joins the text of the box, which is saved on this computer and can be
## corrected. Nothing goes to an agent until the owner presses Enter there: then all of it is sent.
func _build_voice_overlay(area: Control) -> void:
	voice_overlay = PanelContainer.new()
	voice_overlay.visible = false
	voice_area = area
	var cfg := ConfigFile.new()
	cfg.load(SETTINGS)
	voice_place = cfg.get_value("ui", "voice_box", NO_PLACE)
	voice_size = cfg.get_value("ui", "voice_box_size", VOICE_SIZE)
	var v := VBoxContainer.new()
	v.add_theme_constant_override("separation", 6)
	voice_overlay.add_child(v)
	var top := HBoxContainer.new()  # its top line is its handle: the box goes anywhere in the window and stays there
	top.add_theme_constant_override("separation", 6)
	top.mouse_filter = MOUSE_FILTER_STOP
	top.mouse_default_cursor_shape = CURSOR_MOVE
	top.tooltip_text = "Drag to move the box · double click: back to its own place"
	top.gui_input.connect(_box_drag)
	v.add_child(top)
	voice_label = Label.new()  # what the box is doing, and for which session
	voice_label.add_theme_font_size_override("font_size", 13)
	voice_label.size_flags_horizontal = SIZE_EXPAND_FILL
	voice_label.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	voice_label.custom_minimum_size = Vector2(10, 0)
	top.add_child(voice_label)
	top.add_child(_small("Earlier", _draft_earlier, "What you sent or emptied before: bring one back into the box"))
	top.add_child(_small("Empty", _draft_empty, "Empty the box; what it held goes to Earlier"))
	top.add_child(_small("✕", _box_hide, "Hide the box; its text is kept (Esc)"))
	voice_meter = ProgressBar.new()
	voice_meter.custom_minimum_size = Vector2(voice_size.x, 4)
	voice_meter.show_percentage = false
	voice_meter.max_value = 1.0
	v.add_child(voice_meter)
	voice_text = TextEdit.new()
	voice_text.custom_minimum_size = voice_size
	voice_text.wrap_mode = TextEdit.LINE_WRAPPING_BOUNDARY
	voice_text.placeholder_text = "Hold %s and speak. What you say is put together here; Enter sends all of it to the session." % key_text("dictate")
	voice_text.add_theme_font_size_override("font_size", 15)
	voice_text.text_changed.connect(_draft_save)
	voice_text.gui_input.connect(_box_keys)
	v.add_child(voice_text)
	voice_live = Label.new()  # the phrase being heard or written, not in the text yet
	voice_live.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	voice_live.custom_minimum_size = Vector2(voice_size.x, 0)
	voice_live.add_theme_font_size_override("font_size", 14)
	voice_live.visible = false
	v.add_child(voice_live)
	var foot := HBoxContainer.new()
	v.add_child(foot)
	voice_hint = Label.new()
	voice_hint.text = "Enter sends it all  ·  Shift+Enter a new line  ·  Esc hides  ·  %s adds more" % key_text("dictate")
	voice_hint.add_theme_font_size_override("font_size", 12)
	voice_hint.size_flags_horizontal = SIZE_EXPAND_FILL
	foot.add_child(voice_hint)
	foot.add_child(_small("Send", _draft_send, "Send all of it to the selected session (Enter)"))
	voice_grip = Label.new()  # its bottom right corner makes it larger or smaller, to see more of a long text
	voice_grip.text = "◢"
	voice_grip.mouse_filter = MOUSE_FILTER_STOP
	voice_grip.mouse_default_cursor_shape = CURSOR_FDIAGSIZE
	voice_grip.tooltip_text = "Drag to make the box larger or smaller · double click: its own size"
	voice_grip.gui_input.connect(_box_resize)
	foot.add_child(voice_grip)
	add_child(voice_overlay)  # over the whole window, not only the main area: it can be put anywhere
	var look := Timer.new()
	look.wait_time = 0.15
	look.autostart = true
	look.timeout.connect(func() -> void:
		if voice_overlay.visible:
			_box_look())
	add_child(look)
	resized.connect(func() -> void:
		if voice_overlay.visible:
			_box_place())
	earlier_menu = PopupMenu.new()
	earlier_menu.index_pressed.connect(func(i: int) -> void: _draft_add(str(earlier[i]["text"])))
	add_child(earlier_menu)
	_style_voice_box()
	_draft_load()
	dictation.piece.connect(_on_piece)
	dictation.ended.connect(_voice_ended)
	dictation.mute.connect(func(_s: float) -> void:
		voice_mute = true
		status_label.text = "Voice: the microphone gives nothing. Windows may have changed the audio device."
		_box_title())
	dictation.level.connect(func(x: float) -> void:
		voice_meter.value = lerpf(voice_meter.value, x * 3.0, 0.4)
		if x > 0.0:
			voice_mute = false  # it gives sound again
		_box_title()
		if dictation.recording and (Time.get_ticks_msec() - dictation.started_ms) / 1000 >= VOICE_MAX_SECONDS:
			_toast("Stopped listening after %d minutes" % (VOICE_MAX_SECONDS / 60))
			_voice_stop())


## See-through while it only waits, so what is behind it is still there; solid while it is used (listening, writing,
## under the mouse, with the keyboard), so it can be read wherever it was put. Coloured again at every theme change.
func _style_voice_box() -> void:
	voice_looks = []
	for alpha in [0.6, 0.95]:
		var st := AmTheme.box(Color(AmTheme.col("PANEL_2"), alpha), 14, Color(AmTheme.col("MINT"), 0.7), 1, 12)
		st.shadow_color = Color(0, 0, 0, 0.30 if not AmTheme.is_light() else 0.12)
		st.shadow_size = 14
		voice_looks.append(st)
	voice_solid = not voice_solid  # so that the next line sets it
	_box_look()
	var field := AmTheme.box(Color(AmTheme.col("BG"), 0.30), 8, Color(AmTheme.col("BORDER"), 0.5), 1, 8)
	for state in ["normal", "focus", "read_only"]:
		voice_text.add_theme_stylebox_override(state, field)
	voice_text.add_theme_color_override("font_color", AmTheme.col("TEXT"))
	voice_text.add_theme_color_override("font_placeholder_color", AmTheme.col("FAINT"))
	voice_text.add_theme_color_override("background_color", Color(0, 0, 0, 0))
	voice_label.add_theme_color_override("font_color", AmTheme.col("MUTED"))
	voice_live.add_theme_color_override("font_color", AmTheme.col("INFO"))
	voice_hint.add_theme_color_override("font_color", AmTheme.col("FAINT"))
	voice_grip.add_theme_color_override("font_color", AmTheme.col("MUTED"))


func _box_look() -> void:
	var used: bool = dictation.recording or int(take.get("pending", 0)) > 0 or voice_drag != "" or voice_text.has_focus() \
		or (voice_overlay.visible and voice_overlay.get_global_rect().has_point(get_global_mouse_position()))
	if used != voice_solid:
		voice_solid = used
		voice_overlay.add_theme_stylebox_override("panel", voice_looks[1 if used else 0])


## The line at the top of the box: listening (for whom, since when), writing, or how much text waits.
func _box_title() -> void:
	var to := str(_session(selected).get("name", ""))
	var command := str(take.get("mode", "")) == "command"
	if dictation.recording and voice_mute:
		voice_label.text = "⚠  The microphone gives nothing. Check the audio device in Windows, then hold %s again; restarting the app brings it back too." % key_text("dictate")
	elif dictation.recording:
		var s := (Time.get_ticks_msec() - dictation.started_ms) / 1000
		var what := "a command (« approve … », « go to … », « who is waiting? »)" if command else (("« %s »" % to) if to != "" else "the box")
		voice_label.text = "●  Listening for %s   ·   %d:%02d   ·   release %s" % [what, s / 60, s % 60, key_text("command" if command else "dictate")]
	elif int(take.get("pending", 0)) > 0:
		voice_label.text = ("Writing it all down once more, in one piece…" if take.get("ended", false) and (take.get("texts", []) as Array).size() >= 2 else "Writing it down…") + ("   ·   it is sent as soon as it is written" if send_when_written else "")
	else:
		var words := voice_text.text.split(" ", false).size() if voice_text.text.strip_edges() != "" else 0
		voice_label.text = "Dictation%s   ·   %d word%s%s" % [(" for « %s »" % to) if to != "" else "", words, "" if words == 1 else "s", ("   ·   ≈ $%.4f" % draft_cost) if draft_cost > 0.0 and words > 0 else ""]


## Where the box stands. Its own place is the bottom centre of the main area, growing upwards; once the owner has
## moved it, its top left corner stays where it was put. Always whole inside the window.
func _box_place() -> void:
	voice_overlay.reset_size()
	var room := size
	var sz := voice_overlay.size
	var at := voice_place
	if at == NO_PLACE:
		var a := voice_area.get_global_rect()
		at = Vector2(a.position.x + (a.size.x - sz.x) / 2.0, a.end.y - sz.y - 40.0) - global_position
	voice_overlay.position = at.clamp(Vector2.ZERO, (room - sz).max(Vector2.ZERO))


## The mouse on the box's top line: a drag moves the box, and its place is remembered; a double click sends it back.
func _box_drag(e: InputEvent) -> void:
	if e is InputEventMouseButton and e.button_index == MOUSE_BUTTON_LEFT:
		if e.pressed and e.double_click:
			voice_drag = ""
			voice_place = NO_PLACE
			_save("voice_box", voice_place)
			_box_place()
			return
		if e.pressed:
			voice_drag = "held"
		else:
			if voice_drag == "moved":
				voice_place = voice_overlay.position
				_save("voice_box", voice_place)
			voice_drag = ""
	elif e is InputEventMouseMotion and voice_drag != "":
		voice_drag = "moved"
		voice_overlay.position = (voice_overlay.position + e.relative).clamp(Vector2.ZERO, (size - voice_overlay.size).max(Vector2.ZERO))


## The mouse on the box's bottom right corner: a drag makes its text area larger or smaller, and the size is
## remembered; a double click gives it its own size back. Its top left corner stays where it is while it grows.
func _box_resize(e: InputEvent) -> void:
	if e is InputEventMouseButton and e.button_index == MOUSE_BUTTON_LEFT:
		if e.pressed and e.double_click:
			voice_drag = ""
			voice_size = VOICE_SIZE
			_save("voice_box_size", voice_size)
			_box_fit()
			return
		if e.pressed:
			voice_drag = "size"
			if voice_place == NO_PLACE:  # in its own place it grows upwards; held by its corner it must grow towards the mouse
				voice_place = voice_overlay.position
				_save("voice_box", voice_place)
		else:
			voice_drag = ""
			_save("voice_box_size", voice_size)
	elif e is InputEventMouseMotion and voice_drag == "size":
		var around := voice_overlay.size - voice_size  # the box's own edges, title and bottom line
		var most := (size - voice_overlay.position - around).max(VOICE_SMALLEST)
		voice_size = (voice_size + e.relative).clamp(VOICE_SMALLEST, most)
		_box_fit()


func _box_fit() -> void:
	voice_meter.custom_minimum_size = Vector2(voice_size.x, 4)
	voice_text.custom_minimum_size = voice_size
	voice_live.custom_minimum_size = Vector2(voice_size.x, 0)
	_box_place()


func _box_show(keys: bool) -> void:
	voice_overlay.visible = true
	_box_place()
	_box_title()
	if keys:
		voice_text.grab_focus()


func _box_hide() -> void:
	voice_overlay.visible = false
	if terms.has(selected) and is_instance_valid(terms[selected]):
		terms[selected].grab_focus()


## Enter sends it all, Shift+Enter is a new line, Esc hides the box (its text is kept).
func _box_keys(e: InputEvent) -> void:
	if not (e is InputEventKey and e.pressed):
		return
	if e.keycode in [KEY_ENTER, KEY_KP_ENTER]:
		voice_text.accept_event()
		if e.shift_pressed:
			voice_text.insert_text_at_caret("\n")
			_draft_save()
		elif not e.echo:
			_draft_send()
	elif e.keycode == KEY_ESCAPE:
		voice_text.accept_event()
		_box_hide()


func _voice_start() -> void:
	if dictation.closing:
		dictation.resume()  # pressed again at once: the same dictation goes on
		return
	if dictation.recording:
		return
	if not dictation.available():
		_toast("No microphone found")
		return
	take = {"mode": voice_mode, "texts": [], "pending": 0, "ended": false, "failed": [], "cost": 0.0}
	voice_mute = false
	dictation.start()
	voice_live.text = "…"
	voice_live.visible = true
	_box_show(false)  # shown without taking the keyboard: the key is still held


## The key is released. The listening goes on for a moment (the end of the last word is still on its way), then
## `_voice_ended` takes over. Whoever waits for this waits for the end of the listening.
func _voice_stop() -> void:
	if not dictation.recording or dictation.closing:
		return
	dictation.release()
	await dictation.ended


## The listening is over. The text that is kept always comes from the whole recording, written down in one piece: the
## pieces were only what could be shown while speaking, and the end of the recording is in none of them.
func _voice_ended(seconds: float) -> void:
	var t := take
	t["ended"] = true
	t["seconds"] = seconds
	t["ended_ms"] = Time.get_ticks_msec()
	if seconds > 0.0:
		_write_whole(t, dictation.whole_wav(), dictation.rest_wav())
	_take_show(t)
	_box_title()
	if int(t["pending"]) == 0:
		await _take_done(t)


## A piece of the recording, cut at a pause. It is written down at once, with the words said just before, and shown
## under the text while the owner still speaks. The pieces of one dictation may come back in any order.
func _on_piece(i: int, wav: PackedByteArray, seconds: float) -> void:
	var t := take
	var texts: Array = t["texts"]
	while texts.size() <= i:
		texts.append(null)  # null: being written
	t["pending"] = int(t["pending"]) + 1
	_take_show(t)
	var before := (voice_text.text + " " + _take_text(t)).strip_edges().right(300)
	var r := await engine.call_api("POST", "/voice/transcribe", {"audio_b64": Marshalls.raw_to_base64(wav), "seconds": seconds, "context": before}, true, 150.0)
	if t.get("closed", false):
		return  # the whole recording is written already: this piece was only there to be shown, nobody waits for it
	t["pending"] = int(t["pending"]) - 1
	if r.has("error"):
		texts[i] = ""
		(t["failed"] as Array).append({"wav": wav, "seconds": seconds})
		t["error"] = str(r["error"])
	else:
		texts[i] = str(r.get("text", "")).strip_edges()
		t["cost"] = float(t["cost"]) + float(r.get("cost_usd", 0))
	_take_show(t)
	_box_title()
	if t["ended"] and int(t["pending"]) == 0:
		await _take_done(t)


## The whole recording, written down in one piece when the key is released: the text that is kept. The pieces are
## what could be shown while speaking, each one written without the rest of its sentence (the owner, 2026-11-11: « la
## transcription en temps réel est vraiment pas terrible »), and none of them holds the end of the recording. As soon
## as it is written, the dictation is done: a piece still on its way is not waited for. If it cannot be written, the
## pieces stay, and what they do not hold is kept to be written down again.
func _write_whole(t: Dictionary, wav: PackedByteArray, rest: PackedByteArray) -> void:
	t["pending"] = int(t["pending"]) + 1
	var secs := (wav.size() - 44) / 32000.0
	var r := await engine.call_api("POST", "/voice/transcribe", {"audio_b64": Marshalls.raw_to_base64(wav), "seconds": secs, "context": voice_text.text.right(300), "whole": true}, true, 150.0)
	if r.has("error"):
		t["pending"] = int(t["pending"]) - 1
		t["error"] = str(r["error"])
		if (t["texts"] as Array).is_empty():  # nothing else holds it: all of it is kept
			(t["failed"] as Array).append({"wav": wav, "seconds": secs})
		else:
			status_label.text = "Voice: the final writing failed (%s); what was shown while you spoke is kept" % r["error"]
			if rest.size() - 44 >= 12800:  # 0.4 s: the end, which no piece held
				(t["failed"] as Array).append({"wav": rest, "seconds": (rest.size() - 44) / 32000.0})
	else:
		t["whole"] = str(r.get("text", "")).strip_edges()
		t["cost"] = float(t["cost"]) + float(r.get("cost_usd", 0))
		t["closed"] = true
		t["pending"] = 0
	_box_title()
	if t["ended"] and int(t["pending"]) == 0:
		await _take_done(t)


## The pieces of one dictation, put together. A piece is cut at a pause, not at the end of a sentence, and the
## writing ends each of them with a full stop: when the next piece goes on in lower case, that stop was only the pause.
func _take_text(t: Dictionary) -> String:
	var out := ""
	for x in t["texts"]:
		if not (x is String) or x == "":
			continue
		var first: String = x.left(1)
		if out.ends_with(".") and not out.ends_with("..") and first != first.to_upper():
			out = out.left(out.length() - 1)
		out += ("" if out == "" else " ") + x
	return out


func _take_show(t: Dictionary) -> void:
	if not is_same(t, take):
		return
	var writing := dictation.recording or int(t["pending"]) > 0
	voice_live.text = (_take_text(t) + (" …" if writing else "")).strip_edges()
	voice_live.visible = voice_live.text != ""
	_box_place()


## The key is released and every piece is written. A command runs; anything else joins the text of the box. Nothing
## goes to the agent here: the owner reads, corrects, adds more, and Enter sends it all.
func _take_done(t: Dictionary) -> void:
	if t.get("done", false):
		return
	t["done"] = true
	var said := str(t.get("whole", "")).strip_edges()
	if said == "":
		said = _take_text(t).strip_edges()
	if is_same(t, take):
		voice_live.text = ""
		voice_live.visible = false
	# Durations only, never a word of what was said: enough to tell, afterwards, where a slow dictation spent its time.
	print("voice: %.1f s recorded, pieces shown while speaking: %d, written %.1f s after the key was released" % [
		float(t.get("seconds", 0.0)), (t["texts"] as Array).size(), (Time.get_ticks_msec() - int(t.get("ended_ms", Time.get_ticks_msec()))) / 1000.0])
	var failed: Array = [] if t.has("whole") else t["failed"]  # with the whole written, a piece that failed lost nothing
	if not failed.is_empty():  # never lost: kept to be written down again
		voice_kept.append_array(failed)
		var why := str(t.get("error", "it could not be written down"))
		status_label.text = "Voice: " + why
		_toast("%s. That part of the recording is kept: %s › Send my last recording again" % [why, key_text("palette")])
		if why.contains("Keys"):
			set_view("keys")
	elif said == "" and (t.has("whole") or not (t["texts"] as Array).is_empty()):
		_toast("Nothing was heard in that recording")
	if said != "":
		draft_cost += float(t["cost"])
		if str(t["mode"]) == "command":
			await run_voice_command(said)
		else:
			_draft_add(said)
	_box_title()
	if dictation.recording or int(take.get("pending", 0)) > 0:
		return
	if voice_text.text.strip_edges() == "":
		_box_hide()
	elif send_when_written:
		send_when_written = false
		await _draft_send()


## The pieces that could not be written down are tried again, in order; what comes back joins the box.
func _resend_kept() -> void:
	var kept := voice_kept
	voice_kept = []
	_box_show(false)
	voice_label.text = "Writing it down…"
	for k in kept:
		var r := await engine.call_api("POST", "/voice/transcribe", {"audio_b64": Marshalls.raw_to_base64(k["wav"]), "seconds": k["seconds"], "context": voice_text.text.right(300)}, true, 150.0)
		if r.has("error"):
			voice_kept.append(k)
			status_label.text = "Voice: " + str(r["error"])
		elif str(r.get("text", "")).strip_edges() != "":
			_draft_add(str(r["text"]).strip_edges())
	if not voice_kept.is_empty():
		_toast("%s. It is still kept: try again later" % status_label.text)
	_box_title()


## What was said joins the text of the box, which takes the keyboard: Enter sends, typing corrects.
func _draft_add(text: String) -> void:
	var cur := voice_text.text
	voice_text.text = cur + ("" if cur == "" or cur.ends_with("\n") or cur.ends_with(" ") else " ") + text.strip_edges()
	_draft_save()
	_box_show(true)
	var last := voice_text.get_line_count() - 1
	voice_text.set_caret_line(last)
	voice_text.set_caret_column(voice_text.get_line(last).length())


## Enter in the box: all of it goes to the selected session. To an agent it is sent: the owner has read it here and
## pressed Enter. Into a shell it is only written: a spoken line never runs as a command by itself.
func _draft_send() -> void:
	var text := voice_text.text.strip_edges()
	if text == "":
		return
	if dictation.recording or int(take.get("pending", 0)) > 0:
		send_when_written = true  # the last words are still being written: sent as soon as they are there
		_box_title()
		return
	var id := selected
	var s := _session(id)
	if id == "" or s.is_empty() or str(s.get("state", "")) != "running":
		_toast("Select a running session first: your text stays in the box")
		return
	var shell := SessionCard.plain(str(s.get("tool", "")))
	var open: bool = terms.has(id) and is_instance_valid(terms[id]) and terms[id].is_running()
	if open:
		terms[id].paste_text(text)
		if not shell:
			await get_tree().create_timer(0.25).timeout  # the agent's prompt takes the paste in, then Enter
			var r := await engine.call_api("POST", "/sessions/%s/keys" % id, {"keys": ["Enter"]})
			if r.has("error"):
				_toast("It is in %s's prompt, but Enter did not go: press it there" % s["name"])
	elif shell:
		_toast("Open that shell first: your text stays in the box")
		return
	else:
		var r := await engine.call_api("POST", "/sessions/%s/send" % id, {"text": text.replace("\n", " ")})
		if r.has("error"):
			_toast("%s: your text stays in the box" % r["error"])
			return
	_earlier_push(text, str(s.get("name", "")))
	voice_text.text = ""
	draft_cost = 0.0
	_draft_save()
	_box_hide()
	_toast(("Written into %s: read it, then Enter there" if shell else "Sent to %s") % s["name"])


func _draft_empty() -> void:
	if voice_text.text.strip_edges() != "":
		_earlier_push(voice_text.text.strip_edges(), "")
	voice_text.text = ""
	draft_cost = 0.0
	_draft_save()
	voice_text.grab_focus()


## What was sent or emptied before, newest first: choosing one brings it back into the box.
func _draft_earlier() -> void:
	if earlier.is_empty():
		_toast("Nothing earlier yet: what you send or empty is kept here")
		return
	earlier_menu.clear()
	for e in earlier:
		var line := str(e["text"]).replace("\n", " ")
		earlier_menu.add_item((("→ %s:  " % e["to"]) if str(e.get("to", "")) != "" else "emptied:  ") + line.left(70) + ("…" if line.length() > 70 else ""))
	earlier_menu.popup(Rect2i(Vector2i(get_global_mouse_position()), Vector2i.ZERO))


func _earlier_push(text: String, to: String) -> void:
	earlier.push_front({"text": text, "to": to, "at": Time.get_unix_time_from_system()})
	earlier = earlier.slice(0, 20)
	var f := FileAccess.open(EARLIER_FILE, FileAccess.WRITE)
	if f:
		f.store_string(JSON.stringify(earlier))


## The text of the box lives in a file on this computer: closing the app, or a crash, never loses what was said.
func _draft_save() -> void:
	var f := FileAccess.open(DRAFT_FILE, FileAccess.WRITE)
	if f:
		f.store_string(voice_text.text)
	_box_title()


func _draft_load() -> void:
	if FileAccess.file_exists(DRAFT_FILE):
		voice_text.text = FileAccess.get_file_as_string(DRAFT_FILE)
	if FileAccess.file_exists(EARLIER_FILE):
		var d: Variant = JSON.parse_string(FileAccess.get_file_as_string(EARLIER_FILE))
		if d is Array:
			earlier = d


# ------------------------------------------------------------------ voice commands and spoken status (Loop 11)
## Runs what was said. Actions that touch an agent always ask first (a visible confirmation).
func run_voice_command(text: String) -> void:
	if text.strip_edges() == "":
		return
	var c := await engine.call_api("POST", "/voice/command", {"text": text})
	var it := str(c.get("intent", "unknown"))
	var id := str(c.get("id", ""))
	var nm := str(c.get("name", ""))
	match it:
		"approve":
			_confirm("Approve « %s »?   (heard: « %s »)" % [nm, text], func() -> void: _keys(id, ["Enter"]))
		"refuse":
			_confirm("Refuse for « %s »?   (heard: « %s »)" % [nm, text], func() -> void: _keys(id, ["Escape"]))
		"wrap_up":
			_confirm("Wrap up « %s »: its summary, then archive?   (heard: « %s »)" % [nm, text], func() -> void: _wrap_up(id))
		"go_to":
			await select(id)
		"view":
			set_view(str(c["view"]))
		"waiting":
			var w := sessions.filter(func(x): return str(x.get("activity", "")) in ["approval", "waiting", "awaiting_trust"])
			var line := "Nobody is waiting for you." if w.is_empty() else ", ".join(w.map(func(x): return "%s %s" % [x["name"], activity_of(x)[1]]))
			_toast(line)
			_speak(_spoken_waiting(w), true)
		"new_session":
			await _open_new()
			f_name.text = str(c.get("name", "")).capitalize()
		_:
			# not a command: what you said is dictation, it joins the text of the box
			_draft_add(text)


func _speak(text: String, force := false) -> void:
	if not (spoken or force) or text == "":
		return
	last_spoken = text
	if OS.get_name() == "Linux" and not FileAccess.file_exists("/usr/bin/speech-dispatcher"):
		return  # no speech service on this Linux: the toast is enough
	var voices := DisplayServer.tts_get_voices_for_language("fr")
	if voices.is_empty():
		voices = DisplayServer.tts_get_voices_for_language("en")
	if voices.is_empty():
		return  # no system voice: the toast says it already
	DisplayServer.tts_stop()
	DisplayServer.tts_speak(text, voices[0])


func _spoken_waiting(w: Array) -> String:
	if w.is_empty():
		return "Personne ne t'attend."
	return ", ".join(w.map(func(x): return "%s %s" % [x["name"], "attend ton OK" if str(x["activity"]) == "approval" else "attend une réponse"])) + "."


func set_spoken(on: bool) -> void:
	spoken = on
	_save("spoken", on)
	_toast("Spoken status " + ("on: short spoken notices when an agent waits or finishes" if on else "off"))


# ------------------------------------------------------------------ cloud sandboxes (Loop 13)
func _sandboxes_view() -> Control:
	var scroll := ScrollContainer.new()
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	sbx_box = VBoxContainer.new()
	sbx_box.size_flags_horizontal = SIZE_EXPAND_FILL
	sbx_box.add_theme_constant_override("separation", 12)
	scroll.add_child(sbx_box)
	if sbx_last.is_empty():  # the first answer asks Fly.io: a moment. Something shows at once meanwhile
		sbx_box.add_child(SandboxWidgets.Loading.new("Asking Fly.io for your sandboxes…", 300.0))
	return scroll


var sbx_live: Array = []  # [Label, running_since] pairs ticking every second
var sbx_image_open := false # what the image holds is shown
var sbx_open := {}          # a sandbox -> its line is unfolded
var sbx_last := {}          # what the engine said last: a click that only changes what is shown draws from it
var sbx_loading := false
var sbx_reloads := 0        # how many times the page asked the engine (the measuring step reads it)
var sbx_again := false
var sbx_tunnels := {}     # a sandbox -> its connection as the engine last told it (state, ports, what listens, how it is doing)
var sbx_tunnel_boxes := {} # a sandbox -> the box of its « Tunnel and ports » on the page
var sbx_tunnel_names := {}
var sbx_tunnel_sigs := {}  # a sandbox -> what its block was built from (see _sbx_tunnel_sig)
var sbx_page_sig := ""     # what the page was built from: a reload that brings nothing new does not build it again
var sbx_seconds := 0
var sbx_tick: Timer


## The page asks the engine (which asks Fly.io: up to a few seconds), then draws what it got. A click that only
## changes what is shown (unfold a line, the image's contents) draws again from what was last got, at once: before,
## it waited for the engine and the page answered seconds after the click (owner, 2026-11-12).
func _load_sandboxes() -> void:
	if sbx_loading:
		sbx_again = true
		return
	sbx_loading = true
	sbx_reloads += 1
	var r := await engine.call_api("GET", "/sandboxes", null, true, 60.0)
	sbx_loading = false
	if not r.has("error"):
		sbx_last = r
	var sig := _sbx_page_sig(r)
	if sig != sbx_page_sig or not is_instance_valid(sbx_box) or sbx_box.get_child_count() == 0:
		_render_sandboxes(r)   # built again only when something it shows changed: a click is not swallowed by a rebuild
	if sbx_again:
		sbx_again = false
		_load_sandboxes()


## The page's content without what moves every second (running times, costs to the cent are rounded): what must
## be the same for the page to stay as it is.
func _sbx_page_sig(r: Dictionary) -> String:
	var rows: Array = (r.get("inventory", {}).get("sandboxes", []) as Array).map(func(x: Dictionary) -> Array:
		return [x.get("id"), x.get("state"), x.get("destroyed"), x.get("finished"), x.get("runs", []).size(), snappedf(float(x.get("cost_usd", 0)), 0.01)])
	return JSON.stringify([rows, r.get("sizes", {}).get("chosen", ""), r.get("job", {}), r.get("image_info", {}).get("ready", false),
		r.get("orphans", []).size(), r.get("token", false), snappedf(float(r.get("month_spend_usd", 0)), 0.01), sbx_open, sbx_image_open,
		(r.get("sandboxes", []) as Array).map(func(x: Dictionary) -> Array: return [x.get("id"), x.get("door"), x.get("sessions", [])]), online_form_open])


func _render_sandboxes(r: Dictionary) -> void:
	if sbx_box == null or not is_instance_valid(sbx_box):
		return
	sbx_page_sig = _sbx_page_sig(r)
	var scroller := sbx_box.get_parent() as ScrollContainer
	var kept := scroller.scroll_vertical if scroller else 0   # drawn again where one was, not back at the top
	if scroller:
		scroller.set_deferred("scroll_vertical", kept)
	for c in sbx_box.get_children():
		sbx_box.remove_child(c)  # out of the page now: what is made in the same breath keeps its own name
		c.queue_free()
	sbx_live.clear()
	if sbx_tick == null:
		sbx_tick = Timer.new()
		sbx_tick.wait_time = 1.0
		add_child(sbx_tick)
		sbx_tick.timeout.connect(_sbx_second)
		sbx_tick.start()
	var title := Label.new()
	title.text = "Cloud"
	title.add_theme_font_size_override("font_size", 18)
	title.add_theme_font_override("font", AmTheme.ui_font(650))
	sbx_box.add_child(title)
	if r.has("error"):
		sbx_box.add_child(_muted(str(r["error"])))
		return
	var head := _wrap("Fly.io · organisation %s · region %s · each machine has its own Fly app and one or more sessions, always listed on the left · it is private: one of its ports reaches the internet only when you bind it to its public URL, and you unbind it at any time · Agent Manager never destroys a machine on its own." % [
		r.get("org", "—") if str(r.get("org", "")) != "" else "—", r.get("region", "yyz")])
	head.add_theme_font_size_override("font_size", 12)
	sbx_box.add_child(head)
	if not (r.get("token", false) and r.get("flyctl", false)):
		var need := _wrap("First paste your Fly.io token in Keys (◐ → Keys…).")
		need.add_theme_color_override("font_color", AmTheme.col("WARN"))
		sbx_box.add_child(need)
	# A dashboard (owner, 2026-11-12: « une interface un peu plus dense »): the tiles across, then two columns; a
	# narrow window stacks them.
	var inv: Dictionary = r.get("inventory", {}).duplicate()
	if not inv.is_empty():   # Loop 48: every machine on one page, its public URL in its tile
		var public: Array = (r.get("sandboxes", []) as Array).filter(func(x: Dictionary) -> bool:
			return int(x.get("destroyed", 0)) == 0 and x.get("door") is Dictionary and bool(x["door"].get("exposed", false)))
		var ts: Array = SandboxView.tiles(inv)
		ts.insert(1, {"id": "public", "label": "Public URL", "value": str(public.size()), "level": "warn" if not public.is_empty() else "ok",
			"note": "none faces the internet" if public.is_empty() else ", ".join(public.map(func(x: Dictionary) -> String: return "%s → :%d" % [_machine_name(x), int(x["door"].get("port", 0))]))})
		var tiles = RepoWidgets.Tiles.new(ts)
		tiles.name = "SandboxTiles"
		sbx_box.add_child(tiles)
	var width := maxf(sbx_box.size.x, content.size.x - 30.0)
	var two := width >= 1300.0
	var cols: BoxContainer = HBoxContainer.new() if two else VBoxContainer.new()
	cols.name = "SandboxColumns"
	cols.add_theme_constant_override("separation", 14)
	sbx_box.add_child(cols)
	# On the left, what one does to make a sandbox, aligned: deploy (with its sizes), the costs, the image. On the
	# right the sandboxes, one per line like the repositories, the running ones first, the destroyed ones kept;
	# a line unfolds to everything about its sandbox (owner, 2026-11-12: « Même principe que les repos… que ça
	# scale bien »).
	var left := VBoxContainer.new()
	left.name = "SandboxLeft"
	left.add_theme_constant_override("separation", 10)
	left.size_flags_horizontal = SIZE_EXPAND_FILL
	cols.add_child(left)
	var right := VBoxContainer.new()
	right.name = "SandboxRight"
	right.add_theme_constant_override("separation", 6)
	right.size_flags_horizontal = SIZE_EXPAND_FILL
	right.size_flags_stretch_ratio = 1.4
	cols.add_child(right)
	left.add_child(_sbx_deploy_step(r))
	left.add_child(_sbx_costs(r))
	left.add_child(_sbx_image_step(r))
	var live := {}
	for x in r.get("sandboxes", []):
		live[str(x["id"])] = x
	var lines: Array = SandboxView.order(inv.get("sandboxes", []))
	var rh := HBoxContainer.new()
	rh.add_theme_constant_override("separation", 10)
	rh.add_child(_section_label("Machines (%d)" % lines.size()))
	var said := _muted("the destroyed ones stay · bars: the last %d days" % SandboxView.DAYS)
	said.add_theme_font_size_override("font_size", 11)
	said.size_flags_horizontal = SIZE_EXPAND_FILL
	rh.add_child(said)
	var finished: Array = (r.get("sandboxes", []) as Array).filter(func(x): return int(x["destroyed"]) == 0 and int(x["finished"]) == 1 and str(x.get("kind", "sandbox")) != "online")
	if not finished.is_empty():
		rh.add_child(_small("Destroy the finished ones (%d)…" % finished.size(), func() -> void:
			_confirm("Destroy %d finished sandbox(es): %s?\nTheir machines, files and keys are deleted for good." % [finished.size(), ", ".join(finished.map(func(x): return str(x["id"])))], func() -> void:
				for x in finished:
					await engine.call_api("POST", "/sandboxes/%s/destroy" % x["id"], {"confirmed": true}, true, 120.0)
				await refresh()
				await _load_sandboxes())))
	right.add_child(rh)
	if lines.is_empty():
		right.add_child(_muted("No machine was ever made from here. Make one on the left."))
	var now := float(inv.get("now", Time.get_unix_time_from_system()))
	for row in lines:
		right.add_child(_sbx_line(row, live.get(str(row["id"]), {}), r, now))
	_sbx_orphans(r)


## A running sandbox's « Tunnel and ports »: its lasting connection, how it is doing, the wires of what is brought to
## this computer with what passes in each, and one line per port with its buttons.
func _sbx_tunnel(sbid: String, name: String) -> Control:
	var box := VBoxContainer.new()
	box.name = "Tunnel_" + sbid
	box.add_theme_constant_override("separation", 6)
	sbx_tunnel_boxes[sbid] = box
	sbx_tunnel_names[sbid] = name
	_sbx_tunnel_fill(sbid)
	if not sbx_tunnels.has(sbid):
		_sbx_tunnel_ask(sbid)
	return box


func _sbx_tunnel_ask(sbid: String) -> void:
	var t := await engine.call_api("GET", "/sandboxes/%s/tunnel" % sbid, null, true, 30.0)
	if not t.has("error"):
		if (sbx_tunnels.get(sbid, {}) as Dictionary).has("pending"):
			t["pending"] = sbx_tunnels[sbid]["pending"]   # an action is under way: it keeps saying so
		sbx_tunnels[sbid] = t
		# Nothing but figures changed: the charts and the wires are given the new figures and drawn again where they
		# are. The buttons stay: rebuilding the block every three seconds swallowed a click that came meanwhile.
		var box: Control = sbx_tunnel_boxes.get(sbid)
		if is_instance_valid(box) and sbx_tunnel_sigs.get(sbid, "") == _sbx_tunnel_sig(t):
			var health: Node = box.find_child("Health_" + sbid, false, false)
			if health != null:
				health.h = t.get("health", {})
				health._fit()
				health.queue_redraw()
			var wire: Node = box.find_child("Wire_" + sbid, false, false)
			if wire != null:
				wire.rows = SandboxView.wire_rows(t)
			return
		_sbx_tunnel_fill(sbid)


## What decides whether the block must be built again: its state, its ports and their states, what listens, who
## carries the way back, an action under way. Figures (rates, memory, programs) are not in it.
func _sbx_tunnel_sig(t: Dictionary) -> String:
	return JSON.stringify([t.get("state"), t.get("pending", ""), t.get("brain_way", ""), t.get("why", ""), int(t.get("tries", 0)),
		(t.get("ports", []) as Array).map(func(p: Dictionary) -> Array: return [p.get("kind"), p.get("remote_port"), p.get("port"), p.get("state")]),
		(t.get("listening", []) as Array).map(func(l: Dictionary) -> Array: return [l.get("port"), l.get("program"), l.get("open")])])


func _sbx_tunnel_do(sbid: String, path: String, body := {}, said := "") -> void:
	var t: Dictionary = sbx_tunnels.get(sbid, {})
	t["pending"] = {"tunnel/connect": "connecting…", "tunnel/disconnect": "disconnecting…"}.get(path, "working…")
	sbx_tunnels[sbid] = t
	_sbx_tunnel_fill(sbid)   # the click shows at once; the engine answers after
	var res := await engine.call_api("POST", "/sandboxes/%s/%s" % [sbid, path], body, true, 120.0)
	(sbx_tunnels.get(sbid, {}) as Dictionary).erase("pending")
	if res.has("error"):
		_toast(str(res["error"]))
	elif said != "":
		_toast(said)
	await _sbx_tunnel_ask(sbid)


func _sbx_tunnel_fill(sbid: String) -> void:
	var box: VBoxContainer = sbx_tunnel_boxes.get(sbid)
	if box == null or not is_instance_valid(box):
		return
	for c in box.get_children():
		box.remove_child(c)
		c.queue_free()
	var t: Dictionary = sbx_tunnels.get(sbid, {})
	sbx_tunnel_sigs[sbid] = _sbx_tunnel_sig(t)
	var link: Dictionary = SandboxView.link_of(t)
	if t.has("pending"):
		link = {"text": "⏳ " + str(t["pending"]), "level": "warn"}
	var head := HBoxContainer.new()
	head.add_theme_constant_override("separation", 10)
	box.add_child(head)
	var title := Label.new()
	title.text = "Tunnel and ports"
	title.add_theme_font_override("font", AmTheme.ui_font(650))
	title.add_theme_font_size_override("font_size", 13)
	head.add_child(title)
	var said := _muted(str(link["text"]))
	said.add_theme_font_size_override("font_size", 12)
	said.size_flags_horizontal = SIZE_EXPAND_FILL
	if link["level"] == "ok":
		said.add_theme_color_override("font_color", AmTheme.col("MINT"))
	elif link["level"] == "bad":
		said.add_theme_color_override("font_color", AmTheme.col("ERROR"))
	elif link["level"] == "warn":  # it fell and comes back by itself: said with why and when
		said.add_theme_color_override("font_color", AmTheme.col("WARN"))
	head.add_child(said)
	if str(t.get("state", "closed")) == "open":
		head.add_child(_small("Disconnect", _sbx_tunnel_do.bind(sbid, "tunnel/disconnect", {}, "Disconnected: what was brought here is closed"), "Closes the connection and every port it brought here. The sandbox and its terminal are not touched."))
	else:
		head.add_child(_small("Connect", _sbx_tunnel_do.bind(sbid, "tunnel/connect", {}, ""), "Opens one lasting SSH connection to this sandbox, apart from its terminal. It never starts a paused sandbox."))
		return
	var figures: Array = SandboxView.health_words(t.get("health", {}))
	if not figures.is_empty():
		var row := HBoxContainer.new()
		row.add_theme_constant_override("separation", 18)
		box.add_child(row)
		for f in figures:
			if str(f[0]) in ["Memory", "Load"]:
				continue  # drawn in the charts below
			var l := _muted("%s  %s" % [f[0], f[1]])
			l.add_theme_font_size_override("font_size", 12)
			if f[2]:
				l.text = "! " + l.text
				l.add_theme_color_override("font_color", AmTheme.col("WARN"))
			row.add_child(l)
		var health = SandboxWidgets.Health.new(t.get("health", {}))
		health.name = "Health_" + sbid
		box.add_child(health)
	var brain := _muted(SandboxView.brain_words(t))
	brain.add_theme_font_size_override("font_size", 12)
	if brain.text != "":
		box.add_child(brain)
	var rows: Array = SandboxView.port_rows(t)
	var wires: Array = SandboxView.wire_rows(t)
	if not wires.is_empty():
		var wire = SandboxWidgets.Wire.new(wires, str(sbx_tunnel_names.get(sbid, sbid)))
		wire.name = "Wire_" + sbid
		box.add_child(wire)
	if rows.is_empty():
		box.add_child(_muted("Nothing listens in this sandbox yet. Start a web server or a dashboard there: it shows here within a few seconds."))
	for x in rows:
		var port := int(x["port"])
		var line := HBoxContainer.new()
		line.add_theme_constant_override("separation", 6)
		box.add_child(line)
		var words := _muted(SandboxView.port_words(x))
		words.add_theme_font_size_override("font_size", 12)
		words.size_flags_horizontal = SIZE_EXPAND_FILL
		if x["open"]:
			words.add_theme_color_override("font_color", AmTheme.col("WARN") if SandboxView.port_warns(x) else AmTheme.col("TEXT"))
		line.add_child(words)
		_sbx_bind_button(line, sbid, port)
		if not x["open"]:
			line.add_child(_small("Bring it to my localhost", _sbx_tunnel_do.bind(sbid, "ports/%d/open" % port, {"label": str(x["program"])}, ""), "Opens it on 127.0.0.1 of this computer, on the same number when nothing holds it there (in WSL or in Windows); else on the next free one, and the line says so. Nothing is made public."))
			continue
		var address := str(x["address"])
		line.add_child(_small("Open in the browser", func() -> void: OS.shell_open(address), address))
		line.add_child(_small("Copy the address", func() -> void:
			DisplayServer.clipboard_set(address)
			_toast("Copied: " + address)))
		if str(x["state"]) == "paused":
			line.add_child(_small("Resume", _sbx_tunnel_do.bind(sbid, "ports/%d/resume" % port, {}, "")))
		else:
			line.add_child(_small("Pause", _sbx_tunnel_do.bind(sbid, "ports/%d/pause" % port, {}, ""), "It keeps its port but carries nothing until you resume it"))
		line.add_child(_small("Close", _sbx_tunnel_do.bind(sbid, "ports/%d/close" % port, {}, "")))
	# the proxy, and the rules that let the sandbox reach a port of this computer: each its line, each closed by hand
	var extras: Array = SandboxView.extra_rows(t)
	for e in extras:
		var eline := HBoxContainer.new()
		eline.add_theme_constant_override("separation", 6)
		box.add_child(eline)
		var ewords := _wrap(str(e["words"]))
		ewords.add_theme_font_size_override("font_size", 12)
		ewords.add_theme_color_override("font_color", AmTheme.col("TEXT"))
		ewords.size_flags_horizontal = SIZE_EXPAND_FILL
		eline.add_child(ewords)
		if e["kind"] == "socks":
			var proxy := str(e["address"])
			eline.add_child(_small("Copy the address", func() -> void:
				DisplayServer.clipboard_set(proxy)
				_toast("Copied: " + proxy)))
			eline.add_child(_small("Close", _sbx_tunnel_do.bind(sbid, "socks/close", {}, "")))
		else:
			eline.add_child(_small("Close", _sbx_tunnel_do.bind(sbid, "back/%d/close" % int(e["port"]), {}, "The sandbox no longer reaches that port")))
	var more := HBoxContainer.new()
	more.add_theme_constant_override("separation", 6)
	box.add_child(more)
	if not extras.any(func(e: Dictionary) -> bool: return e["kind"] == "socks"):
		more.add_child(_small("Open a SOCKS proxy", _sbx_tunnel_do.bind(sbid, "socks/open", {}, ""), "One address on this computer (127.0.0.1) through which a program set on it reaches everything inside the sandbox. Nothing is made public."))
	more.add_child(_small("Let the sandbox reach a port of this computer…", func() -> void:
		_ask("A rule: which port of this computer may this sandbox reach? (it stays until you close it)", "", func(text: String) -> void:
			if not text.strip_edges().is_valid_int():
				_toast("A port is a number, like 5432")
				return
			_sbx_tunnel_do(sbid, "back/%d/open" % int(text.strip_edges()), {}, "")), "Without a rule, a sandbox reaches nothing of this computer but its way back to the Second Brain."))


## Loop 48: on a port's line, « Bind to a public URL » beside « Bring it to my localhost » (a machine with a door), or
## the public URL when it is this port that is bound, with Unbind.
func _sbx_bind_button(line: HBoxContainer, sbid: String, port: int) -> void:
	var sb: Dictionary = {}
	for x in sbx_last.get("sandboxes", []):
		if str(x.get("id", "")) == sbid:
			sb = x
	var on: Dictionary = sb.get("door") if sb.get("door") is Dictionary else {}
	if on.is_empty() or port in [8443, 2222, 8765, 22]:
		return
	if bool(on.get("exposed", false)) and int(on.get("port", 0)) == port:
		var url := str(on.get("url", ""))
		var pub := _small("PUBLIC ↗", func() -> void: OS.shell_open(url), url)
		pub.add_theme_color_override("font_color", AmTheme.col("WARN"))
		line.add_child(pub)
		line.add_child(_small("Unbind", _cloud_unbind.bind(sbid), "Gives its public addresses back: nothing of it is reachable from the internet"))
	elif str(on.get("door", "")) == "relay" or int(on.get("port", 0)) == port:
		line.add_child(_small("Bind to a public URL", _cloud_bind.bind(sb, port), "https://%s.fly.dev would reach this port, on your confirmation. One port per machine." % str(sb.get("app", ""))))


## One sandbox's line: its state's sign, its name, its size, its life as a bar, how long it ran, its cost, an arrow.
## Unfolded (click its name or the arrow): its card, with its tunnel and ports, or for a destroyed one what is kept.
func _sbx_line(row: Dictionary, sb: Dictionary, r: Dictionary, now: float) -> Control:
	var sbid := str(row["id"])
	var st: Dictionary = SandboxView.state_of(row)
	var lv := str(st["level"])
	var open: bool = sbx_open.get(sbid, false)
	var box := VBoxContainer.new()
	box.name = "Sandbox_" + sbid
	box.add_theme_constant_override("separation", 0)
	var panel := PanelContainer.new()
	var edge: Color = {"ok": AmTheme.col("MINT"), "warn": AmTheme.col("WARN"), "bad": AmTheme.col("ERROR")}.get(lv, AmTheme.col("BORDER"))
	panel.add_theme_stylebox_override("panel", AmTheme.box(AmTheme.col("PANEL"), 8, Color(edge, 0.55) if lv != "off" else AmTheme.col("BORDER"), 1, 6))
	box.add_child(panel)
	var inner := VBoxContainer.new()
	inner.add_theme_constant_override("separation", 8)
	panel.add_child(inner)
	var line := HBoxContainer.new()
	line.add_theme_constant_override("separation", 8)
	line.tooltip_text = SandboxView.tip(row, now, int(Time.get_time_zone_from_system().get("bias", 0)))
	inner.add_child(line)
	var mark := Label.new()
	mark.text = {"ok": "●", "warn": "◌", "bad": "✗", "off": "⊖"}.get(lv, "●")
	mark.custom_minimum_size.x = 18.0
	mark.add_theme_color_override("font_color", edge if lv != "off" else AmTheme.col("FAINT"))
	line.add_child(mark)
	var toggle := func() -> void:
		sbx_open[sbid] = not open
		_render_sandboxes(sbx_last)
	var name := Button.new()
	name.text = SandboxView.name_of(row)
	name.flat = true
	name.alignment = HORIZONTAL_ALIGNMENT_LEFT
	name.clip_text = true
	name.custom_minimum_size.x = 150.0
	name.add_theme_font_override("font", AmTheme.ui_font(400 if lv == "off" else 650))
	name.pressed.connect(toggle)
	line.add_child(name)
	# Loop 48: whether a port of it reaches the internet, at a glance: its gate, lit when bound to its public URL
	var door: Dictionary = sb.get("door") if sb.get("door") is Dictionary else {}
	var pub := bool(door.get("exposed", false)) and int(sb.get("destroyed", 0)) == 0
	var gate = OnlineWidgets.Gate.new(pub, str(sb.get("state", "")) == "started")
	gate.custom_minimum_size = Vector2(40, 22)
	if door.is_empty():
		gate.tooltip_text = "Made before machines had a door: private for good"
	line.add_child(gate)
	var badge := Label.new()
	badge.text = ("PUBLIC → :%d" % int(door.get("port", 0))) if pub else ""
	badge.custom_minimum_size.x = 96.0
	badge.add_theme_color_override("font_color", AmTheme.col("WARN"))
	badge.add_theme_font_size_override("font_size", 11)
	badge.add_theme_font_override("font", AmTheme.ui_font(650))
	if pub:
		badge.tooltip_text = str(door.get("url", ""))
	line.add_child(badge)
	var state := _muted(str(st["text"]))
	state.add_theme_font_size_override("font_size", 12)
	state.custom_minimum_size.x = 84.0
	if lv != "off":
		state.add_theme_color_override("font_color", edge)
	line.add_child(state)
	var size := _muted(SandboxView.size_words(str(row.get("size", ""))))
	size.add_theme_font_size_override("font_size", 11)
	size.custom_minimum_size.x = 150.0
	line.add_child(size)
	var bar = SandboxWidgets.LifeBar.new(row, now, 120.0)
	bar.size_flags_horizontal = SIZE_EXPAND_FILL
	line.add_child(bar)
	var ran := _muted("–" if int(row.get("run_seconds", 0)) <= 0 else HostView.span(float(row["run_seconds"])))
	ran.add_theme_font_size_override("font_size", 12)
	ran.custom_minimum_size.x = 64.0
	ran.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
	line.add_child(ran)
	var cost := _muted(SandboxView.money(float(row.get("cost_usd", 0.0))))
	cost.add_theme_font_size_override("font_size", 12)
	cost.custom_minimum_size.x = 56.0
	cost.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
	line.add_child(cost)
	var arrow := _small("▾" if open else "▸", toggle, "Everything about this sandbox: its state, its actions, its tunnel and ports")
	arrow.custom_minimum_size.x = 30.0
	line.add_child(arrow)
	if open:
		if not sb.is_empty() and int(sb.get("destroyed", 0)) == 0:
			inner.add_child(_online_card(sb, r) if sb.get("door") is Dictionary else _sandbox_card(sb, r))
		else:
			var gone := _wrap(SandboxView.tip(row, now, int(Time.get_time_zone_from_system().get("bias", 0))).replace("\n", "  ·  "))
			gone.add_theme_font_size_override("font_size", 12)
			inner.add_child(gone)
	return box


func _sbx_second() -> void:
	sbx_seconds += 1
	# the page is asked again every thirty seconds while it is shown, by this one clock. Before, every drawing of the
	# page started a timer of its own that asked again, so each click added a loop: eight clicks, ten reloads in
	# thirty seconds (measured), each one rebuilding the page.
	if view == "sandboxes" and is_instance_valid(sbx_box) and sbx_seconds % 30 == 0:
		_load_sandboxes()
	if view in ["sandboxes", "online"] and sbx_seconds % 3 == 0:  # what passes and what listens, asked again while one looks (the engine answers from what it last read)
		for sbid in sbx_tunnel_boxes.keys():
			if is_instance_valid(sbx_tunnel_boxes[sbid]) and str(sbx_tunnels.get(sbid, {}).get("state", "closed")) in ["open", "lost"]:
				_sbx_tunnel_ask(sbid)
	if view not in ["sandboxes", "online"]:
		return
	for pair in sbx_live:
		var l = pair[0]  # not typed: a label freed when the cards were rebuilt cannot be put in a typed variable (it raised an error every second)
		if is_instance_valid(l):
			(l as Label).text = "on for " + _span(Time.get_unix_time_from_system() - float(pair[1]))


static func _span(sec: float) -> String:
	var s := int(maxf(0.0, sec))
	if s < 60:
		return "%ds" % s
	if s >= 86400:
		return "%dd %02dh" % [s / 86400, (s % 86400) / 3600]
	if s >= 3600:
		return "%dh %02dm" % [s / 3600, (s % 3600) / 60]
	return "%dm %02ds" % [s / 60, s % 60]


func _section_label(t: String) -> Label:
	var l := Label.new()
	l.text = t
	l.add_theme_font_size_override("font_size", 15)
	l.add_theme_font_override("font", AmTheme.ui_font(650))
	return l


func _step_panel(step: String, title: String, done: bool) -> Array:
	var card := PanelContainer.new()
	card.add_theme_stylebox_override("panel", AmTheme.box(AmTheme.col("PANEL"), 10, AmTheme.col("MINT") if done else AmTheme.col("BORDER"), 1, 14))
	var v := VBoxContainer.new()
	v.add_theme_constant_override("separation", 8)
	card.add_child(v)
	var h := HBoxContainer.new()
	h.add_theme_constant_override("separation", 10)
	var num := Label.new()
	num.text = "✓" if done else step
	num.add_theme_color_override("font_color", AmTheme.col("MINT") if done else AmTheme.col("FAINT"))
	num.add_theme_font_override("font", AmTheme.ui_font(650))
	h.add_child(num)
	var t := Label.new()
	t.text = title
	t.add_theme_font_override("font", AmTheme.ui_font(650))
	t.add_theme_font_size_override("font_size", 15)
	h.add_child(t)
	v.add_child(h)
	return [card, v, h]


func _sbx_image_step(r: Dictionary) -> Control:
	var info: Dictionary = r.get("image_info", {})
	var ready := bool(info.get("ready", false))
	var job: Dictionary = r.get("job", {})
	var parts := _step_panel("1", "The image" if ready else "The image: what each sandbox starts from", ready)
	var v: VBoxContainer = parts[1]
	var h: HBoxContainer = parts[2]
	var st := _muted(("ready · built " + _date(float(info.get("built", 0)))) if ready and float(info.get("built", 0)) > 0 else ("ready" if ready else "not deployed yet"))
	st.size_flags_horizontal = SIZE_EXPAND_FILL
	h.add_child(st)
	if ready:  # once it is ready, the image is one line: what it holds is one click away
		h.add_child(_small("Contents ▾" if sbx_image_open else "Contents ▸", func() -> void:
			sbx_image_open = not sbx_image_open
			_render_sandboxes(sbx_last)))
	var grid := GridContainer.new()
	grid.visible = sbx_image_open or not ready
	grid.columns = 2
	grid.add_theme_constant_override("h_separation", 18)
	grid.add_theme_constant_override("v_separation", 4)
	for c in info.get("contents", []):
		var k := Label.new()
		k.text = "• " + str(c[0])
		k.add_theme_font_size_override("font_size", 13)
		grid.add_child(k)
		var d := _muted(str(c[1]))
		d.add_theme_font_size_override("font_size", 13)
		grid.add_child(d)
	v.add_child(grid)
	if ready and not sbx_image_open:
		var keep := _small("Rebuild", func() -> void:
			_toast("Fly builds the image (about 2 minutes)…")
			await engine.call_api("POST", "/sandboxes/prepare", {})
			await _load_sandboxes())
		keep.disabled = not (r.get("token", false) and r.get("flyctl", false)) or str(job.get("state", "")) == "preparing"
		keep.tooltip_text = "Builds the image again, with the newest Claude Code and Codex (about 2 minutes)"
		h.add_child(keep)
		return parts[0]
	v.add_child(_muted("We provide it: %s, built by Fly in your organisation's private registry (about 2 minutes, once)." % str(info.get("recipe", "sandbox/Dockerfile"))))
	if str(job.get("state", "")) == "preparing":
		v.add_child(_muted("⏳ " + str(job.get("message", "building…"))))
	elif str(job.get("state", "")) == "error":
		var er := _wrap("The build failed: " + str(job.get("message", "")))
		er.add_theme_color_override("font_color", AmTheme.col("ERROR"))
		v.add_child(er)
	if str(job.get("state", "")) != "preparing":
		var btn := _small("Rebuild (newer Claude Code and Codex)" if ready else "Use this image → Deploy it", func() -> void:
			_toast("Fly builds the image (about 2 minutes)…")
			await engine.call_api("POST", "/sandboxes/prepare", {})
			await _load_sandboxes())
		btn.disabled = not (r.get("token", false) and r.get("flyctl", false))
		btn.size_flags_horizontal = SIZE_SHRINK_BEGIN
		v.add_child(btn)
	return parts[0]


func _sbx_deploy_step(r: Dictionary) -> Control:
	var e: Dictionary = r.get("estimate", {})
	var ready := bool(r.get("ready", false))
	var parts := _step_panel("2", "Make a machine", false)
	var v: VBoxContainer = parts[1]
	var est := _wrap("Estimated, before you deploy (%s, %s): ≈ %s an hour while it runs · ≈ %s a day if left on · ≈ %s a month paused (its disk only)." % [
		str(e.get("size", "")), str(e.get("source", "")), CostChart.money(float(e.get("per_hour", 0))), CostChart.money(float(e.get("per_day_on", 0))), CostChart.money(float(e.get("paused_per_month", 0)))])
	v.add_child(est)
	# the size the next sandboxes get: one card per size, with its price (Fly.io's page, dated); a click chooses
	var sizes: Dictionary = r.get("sizes", {})
	if not (sizes.get("sizes", []) as Array).is_empty():
		var pick = SandboxWidgets.Sizes.new(sizes)
		pick.name = "SandboxSizes"
		pick.picked.connect(func(id: String) -> void:
			pick.chosen = id   # at once on the card; the engine is told aside
			pick.queue_redraw()
			var res := await engine.call_api("POST", "/sandboxes/size", {"size": id})
			_toast(str(res["error"]) if res.has("error") else "The next sandboxes get %s" % id)
			if not res.has("error") and sbx_last.has("sizes"):
				sbx_last["sizes"] = res
			_load_sandboxes())
		v.add_child(pick)
		var note := _muted("Prices: %s, while the machine runs, billed by the second; paused, only its disk (≈ %s a month). Region %s.%s A sandbox that runs keeps its size." % [
			str(sizes.get("source", "")), CostChart.money(float(sizes.get("paused_per_month", 0))), str(sizes.get("region", "")),
			(" " + str(sizes.get("region_note", ""))) if str(sizes.get("region_note", "")) != "" else ""])
		note.add_theme_font_size_override("font_size", 11)
		note.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		v.add_child(note)
	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 8)
	var a := _small("☁ A machine + a shell", func() -> void: _open_new("sandbox", "shell"))
	var b := _small("☁ A machine + an agentic coding session", func() -> void: _open_new("sandbox", "claude"))
	for x in [a, b]:
		x.disabled = not ready
		x.tooltip_text = "" if ready else "Deploy the image first (step 1)"
		row.add_child(x)
	v.add_child(row)
	# Loop 48: a machine with a name, a volume, a repository, secrets, an expert (the Online form before)
	var more := _small("− Close the form" if online_form_open else "+ A machine with a name, a volume, a repository…", func() -> void:
		online_form_open = not online_form_open
		_render_sandboxes(sbx_last))
	more.name = "CloudNew"
	more.disabled = not ready
	v.add_child(more)
	if online_form_open and ready:
		v.add_child(_online_new())
	v.add_child(_wrap("Each machine belongs to the session that made it: it is on the left with ☁, and goes away only when you destroy it. More sessions can open on the same machine from its card. It is private: bind one of its ports to its public URL from its card when you want the internet to reach it."))
	return parts[0]


func _sbx_costs(r: Dictionary) -> Control:
	var costs: Dictionary = r.get("costs", {})
	var b: Dictionary = r.get("budget", {})
	var limit := float(b.get("monthly_usd", 0))
	var parts := _step_panel("3", "Costs", false)
	var v: VBoxContainer = parts[1]
	(parts[2] as HBoxContainer).get_child(0).text = "$"
	var nums := HBoxContainer.new()
	nums.add_theme_constant_override("separation", 28)
	var month := float(costs.get("month", 0))
	for kv in [["Today", float(costs.get("today", 0))], ["This month", month], ["Budget", limit]]:
		var col := VBoxContainer.new()
		var big := Label.new()
		big.text = CostChart.money(kv[1]) if not (kv[0] == "Budget" and limit <= 0) else "none"
		big.add_theme_font_size_override("font_size", 22)
		big.add_theme_font_override("font", AmTheme.ui_font(650))
		if kv[0] == "This month" and limit > 0:
			big.add_theme_color_override("font_color", AmTheme.col("ERROR") if month >= limit else (AmTheme.col("WARN") if month >= 0.8 * limit else AmTheme.col("TEXT")))
		col.add_child(big)
		col.add_child(_muted(kv[0] + ((" · %d %%" % int(100 * month / limit)) if kv[0] == "This month" and limit > 0 else "")))
		nums.add_child(col)
	v.add_child(nums)
	var chart := CostChart.new()
	chart.set_data(costs, limit)
	v.add_child(chart)
	var key := _muted("Bars: cost per day · line: this month's running total%s. %s." % [(" · dashed: your budget" if month >= 0.25 * limit else " · your budget is far above, so it is not drawn") if limit > 0 else "", str(costs.get("measured_note", ""))])
	key.add_theme_font_size_override("font_size", 12)
	key.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	v.add_child(key)
	v.add_child(_budget_panel(r))
	return parts[0]


func _sbx_orphans(r: Dictionary) -> void:
	var orph: Array = r.get("orphans", [])
	if orph.is_empty():
		return
	sbx_box.add_child(_section_label("Not known by this Agent Manager (never touched unless you destroy them)"))
	for o in orph:
		var orow := HBoxContainer.new()
		orow.add_theme_constant_override("separation", 10)
		var ol := _muted("• app %s %s %s" % [o["app"], ("machine " + str(o["machine"])) if str(o["machine"]) != "" else "", ("(" + str(o["name"]) + ", " + str(o["state"]) + ")")])
		ol.add_theme_font_size_override("font_size", 12)
		orow.add_child(ol)
		var oapp := str(o["app"])
		var omac := str(o["machine"])
		orow.add_child(_small("Destroy…", func() -> void:
			var what := "the machine %s of %s" % [omac, oapp]
			if omac == "":
				var c := await engine.call_api("GET", "/sandboxes/orphans/" + oapp, null, true, 60.0)
				if c.has("error"):
					_toast(str(c["error"]))
					return
				var ms: Array = c.get("machines", [])
				what = "the whole app %s and its %d machine(s)%s" % [oapp, ms.size(), (":\n" + "\n".join(ms.map(func(m): return "• %s %s (%s)" % [m["id"], m["name"], m["state"]]))) if not ms.is_empty() else ""]
			_confirm("Destroy %s?\nNot known by this Agent Manager: its files are deleted for good, nothing is checked for unpushed work." % what, func() -> void:
				_toast("Destroying…")
				var res := await engine.call_api("POST", "/sandboxes/orphans/destroy", {"app": oapp, "machine": omac, "confirmed": true}, true, 300.0)
				_toast(str(res["error"]) if res.has("error") else "Destroyed")
				await _load_sandboxes())))
		sbx_box.add_child(orow)


func _budget_panel(r: Dictionary) -> Control:
	# a monthly budget (warning at 80 %, no new sandbox at 100 %), optional caps that only pause, "Stop everything"
	var b: Dictionary = r.get("budget", {})
	var box := VBoxContainer.new()
	box.add_theme_constant_override("separation", 6)
	var row := HFlowContainer.new()  # it wraps in a narrow column
	row.add_theme_constant_override("separation", 8)
	row.add_child(_muted("Monthly budget $"))
	var amt := SpinBox.new()
	amt.max_value = 10000
	amt.step = 1
	amt.value = float(b.get("monthly_usd", 0))
	amt.tooltip_text = "0 = no budget. At 80 % a warning, at 100 % no new sandbox this month"
	row.add_child(amt)
	row.add_child(_muted("Pause a sandbox idle for"))
	var idle := SpinBox.new()
	idle.max_value = 1440
	idle.step = 5
	idle.value = int(b.get("stop_idle_minutes", 0))
	idle.suffix = "min"
	idle.tooltip_text = "0 = never (pause only, never destroy)"
	row.add_child(idle)
	var over := CheckBox.new()
	over.text = "Pause everything at the budget"
	over.button_pressed = bool(b.get("stop_over_budget", false))
	row.add_child(over)
	row.add_child(_small("Save", func() -> void:
		var res := await engine.call_api("POST", "/sandboxes/budget", {"monthly_usd": amt.value, "stop_idle_minutes": int(idle.value), "stop_over_budget": over.button_pressed})
		_toast(str(res["error"]) if res.has("error") else "Budget saved")
		await _load_sandboxes()))
	box.add_child(row)
	var running: Array = (r.get("sandboxes", []) as Array).filter(func(x): return str(x["state"]) == "started")
	if not running.is_empty():
		var stop := _small("Stop everything (%d running)" % running.size(), func() -> void:
			_confirm("Pause the %d running sandbox(es)? Nothing is destroyed: start them again anytime." % running.size(), func() -> void:
				_toast("Pausing every sandbox…")
				await engine.call_api("POST", "/sandboxes/stop-all", {}, true, 300.0)
				await _load_sandboxes()))
		stop.size_flags_horizontal = SIZE_SHRINK_BEGIN
		box.add_child(stop)
	return box


func _chip(text: String, state) -> Label:
	# state: true (good), false (bad), "warn" (on purpose, e.g. paused), null (not known / not used)
	var l := Label.new()
	l.text = ("● " if state != null else "○ ") + text
	l.add_theme_font_size_override("font_size", 12)
	var c := AmTheme.col("FAINT")
	if state is bool:
		c = AmTheme.col("MINT") if state else AmTheme.col("ERROR")
	elif state is String and state == "warn":
		c = AmTheme.col("WARN")
	l.add_theme_color_override("font_color", c)
	return l


func _sandbox_card(sb: Dictionary, r: Dictionary) -> Control:
	var sbid := str(sb["id"])
	var st := str(sb["state"])
	var col: Color = {"started": AmTheme.col("MINT"), "stopped": AmTheme.col("WARN")}.get(st, AmTheme.col("ERROR"))
	var card := PanelContainer.new()
	card.add_theme_stylebox_override("panel", AmTheme.box(AmTheme.col("PANEL"), 10, Color(col, 0.6), 1, 14))
	var v := VBoxContainer.new()
	v.add_theme_constant_override("separation", 7)
	card.add_child(v)
	var top := HBoxContainer.new()
	top.add_theme_constant_override("separation", 12)
	v.add_child(top)
	var sess := _session(str(sb["session_id"]))
	var n := Label.new()
	n.text = ("⬡ " if str(sb.get("kind", "")) == "online" else "☁ ") + str(sess.get("name", "session " + str(sb["session_id"])))
	n.add_theme_font_size_override("font_size", 16)
	n.add_theme_font_override("font", AmTheme.ui_font(650))
	top.add_child(n)
	var chip := Label.new()
	chip.text = {"started": "● running", "stopped": "● paused"}.get(st, "● " + st) + ("  · finished, ready to destroy" if int(sb["finished"]) == 1 else "")
	chip.add_theme_color_override("font_color", col)
	chip.add_theme_font_size_override("font_size", 12)
	top.add_child(chip)
	var live := Label.new()
	live.add_theme_font_override("font", AmTheme.ui_font(650))
	live.add_theme_font_size_override("font_size", 13)
	live.size_flags_horizontal = SIZE_EXPAND_FILL
	live.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
	if sb.get("running_since") != null:
		live.text = "on for " + _span(Time.get_unix_time_from_system() - float(sb["running_since"]))
		sbx_live.append([live, float(sb["running_since"])])
	else:
		live.text = "paused" if st == "stopped" else ""
	top.add_child(live)
	# health: what the monitor saw last (about once a minute while the terminal is open)
	var hl: Dictionary = sb.get("health") if sb.get("health") is Dictionary else {}
	var chips := HBoxContainer.new()
	chips.add_theme_constant_override("separation", 16)
	chips.add_child(_chip("machine " + {"started": "running", "stopped": "paused"}.get(st, st), true if st == "started" else ("warn" if st == "stopped" else false)))
	chips.add_child(_chip("terminal " + ("open" if hl.get("terminal", false) else "closed"), hl.get("terminal") if not hl.is_empty() else null))
	var tun := str(hl.get("tunnel", ""))
	chips.add_child(_chip("SSH tunnel " + (tun if tun != "" else "not checked") + (("  %d ms" % int(hl["latency_ms"])) if hl.get("latency_ms") != null else ""), (tun == "up") if tun != "" else null))
	var uses_brain := bool(sess.get("brain", false))
	chips.add_child(_chip("MCP Second Brain " + ("ready" if hl.get("mcp") == true else ("not ready" if hl.get("mcp") == false else ("not used" if not uses_brain else "not checked"))), hl.get("mcp") if uses_brain else null))
	if hl.has("checked"):
		chips.add_child(_muted("checked " + _span(Time.get_unix_time_from_system() - float(hl["checked"])) + " ago"))
	v.add_child(chips)
	# what is happening inside
	var what := HBoxContainer.new()
	what.add_theme_constant_override("separation", 18)
	var repo_name := str(sess.get("repo_name", ""))
	what.add_child(_muted("⎇ " + (repo_name + " · " if repo_name != "" else "") + (str(hl.get("branch", "")) if str(hl.get("branch", "")) != "" else "am/" + sbid)))
	if hl.get("dirty") != null:
		what.add_child(_muted("%d file(s) not committed · %d commit(s) not pushed" % [int(hl["dirty"]), int(hl["unpushed"])]))
	what.add_child(_muted(str(sess.get("tool_label", sess.get("tool", ""))) + " · " + str(sess.get("activity", sess.get("state", "")))))
	v.add_child(what)
	var money := _muted("cost today %s · this month %s · since it was made %s · %s %s · machine %s" % [
		CostChart.money(float(sb.get("cost_today", 0))), CostChart.money(float(sb.get("cost_month", 0))), CostChart.money(float(sb.get("cost_usd", 0))),
		str(sb["region"]), str(sb["size"]), str(sb["machine"])])
	money.add_theme_font_size_override("font_size", 12)
	money.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	v.add_child(money)
	if int(sb.get("destroyed", 0)) == 0:
		v.add_child(_sbx_sessions(sb, st))
	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 6)
	v.add_child(row)
	row.add_child(_small("Open", func() -> void: select(str(sb["session_id"]))))
	row.add_child(_small("Check now", func() -> void:
		_toast("Checking the sandbox…")
		await engine.call_api("GET", "/sandboxes/%s/connection" % sbid, null, true, 90.0)
		await _load_sandboxes()))
	if st == "stopped":
		row.add_child(_small("Start", func() -> void:
			await engine.call_api("POST", "/sandboxes/%s/start" % sbid, {}, true, 120.0)
			await _load_sandboxes()))
	elif st == "started":
		row.add_child(_small("Stop (pause)", func() -> void:
			await engine.call_api("POST", "/sandboxes/%s/stop" % sbid, {}, true, 120.0)
			await _load_sandboxes(), "Only its disk is billed while paused; it is persistent: its disk is kept." if int(sb.get("persist", 0)) == 1 else ("Only its disk is billed while paused. Seen on Fly.io (2026-11-14): when it starts again its disk is the image's again; only a volume (/data) is kept. Commit and push first." if int(sb.get("volume_gb", 0)) == 0 else "Only its disk and volume are billed while paused. /data is kept; the rest of its disk starts again from the image.")))
	row.add_child(_small("Not finished" if int(sb["finished"]) == 1 else "Mark finished", func() -> void:
		await engine.call_api("POST", "/sandboxes/%s/finish" % sbid, {"finished": int(sb["finished"]) == 0})
		await _load_sandboxes()))
	row.add_child(_small("Destroy…", func() -> void:
		_toast("Checking for work not pushed…")
		var u := await engine.call_api("GET", "/sandboxes/%s/unpushed" % sbid, null, true, 120.0)
		var rep := str(u.get("report", u.get("error", "")))
		var warn := "Nothing unsaved found." if u.get("clean", false) else ("Work that would be LOST:\n" + rep.left(900) if u.get("checked", false) else "Could not check the sandbox (%s): its work may be lost." % rep.left(200))
		_confirm("Destroy the sandbox of « %s »? Its machine, files and key are deleted for good.\n\n%s" % [sess.get("name", sbid), warn], func() -> void:
			var d := await engine.call_api("POST", "/sandboxes/%s/destroy" % sbid, {"confirmed": true}, true, 120.0)
			_toast(str(d.get("error", "Sandbox destroyed")))
			await refresh()
			await _load_sandboxes())))
	if st == "started":  # Loop 38: its ports, brought to this computer on a click, with what passes
		v.add_child(_sbx_tunnel(sbid, str(sess.get("name", "sandbox " + sbid))))
	return card


# ------------------------------------------------------------------ Experts (Loop 44)
var exp_box: VBoxContainer
var exp_last := {}
var exp_repos: Array = []
var exp_secrets: Array = []
var exp_mcps: Array = []        # Loop 49c: the names of the owner's MCP servers (⌁ MCP), for the experts' chips and editor
var exp_tab := "experts"          # experts | skills
var exp_launch := ""             # the expert whose launch panel is open
var exp_edit := ""               # the expert being edited ("+" for a new one)
var exp_updates := {}            # a source -> what changed upstream (after « Check for updates »)
var exp_reader: AcceptDialog
var exp_add_source := false


## Experts (owner, 2026-11-14: « des agents spécialistes… on viendrait loader un agent, puis l'assigner à une
## session… agnostique du service »). Two faces: the experts, each launched in a repository with Claude Code or
## Codex; and the skills they are made of, from pinned sources (Anthropic's first) and the owner's own.
func _experts_view() -> Control:
	var scroll := ScrollContainer.new()
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	exp_box = VBoxContainer.new()
	exp_box.size_flags_horizontal = SIZE_EXPAND_FILL
	exp_box.add_theme_constant_override("separation", 12)
	scroll.add_child(exp_box)
	if exp_last.is_empty():
		exp_box.add_child(SandboxWidgets.Loading.new("Reading the experts and their skills…", 300.0))
	return scroll


func _load_experts() -> void:
	var r := await engine.call_api("GET", "/experts", null, true, 60.0)
	if r.has("error"):
		_toast(str(r["error"]))
		return
	exp_last = r
	var rr := await engine.call_api("GET", "/repos")
	exp_repos = rr.get("repos", [])
	var sr := await engine.call_api("GET", "/secrets")
	exp_secrets = (sr.get("secrets", []) as Array).map(func(x: Dictionary) -> String: return str(x.get("name", "")))
	var mr := await engine.call_api("GET", "/mcp")
	exp_mcps = (mr.get("servers", []) as Array).map(func(x: Dictionary) -> String: return str(x.get("name", "")))
	_render_experts()


func _render_experts() -> void:
	if exp_box == null or not is_instance_valid(exp_box):
		return
	var scroller := exp_box.get_parent() as ScrollContainer
	var kept := scroller.scroll_vertical if scroller else 0
	if scroller:
		scroller.set_deferred("scroll_vertical", kept)
	for c in exp_box.get_children():
		exp_box.remove_child(c)
		c.queue_free()
	var r := exp_last
	var top := HBoxContainer.new()
	top.add_theme_constant_override("separation", 12)
	exp_box.add_child(top)
	var title := Label.new()
	title.text = "Experts"
	title.add_theme_font_size_override("font_size", 18)
	title.add_theme_font_override("font", AmTheme.ui_font(650))
	top.add_child(title)
	var experts: Array = r.get("experts", [])
	var skills: Array = r.get("skills", [])
	for t in [["experts", "Experts (%d)" % experts.size()], ["skills", "Skills (%d)" % skills.size()]]:
		var b := _small(str(t[1]), func() -> void:
			exp_tab = str(t[0])
			_render_experts())
		b.toggle_mode = true
		b.button_pressed = exp_tab == str(t[0])
		top.add_child(b)
	var spacer := Control.new()
	spacer.size_flags_horizontal = SIZE_EXPAND_FILL
	top.add_child(spacer)
	top.add_child(_small("↻", _load_experts, "Read the experts' folder again"))
	# where they live
	var where := HBoxContainer.new()
	where.add_theme_constant_override("separation", 10)
	exp_box.add_child(where)
	var repo_name := ""
	for x in exp_repos:
		if str(x["id"]) == str(r.get("repo_id", "")):
			repo_name = str(x["name"])
	where.add_child(_muted(("Kept in the repository ⎇ %s · " % repo_name if repo_name != "" else ("Kept in Agent Manager's data folder · " if r.get("in_data_folder", true) else "Kept in a folder of yours · ")) + str(r.get("root", ""))))
	if exp_repos.size() > 0:
		var pick := OptionButton.new()
		pick.add_item("Keep them in a repository…")
		pick.set_item_metadata(0, "")
		for x in exp_repos:
			pick.add_item("⎇ " + str(x["name"]))
			pick.set_item_metadata(pick.item_count - 1, str(x["id"]))
		pick.tooltip_text = "A connected repository (for instance agent-experts, private): experts and sources.lock are versioned there and follow you. What is in the current folder is not moved."
		pick.item_selected.connect(func(i: int) -> void:
			var rid := str(pick.get_item_metadata(i))
			if rid == "":
				return
			var d := await engine.call_api("POST", "/experts/root", {"repo": rid}, true, 120.0)
			_toast(str(d.get("error", "The experts are now kept in that repository")))
			await _load_experts())
		where.add_child(pick)
	if exp_tab == "skills":
		_render_skills(r)
	else:
		_render_expert_cards(r)


func _render_expert_cards(r: Dictionary) -> void:
	var experts: Array = r.get("experts", [])
	var skills: Array = r.get("skills", [])
	var by := {}
	for k in skills:
		by[str(k["id"])] = k
	if experts.is_empty():
		var hello := _wrap("An expert is a short role, a set of skills, and the secrets it needs. Launched in a repository, it works as that expert, in Claude Code or in Codex." +
			(" Start with three made of Anthropic's skills, or make your own." if r.get("has_anthropic", false) else " First add Anthropic's skills (Skills), then start from three experts made of them."))
		exp_box.add_child(hello)
	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 8)
	exp_box.add_child(row)
	row.add_child(_small("+ New expert", func() -> void:
		exp_edit = "+"
		_render_experts()))
	if r.get("has_anthropic", false):
		row.add_child(_small("Add the three starters", func() -> void:
			var d := await engine.call_api("POST", "/experts/starters", {})
			_toast("Made: " + (", ".join(d.get("made", [])) if not (d.get("made", []) as Array).is_empty() else "none (they are there already)"))
			await _load_experts(), "Frontend, Documents and MCP builder, made of Anthropic's skills. Never overwrites an expert."))
	else:
		row.add_child(_small("Add Anthropic's skills…", func() -> void:
			exp_tab = "skills"
			_render_experts()))
	if "loop0" in exp_mcps and not experts.any(func(x: Dictionary) -> bool: return str(x["name"]) == "loop0"):
		row.add_child(_small("Add the Loop 0 expert", func() -> void:   # Loop 49c: an expert made of an MCP server
			var d := await engine.call_api("POST", "/experts/starters", {})
			_toast("Made: " + (", ".join(d.get("made", [])) if not (d.get("made", []) as Array).is_empty() else "none (it is there already)"))
			await _load_experts(), "An expert that works with the Loop 0 method through your loop0 server (⌁ MCP): it starts with it connected. Never overwrites an expert."))
	if exp_edit != "":
		exp_box.add_child(_expert_editor(r, by))
	var grid := GridContainer.new()
	grid.columns = maxi(1, int((maxf(exp_box.size.x, content.size.x - 30.0)) / 440.0))
	grid.add_theme_constant_override("h_separation", 12)
	grid.add_theme_constant_override("v_separation", 12)
	exp_box.add_child(grid)
	for e in experts:
		grid.add_child(_expert_card(e, by))
	if exp_launch != "":
		for e in experts:
			if str(e["name"]) == exp_launch:
				exp_box.add_child(_expert_launch(e))


func _expert_card(e: Dictionary, by: Dictionary) -> Control:
	var name := str(e["name"])
	var card := PanelContainer.new()
	card.name = "Expert_" + name
	card.size_flags_horizontal = SIZE_EXPAND_FILL
	card.add_theme_stylebox_override("panel", AmTheme.box(AmTheme.col("PANEL"), 12, Color(AmTheme.col("MINT"), 0.55 if exp_launch == name else 0.25), 1, 14))
	var h := HBoxContainer.new()
	h.add_theme_constant_override("separation", 14)
	card.add_child(h)
	var beads: Array = (e.get("skills", []) as Array).map(func(k) -> Dictionary: return {"name": str(k), "scripts": int(by.get(str(k), {}).get("script_count", 0))})
	h.add_child(ExpertWidgets.Emblem.new(str(e.get("glyph", "◆")), beads, (e.get("secrets", []) as Array).size(), AmTheme.col("MINT")))
	var v := VBoxContainer.new()
	v.size_flags_horizontal = SIZE_EXPAND_FILL
	v.add_theme_constant_override("separation", 4)
	h.add_child(v)
	var t := Label.new()
	t.text = str(e.get("title", name))
	t.add_theme_font_override("font", AmTheme.ui_font(650))
	t.add_theme_font_size_override("font_size", 16)
	v.add_child(t)
	var ctx := _muted(str(e.get("context", "")).strip_edges().left(140) + ("…" if str(e.get("context", "")).length() > 140 else ""))
	ctx.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	ctx.add_theme_font_size_override("font_size", 12)
	v.add_child(ctx)
	var chips := HFlowContainer.new()
	chips.add_theme_constant_override("h_separation", 6)
	v.add_child(chips)
	for k in e.get("skills", []):
		var known := by.has(str(k))
		chips.add_child(_chip(str(k).get_slice("/", 1), true if known else false))
	for sname in e.get("secrets", []):
		chips.add_child(_chip("⚷ " + str(sname), true if str(sname) in exp_secrets else "warn"))
	for m in e.get("mcps", []):   # Loop 49c: the MCP servers it starts with
		chips.add_child(_chip("⌁ " + str(m), true if str(m) in exp_mcps else "warn"))
	var mem: Dictionary = exp_last.get("memory", {}).get(name, {})   # Loop 45: what it learned, in the Second Brain
	if exp_last.has("memory"):
		var ml := _muted(("◉ %d lesson%s in the Second Brain" % [int(mem.get("lessons", 0)), "s" if int(mem.get("lessons", 0)) != 1 else ""]) +
			((" · latest: " + str(mem["latest"])) if str(mem.get("latest", "")) != "" else " · it writes them as it works"))
		ml.add_theme_font_size_override("font_size", 11)
		ml.add_theme_color_override("font_color", AmTheme.col("MINT") if int(mem.get("lessons", 0)) > 0 else AmTheme.col("FAINT"))
		ml.tooltip_text = "Launched with the Second Brain, it reads « Expert · %s » first and proposes each lesson that will serve this trade again" % str(e.get("title", name))
		v.add_child(ml)
	var acts := HBoxContainer.new()
	acts.add_theme_constant_override("separation", 6)
	v.add_child(acts)
	var go := _small("▶ Launch", func() -> void:
		exp_launch = "" if exp_launch == name else name
		_render_experts(), "Choose where and with which tool, then it starts as this expert")
	go.name = "Launch_" + name
	acts.add_child(go)
	acts.add_child(_small("Edit", func() -> void:
		exp_edit = name
		_render_experts()))
	acts.add_child(_muted({"claude": "Claude Code", "codex": "Codex"}.get(str(e.get("tool", "claude")), "") + " by default"))
	return card


## Where and how an expert starts: a connected repository or a folder, its own worktree, the tool, the level.
func _expert_launch(e: Dictionary) -> Control:
	var name := str(e["name"])
	var panel := PanelContainer.new()
	panel.name = "ExpertLaunch"
	panel.add_theme_stylebox_override("panel", AmTheme.box(AmTheme.col("PANEL"), 12, AmTheme.col("MINT"), 1, 14))
	var v := VBoxContainer.new()
	v.add_theme_constant_override("separation", 8)
	panel.add_child(v)
	v.add_child(_section_label("▶ Launch « %s »" % str(e.get("title", name))))
	var r1 := HBoxContainer.new()
	r1.add_theme_constant_override("separation", 8)
	v.add_child(r1)
	r1.add_child(_muted("where"))
	var where := OptionButton.new()
	for x in exp_repos:
		where.add_item("⎇ " + str(x["name"]))
		where.set_item_metadata(where.item_count - 1, "repo:" + str(x["id"]))
	where.add_item("a folder…")
	where.set_item_metadata(where.item_count - 1, "folder")
	r1.add_child(where)
	var folder := LineEdit.new()
	folder.placeholder_text = "~/code/my-project"
	folder.custom_minimum_size.x = 260
	folder.visible = exp_repos.is_empty()
	r1.add_child(folder)
	where.item_selected.connect(func(i: int) -> void: folder.visible = str(where.get_item_metadata(i)) == "folder")
	var cloud := CheckBox.new()
	cloud.text = "in a new cloud sandbox"
	cloud.tooltip_text = "A new Fly.io machine for it (☁ Sandboxes), with the chosen repository cloned there; its skills and role are sent to the machine"
	r1.add_child(cloud)
	var wt := CheckBox.new()
	wt.text = "its own worktree"
	wt.tooltip_text = "Its own branch in a folder beside the repository. Codex as an expert always gets one (it reads skills from its folder)."
	r1.add_child(wt)
	var r2 := HBoxContainer.new()
	r2.add_theme_constant_override("separation", 8)
	v.add_child(r2)
	r2.add_child(_muted("tool"))
	var tool := OptionButton.new()
	tool.add_item("Claude Code")
	tool.set_item_metadata(0, "claude")
	tool.add_item("Codex")
	tool.set_item_metadata(1, "codex")
	tool.select(1 if str(e.get("tool", "claude")) == "codex" else 0)
	r2.add_child(tool)
	r2.add_child(_muted("level"))
	var level := OptionButton.new()
	for k in ["ask", "edits", "auto", "full"]:
		level.add_item(str(LEVELS[k][0]))
		level.set_item_metadata(level.item_count - 1, k)
	level.select(2)
	r2.add_child(level)
	var nm := LineEdit.new()
	nm.text = str(e.get("title", name))
	nm.custom_minimum_size.x = 200
	nm.tooltip_text = "The session's name"
	r2.add_child(_muted("name"))
	r2.add_child(nm)
	var missing: Array = (e.get("secrets", []) as Array).filter(func(x) -> bool: return not (str(x) in exp_secrets))
	var no_server: Array = (e.get("mcps", []) as Array).filter(func(x) -> bool: return not (str(x) in exp_mcps))
	if not no_server.is_empty():
		var ws := _wrap("It starts with MCP servers not in ⌁ MCP yet: %s. Add them there first." % ", ".join(no_server))
		ws.add_theme_color_override("font_color", AmTheme.col("WARN"))
		v.add_child(ws)
	elif not (e.get("mcps", []) as Array).is_empty():
		v.add_child(_muted("It starts with its MCP servers: " + ", ".join(e["mcps"])))
	if not missing.is_empty():
		var w := _wrap("It needs secrets not in Keys › Secrets yet: %s. Add them there first." % ", ".join(missing))
		w.add_theme_color_override("font_color", AmTheme.col("WARN"))
		v.add_child(w)
	elif not (e.get("secrets", []) as Array).is_empty():
		v.add_child(_muted("Its secrets go to this session only: " + ", ".join(e["secrets"])))
	var go := _small("Launch", func() -> void:
		var target := str(where.get_selected_metadata())
		var body := {"name": nm.text.strip_edges(), "tool": str(tool.get_selected_metadata()), "expert": name,
			"level": str(level.get_selected_metadata()), "worktree": wt.button_pressed, "brain": true}
		if target.begins_with("repo:"):
			body["repo"] = target.substr(5)
			body["cwd"] = "~"
		else:
			body["cwd"] = folder.text.strip_edges()
		if cloud.button_pressed:   # Loop 45: on a new cloud machine
			body["host"] = "sandbox"
			if not target.begins_with("repo:"):
				body.erase("repo")
		_toast("Launching « %s »…" % body["name"])
		var d := await engine.call_api("POST", "/sessions", body, true, 900.0 if cloud.button_pressed else 60.0)
		if d.has("error"):
			_toast(str(d["error"]))
			return
		exp_launch = ""
		await refresh()
		select(str(d.get("id", ""))), "Starts the session as this expert: its skills, its context, its secrets")
	go.name = "ExpertGo"
	go.size_flags_horizontal = SIZE_SHRINK_BEGIN
	go.disabled = not missing.is_empty()
	v.add_child(go)
	return panel


## Making or changing an expert: its name, its title and glyph, its tool, its context, its skills, its secrets.
func _expert_editor(r: Dictionary, by: Dictionary) -> Control:
	var editing: Dictionary = {}
	for e in r.get("experts", []):
		if str(e["name"]) == exp_edit:
			editing = e
	var panel := PanelContainer.new()
	panel.name = "ExpertEditor"
	panel.add_theme_stylebox_override("panel", AmTheme.box(AmTheme.col("PANEL"), 12, Color(AmTheme.col("MINT"), 0.6), 1, 14))
	var v := VBoxContainer.new()
	v.add_theme_constant_override("separation", 8)
	panel.add_child(v)
	v.add_child(_section_label("A new expert" if editing.is_empty() else "Expert « %s »" % str(editing.get("title", ""))))
	var r1 := HBoxContainer.new()
	r1.add_theme_constant_override("separation", 8)
	v.add_child(r1)
	var name := LineEdit.new()
	name.placeholder_text = "discord"
	name.text = str(editing.get("name", ""))
	name.editable = editing.is_empty()
	name.custom_minimum_size.x = 150
	name.tooltip_text = "Lowercase letters, digits, dashes: its folder"
	r1.add_child(name)
	var title := LineEdit.new()
	title.placeholder_text = "Discord"
	title.text = str(editing.get("title", ""))
	title.custom_minimum_size.x = 180
	r1.add_child(title)
	var glyph := LineEdit.new()
	glyph.text = str(editing.get("glyph", "◆"))
	glyph.max_length = 2
	glyph.custom_minimum_size.x = 44
	glyph.tooltip_text = "Its glyph, one character"
	r1.add_child(glyph)
	var tool := OptionButton.new()
	tool.add_item("Claude Code")
	tool.set_item_metadata(0, "claude")
	tool.add_item("Codex")
	tool.set_item_metadata(1, "codex")
	tool.select(1 if str(editing.get("tool", "claude")) == "codex" else 0)
	r1.add_child(tool)
	var model := LineEdit.new()
	model.placeholder_text = "model (optional)"
	model.text = str(editing.get("model", ""))
	model.custom_minimum_size.x = 140
	r1.add_child(model)
	var ctx := TextEdit.new()
	ctx.placeholder_text = "Its role and its rules, short: they are read at every turn. « You run our Discord bots. Test on the test server first… »"
	ctx.text = str(editing.get("context", ""))
	ctx.custom_minimum_size.y = 90
	ctx.wrap_mode = TextEdit.LINE_WRAPPING_BOUNDARY
	v.add_child(ctx)
	v.add_child(_muted("Its skills (loaded only when the task needs them):"))
	var picks := HFlowContainer.new()
	picks.add_theme_constant_override("h_separation", 10)
	v.add_child(picks)
	var chosen: Array = editing.get("skills", [])
	for k in r.get("skills", []):
		var cb := CheckBox.new()
		cb.text = str(k["id"])
		cb.button_pressed = str(k["id"]) in chosen
		cb.tooltip_text = str(k.get("description", "")).left(300) + ("\n%d script(s)" % int(k["script_count"]) if int(k.get("script_count", 0)) > 0 else "")
		picks.add_child(cb)
	if (r.get("skills", []) as Array).is_empty():
		picks.add_child(_muted("No skill in the library yet: add Anthropic's skills, or put your own in skills/."))
	v.add_child(_muted("The secrets it needs (from Keys › Secrets):"))
	var sp := HFlowContainer.new()
	sp.add_theme_constant_override("h_separation", 10)
	v.add_child(sp)
	var want: Array = editing.get("secrets", [])
	for n in exp_secrets:
		var cb := CheckBox.new()
		cb.text = n
		cb.button_pressed = n in want
		sp.add_child(cb)
	var extra := LineEdit.new()
	extra.placeholder_text = "or names not in the vault yet: DISCORD_BOT_TOKEN, …"
	extra.text = ", ".join(want.filter(func(x) -> bool: return not (str(x) in exp_secrets)))
	v.add_child(extra)
	v.add_child(_muted("The MCP servers it starts with (from ⌁ MCP):"))
	var mp := HFlowContainer.new()
	mp.add_theme_constant_override("h_separation", 10)
	v.add_child(mp)
	var want_m: Array = editing.get("mcps", [])
	for n in exp_mcps:
		var cb := CheckBox.new()
		cb.text = n
		cb.button_pressed = n in want_m
		mp.add_child(cb)
	if exp_mcps.is_empty():
		mp.add_child(_muted("None yet: add servers in ⌁ MCP."))
	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 8)
	v.add_child(row)
	row.add_child(_small("Save", func() -> void:
		var sk := []
		for c in picks.get_children():
			if c is CheckBox and (c as CheckBox).button_pressed:
				sk.append((c as CheckBox).text)
		var sec := []
		for c in sp.get_children():
			if c is CheckBox and (c as CheckBox).button_pressed:
				sec.append((c as CheckBox).text)
		for x in extra.text.split(",", false):
			if x.strip_edges() != "":
				sec.append(x.strip_edges().to_upper())
		var ms := []
		for c in mp.get_children():
			if c is CheckBox and (c as CheckBox).button_pressed:
				ms.append((c as CheckBox).text)
		var d := await engine.call_api("POST", "/experts", {"name": name.text.strip_edges(), "title": title.text.strip_edges(), "glyph": glyph.text.strip_edges(),
			"tool": str(tool.get_selected_metadata()), "model": model.text.strip_edges(), "context": ctx.text, "skills": sk, "secrets": sec, "mcps": ms})
		if d.has("error"):
			_toast(str(d["error"]))
			return
		exp_edit = ""
		_toast("Expert « %s » saved" % str(d.get("title", "")))
		await _load_experts()))
	row.add_child(_small("Cancel", func() -> void:
		exp_edit = ""
		_render_experts()))
	if not editing.is_empty():
		row.add_child(_small("Delete…", func() -> void:
			_confirm("Delete the expert « %s »? Its skills stay in the library; sessions launched as it keep running." % str(editing.get("title", "")), func() -> void:
				await engine.call_api("POST", "/experts/%s/delete" % exp_edit, {"confirmed": true})
				exp_edit = ""
				await _load_experts())))
	return panel


## The library: each source with its pinned commit and its updates, then a card per skill.
func _render_skills(r: Dictionary) -> void:
	var sources: Array = r.get("sources", [])
	# Importing (owner, 2026-11-14: « on peut importer des skills? on sélectionne un répertoire? ou un repo? »)
	var imp := HBoxContainer.new()
	imp.add_theme_constant_override("separation", 8)
	exp_box.add_child(imp)
	imp.add_child(_small("Import a folder…", func() -> void:
		_pick_folder_then("", func(dir: String) -> void:
			var d := await engine.call_api("POST", "/experts/import", {"path": dir}, true, 120.0)
			if d.has("error"):
				_toast(str(d["error"]))
				return
			var said := "Imported: " + (", ".join(d.get("imported", [])) if not (d.get("imported", []) as Array).is_empty() else "nothing")
			if not (d.get("kept", []) as Array).is_empty():
				said += " · kept as they were (same name): " + ", ".join(d["kept"])
			_toast(said)
			await _load_experts()), "A skill's folder (it holds a SKILL.md), or a folder of skills: copied into your own skills. Nothing is downloaded."))
	imp.add_child(_small("Add a git source…", func() -> void:
		exp_add_source = not exp_add_source
		_render_experts(), "A public git repository of skills (https), pinned to a commit and updated on your OK, like Anthropic's"))
	if exp_add_source:
		var f := HBoxContainer.new()
		f.add_theme_constant_override("separation", 8)
		exp_box.add_child(f)
		var url := LineEdit.new()
		url.placeholder_text = "https://github.com/owner/skills.git"
		url.size_flags_horizontal = SIZE_EXPAND_FILL
		f.add_child(url)
		var sub := LineEdit.new()
		sub.placeholder_text = "folder of its skills (e.g. skills; empty: the top)"
		sub.custom_minimum_size.x = 280
		f.add_child(sub)
		f.add_child(_small("Add…", func() -> void:
			var u := url.text.strip_edges()
			var sid := u.trim_suffix(".git").get_file().to_lower()
			var owner := u.trim_suffix(".git").get_base_dir().get_file().to_lower()
			var id := (owner + "-" + sid).replace("_", "-").replace(".", "-").left(60) if owner != "" else sid
			_confirm("Download %s into Agent Manager's cache?\n\nIt is pinned to the commit it is at now, shown as the source « %s ». Its skills can hold scripts that agents run: read them first." % [u, id], func() -> void:
				_toast("Downloading %s…" % u)
				var d := await engine.call_api("POST", "/experts/sources", {"id": id, "url": u, "path": sub.text.strip_edges(), "title": owner + "/" + sid, "page": u.trim_suffix(".git"), "confirmed": true}, true, 600.0)
				if d.has("error"):
					_toast(str(d["error"]))
					return
				exp_add_source = false
				_toast("Source « %s » added" % id)
				await _load_experts())))
	if not r.get("has_anthropic", false):
		var a: Dictionary = r.get("anthropic", {})
		var panel := PanelContainer.new()
		panel.name = "AddAnthropic"
		panel.add_theme_stylebox_override("panel", AmTheme.box(AmTheme.col("PANEL"), 12, Color(AmTheme.col("MINT"), 0.5), 1, 14))
		var v := VBoxContainer.new()
		v.add_theme_constant_override("separation", 6)
		panel.add_child(v)
		v.add_child(_section_label("Anthropic's skills"))
		v.add_child(_wrap("A public repository of skills in the open Agent Skills format (%s): frontend design, web app testing, documents (Word, PDF, PowerPoint, Excel), MCP builders and more. Claude Code and Codex both read them. Most are under the Apache 2.0 licence; each card says." % str(a.get("page", ""))))
		v.add_child(_small("Add Anthropic's skills…", func() -> void:
			_confirm("Download %s into Agent Manager's cache?\n\nIt is pinned to the commit it is at now: nothing changes afterwards unless you update it, and you see what changed first (skills can hold scripts that agents run)." % str(a.get("url", "")), func() -> void:
				_toast("Downloading Anthropic's skills…")
				var d := await engine.call_api("POST", "/experts/sources", {"preset": "anthropic", "confirmed": true}, true, 600.0)
				_toast(str(d.get("error", "Anthropic's skills are in the library")))
				await _load_experts()), "Downloads the repository once, pinned to a commit"))
		exp_box.add_child(panel)
	for s in sources:
		exp_box.add_child(_source_band(s))
	var skills: Array = r.get("skills", [])
	if skills.is_empty():
		return
	var grid := GridContainer.new()
	grid.name = "SkillGrid"
	grid.columns = maxi(1, int((maxf(exp_box.size.x, content.size.x - 30.0)) / 330.0))
	grid.add_theme_constant_override("h_separation", 10)
	grid.add_theme_constant_override("v_separation", 10)
	exp_box.add_child(grid)
	for k in skills:
		var face = ExpertWidgets.SkillFace.new(k)
		face.name = "Skill_" + str(k["id"]).replace("/", "_")
		face.gui_input.connect(func(ev: InputEvent) -> void:
			if ev is InputEventMouseButton and ev.pressed and ev.button_index == MOUSE_BUTTON_LEFT:
				_read_skill(str(k["id"])))
		grid.add_child(face)
	exp_box.add_child(_muted("Your own skills go in %s/skills/<name>/SKILL.md (the same format). Click a card to read it." % str(r.get("root", ""))))


func _source_band(s: Dictionary) -> Control:
	var sid := str(s["id"])
	var panel := PanelContainer.new()
	panel.name = "Source_" + sid
	panel.add_theme_stylebox_override("panel", AmTheme.box(AmTheme.col("PANEL"), 10, Color(AmTheme.col("FAINT"), 0.5), 1, 12))
	var v := VBoxContainer.new()
	v.add_theme_constant_override("separation", 6)
	panel.add_child(v)
	var h := HBoxContainer.new()
	h.add_theme_constant_override("separation", 12)
	v.add_child(h)
	var t := Label.new()
	t.text = str(s.get("title", sid))
	t.add_theme_font_override("font", AmTheme.ui_font(650))
	h.add_child(t)
	h.add_child(_chip("pinned " + str(s.get("commit", "")).left(7), true))
	h.add_child(_muted("added " + str(s.get("added", "")) + ((" · updated " + str(s["updated"])) if s.has("updated") else "")))
	var sp := Control.new()
	sp.size_flags_horizontal = SIZE_EXPAND_FILL
	h.add_child(sp)
	if str(s.get("page", "")) != "":
		var page := str(s["page"])
		h.add_child(_small("Open its page ↗", func() -> void: OS.shell_open(page)))
	h.add_child(_small("Check for updates", func() -> void:
		_toast("Asking %s what changed…" % str(s.get("title", sid)))
		var d := await engine.call_api("GET", "/experts/sources/%s/updates" % sid, null, true, 300.0)
		if d.has("error"):
			_toast(str(d["error"]))
			return
		exp_updates[sid] = d
		_render_experts(), "Downloads what is new into the cache and shows it, skill by skill. Nothing in use changes."))
	var up: Dictionary = exp_updates.get(sid, {})
	if not up.is_empty():
		var changes: Array = up.get("changes", [])
		if changes.is_empty():
			v.add_child(_muted("Up to date: nothing changed in its skills since %s." % str(up.get("pinned", "")).left(7)))
		else:
			v.add_child(_muted("Since %s, upstream (%s):" % [str(up.get("pinned", "")).left(7), str(up.get("latest", "")).left(7)]))
			var scripts_new := false
			for c in changes:
				var line := HBoxContainer.new()
				line.add_theme_constant_override("separation", 10)
				var kind := str(c.get("kind", ""))
				line.add_child(_chip(kind, true if kind == "new skill" else ("warn" if kind == "changed" else false)))
				var nm := Label.new()
				nm.text = str(c.get("skill", ""))
				nm.custom_minimum_size.x = 180
				line.add_child(nm)
				line.add_child(_muted("%d added · %d changed · %d removed file(s)" % [(c["added"] as Array).size(), (c["changed"] as Array).size(), (c["removed"] as Array).size()]))
				if not (c.get("scripts", []) as Array).is_empty():
					scripts_new = true
					var w := Label.new()
					w.text = "scripts: " + ", ".join(c["scripts"])
					w.add_theme_color_override("font_color", AmTheme.col("WARM"))
					w.add_theme_font_size_override("font_size", 12)
					line.add_child(w)
				v.add_child(line)
			var latest := str(up.get("latest", ""))
			v.add_child(_small("Update to %s…" % latest.left(7), func() -> void:
				_confirm("Move %s to %s?%s\n\nSessions started afterwards get the new skills; running ones keep what they loaded." % [str(s.get("title", sid)), latest.left(7),
					"\n\nSome skills bring new or changed scripts: agents will run them." if scripts_new else ""], func() -> void:
					var d := await engine.call_api("POST", "/experts/sources/%s/update" % sid, {"commit": latest, "confirmed": true}, true, 120.0)
					_toast(str(d.get("error", "Updated")))
					exp_updates.erase(sid)
					await _load_experts())))
	return panel


func _read_skill(skill_id: String) -> void:
	var d := await engine.call_api("GET", "/experts/skill?id=" + skill_id.uri_encode())
	if d.has("error"):
		_toast(str(d["error"]))
		return
	if exp_reader == null or not is_instance_valid(exp_reader):
		exp_reader = AcceptDialog.new()
		exp_reader.ok_button_text = "Close"
		var te := TextEdit.new()
		te.name = "Text"
		te.editable = false
		te.wrap_mode = TextEdit.LINE_WRAPPING_BOUNDARY
		te.custom_minimum_size = Vector2(860, 560)
		te.add_theme_font_override("font", font)
		te.add_theme_font_size_override("font_size", 12)
		exp_reader.add_child(te)
		add_child(exp_reader)
	exp_reader.title = "%s · %s · %s" % [str(d.get("id", "")), str(d.get("license", "")), ("%d script(s): " % int(d.get("script_count", 0)) + ", ".join(d.get("scripts", []))) if int(d.get("script_count", 0)) > 0 else "instructions only"]
	(exp_reader.get_node("Text") as TextEdit).text = str(d.get("text", ""))
	exp_reader.popup_centered()


# ------------------------------------------------------------------ Online machines (Loop 41)
var online_form := {}
var online_form_open := false  # Loop 48: the « new machine » form in ☁ Cloud, step 2


## Machines for services on the internet (owner, 2026-11-14: « ce serait pour lancer des services en ligne… un
## service sur le port 443. Le reste ce serait en backend »; the name « Online » is the owner's). Never mixed with
## the sandboxes: a sandbox is private and throw-away, an Online machine lasts and may have one public door.
## Making one (Loop 48: in ☁ Cloud, step 2): its name in its address (optional), its volume (none: a sandbox; one: a
## machine for a service, its start script at boot), its size, repository, expert, secrets, the tool of its first session.
func _online_new() -> Control:
	var panel := PanelContainer.new()
	panel.add_theme_stylebox_override("panel", AmTheme.box(AmTheme.col("PANEL"), 10, Color(AmTheme.col("MINT"), 0.35), 1, 14))
	var v := VBoxContainer.new()
	v.add_theme_constant_override("separation", 8)
	panel.add_child(v)
	v.add_child(_section_label("A new machine"))
	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 8)
	v.add_child(row)
	row.add_child(_muted("name"))
	var name_edit := LineEdit.new()
	name_edit.placeholder_text = "optional: shop"
	name_edit.custom_minimum_size.x = 160
	name_edit.tooltip_text = "Lowercase letters, digits, dashes: it goes in its public URL (agmgd-…-<name>-….fly.dev). Optional."
	row.add_child(name_edit)
	row.add_child(_muted("volume /data (GB, 0: none)"))
	var vol := SpinBox.new()
	vol.min_value = 0
	vol.max_value = 500
	vol.value = 0
	vol.tooltip_text = "With a volume it is a machine for a service: /data is kept, /data/start.sh runs at every boot, Fly starts it again if it stops. Without, a sandbox."
	row.add_child(vol)
	# owner, 2026-11-14: « Est-ce que c'est persistant ou c'est sandbox? C'est ça la différence »
	var disk := OptionButton.new()
	disk.name = "CloudDisk"
	disk.add_item("Sandbox: its disk starts again from the image")
	disk.set_item_metadata(0, false)
	disk.add_item("Persistent: its disk is kept across pauses")
	disk.set_item_metadata(1, true)
	disk.tooltip_text = "A sandbox is throw-away: when it starts again after a pause, its disk is the image's again (only a volume is kept). A persistent machine keeps its whole disk (Fly.io's root disk persistence)."
	row.add_child(disk)
	var tool := OptionButton.new()
	for t in [["claude", "Claude Code"], ["codex", "Codex"], ["shell", "Shell"]]:
		tool.add_item(t[1])
		tool.set_item_metadata(tool.item_count - 1, t[0])
	tool.tooltip_text = "The first session on it: the one that builds and runs the service"
	row.add_child(tool)
	# Loop 43: its connected repository (cloned on the volume with its own key) and the secrets the machine gets
	var row2 := HBoxContainer.new()
	row2.add_theme_constant_override("separation", 8)
	v.add_child(row2)
	row2.add_child(_muted("repository"))
	var repo := OptionButton.new()
	repo.name = "OnlineRepo"
	repo.add_item("none (an empty folder)")
	repo.set_item_metadata(0, "")
	repo.tooltip_text = "A connected repository (⎇ Repos): cloned on its volume (/data/work) with its own deploy key"
	row2.add_child(repo)
	row2.add_child(_muted("expert"))
	var ex := OptionButton.new()
	ex.name = "OnlineExpert"
	ex.add_item("none")
	ex.set_item_metadata(0, "")
	ex.tooltip_text = "Its first session works as this expert (✦ Experts): its skills and role on the machine, its secrets given"
	row2.add_child(ex)
	row2.add_child(_muted("secrets"))
	var picks := HBoxContainer.new()
	picks.name = "OnlineSecrets"
	picks.add_theme_constant_override("separation", 6)
	row2.add_child(picks)
	var fill := func() -> void:
		var rr := await engine.call_api("GET", "/repos")
		for x in rr.get("repos", []):
			repo.add_item("⎇ " + str(x["name"]) + ("" if str(x.get("status", "")) == "connected" else "  (key not working yet)"))
			repo.set_item_metadata(repo.item_count - 1, str(x["id"]))
		var er := await engine.call_api("GET", "/experts")
		for x in er.get("experts", []):
			ex.add_item(str(x.get("glyph", "◆")) + " " + str(x.get("title", x["name"])))
			ex.set_item_metadata(ex.item_count - 1, str(x["name"]))
		var sr := await engine.call_api("GET", "/secrets")
		for x in sr.get("secrets", []):
			var cb := CheckBox.new()
			cb.text = str(x.get("name", ""))
			cb.tooltip_text = "Given to the machine: its sessions and its start script get it in their environment"
			picks.add_child(cb)
		if picks.get_child_count() == 0:
			picks.add_child(_muted("none in Keys › Secrets"))
	fill.call()
	if bool(sbx_last.get("image_info", {}).get("outdated", false)):
		var old := _wrap("Your image was built before the door: Rebuild it (step 1) so a machine made from it can be bound to a public URL.")
		old.add_theme_color_override("font_color", AmTheme.col("WARN"))
		v.add_child(old)
	# its size (owner, 2026-11-14: « ça l'a déployé directement de ma chaîne performance à 2 gigs… faudra avoir les
	# SKU »): the same sizes as the sandboxes, the smallest chosen first, its price beside it
	var row3 := HBoxContainer.new()
	row3.add_theme_constant_override("separation", 8)
	v.add_child(row3)
	row3.add_child(_muted("size"))
	var size := OptionButton.new()
	size.name = "OnlineSize"
	var sizes: Array = sbx_last.get("sizes", {}).get("sizes", [])
	if sizes.is_empty():
		sizes = [{"id": "shared-cpu-1x-256", "kind": "shared", "cpus": 1, "memory_mb": 256, "month": 2.19}]
	for z in sizes:
		size.add_item("%s · %d CPU · %s · $%.2f / month" % [str(z.get("kind", "")), int(z.get("cpus", 1)),
			("%d MB" % int(z["memory_mb"])) if int(z.get("memory_mb", 0)) < 1024 else ("%.0f GB" % (int(z["memory_mb"]) / 1024.0)), float(z.get("month", 0))])
		size.set_item_metadata(size.item_count - 1, str(z["id"]))
	size.select(0)
	size.tooltip_text = "Billed by the second while it runs; paused, only its disk. The same sizes as ☁ Sandboxes."
	row3.add_child(size)
	var cost := _muted("")
	cost.add_theme_font_size_override("font_size", 12)
	row3.add_child(cost)
	var say_cost := func(i: int) -> void:
		var z: Dictionary = sizes[i] if i < sizes.size() else {}
		cost.text = "≈ %s a month while it runs + $%.2f per GB of volume · its own Fly app and its public addresses are free" % [CostChart.money(float(z.get("month", 0))), 0.15]
	size.item_selected.connect(say_cost)
	say_cost.call(0)
	var go := _small("Make it (private)", func() -> void:
		var n := name_edit.text.strip_edges().to_lower()
		_toast("Making the machine%s: its app%s, its machine (about a minute)…" % [(" « %s »" % n) if n != "" else "", ", its volume" if int(vol.value) > 0 else ""])
		var chosen := []
		for c in picks.get_children():
			if c is CheckBox and (c as CheckBox).button_pressed:
				chosen.append((c as CheckBox).text)
		var d := await engine.call_api("POST", "/online", {"name": n, "port": 0, "volume_gb": int(vol.value), "persistent": bool(disk.get_selected_metadata()),
			"tool": str(tool.get_selected_metadata()), "repo": str(repo.get_selected_metadata()), "secrets": chosen,
			"size": str(size.get_selected_metadata()),
			"expert": str(ex.get_selected_metadata())}, true, 900.0)
		if d.has("error"):
			_toast(str(d["error"]))
			return
		_toast("The machine is made, private. Bind a port to its public URL from its card when its service is ready.")
		online_form_open = false
		await refresh()
		await _load_sandboxes(), "Its own Fly app, Fly's HTTPS declared toward its door: no public address until you bind one of its ports.")
	go.name = "OnlineMake"
	v.add_child(go)
	return panel


## A machine with a door (Loop 48: every machine made now; Online machines made before): the door drawn, whether a
## port of it is bound to its public URL, Bind / Unbind, then what a sandbox's card has (state, sessions, actions,
## tunnel and ports, where each port can be bound too).
func _online_card(sb: Dictionary, r: Dictionary) -> Control:
	var sbid := str(sb["id"])
	var on: Dictionary = sb.get("door") if sb.get("door") is Dictionary else {}
	var exposed := bool(on.get("exposed", false))
	var relay := str(on.get("door", "")) == "relay"
	var box := VBoxContainer.new()
	box.name = "Online_" + sbid
	box.add_theme_constant_override("separation", 6)
	var top := HBoxContainer.new()
	top.add_theme_constant_override("separation", 12)
	box.add_child(top)
	var n := Label.new()
	n.text = ("⬡ " if str(sb.get("kind", "")) == "online" else "☁ ") + _machine_name(sb)
	n.add_theme_font_size_override("font_size", 17)
	n.add_theme_font_override("font", AmTheme.ui_font(650))
	top.add_child(n)
	var badge := Label.new()
	badge.text = ("PUBLIC → port %d" % int(on.get("port", 0))) if exposed else "PRIVATE"
	badge.add_theme_color_override("font_color", AmTheme.col("WARN") if exposed else AmTheme.col("FAINT"))
	badge.add_theme_font_override("font", AmTheme.ui_font(650))
	top.add_child(badge)
	if exposed:
		var url := str(on.get("url", ""))
		top.add_child(_small(url + "  ↗", func() -> void: OS.shell_open(url), "Opens it in your browser"))
	var spacer := Control.new()
	spacer.size_flags_horizontal = SIZE_EXPAND_FILL
	top.add_child(spacer)
	if exposed:
		top.add_child(_small("Unbind the public URL", _cloud_unbind.bind(sbid), "Gives its public addresses back and closes its door. The machine, its service and its data stay."))
	elif relay:
		top.add_child(_small("Bind a port to the public URL…", func() -> void:
			_ask("Which port of « %s » should https://%s.fly.dev reach? (the port its service listens on inside, 127.0.0.1 is fine)" % [_machine_name(sb), sb["app"]], "", func(text: String) -> void:
				if not text.strip_edges().is_valid_int():
					_toast("A port is a number, like 3000")
					return
				_cloud_bind(sb, int(text.strip_edges()))), "Or from Tunnel and ports below, beside « Bring it to my localhost »: one port, on your confirmation"))
	else:
		top.add_child(_small("Bind port %d to the public URL…" % int(on.get("port", 0)), _cloud_bind.bind(sb, int(on.get("port", 0))), "Made before Loop 48: its public URL goes to this port only"))
	box.add_child(OnlineWidgets.Door.new(exposed, int(on.get("port", 0)), str(sb["app"]), relay, int(sb.get("volume_gb", 0)) > 0))
	var hl: Dictionary = sb.get("health") if sb.get("health") is Dictionary else {}
	var svc := HBoxContainer.new()
	svc.add_theme_constant_override("separation", 14)
	box.add_child(svc)
	if relay:
		var dr = hl.get("door")
		svc.add_child(_chip("door " + ("runs" if dr == true else ("missing: its image was built before Loop 48" if dr == false else "not checked")), dr if dr != null else null))
	if str(sb.get("kind", "")) == "online":
		var ss = hl.get("start_script")
		svc.add_child(_chip("start script /data/start.sh " + ("ready" if ss == true else ("missing: the service will not come back after a restart" if ss == false else "not checked")), ss if ss != null else null))
	var tip := _wrap("try it on your localhost first (Tunnel and ports › Bring it to my localhost), then bind it")
	tip.size_flags_horizontal = SIZE_EXPAND_FILL
	svc.add_child(tip)
	if str(hl.get("service_log", "")) != "":
		var lg := _muted("/data/start.log: " + str(hl["service_log"]).replace("\n", "  ⏎  "))
		lg.add_theme_font_override("font", font)
		lg.add_theme_font_size_override("font_size", 11)
		lg.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		box.add_child(lg)
	var facts := ("persistent: its disk is kept across pauses · " if bool(on.get("persist", false)) else "sandbox: its disk starts again from the image after a pause · ") + "public URL https://%s.fly.dev (one per machine) · app %s" % [sb["app"], sb["app"]]
	if int(on.get("volume_gb", 0)) > 0:
		facts = "volume %d GB (≈ $%.2f a month) · " % [int(on.get("volume_gb", 0)), float(on.get("volume_month", 0))] + facts
	box.add_child(_wrap(facts))
	box.add_child(_sandbox_card(sb, r))
	return box


## A machine's name as the page says it: the name it was given, else its session's.
func _machine_name(sb: Dictionary) -> String:
	if str(sb.get("name", "")) != "":
		return str(sb["name"])
	var sess := _session(str(sb.get("session_id", "")))
	return str(sess.get("name", "machine " + str(sb.get("id", ""))))


## Loop 48: one port of the machine bound to its public URL, on the owner's confirmation; live, no restart.
func _cloud_bind(sb: Dictionary, port: int) -> void:
	var sbid := str(sb["id"])
	var on: Dictionary = sb.get("door") if sb.get("door") is Dictionary else {}
	var moving := bool(on.get("exposed", false)) and int(on.get("port", 0)) != port
	_confirm("Bind port %d of « %s » to its public URL?

Anyone will reach https://%s.fly.dev, which goes to port %d inside the machine. Only that port: SSH and everything else stay private.%s
The service there sees the machine's files: make sure it shows only what it should.

Two public addresses are given (IPv6 and a shared IPv4, both free). Unbind it at any time." % [
		port, _machine_name(sb), sb["app"], port, ("\nPort %d is no longer reached." % int(on.get("port", 0))) if moving else ""], func() -> void:
		_toast("Binding port %d to https://%s.fly.dev…" % [port, sb["app"]])
		var d := await engine.call_api("POST", "/sandboxes/%s/bind" % sbid, {"port": port, "confirmed": true}, true, 180.0)
		_toast(str(d.get("error", "Public: %s → port %d" % [str(d.get("url", "")), port])))
		await _load_sandboxes()
		if is_instance_valid(sbx_tunnel_boxes.get(sbid)):
			_sbx_tunnel_fill(sbid))


func _cloud_unbind(sbid: String) -> void:
	var d := await engine.call_api("POST", "/sandboxes/%s/unbind" % sbid, {}, true, 120.0)
	_toast(str(d.get("error", "Unbound: nothing of it is reachable from the internet any more")))
	await _load_sandboxes()
	if is_instance_valid(sbx_tunnel_boxes.get(sbid)):
		_sbx_tunnel_fill(sbid)


## Loop 40: every session on this machine (owner, 2026-11-14: « ouvrir plusieurs sessions SSH sur la même VM
## Fly »), each with its state and its own terminal; one more opens beside them, no new machine.
func _sbx_sessions(sb: Dictionary, st: String) -> Control:
	var sbid := str(sb["id"])
	var ids: Array = sb.get("sessions", [sb["session_id"]])
	var box := VBoxContainer.new()
	box.add_theme_constant_override("separation", 4)
	var head := HBoxContainer.new()
	head.add_theme_constant_override("separation", 10)
	var t := Label.new()
	t.text = "Sessions on this machine · %d" % ids.size()
	t.add_theme_font_override("font", AmTheme.ui_font(650))
	t.add_theme_font_size_override("font_size", 13)
	head.add_child(t)
	head.add_child(_muted("each its own terminal in the machine; agents added get their own git worktree"))
	box.add_child(head)
	for i in ids.size():
		var s := _session(str(ids[i]))
		var line := HBoxContainer.new()
		line.add_theme_constant_override("separation", 10)
		var act := activity_of(s) if not s.is_empty() else [AmTheme.col("FAINT"), "not in the list"]
		var dot := Label.new()
		dot.text = "●"
		dot.add_theme_color_override("font_color", act[0])
		line.add_child(dot)
		var n := Label.new()
		n.text = str(s.get("name", ids[i])) + ("  · first" if i == 0 else "")
		n.custom_minimum_size.x = 200
		n.clip_text = true
		line.add_child(n)
		var tool := _muted(str(s.get("tool_label", s.get("tool", ""))))
		tool.custom_minimum_size.x = 110
		line.add_child(tool)
		var a := Label.new()
		a.text = str(act[1])
		a.add_theme_color_override("font_color", act[0])
		a.add_theme_font_size_override("font_size", 12)
		a.size_flags_horizontal = SIZE_EXPAND_FILL
		line.add_child(a)
		if not s.is_empty():
			var sid := str(ids[i])
			line.add_child(_small("Open", func() -> void: select(sid)))
		box.add_child(line)
	if st == "started" or st == "stopped":
		var add := HBoxContainer.new()
		add.add_theme_constant_override("separation", 6)
		add.add_child(_muted("+ a session on this machine:"))
		for tool in [["claude", "Claude Code"], ["codex", "Codex"], ["shell", "Shell"]]:
			var id: String = tool[0]
			var label: String = tool[1]
			add.add_child(_small("+ " + label, func() -> void:
				_ask("A %s session on this sandbox: its name" % label, label + " " + str(ids.size() + 1), func(text: String) -> void:
					if text.strip_edges() == "":
						return
					_toast("Opening a %s session on the sandbox…" % label)
					var d := await engine.call_api("POST", "/sessions", {"name": text.strip_edges(), "tool": id, "host": "sandbox", "sandbox": sbid}, true, 60.0)
					if d.has("error"):
						_toast(str(d["error"]))
						return
					await refresh()
					await _load_sandboxes()
					select(str(d.get("id", "")))),
				"One more session on this machine: no new machine, no extra cost but its share of the processor. " + ("Its own git worktree, on its own branch." if id != "shell" else "In the sandbox's folder.")))
		box.add_child(add)
	return box


# ------------------------------------------------------------------ usage (Loop 14)
## Loop 31: every agent and what it may do, at a glance; Edit… opens its Permissions dialog.
func _permissions_view() -> Control:
	var scroll := ScrollContainer.new()
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	perms_box = VBoxContainer.new()
	perms_box.size_flags_horizontal = SIZE_EXPAND_FILL
	perms_box.add_theme_constant_override("separation", 12)
	scroll.add_child(perms_box)
	return scroll


func _load_permissions() -> void:
	var r := await engine.call_api("GET", "/permissions")
	if r.has("error") or perms_box == null or not is_instance_valid(perms_box):
		return
	for c in perms_box.get_children():
		c.queue_free()
	var title := Label.new()
	title.text = "Agent permissions"
	title.add_theme_font_size_override("font_size", 18)
	title.add_theme_font_override("font", AmTheme.ui_font(650))
	perms_box.add_child(title)
	var sb: Dictionary = r.get("claude_sandbox", {})
	perms_box.add_child(_muted("What each agent may do. Edit… changes it; it applies on the same conversation. ▣ a guard rail on Claude's file tools · ■ shell commands contained by the system" +
		("" if bool(sb.get("available", false)) else "  (needs %s: %s)" % [" and ".join(sb.get("missing", [])), str(sb.get("install", ""))])))
	var agents: Array = r.get("agents", [])
	if agents.is_empty():
		perms_box.add_child(_muted("No agent yet (shells have no permissions to show)."))
	else:
		var grid := GridContainer.new()
		grid.columns = 8
		grid.add_theme_constant_override("h_separation", 22)
		grid.add_theme_constant_override("v_separation", 8)
		perms_box.add_child(grid)
		for h in ["Agent", "Group", "Level", "Files", "Shell", "Git push", "Merge · rebase", ""]:
			var hl := _muted(h)
			hl.add_theme_font_size_override("font_size", 12)
			grid.add_child(hl)
		for a in agents:
			var gr: Dictionary = a.get("git_rights", {})
			var lv := str(a.get("level", "auto"))
			var acc := str(a.get("access", "open"))
			var name := Label.new()
			name.text = ("✻ " if str(a["tool"]) == "claude" else "◎ ") + str(a["name"]) + ("  ↻" if a.get("level_pending", false) else "")
			name.tooltip_text = "A new setting waits for the end of its turn" if a.get("level_pending", false) else str(a.get("state", ""))
			name.mouse_filter = Control.MOUSE_FILTER_PASS
			grid.add_child(name)
			grid.add_child(_muted(str(a.get("grp", "")) if str(a.get("grp", "")) != "" else ("under the orchestrator" if str(a.get("parent", "")) != "" else "—")))
			var lvl := Label.new()
			lvl.text = str(LEVELS.get(lv, [lv])[0]).get_slice(" (", 0)
			if lv == "full":
				lvl.add_theme_color_override("font_color", AmTheme.col("WARM"))
			grid.add_child(lvl)
			var dirs := (a.get("extra_dirs", []) as Array).size()
			grid.add_child(_muted(str(ACCESS.get(acc, [acc])[0]).get_slice(" (", 0) + ("  +%d folder%s" % [dirs, "s" if dirs > 1 else ""] if dirs > 0 else "")))
			grid.add_child(_muted("■ contained" if a.get("os_sandbox", false) else ("—" if str(a["tool"]) == "claude" else "its own")))
			var yes_no := func(v: bool) -> Label:
				var l := Label.new()
				l.text = "yes" if v else "no"
				l.add_theme_color_override("font_color", AmTheme.col("WARM") if v else AmTheme.col("MUTED"))
				return l
			if str(a["tool"]) == "claude":
				grid.add_child(yes_no.call(bool(gr.get("push", false))))
				grid.add_child(yes_no.call(bool(gr.get("merge", false))))
			else:
				grid.add_child(_muted("—"))
				grid.add_child(_muted("—"))
			var edit := Button.new()
			edit.text = "Edit…"
			var aid := str(a["id"])
			edit.pressed.connect(func() -> void: _open_permissions(aid))
			grid.add_child(edit)
	var groups: Array = r.get("groups", [])
	if not groups.is_empty():
		var gt := Label.new()
		gt.text = "Group defaults (for new sessions)"
		gt.add_theme_font_override("font", AmTheme.ui_font(650))
		perms_box.add_child(gt)
		for g in groups:
			var lv := str(g.get("level", ""))
			var acc := str(g.get("access", ""))
			perms_box.add_child(_muted("%s  ·  level: %s  ·  files: %s   (right click the group to change)" % [str(g["name"]),
				str(LEVELS.get(lv, ["auto"])[0]).get_slice(" (", 0) if lv != "" else "auto", str(ACCESS.get(acc, ["open"])[0]).get_slice(" (", 0) if acc != "" else "open"]))


func _usage_view() -> Control:
	var scroll := ScrollContainer.new()
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	usage_box = VBoxContainer.new()
	usage_box.size_flags_horizontal = SIZE_EXPAND_FILL
	usage_box.add_theme_constant_override("separation", 12)
	scroll.add_child(usage_box)
	return scroll


static func _tok(n: int) -> String:
	if n >= 1_000_000:
		return "%.1fM" % (n / 1_000_000.0)
	if n >= 1000:
		return "%.1fk" % (n / 1000.0)
	return str(n)


func _load_usage() -> void:
	var r := await engine.call_api("GET", "/usage", null, true, 60.0)  # it reads the agents' own logs: a lot of them takes a while
	if r.has("error") or usage_box == null or not is_instance_valid(usage_box):
		return
	for c in usage_box.get_children():
		c.queue_free()
	var title := Label.new()
	title.text = "Usage · tokens"
	title.add_theme_font_size_override("font_size", 18)
	title.add_theme_font_override("font", AmTheme.ui_font(650))
	usage_box.add_child(title)
	var note := _muted(str(r.get("note", "")))
	note.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	usage_box.add_child(note)
	var tools: Dictionary = r.get("tools", {})
	var totals := HBoxContainer.new()
	totals.add_theme_constant_override("separation", 12)
	usage_box.add_child(totals)
	for t in [["claude", "✻ Claude Code"], ["codex", "◎ Codex"]]:
		var tile := PanelContainer.new()
		tile.add_theme_stylebox_override("panel", AmTheme.box(AmTheme.col("PANEL"), 10, AmTheme.col("BORDER"), 1, 14))
		var tv := VBoxContainer.new()
		tile.add_child(tv)
		tv.add_child(_muted(t[1]))
		var big := Label.new()
		big.text = _tok(int(tools.get(t[0], 0)))
		big.add_theme_font_size_override("font_size", 28)
		big.add_theme_font_override("font", AmTheme.ui_font(650))
		tv.add_child(big)
		tv.add_child(_muted("tokens, all sessions"))
		totals.add_child(tile)
	# tokens per day: one series, thin bars on a shared baseline, a value on hover
	var days: Array = (r.get("days", []) as Array).slice(maxi(0, (r.get("days", []) as Array).size() - 21))
	if not days.is_empty():
		usage_box.add_child(_muted("Tokens per day (last %d days with activity)" % days.size()))
		var chart := HBoxContainer.new()
		chart.custom_minimum_size = Vector2(0, 160)
		chart.add_theme_constant_override("separation", 4)
		chart.alignment = BoxContainer.ALIGNMENT_BEGIN
		var top := 1
		for d in days:
			top = maxi(top, int(d["total"]))
		for d in days:
			var col := VBoxContainer.new()
			col.custom_minimum_size = Vector2(34, 160)
			col.alignment = BoxContainer.ALIGNMENT_END
			var bar := Panel.new()
			var sb := StyleBoxFlat.new()
			sb.bg_color = AmTheme.col("INFO")
			sb.corner_radius_top_left = 4
			sb.corner_radius_top_right = 4
			bar.add_theme_stylebox_override("panel", sb)
			bar.custom_minimum_size = Vector2(26, maxf(2.0, 130.0 * int(d["total"]) / top))
			bar.size_flags_horizontal = SIZE_SHRINK_CENTER
			bar.tooltip_text = "%s · %s tokens (in %s, out %s, cache read %s, cache write %s)" % [d["day"], _tok(int(d["total"])), _tok(int(d.get("input", 0))), _tok(int(d.get("output", 0))), _tok(int(d.get("cache_read", 0))), _tok(int(d.get("cache_write", 0)))]
			col.add_child(bar)
			var dl := Label.new()
			dl.text = str(d["day"]).substr(5)
			dl.add_theme_font_size_override("font_size", 10)
			dl.add_theme_color_override("font_color", AmTheme.col("FAINT"))
			dl.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
			col.add_child(dl)
			chart.add_child(col)
		usage_box.add_child(chart)
	# per session
	var grid := GridContainer.new()
	grid.columns = 6
	grid.add_theme_constant_override("h_separation", 22)
	grid.add_theme_constant_override("v_separation", 6)
	usage_box.add_child(grid)
	for h in ["Session", "Total", "Input", "Output", "Cache read", "Cache write"]:
		var hl := _muted(h)
		hl.add_theme_font_size_override("font_size", 12)
		grid.add_child(hl)
	for s0 in r.get("sessions", []):
		var tk: Dictionary = s0["tokens"]
		var name := Label.new()
		name.text = "%s %s%s" % [SessionCard.TOOL_BADGE.get(str(s0["tool"]), ["•"])[0], s0["name"], ("   (no log found)" if int(s0["logs_found"]) == 0 else "")]
		grid.add_child(name)
		for v in [s0["total"], tk.get("input", 0), tk.get("output", 0), tk.get("cache_read", 0), tk.get("cache_write", 0)]:
			var vl := Label.new()
			vl.text = _tok(int(v))
			vl.add_theme_font_override("font", font)
			vl.add_theme_font_size_override("font_size", 13)
			grid.add_child(vl)


# ------------------------------------------------------------------ ⌁ MCP (Loop 49a)
## Owner, 2026-11-15: « J'aimerais ça être capable de le brancher en MCP… de partir une session avec. Puis même que ça
## soit scalable ». The page: four tiles, a drawn card per server with what can be done with it, and the form to add one.
# ------------------------------------------------------------------ tunnels (Loop 59): the module in app/modules/tunnels
var tunnels_panel = null


func _tunnels_view() -> Control:
	var scroll := ScrollContainer.new()
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	tunnels_panel = TunnelsPanel.new(TunnelsService.new(engine), _toast, _ask_name)
	scroll.add_child(tunnels_panel)
	tunnels_panel.reload()
	return scroll


## A confirmation that needs a name typed back (a tunnel's): done(typed) runs only on OK.
func _ask_name(text: String, name: String, done: Callable) -> void:
	var d := ConfirmationDialog.new()
	d.title = "Confirm"
	var v := VBoxContainer.new()
	var l := Label.new()
	l.text = text
	l.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	l.custom_minimum_size.x = 420
	v.add_child(l)
	var e := LineEdit.new()
	e.placeholder_text = name
	v.add_child(e)
	d.add_child(v)
	d.get_ok_button().disabled = true
	e.text_changed.connect(func(t: String) -> void: d.get_ok_button().disabled = t.strip_edges() != name)
	d.confirmed.connect(func() -> void: done.call(e.text.strip_edges()))
	d.visibility_changed.connect(func() -> void:
		if not d.visible:
			d.queue_free())
	add_child(d)
	d.popup_centered()
	e.grab_focus()


func _mcp_view() -> Control:
	var scroll := ScrollContainer.new()
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	mcp_box = VBoxContainer.new()
	mcp_box.size_flags_horizontal = SIZE_EXPAND_FILL
	mcp_box.add_theme_constant_override("separation", 12)
	scroll.add_child(mcp_box)
	if mcp_last.is_empty():
		mcp_box.add_child(SandboxWidgets.Loading.new("Reading your MCP servers…", 300.0))
	return scroll


func _load_mcp() -> void:
	var r := await engine.call_api("GET", "/mcp")
	if r.has("error"):
		_toast(str(r["error"]))
		return
	mcp_last = r.get("servers", [])
	_render_mcp()


func _render_mcp() -> void:
	if mcp_box == null or not is_instance_valid(mcp_box) or view != "mcp":
		return
	for c in mcp_box.get_children():
		mcp_box.remove_child(c)
		c.queue_free()
	var title := Label.new()
	title.text = "MCP servers"
	title.add_theme_font_size_override("font_size", 18)
	title.add_theme_font_override("font", AmTheme.ui_font(650))
	mcp_box.add_child(title)
	var intro := _muted("Servers that give agents more tools, added once: by its address (over HTTPS), or by the command that starts it on this computer. Each one goes to the sessions where you tick it, or to every agent session. Adding one sends nothing; Test talks to it. Agent Manager's own servers (agent-manager, the Second Brain) are always there.")
	intro.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	mcp_box.add_child(intro)
	mcp_box.add_child(RepoWidgets.Tiles.new(McpView.tiles(mcp_last, sessions)))
	var now := Time.get_unix_time_from_system()
	for s in mcp_last:
		mcp_box.add_child(_mcp_card(s, now))
	if mcp_last.is_empty():
		var none := _muted("No server yet. Paste an address below, like the one of loop0 (https://…/mcp), then Test it.")
		none.add_theme_color_override("font_color", AmTheme.col("FAINT"))
		mcp_box.add_child(none)
	mcp_box.add_child(_mcp_form())


func _mcp_card(s: Dictionary, now: float) -> Control:
	var name := str(s["name"])
	var card := PanelContainer.new()
	card.add_theme_stylebox_override("panel", AmTheme.box(AmTheme.col("PANEL"), 10, AmTheme.col("BORDER"), 1, 8))
	var v := VBoxContainer.new()
	card.add_child(v)
	var drawn = McpWidgets.Card.new(s, McpView.users(s, sessions))
	drawn.name = "Mcp_" + name
	if mcp_testing.has(name):
		drawn.set_testing(true)
	v.add_child(drawn)
	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 8)
	v.add_child(row)
	var w := _muted(McpView.words(s, now))
	w.add_theme_font_size_override("font_size", 11)
	w.size_flags_horizontal = SIZE_EXPAND_FILL
	w.clip_text = true
	w.tooltip_text = w.text
	row.add_child(w)
	var test := _small("Test", func() -> void: _mcp_test(name, drawn), "Talk to it now: does it answer, what tools and prompts does it offer, how fast")
	test.disabled = mcp_testing.has(name)
	row.add_child(test)
	var every := CheckBox.new()
	every.text = "Every agent session"
	every.add_theme_font_size_override("font_size", 12)
	every.button_pressed = bool(s.get("everywhere", false))
	every.tooltip_text = "On: every Claude Code or Codex session gets it from its next start. Off: only those where it is ticked."
	every.toggled.connect(func(on: bool) -> void:
		var res := await engine.call_api("POST", "/mcp/%s/everywhere" % name, {"on": on})
		_toast(str(res["error"]) if res.has("error") else ("%s goes to every agent session from its next start" % name if on else "%s goes only where it is ticked" % name))
		await _load_mcp())
	row.add_child(every)
	var give := OptionButton.new()   # tick it for a session that does not have it, from that session's next start
	give.add_item("Give to a session…")
	for x in sessions:
		if str(x.get("tool", "")) in ["claude", "codex"] and (str(x.get("cwd", "")) != "/work" or bool(s.get("remote", false))) and not (name in (x.get("mcps", []) as Array)):
			give.add_item(str(x["name"]))
			give.set_item_metadata(give.item_count - 1, str(x["id"]))
	give.disabled = give.item_count < 2 or bool(s.get("everywhere", false))
	give.item_selected.connect(func(i: int) -> void:
		if i == 0:
			return
		var sid := str(give.get_item_metadata(i))
		var have: Array = (_session(sid).get("mcps", []) as Array).duplicate()
		have.append(name)
		var res := await engine.call_api("POST", "/sessions/%s/mcps" % sid, {"names": have})
		_toast(str(res["error"]) if res.has("error") else "%s goes to « %s » from its next start (Restart it to give it now)" % [name, _session(sid).get("name", "")])
		await refresh()
		await _load_mcp())
	row.add_child(give)
	row.add_child(_small("▶ Start a session with it…", func() -> void:
		await _open_new("", "claude", name, McpView.first_prompt(s, "")),
		"New session with this server ticked, and its prompt to begin as the first message when it has one"))
	row.add_child(_small("Remove…", func() -> void:
		_confirm("Remove the MCP server %s from the list?\nSessions no longer get it from their next start; an agent already running keeps it until then." % name, func() -> void:
			await engine.call_api("POST", "/mcp/%s/remove" % name, {})
			await refresh()
			await _load_mcp())))
	return card


func _mcp_test(name: String, drawn: Variant) -> void:
	mcp_testing[name] = true
	if is_instance_valid(drawn):
		drawn.set_testing(true)
	var res := await engine.call_api("POST", "/mcp/%s/test" % name, {}, true, 30.0)
	mcp_testing.erase(name)
	if res.has("error"):
		_toast(str(res["error"]))
	else:
		var t: Dictionary = res.get("last_test", {})
		_toast(("%s answered in %d ms: %s" % [name, int(t.get("ms", 0)), McpView.offers(t)]) if bool(t.get("ok", false)) else ("%s did not answer: %s" % [name, str(t.get("error", ""))]))
	await _load_mcp()


func _mcp_form() -> Control:
	var box := VBoxContainer.new()
	box.add_theme_constant_override("separation", 6)
	var head := Label.new()
	head.text = "Add a server"
	head.add_theme_font_override("font", AmTheme.ui_font(650))
	box.add_child(head)
	var form := HBoxContainer.new()
	form.add_theme_constant_override("separation", 8)
	box.add_child(form)
	var fname := LineEdit.new()
	fname.placeholder_text = "name (like loop0)"
	fname.custom_minimum_size = Vector2(170, 0)
	form.add_child(fname)
	var fwhere := LineEdit.new()
	fwhere.placeholder_text = "https://…/mcp, or the command that starts it (npx -y …)"
	fwhere.size_flags_horizontal = SIZE_EXPAND_FILL
	form.add_child(fwhere)
	var fnote := LineEdit.new()
	fnote.placeholder_text = "a note (what it is for)"
	fnote.custom_minimum_size = Vector2(200, 0)
	form.add_child(fnote)
	var fevery := CheckBox.new()
	fevery.text = "every agent session"
	fevery.add_theme_font_size_override("font_size", 12)
	form.add_child(fevery)
	var hint := _muted("")
	hint.add_theme_font_size_override("font_size", 11)
	hint.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	fname.text_changed.connect(func(text: String) -> void:
		var tidy := McpView.tidy_name(text)
		if tidy != text:
			var at := fname.caret_column
			fname.text = tidy
			fname.caret_column = mini(at, tidy.length())
		hint.text = McpView.name_problem(tidy) if tidy != "" else "")
	fwhere.text_changed.connect(func(text: String) -> void:
		hint.text = McpView.address_problem(text) if text.strip_edges() != "" else "")
	var add := func() -> void:
		var problem := McpView.name_problem(fname.text)
		if problem == "":
			problem = McpView.address_problem(fwhere.text)
		if problem != "":
			hint.text = problem
			return
		var where := fwhere.text.strip_edges()
		var body := {"name": fname.text, "note": fnote.text, "everywhere": fevery.button_pressed}
		body["url" if McpView.is_address(where) else "command"] = where
		var res := await engine.call_api("POST", "/mcp", body)
		if res.has("error"):
			hint.text = str(res["error"])
			return
		_toast("Added: %s. Testing it…" % fname.text)
		mcp_last = (mcp_last.duplicate() + [res])
		_render_mcp()
		if str(res.get("kind", "")) == "http":
			await _mcp_test(str(res["name"]), null)
	form.add_child(_small("+ Add", func() -> void:
		var where := fwhere.text.strip_edges()
		var remote := McpView.is_address(where) and not (McpView.host_of(where) in McpView.LOCAL)
		if remote:
			_confirm("Add %s, on the internet?\nThe sessions you give it to will send it what their agent asks it (the text of a request, sometimes your files' content). Agent Manager tests it once now, when you confirm." % McpView.host_of(where), add)
		else:
			add.call()))
	box.add_child(hint)
	return box


## New session: one box per MCP server, the one asked for ticked; the words under them say who gets what.
func _fill_mcp_boxes(pre := "") -> void:
	for c in f_mcps.get_children():
		c.queue_free()
	var r := await engine.call_api("GET", "/mcp")
	var servers: Array = r.get("servers", [])
	mcp_form_servers = servers
	if servers.is_empty():
		f_mcps_words.text = "None of yours: add some in ⌁ MCP, then tick the ones a session needs."
		return
	for s in servers:
		var cb := CheckBox.new()
		cb.text = str(s["name"])
		cb.button_pressed = str(s["name"]) == pre
		cb.disabled = bool(s.get("everywhere", false))
		if cb.disabled:
			cb.button_pressed = true
			cb.tooltip_text = "Given to every agent session (⌁ MCP)"
		cb.toggled.connect(func(_on: bool) -> void: _mcp_words())
		f_mcps.add_child(cb)
	_mcp_words()


## The words under New session's MCP boxes, for where it will run (Loop 49b: a cloud machine gets those on the internet).
func _mcp_words() -> void:
	if f_mcps_words == null:
		return
	var cloud := f_where != null and f_where.item_count > 0 and str(f_where.get_selected_metadata()) == "sandbox"
	f_mcps_words.text = McpView.session_words(_ticked_mcps(), mcp_form_servers, cloud)
	if f_first != null:   # a first message is not given in a cloud machine yet
		f_first.editable = not cloud
		f_first.placeholder_text = "not on a cloud machine yet: write it in its terminal once it has started" if cloud else "optional: what the agent starts with, like /mcp__loop0__start \"my idea\""


func _ticked_mcps() -> Array:
	if f_mcps == null:
		return []
	var out := []
	for c in f_mcps.get_children():
		if c is CheckBox and (c as CheckBox).button_pressed and not (c as CheckBox).disabled and not c.is_queued_for_deletion():
			out.append((c as CheckBox).text)
	return out


# ------------------------------------------------------------------ keys (Loop 10)
## New session: one box per secret of the vault, none ticked; the words under them say who gets what.
func _fill_secret_boxes() -> void:
	for c in f_secrets.get_children():
		c.queue_free()
	var r := await engine.call_api("GET", "/secrets")
	var names: Array = (r.get("secrets", []) as Array).map(func(x: Dictionary) -> String: return str(x["name"]))
	if names.is_empty():
		f_secrets_words.text = "The vault is empty: add secrets under Keys › Secrets, then tick the ones a session needs."
		return
	for n in names:
		var cb := CheckBox.new()
		cb.text = n
		cb.toggled.connect(func(_on: bool) -> void: f_secrets_words.text = SecretView.session_words(_ticked_secrets()))
		f_secrets.add_child(cb)
	f_secrets_words.text = SecretView.session_words([])


func _ticked_secrets() -> Array:
	if f_secrets == null:   # Loop 43: a cloud sandbox's session may be given secrets too (they reach its machine)
		return []
	var out := []
	for c in f_secrets.get_children():
		if c is CheckBox and (c as CheckBox).button_pressed and not c.is_queued_for_deletion():
			out.append((c as CheckBox).text)
	return out


## Keys › Secrets (Loop 39): the tiles, a drawn card per secret with what can be done with it, and the form to add one.
func _load_secrets(into: VBoxContainer) -> int:
	var r := await engine.call_api("GET", "/secrets")
	if into == null or not is_instance_valid(into):
		return 0
	if r.has("error"):
		into.add_child(_muted(str(r["error"])))
		return 0
	var now := Time.get_unix_time_from_system()
	into.add_child(RepoWidgets.Tiles.new(SecretView.tiles(r, sessions, now)))
	var encrypted := str(r.get("protection", "")).begins_with("Windows")
	for x in r.get("secrets", []):
		var name := str(x["name"])
		var held := SecretView.holders(name, sessions)
		var card := PanelContainer.new()
		card.add_theme_stylebox_override("panel", AmTheme.box(AmTheme.col("PANEL"), 10, AmTheme.col("BORDER"), 1, 8))
		var v := VBoxContainer.new()
		card.add_child(v)
		var drawn = SecretWidgets.Card.new(x, held, SecretView.days(r.get("journal", []), name, now), encrypted)
		drawn.name = "Secret_" + name
		v.add_child(drawn)
		var row := HBoxContainer.new()
		row.add_theme_constant_override("separation", 8)
		v.add_child(row)
		var w := _muted(SecretView.words(x, held, now))
		w.add_theme_font_size_override("font_size", 11)
		w.size_flags_horizontal = SIZE_EXPAND_FILL
		w.clip_text = true
		row.add_child(w)
		var give := OptionButton.new()   # give it to a session that does not have it, from that session's next start
		give.add_item("Give to a session…")
		for s in sessions:
			if str(s.get("cwd", "")) != "/work" and not (name in (s.get("secrets", []) as Array)):
				give.add_item(str(s["name"]))
				give.set_item_metadata(give.item_count - 1, str(s["id"]))
		give.disabled = give.item_count < 2
		give.item_selected.connect(func(i: int) -> void:
			if i == 0:
				return
			var sid := str(give.get_item_metadata(i))
			var have: Array = (_session(sid).get("secrets", []) as Array).duplicate()
			have.append(name)
			var res := await engine.call_api("POST", "/sessions/%s/secrets" % sid, {"names": have})
			_toast(str(res["error"]) if res.has("error") else "%s goes to « %s » from its next start (Restart it to give it now)" % [name, _session(sid).get("name", "")])
			await refresh()
			await _load_keys())
		row.add_child(give)
		if not held.is_empty():
			var back := OptionButton.new()
			back.add_item("Take back from…")
			for h in held:
				back.add_item(str(h["name"]))
				back.set_item_metadata(back.item_count - 1, str(h["id"]))
			back.item_selected.connect(func(i: int) -> void:
				if i == 0:
					return
				var sid := str(back.get_item_metadata(i))
				var have: Array = (_session(sid).get("secrets", []) as Array).filter(func(n) -> bool: return str(n) != name)
				var res := await engine.call_api("POST", "/sessions/%s/secrets" % sid, {"names": have})
				_toast(str(res["error"]) if res.has("error") else "« %s » no longer gets %s from its next start: a program already running keeps what it had" % [_session(sid).get("name", ""), name])
				await refresh()
				await _load_keys())
			row.add_child(back)
		var edit := LineEdit.new()
		edit.secret = true
		edit.placeholder_text = "a new value"
		edit.custom_minimum_size = Vector2(150, 0)
		row.add_child(edit)
		row.add_child(_small("Replace", func() -> void:
			var value := edit.text
			edit.text = ""
			var res := await engine.call_api("POST", "/secrets", {"name": name, "value": value}, true, 60.0)
			_toast(str(res.get("error", "Replaced: %s (encrypted). Sessions get it at their next start." % name)))
			await _load_keys(), "Replace its value; the sessions given it get the new one when they start again"))
		row.add_child(_small("Delete…", func() -> void:
			_confirm("Delete the secret %s from this computer?
The sessions given it no longer get it from their next start; a program already running keeps what it had." % name, func() -> void:
				await engine.call_api("DELETE", "/secrets/" + name)
				await _load_keys())))
		into.add_child(card)
	# the form: a name, the value (hidden as it is typed), a note
	var form := HBoxContainer.new()
	form.add_theme_constant_override("separation", 8)
	var fname := LineEdit.new()
	fname.placeholder_text = "NAME (like ELEVENLABS_API_KEY)"
	fname.custom_minimum_size = Vector2(260, 0)
	form.add_child(fname)
	var fvalue := LineEdit.new()
	fvalue.secret = true
	fvalue.placeholder_text = "the value: hidden, never shown again"
	fvalue.size_flags_horizontal = SIZE_EXPAND_FILL
	form.add_child(fvalue)
	var fnote := LineEdit.new()
	fnote.placeholder_text = "a note (what it is for)"
	fnote.custom_minimum_size = Vector2(220, 0)
	form.add_child(fnote)
	var hint := _muted("")
	hint.add_theme_font_size_override("font_size", 11)
	fname.text_changed.connect(func(text: String) -> void:
		var tidy := SecretView.tidy_name(text)
		if tidy != text:
			var at := fname.caret_column
			fname.text = tidy
			fname.caret_column = mini(at, tidy.length())
		hint.text = SecretView.name_problem(tidy) if tidy != "" else "")
	form.add_child(_small("+ Add the secret", func() -> void:
		var problem := SecretView.name_problem(fname.text)
		if problem != "":
			hint.text = problem
			return
		var value := fvalue.text
		fvalue.text = ""
		var res := await engine.call_api("POST", "/secrets", {"name": fname.text, "value": value, "note": fnote.text}, true, 60.0)
		if res.has("error"):
			hint.text = str(res["error"])
			return
		_toast("Kept: %s (encrypted). Give it to a session, or tick it in New session." % fname.text)
		await _load_keys()))
	into.add_child(form)
	into.add_child(hint)
	return (r.get("secrets", []) as Array).size()


func _keys_view() -> Control:
	# it scrolls, like the other pages: its third step (the vault, « Give to a session… ») and the Brain's keys sit
	# below the first two steps, out of a window's height (owner, 2026-12-09: « je peux pas scroller down »)
	var scroll := ScrollContainer.new()
	scroll.name = "KeysScroll"
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	var v := VBoxContainer.new()
	v.size_flags_horizontal = SIZE_EXPAND_FILL
	v.add_theme_constant_override("separation", 12)
	scroll.add_child(v)
	var title := Label.new()
	title.text = "Keys"
	title.add_theme_font_size_override("font_size", 18)
	title.add_theme_font_override("font", AmTheme.ui_font(650))
	v.add_child(title)
	var intro := _muted("Three steps, each one only when you want what it opens. Every key is encrypted on this computer, never shown again, never written to a log, and read only when the feature that needs it runs.")
	intro.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	v.add_child(intro)
	keys_list = VBoxContainer.new()
	keys_list.add_theme_constant_override("separation", 0)
	v.add_child(keys_list)
	return scroll


## One step of the Keys page: the rail (its number, done or waiting) on the left; its title, its pill, what it opens
## and how to get the key on the right, then its body (the key cards, or the vault).
func _key_step(n: int, state: String, last: bool, title: String, pill: String, lines: Array, body: Control) -> Control:
	var row := HBoxContainer.new()
	row.name = "KeyStep%d" % n
	row.add_theme_constant_override("separation", 14)
	row.add_child(KeyWidgets.StepRail.new(n, state, last))
	var col := VBoxContainer.new()
	col.add_theme_constant_override("separation", 6)
	col.size_flags_horizontal = SIZE_EXPAND_FILL
	row.add_child(col)
	var top := HBoxContainer.new()
	top.add_theme_constant_override("separation", 10)
	col.add_child(top)
	var t := Label.new()
	t.text = title
	t.add_theme_font_size_override("font_size", 17)
	t.add_theme_font_override("font", AmTheme.ui_font(650))
	top.add_child(t)
	var p := Label.new()
	p.text = pill
	p.add_theme_font_size_override("font_size", 12)
	p.add_theme_color_override("font_color", AmTheme.col("MINT") if state == "done" else AmTheme.col("FAINT"))
	top.add_child(p)
	for line in lines:
		var l := _muted(str(line))
		l.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		col.add_child(l)
	col.add_child(body)
	var pad := Control.new()  # room before the next step, the rail's line runs through it
	pad.custom_minimum_size = Vector2(0, 18)
	col.add_child(pad)
	return row


func _load_keys() -> void:
	var r := await engine.call_api("GET", "/keys")
	if r.has("error") or keys_list == null or not is_instance_valid(keys_list):
		return
	for c in keys_list.get_children():
		c.queue_free()
	var by := {}
	for k in r["keys"]:
		by[str(k["name"])] = k
	var prot := _muted("Protection on this computer: " + str(r.get("protection", "")))
	prot.add_theme_font_size_override("font_size", 12)
	keys_list.add_child(prot)
	var gap := Control.new()
	gap.custom_minimum_size = Vector2(0, 10)
	keys_list.add_child(gap)
	# 1. the voice: the OpenAI key transcribes what you say
	var b1 := VBoxContainer.new()
	if by.has("openai"):
		b1.add_child(_key_card(by["openai"]))
	var s1 := KeyWidgets.step_state(by, ["openai"])
	keys_list.add_child(_key_step(1, s1, false, "Voice dictation", "● ready" if s1 == "done" else "○ the voice waits for this key", [
		"Hold %s and speak: when you let go, the sound goes to OpenAI with your own key, comes back as text and is written into the session. Hold %s for a voice command instead." % [key_text("dictate"), key_text("command")],
		"Get a key on platform.openai.com › API keys, then paste it here. Each minute of speech is billed to your OpenAI account. Without it everything else works; only the voice waits. The same key lets Codex work in a cloud sandbox."], b1))
	# 2. cloud sandboxes: the Fly.io token, and an Anthropic key if Claude Code should work in them
	var b2 := VBoxContainer.new()
	b2.add_theme_constant_override("separation", 8)
	for n in ["fly", "anthropic"]:
		if by.has(n):
			b2.add_child(_key_card(by[n]))
	var s2 := KeyWidgets.step_state(by, ["fly"], true)
	keys_list.add_child(_key_step(2, s2, false, "Cloud sandboxes", "● ready" if s2 == "done" else "○ only if you want Sandboxes", [
		"A cloud sandbox is a Fly.io machine for one session, an extension of your localhost: its ports come back to this computer through an SSH tunnel. It runs on your own Fly.io account, billed by Fly.io for the time it runs.",
		"Make a token in your Fly.io dashboard (Tokens), or with « fly tokens create org », and paste it below. The Anthropic key is for Claude Code inside a sandbox; the OpenAI key from step 1 serves Codex there."], b2))
	# 3. your projects' secrets, and dotenvx
	var b3 := VBoxContainer.new()
	b3.add_theme_constant_override("separation", 10)
	var kept: int = await _load_secrets(b3)
	if keys_list == null or not is_instance_valid(keys_list):
		return
	keys_list.add_child(_key_step(3, "done" if kept > 0 else "optional", true, "Your projects' secrets, with dotenvx", "an ElevenLabs key, a GitHub token, a dotenvx private key", [
		"dotenvx keeps a project's .env encrypted: the file can be committed, and only its private key opens it. Keep that private key here as DOTENV_PRIVATE_KEY (or DOTENV_PRIVATE_KEY_PRODUCTION…), give it to a session, and « dotenvx run -- python script.py » works as it is. Agent Manager does not install dotenvx.",
		"Why here and not in a file: a key in a file of WSL can be read by every agent. A secret kept here is %s and goes only to the sessions you give it to, in their program's environment when it starts: not in a file, not in tmux, not on a command line." % ("encrypted for your Windows user (DPAPI)" if str(r.get("protection", "")).begins_with("Windows") else "protected by its file's permissions only (no Windows here to encrypt it)"),
		"What it does not do: an agent can read, and print, what it is given. The vault keeps a key from being everywhere; it is not a wall between agents."], b3))
	var gap2 := Control.new()
	gap2.custom_minimum_size = Vector2(0, 16)
	keys_list.add_child(gap2)
	await _load_brain_keys()


## The Second Brain keys Agent Manager made (one per session or sandbox): what uses each one; unused ones can be
## revoked, one by one or all at once, always confirmed. A key in use goes away with its session or sandbox.
func _load_brain_keys() -> void:
	var r := await engine.call_api("GET", "/brain/keys", null, true, 30.0)
	if keys_list == null or not is_instance_valid(keys_list):
		return
	var t := Label.new()
	t.text = "Second Brain keys made by Agent Manager"
	t.add_theme_font_size_override("font_size", 15)
	t.add_theme_font_override("font", AmTheme.ui_font(650))
	keys_list.add_child(t)
	if r.has("error"):
		keys_list.add_child(_muted(str(r["error"])))
		return
	keys_list.add_child(await _brain_trust_row())
	var keys: Array = r.get("keys", [])
	var unused: Array = keys.filter(func(k): return str(k["used_by"]) == "")
	keys_list.add_child(_muted("%d keys · %d in use · %d unused. A key in use goes away when its session or sandbox is removed." % [keys.size(), keys.size() - unused.size(), unused.size()]))
	if not unused.is_empty():
		var all_btn := _small("Revoke the %d unused keys…" % unused.size(), func() -> void:
			_confirm("Revoke %d Second Brain keys nothing uses any more?\n%s" % [unused.size(), "\n".join(unused.map(func(k): return "• %s (%s)" % [k["name"], k["id"]]))], func() -> void:
				for k in unused:
					await engine.call_api("POST", "/brain/keys/%s/revoke" % k["id"], {"confirmed": true}, true, 30.0)
				_toast("Revoked")
				await _load_keys()))
		all_btn.size_flags_horizontal = SIZE_SHRINK_BEGIN
		keys_list.add_child(all_btn)
	for k in keys:
		var row := HBoxContainer.new()
		row.add_theme_constant_override("separation", 10)
		var used := str(k["used_by"])
		var dot := Label.new()
		dot.text = "●" if used != "" else "○"
		dot.add_theme_color_override("font_color", AmTheme.col("MINT") if used != "" else AmTheme.col("FAINT"))
		row.add_child(dot)
		var n := Label.new()
		n.text = str(k["name"]).trim_prefix("Agent Manager · ")
		n.custom_minimum_size = Vector2(260, 0)
		row.add_child(n)
		var info := _muted(("⚡ files directly   ·   " if bool(k.get("direct", false)) else "") + ("used by " + used if used != "" else "unused") + "   ·   " + str(int(k.get("calls", 0) if k.get("calls") != null else 0)) + " calls" + ("   ·   last seen " + str(k["last_seen"]).substr(0, 16).replace("T", " ") if k.get("last_seen") else ""))
		info.size_flags_horizontal = SIZE_EXPAND_FILL
		row.add_child(info)
		if used == "":
			var cid := str(k["id"])
			var kname := str(k["name"])
			row.add_child(_small("Revoke…", func() -> void:
				_confirm("Revoke the Second Brain key « %s »?\nWhatever still holds it can no longer read or propose." % kname, func() -> void:
					var res := await engine.call_api("POST", "/brain/keys/%s/revoke" % cid, {"confirmed": true}, true, 30.0)
					_toast(str(res["error"]) if res.has("error") else "Revoked")
					await _load_keys())))
		keys_list.add_child(row)


# Loop 51d: the trust given to Agent Manager's keys. Off by default; on, the keys of NEW documenting sessions file their
# journals and notes without waiting (new items only: never a change, a move or a deletion); off again, taken back from all.
func _brain_trust_row() -> Control:
	var tr := await engine.call_api("GET", "/brain/trust", null, true, 30.0)
	var box := VBoxContainer.new()
	box.add_theme_constant_override("separation", 2)
	var cb := CheckButton.new()
	cb.text = "Documenting sessions file their journals and notes without waiting for you"
	cb.button_pressed = bool(tr.get("direct", false))
	cb.disabled = tr.has("error")
	box.add_child(cb)
	var why := _muted("Off by default. On: the Second Brain keys of sessions started from now on that document themselves file new items directly (the archivist still files them by your rules, and Undo works). Never a change, a move or a deletion: those stay impossible for them. Existing keys do not change. Off again: taken back from every key at once. %d key(s) file directly now." % int(tr.get("keys_direct", 0)))
	why.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	why.add_theme_font_size_override("font_size", 12)
	box.add_child(why)
	cb.toggled.connect(func(on: bool) -> void:
		if on:
			cb.set_pressed_no_signal(false)
			_confirm("Let documenting sessions file their journals and notes in the Second Brain without waiting for your approval?\nNew items only, from sessions started from now on; never a change or a deletion. You can turn it off at any time.", func() -> void:
				var res := await engine.call_api("POST", "/brain/trust", {"direct": true, "confirmed": true}, true, 30.0)
				_toast(str(res["error"]) if res.has("error") else "On: new documenting sessions file directly")
				await _load_keys())
		else:
			var res := await engine.call_api("POST", "/brain/trust", {"direct": false}, true, 30.0)
			var failed: Array = res.get("failed", [])
			_toast(str(res["error"]) if res.has("error") else ("Off: every key waits for your approval again" if failed.is_empty() else "Off, but the Brain did not answer for: " + ", ".join(failed)))
			await _load_keys())
	return box


func _key_card(k: Dictionary) -> Control:
	var name := str(k["name"])
	var card := PanelContainer.new()
	var is_set := bool(k["set"])
	card.add_theme_stylebox_override("panel", AmTheme.box(AmTheme.col("PANEL"), 10, AmTheme.col("MINT") if is_set else AmTheme.col("BORDER"), 1, 14))
	var v := VBoxContainer.new()
	card.add_child(v)
	var top := HBoxContainer.new()
	v.add_child(top)
	var l := Label.new()
	l.text = str(k["label"])
	l.add_theme_font_size_override("font_size", 15)
	l.add_theme_font_override("font", AmTheme.ui_font(650))
	top.add_child(l)
	var st := Label.new()
	st.text = ("   ● set on " + _date(float(k["set_at"]))) if is_set else "   ○ not set"
	st.add_theme_color_override("font_color", AmTheme.col("MINT") if is_set else AmTheme.col("FAINT"))
	st.add_theme_font_size_override("font_size", 12)
	st.size_flags_horizontal = SIZE_EXPAND_FILL
	top.add_child(st)
	v.add_child(_muted("Used for: " + str(k["use"])))
	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 8)
	v.add_child(row)
	var edit := LineEdit.new()
	edit.secret = true
	edit.placeholder_text = "paste a new key to replace it" if is_set else "paste the key"
	edit.size_flags_horizontal = SIZE_EXPAND_FILL
	row.add_child(edit)
	row.add_child(_small("Save", func() -> void:
		var value := edit.text
		edit.text = ""
		var r := await engine.call_api("POST", "/keys", {"name": name, "value": value})
		_toast(str(r.get("error", "Saved: %s (encrypted)" % k["label"])))
		await _load_keys()))
	if is_set:
		row.add_child(_small("Remove", func() -> void:
			_confirm("Remove the %s key from this computer?" % k["label"], func() -> void:
				await engine.call_api("DELETE", "/keys/" + name)
				await _load_keys())))
	return card


# ------------------------------------------------------------------ repositories (Loop 9)
## The Repos page (rebuilt for its lines, 2026-11-12): one line per repository with its state in columns, the ones
## that need a hand first and unfolded; the rest of a repository (its public key, where to add it, Check, Rotate,
## Disconnect, its folder) one click away. The words and the order are in scripts/repo_view.gd.
func _repos_view() -> Control:
	var v := VBoxContainer.new()
	v.add_theme_constant_override("separation", 10)
	var top := HBoxContainer.new()
	top.add_theme_constant_override("separation", 12)
	v.add_child(top)
	var title := Label.new()
	title.text = "Connected repositories"
	title.add_theme_font_size_override("font_size", 18)
	title.add_theme_font_override("font", AmTheme.ui_font(650))
	top.add_child(title)
	repos_summary = _muted("")
	repos_summary.size_flags_horizontal = SIZE_EXPAND_FILL
	top.add_child(repos_summary)
	top.add_child(_small("Check all", _repos_check_all, "Checks again, now, every key that was added on its host, and reads every folder again"))
	top.add_child(_small("+ Connect a repository", func() -> void:
		repos_form_open = not repos_form_open
		repos_form.visible = repos_form_open or repos_cache.is_empty()))
	repos_gh_box = VBoxContainer.new()   # Loop 42: GitHub's own CLI, the owner's login
	repos_gh_box.name = "GitHubCLI"
	repos_gh_box.add_theme_constant_override("separation", 6)
	v.add_child(repos_gh_box)
	if not repos_gh.is_empty():
		_render_github.call_deferred()
	_load_github()
	repos_term_box = VBoxContainer.new()   # Loop 56: governed terminals for clients, the owner's policy
	repos_term_box.name = "TerminalsForClients"
	repos_term_box.add_theme_constant_override("separation", 6)
	v.add_child(repos_term_box)
	if not repos_term.is_empty():
		_render_terminals.call_deferred()
	_load_terminals()
	repos_form = VBoxContainer.new()
	repos_form.add_theme_constant_override("separation", 8)
	repos_form.visible = repos_form_open or repos_cache.is_empty()
	v.add_child(repos_form)
	repos_form.add_child(_wrap("Create the repository on its host, then give its SSH address here: Agent Manager makes a key for it and shows where to add it. On GitHub it is a deploy key, for that repository only. On Azure DevOps a key goes on your profile and opens everything your account reaches."))
	var form := HBoxContainer.new()
	form.add_theme_constant_override("separation", 8)
	repos_form.add_child(form)
	var url := LineEdit.new()
	url.name = "RepoAddress"
	url.placeholder_text = RepoView.ADDRESS_HINT
	url.size_flags_horizontal = SIZE_EXPAND_FILL
	form.add_child(url)
	var where := OptionButton.new()
	where.add_item("I already have it on this computer")
	where.add_item("Clone it for me")
	where.tooltip_text = "Your own clone is used as it is (no second copy); otherwise Agent Manager clones it in its data folder"
	form.add_child(where)
	var hint := _wrap("")  # what the address typed will be: the host it names, the key it gets, what that key opens
	hint.name = "RepoHint"
	hint.visible = false
	repos_form.add_child(hint)
	url.text_changed.connect(func(t: String) -> void:
		hint.text = RepoView.address_hint(t)
		hint.visible = hint.text != "")
	var form2 := HBoxContainer.new()
	form2.add_theme_constant_override("separation", 8)
	repos_form.add_child(form2)
	var path := LineEdit.new()
	path.placeholder_text = "your folder: C:\\git-2026\\my-repo (its top folder)"
	path.size_flags_horizontal = SIZE_EXPAND_FILL
	form2.add_child(path)
	var browse := _small("Browse…", func() -> void:
		_pick_folder_then(path.text, func(dir: String) -> void: path.text = dir))
	form2.add_child(browse)
	where.item_selected.connect(func(i: int) -> void:
		path.visible = i == 0
		browse.visible = i == 0)
	var add := Button.new()
	add.text = "+ Add the repository"
	add.pressed.connect(func() -> void:
		var own := where.selected == 0
		if own and path.text.strip_edges() == "":
			_toast("Choose your folder (Browse…), or « Clone it for me »")
			return
		var r := await engine.call_api("POST", "/repos", {"url": url.text.strip_edges(), "local_path": path.text.strip_edges() if own else ""})
		if r.has("error"):
			var proposed := RepoView.proposed_address(str(r["error"]))
			if proposed != "":  # a web address was given: its SSH form is put in its place, for the owner to confirm
				url.text = proposed
				url.text_changed.emit(proposed)
				_toast("That was the web address. Its SSH address is filled in: press « + Add the repository » again.")
			else:
				_toast(str(r["error"]))
			return
		url.text = ""
		path.text = ""
		hint.visible = false
		repos_form_open = false
		await _load_repos())
	form2.add_child(add)
	var scroll := ScrollContainer.new()
	scroll.size_flags_vertical = SIZE_EXPAND_FILL
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	v.add_child(scroll)
	repos_list = VBoxContainer.new()
	repos_list.size_flags_horizontal = SIZE_EXPAND_FILL
	repos_list.add_theme_constant_override("separation", 6)
	scroll.add_child(repos_list)
	var tick := Timer.new()  # lives with the page: while a key is checked or a folder read, the lines follow
	tick.wait_time = 1.0
	tick.autostart = true
	tick.timeout.connect(_repos_tick)
	v.add_child(tick)
	if not repos_cache.is_empty():
		_render_repos.call_deferred()  # what was known is shown at once; the engine's answer follows
	return v


# ------------------------------------------------------------------ GitHub's CLI under Repos (Loop 42)
var repos_gh := {}
var repos_gh_box: VBoxContainer
var repos_gh_form := false
var repos_prov := {}   # Loop 53: the owner's policy for clients that provision repositories, and what they made
var repos_trust := {}  # Loop 55: the repositories whose folder Claude Code trusts by the owner's policy


func _load_github(fresh := false) -> void:
	var r := await engine.call_api("GET", "/github" + ("?fresh=1" if fresh else ""), null, true, 60.0)
	if r.has("error"):
		return
	var could := bool(repos_gh.get("can_add_keys", false))
	repos_gh = r
	var prov := await engine.call_api("GET", "/provisioning", null, true, 20.0)
	if not prov.has("error"):
		repos_prov = prov
	var tr := await engine.call_api("GET", "/workspace-trust", null, true, 20.0)
	if not tr.has("error"):
		repos_trust = tr
	_render_github()
	if could != bool(r.get("can_add_keys", false)):
		_render_repos()   # the lines' « Add it with gh » follows what gh can do


## One band: is gh there, who is logged in, where its token is kept (said plainly when it is a file every program can
## read), Log in / Log out in a terminal the owner sees, and a new repository on GitHub, private by default.
func _render_github() -> void:
	if repos_gh_box == null or not is_instance_valid(repos_gh_box):
		return
	for c in repos_gh_box.get_children():
		repos_gh_box.remove_child(c)
		c.queue_free()
	var g := repos_gh
	var panel := PanelContainer.new()
	var ok := bool(g.get("logged_in", false))
	panel.add_theme_stylebox_override("panel", AmTheme.box(AmTheme.col("PANEL"), 10, Color(AmTheme.col("MINT") if ok else AmTheme.col("FAINT"), 0.45), 1, 12))
	repos_gh_box.add_child(panel)
	var v := VBoxContainer.new()
	v.add_theme_constant_override("separation", 6)
	panel.add_child(v)
	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 14)
	v.add_child(row)
	var t := Label.new()
	t.text = "GitHub CLI"
	t.add_theme_font_override("font", AmTheme.ui_font(650))
	row.add_child(t)
	if not bool(g.get("installed", false)):
		row.add_child(_chip("gh is not installed", false))
		row.add_child(_muted("install it yourself: " + str(g.get("install", ""))))
	else:
		row.add_child(_chip("gh " + str(g.get("version", "")), true))
		row.add_child(_chip(("logged in as " + str(g.get("account", ""))) if ok else "not logged in", true if ok else null))
		if ok:
			var where := str(g.get("storage", ""))
			row.add_child(_chip({"keyring": "token in the system's keyring", "file": "token in a plain file", "environment": "token from the environment"}.get(where, where), true if where == "keyring" else "warn"))
			var sc: Array = g.get("scopes", [])
			if not sc.is_empty():
				row.add_child(_muted("scopes: " + ", ".join(sc)))
	var spacer := Control.new()
	spacer.size_flags_horizontal = SIZE_EXPAND_FILL
	row.add_child(spacer)
	if bool(g.get("installed", false)):
		var which := "logout" if ok else "login"
		row.add_child(_small("Log out…" if ok else "Log in with gh…", func() -> void:
			var d := await engine.call_api("POST", "/github/" + which, {})
			if d.has("error"):
				_toast(str(d["error"]))
				return
			_toast("A terminal opened with « %s »: answer there. Then come back here." % str(g.get(which, "")))
			await refresh()
			select(str(d.get("id", ""))), "Opens a terminal here with « %s ». You answer in it; Agent Manager never sees the token." % str(g.get(which, ""))))
		row.add_child(_small("↻", func() -> void: _load_github(true), "Read gh's state again"))
		if ok:
			row.add_child(_small("+ New repository on GitHub", func() -> void:
				repos_gh_form = not repos_gh_form
				_render_github()))
	if str(g.get("note", "")) != "":
		var n := _wrap(str(g["note"]))
		n.add_theme_color_override("font_color", AmTheme.col("WARN"))
		n.add_theme_font_size_override("font_size", 12)
		v.add_child(n)
	if not ok and bool(g.get("installed", false)):
		v.add_child(_muted("Logged in, gh adds a repository's deploy key in one click and creates new repositories. Agents never get gh's token: each session gets its repository's own key."))
	if ok and repos_gh_form:
		var f := HBoxContainer.new()
		f.add_theme_constant_override("separation", 8)
		v.add_child(f)
		var name := LineEdit.new()
		name.placeholder_text = "new-repository"
		name.custom_minimum_size.x = 200
		f.add_child(name)
		var vis := OptionButton.new()
		vis.add_item("Private")
		vis.add_item("Public")
		vis.tooltip_text = "Private unless you choose otherwise. Agent Manager never changes an existing repository's visibility."
		f.add_child(vis)
		var desc := LineEdit.new()
		desc.placeholder_text = "description (optional)"
		desc.size_flags_horizontal = SIZE_EXPAND_FILL
		f.add_child(desc)
		var go := _small("Create and connect", func() -> void:
			var nm := name.text.strip_edges()
			if nm == "":
				_toast("A name first")
				return
			var visibility := "public" if vis.selected == 1 else "private"
			var create := func() -> void:
				_toast("Creating %s/%s (%s), its key, its deploy key…" % [g.get("account", ""), nm, visibility])
				var d := await engine.call_api("POST", "/github/create", {"name": nm, "visibility": visibility, "description": desc.text.strip_edges()}, true, 120.0)
				if d.has("error"):
					_toast(str(d["error"]))
					return
				var dk: Dictionary = d.get("deploy_key", {})
				_toast("%s created (%s) and connected%s" % [d["created"]["owner_repo"], visibility, (", its deploy key added with write access" if dk.get("found", false) else ": add its deploy key (" + str(dk.get("error", "")) + ")")])
				repos_gh_form = false
				_render_github()
				await _load_repos()
			if visibility == "public":
				_confirm("Create %s as a PUBLIC repository? Anyone will see what is pushed there." % nm, create)
			else:
				create.call(), "Creates it on GitHub under your account, connects it here with its own key, and adds that key as its deploy key (write access: agents push their branches)")
		f.add_child(go)
	if ok:
		v.add_child(_provisioning_band())
	v.add_child(_trust_band())


## Loop 55: Claude Code asks « Yes, I trust this folder » the first time it starts in a repository. For the ones the owner
## ticks here (and, if said, those provisioned for a client), Agent Manager sets that trust in Claude Code's own file
## before the session starts, for the repository's main checkout only, after checking it. Off by default; every
## decision goes to an audit log. A session that still asks shows « asks to trust its folder », never « working ».
func _trust_band() -> Control:
	var chosen: Array = repos_trust.get("repos", [])
	var box := VBoxContainer.new()
	box.add_theme_constant_override("separation", 4)
	var head := HBoxContainer.new()
	head.add_theme_constant_override("separation", 10)
	box.add_child(head)
	var t := Label.new()
	t.text = "◈ Claude Code's trust"
	t.add_theme_font_override("font", AmTheme.ui_font(650))
	head.add_child(t)
	var on := not chosen.is_empty() or bool(repos_trust.get("provisioned", false))
	var state := _muted(("%d repositor%s trusted%s" % [chosen.size(), "y" if chosen.size() == 1 else "ies",
		" · provisioned ones too" if bool(repos_trust.get("provisioned", false)) else ""]) if on else "off: Claude Code asks in each new repository")
	state.add_theme_color_override("font_color", AmTheme.col("MINT") if on else AmTheme.col("FAINT"))
	head.add_child(state)
	var flow := HFlowContainer.new()
	flow.add_theme_constant_override("h_separation", 10)
	box.add_child(flow)
	var boxes := {}
	for r in repos_cache:
		var c := CheckBox.new()
		c.text = str(r.get("name", r.get("id", "")))
		c.button_pressed = chosen.has(str(r.get("id", "")))
		c.tooltip_text = "Claude Code trusts %s (its main checkout, its subfolders and its worktrees) without asking" % str((r.get("folder", {}) as Dictionary).get("path", r.get("local_path", "")))
		flow.add_child(c)
		boxes[str(r.get("id", ""))] = c
	var f := HBoxContainer.new()
	f.add_theme_constant_override("separation", 8)
	box.add_child(f)
	var prov := CheckBox.new()
	prov.text = "repositories provisioned for a client too"
	prov.button_pressed = bool(repos_trust.get("provisioned", false))
	prov.tooltip_text = "A repository a client makes in your root folders (Provisioning by clients) is added here when it is made"
	f.add_child(prov)
	f.add_child(_small("Save", func() -> void:
		var list: Array = []
		for id in boxes:
			if (boxes[id] as CheckBox).button_pressed:
				list.append(id)
		var save := func() -> void:
			var r := await engine.call_api("POST", "/workspace-trust", {"repos": list, "provisioned": prov.button_pressed})
			if r.has("error"):
				_toast(str(r["error"]))
				return
			_toast("Claude Code's trust: %d repositor%s" % [list.size(), "y" if list.size() == 1 else "ies"])
			await _load_github()
		if list.size() > chosen.size() or (prov.button_pressed and not bool(repos_trust.get("provisioned", false))):
			_confirm("Let Claude Code trust these repositories without asking? Their settings, hooks and MCP servers will load as soon as a session starts there.", save)
		else:
			save.call(), "Sets Claude Code's trust for the ticked repositories, before their sessions start; never any other folder"))
	var note := _muted("Never --dangerously-skip-permissions: permissions and levels stay as they are. A folder reached through a link is refused.")
	note.add_theme_font_size_override("font_size", 12)
	box.add_child(note)
	return box


# ------------------------------------------------------------------ Loop 56: governed terminals for clients
var repos_term := {}
var repos_term_box: VBoxContainer


func _load_terminals() -> void:
	var r := await engine.call_api("GET", "/terminal-policy", null, true, 20.0)
	if r.has("error"):
		return
	repos_term = r
	_render_terminals()


func _save_terminals(change: Dictionary, done: String) -> void:
	var r := await engine.call_api("POST", "/terminal-policy", {"policy": change})
	if r.has("error"):
		_toast(str(r["error"]))
		return
	_toast(done)
	await _load_terminals()


## The owner's policy for governed terminals: which programs (pinned to their path), the read-only basics, which
## repositories. Nothing is allowed until the owner adds something here AND ticks « opens terminals » in a client's
## card. A shell or an interpreter is refused by the engine: it would run anything.
func _render_terminals() -> void:
	if repos_term_box == null or not is_instance_valid(repos_term_box):
		return
	for c in repos_term_box.get_children():
		repos_term_box.remove_child(c)
		c.queue_free()
	var pol: Dictionary = repos_term.get("policy", {})
	var progs: Array = pol.get("programs", [])
	var open_repos: Array = pol.get("repos", [])
	var basics_on := bool(pol.get("basics", false))
	var on := (not progs.is_empty() or basics_on) and not open_repos.is_empty()
	var panel := PanelContainer.new()
	panel.add_theme_stylebox_override("panel", AmTheme.box(AmTheme.col("PANEL"), 10, Color(AmTheme.col("WARN") if on else AmTheme.col("FAINT"), 0.45), 1, 12))
	repos_term_box.add_child(panel)
	var v := VBoxContainer.new()
	v.add_theme_constant_override("separation", 6)
	panel.add_child(v)
	var head := HBoxContainer.new()
	head.add_theme_constant_override("separation", 12)
	v.add_child(head)
	var t := Label.new()
	t.text = "▣ Terminals for clients"
	t.add_theme_font_override("font", AmTheme.ui_font(650))
	head.add_child(t)
	head.add_child(_chip(("%d program%s%s · %d repositor%s" % [progs.size(), "" if progs.size() == 1 else "s",
		" + read-only basics" if basics_on else "", open_repos.size(), "y" if open_repos.size() == 1 else "ies"]) if on else "off", "warn" if on else null))
	var note := _wrap("A governed terminal is not a shell: a client that you allow (« opens terminals » in its card) runs only the programs listed here, one at a time, without pipes or redirections, inside the repositories ticked here. Each command is checked, shown in its terminal and logged. A shell or an interpreter is never accepted. An allowed program's own features are the program's: list only programs you trust.")
	note.add_theme_font_size_override("font_size", 12)
	note.add_theme_color_override("font_color", AmTheme.col("FAINT"))
	v.add_child(note)
	for i in progs.size():
		var pr: Dictionary = progs[i]
		var row := HBoxContainer.new()
		row.add_theme_constant_override("separation", 10)
		v.add_child(row)
		var nm := Label.new()
		nm.text = str(pr.get("name", ""))
		nm.add_theme_font_override("font", AmTheme.ui_font(650))
		row.add_child(nm)
		var bits := [str(pr.get("path", "")), "arguments" if bool(pr.get("args", false)) else "no arguments"]
		if bool(pr.get("interactive", false)):
			bits.append("interactive (keys)")
		bits.append(("at most %d s" % int(pr.get("timeout_s", 0))) if int(pr.get("timeout_s", 0)) > 0 else "no time limit")
		var d := _muted(" · ".join(bits))
		d.size_flags_horizontal = SIZE_EXPAND_FILL
		d.add_theme_font_size_override("font_size", 12)
		row.add_child(d)
		var keep: Array = []
		for j in progs.size():
			if j != i:
				keep.append(progs[j])
		var gone := str(pr.get("name", ""))
		row.add_child(_small("✕", func() -> void: _save_terminals({"programs": keep}, "%s is no longer allowed in terminals" % gone),
			"Remove it from the allowlist: no client can run it any more"))
	var add := HBoxContainer.new()
	add.add_theme_constant_override("separation", 8)
	v.add_child(add)
	var name := LineEdit.new()
	name.placeholder_text = "name (what a client types)"
	name.custom_minimum_size.x = 180
	add.add_child(name)
	var path := LineEdit.new()
	path.placeholder_text = "absolute path, e.g. /home/you/git/mcp-tunnel-manager/.venv/bin/mcp-tunnel-manager"
	path.size_flags_horizontal = SIZE_EXPAND_FILL
	add.add_child(path)
	var args := CheckBox.new()
	args.text = "arguments"
	args.tooltip_text = "A client may give it arguments (paths in them stay inside the repository)"
	add.add_child(args)
	var inter := CheckBox.new()
	inter.text = "interactive"
	inter.tooltip_text = "A full-screen program (a TUI): a client may press keys in it while it runs, and it has no time limit"
	add.add_child(inter)
	add.add_child(_small("Allow", func() -> void:
		var nm2 := name.text.strip_edges()
		var p2 := path.text.strip_edges()
		if nm2 == "" or p2 == "":
			_toast("A name and an absolute path first")
			return
		var entry := {"name": nm2, "path": p2, "args": args.button_pressed, "interactive": inter.button_pressed}
		var all: Array = progs.duplicate(true)
		all.append(entry)
		_confirm("Allow clients that open terminals to run « %s » (%s)%s? It runs as you, with your files and your settings." % [nm2, p2, ", with arguments" if args.button_pressed else ""],
			func() -> void: _save_terminals({"programs": all}, "%s allowed in terminals" % nm2)),
		"Adds it to the allowlist, pinned to this path"))
	var opts := HFlowContainer.new()
	opts.add_theme_constant_override("h_separation", 12)
	v.add_child(opts)
	var basics := CheckBox.new()
	basics.text = "read-only basics"
	basics.tooltip_text = "pwd, ls, cat, head, tail, wc and git status/log/diff/show/branch, from the system's folders, 30 s each; secret files refused"
	basics.button_pressed = basics_on
	basics.toggled.connect(func(b: bool) -> void: _save_terminals({"basics": b}, "Read-only basics " + ("on" if b else "off")))
	opts.add_child(basics)
	opts.add_child(_muted("Open in:"))
	for r in repos_cache:
		var rid := str(r.get("id", ""))
		var cb := CheckBox.new()
		cb.text = str(r.get("name", rid))
		cb.button_pressed = open_repos.has(rid)
		cb.tooltip_text = "Clients that open terminals may open one in this repository (if it is ticked in their card too)"
		cb.toggled.connect(func(b: bool) -> void:
			var list: Array = open_repos.duplicate()
			if b and not list.has(rid):
				list.append(rid)
			if not b:
				list.erase(rid)
			_save_terminals({"repos": list}, "Terminals " + ("allowed" if b else "no longer allowed") + " in " + cb.text))
		opts.add_child(cb)
	var audit: Array = repos_term.get("audit", [])
	for e in audit.slice(maxi(0, audit.size() - 3)):
		if not e.has("line"):
			continue
		var l := _muted("%s · %s · %s" % [Time.get_datetime_string_from_unix_time(int(e.get("at", 0))).replace("T", " "),
			"ran" if bool(e.get("accepted", false)) else ("keys" if e.has("keys") else "refused"),
			str(e.get("line", "")) + ((" " if str(e.get("line", "")) != "" else "") + " ".join(e.get("keys", [])) if e.has("keys") else "")])
		l.add_theme_font_size_override("font_size", 12)
		v.add_child(l)


## Loop 53: where clients that may provision (their card says so) make new repositories, and what they may make.
## No root: provisioning is off for every client. Public and write keys are the owner's choices, said and confirmed.
func _provisioning_band() -> Control:
	var pol: Dictionary = repos_prov.get("policy", {})
	var roots: Array = pol.get("roots", [])
	var box := VBoxContainer.new()
	box.add_theme_constant_override("separation", 4)
	var head := HBoxContainer.new()
	head.add_theme_constant_override("separation", 10)
	box.add_child(head)
	var t := Label.new()
	t.text = "⤓ Provisioning by clients"
	t.add_theme_font_override("font", AmTheme.ui_font(650))
	head.add_child(t)
	var made: Array = repos_prov.get("provisions", [])
	var state := _muted("off: no root folder" if roots.is_empty() else "in %s · %s · deploy keys %s · %d made" % [
		", ".join(roots), "public allowed" if bool(pol.get("public", false)) else "private only",
		"write" if bool(pol.get("write", true)) else "read only", made.size()])
	state.add_theme_color_override("font_color", AmTheme.col("FAINT") if roots.is_empty() else AmTheme.col("MINT"))
	head.add_child(state)
	var f := HBoxContainer.new()
	f.add_theme_constant_override("separation", 8)
	box.add_child(f)
	var where := LineEdit.new()
	where.placeholder_text = "root folders, separated by ;  (e.g. C:\\Git2026)"
	where.text = "; ".join(roots)
	where.size_flags_horizontal = SIZE_EXPAND_FILL
	where.tooltip_text = "Only these folders: a client's new repository is made directly inside one, never elsewhere. Empty: provisioning is off."
	f.add_child(where)
	var pub := CheckBox.new()
	pub.text = "public allowed"
	pub.button_pressed = bool(pol.get("public", false))
	pub.tooltip_text = "Off: every new repository is private. On: a client may ask for a public one, by name"
	f.add_child(pub)
	var wr := CheckBox.new()
	wr.text = "deploy keys write"
	wr.button_pressed = bool(pol.get("write", true))
	wr.tooltip_text = "Its sessions may push their branches with the repository's own key"
	f.add_child(wr)
	f.add_child(_small("Save", func() -> void:
		var list: Array = []
		for x in where.text.split(";", false):
			if x.strip_edges() != "":
				list.append(x.strip_edges())
		var save := func() -> void:
			var r := await engine.call_api("POST", "/provisioning", {"policy": {"roots": list, "public": pub.button_pressed, "write": wr.button_pressed}})
			if r.has("error"):
				_toast(str(r["error"]))
				return
			_toast("Provisioning: " + ("off" if list.is_empty() else "in " + ", ".join(r["policy"]["roots"])))
			await _load_github()
		if pub.button_pressed and not bool(pol.get("public", false)):
			_confirm("Let clients that provision make PUBLIC repositories when they ask for one? Anyone will see what is pushed there.", save)
		else:
			save.call(), "Saves where and what clients may provision; each client still needs « provisions repositories » in its card"))
	for p in made.slice(0, 4):
		var line := _muted("%s · %s · %s · %s" % [str(p.get("owner_repo", "")), str(p.get("visibility", "")), str(p.get("state", "")), str(p.get("local_path", ""))])
		line.add_theme_font_size_override("font_size", 12)
		box.add_child(line)
	return box


## The page was opened: the engine is asked to read again what is old (the folders; the keys checked more than ten
## minutes ago), aside, and the lines are shown with what is known meanwhile. Nothing is checked in the background:
## only here, and on « Check all ».
func _repos_opened() -> void:
	await engine.call_api("POST", "/repos/refresh", {"keys": true})
	await _load_repos()


func _repos_check_all() -> void:
	await engine.call_api("POST", "/repos/refresh", {"keys": true, "force": true})
	await _load_repos()
	_toast("Checking every key that was added, and reading every folder…")


func _repos_tick() -> void:
	if view != "repos":
		return
	repos_ticks += 1
	if repos_cache.any(func(r: Dictionary) -> bool: return not (r.get("busy", []) as Array).is_empty()):
		await _load_repos()  # something is being read: the line that says « checking… » gets its answer
	elif repos_ticks % 30 == 0:
		await engine.call_api("POST", "/repos/refresh", {"keys": false})  # the folders, every half minute while one looks
		await _load_repos()
	elif repos_ticks % 10 == 0 and not (is_instance_valid(repos_list) and repos_list.get_global_rect().has_point(repos_list.get_global_mouse_position())):
		_render_repos()  # the ages move on, but not under the pointer: a click there is not swallowed


func _load_repos() -> void:
	var r := await engine.call_api("GET", "/repos")
	if r.has("error"):
		return
	repos_cache = r["repos"]
	_render_repos_button()
	# built again only when something it shows changed (a check's answer, a folder read): the second-by-second
	# asking while a key is checked no longer rebuilds the lines under the pointer and swallows a click
	var sig := JSON.stringify(repos_cache.map(func(x: Dictionary) -> Array:
		return [x.get("id"), x.get("status"), x.get("message"), x.get("busy"), x.get("folder"), x.get("sessions", []).size(), x.get("key_made")]))
	if sig != repos_sig or repos_list == null or not is_instance_valid(repos_list) or repos_list.get_child_count() == 0:
		repos_sig = sig
		_render_repos()


func _render_repos() -> void:
	if repos_list == null or not is_instance_valid(repos_list):
		return
	for c in repos_list.get_children():
		repos_list.remove_child(c)  # out of the page now: a line made in the same breath keeps its own name
		c.queue_free()
	repos_summary.text = RepoView.summary(repos_cache)
	repos_form.visible = repos_form_open or repos_cache.is_empty()
	if repos_cache.is_empty():
		return
	var fit: Dictionary = RepoView.fit(repos_list.size.x if repos_list.size.x > 100.0 else content.size.x - 20.0)
	var by_id := {}  # the app's own list of sessions: what each is doing now, for the dots
	for x in sessions:
		by_id[str(x["id"])] = x
	var now := Time.get_unix_time_from_system()
	var tiles = RepoWidgets.Tiles.new(RepoView.tiles(repos_cache, by_id))
	tiles.name = "RepoTiles"
	repos_list.add_child(tiles)
	repos_list.add_child(_repo_head(fit))
	for repo in RepoView.order(repos_cache):
		repos_list.add_child(_repo_line(repo, fit, by_id, now))


func _repo_cell(text: String, width: float, tip := "") -> Label:
	var l := Label.new()
	l.text = text
	l.custom_minimum_size.x = width
	l.clip_text = true
	l.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	l.add_theme_font_size_override("font_size", 13)
	l.tooltip_text = tip if tip != "" else text
	l.mouse_filter = Control.MOUSE_FILTER_STOP  # so the whole of a cut text is read where the pointer rests
	return l


func _repo_head(fit: Dictionary) -> Control:
	var row := HBoxContainer.new()
	row.name = "RepoHead"
	row.add_theme_constant_override("separation", 0)
	var pad := Control.new()  # the line's frame, its mark, and the name's own margin: the titles stand over their columns
	pad.custom_minimum_size.x = 7.0 + 26.0 + 9.0
	row.add_child(pad)
	var titles := [["Repository", float(fit["name"]) - 9.0]]
	for c in RepoView.COLUMNS:
		if fit["shown"].has(c[0]):
			titles.append([str(c[1]), float(c[2])])
	for t in titles:
		var l := _repo_cell(str(t[0]), float(t[1]))
		l.add_theme_font_size_override("font_size", 11)
		l.add_theme_color_override("font_color", AmTheme.col("MUTED"))
		row.add_child(l)
	return row


## One repository: its line, and under it, when unfolded, everything else about it.
func _repo_line(r: Dictionary, fit: Dictionary, by_id: Dictionary, now: float) -> Control:
	var rid := str(r["id"])
	var lv: String = RepoView.level(r)
	var tint: Color = {"ok": AmTheme.col("MINT"), "warn": AmTheme.col("WARN"), "bad": AmTheme.col("ERROR")}[lv]
	var open: bool = repos_open.get(rid, lv != "ok")  # a line that needs a hand is unfolded unless it was folded by hand
	var box := VBoxContainer.new()
	box.name = "Repo_" + rid
	box.add_theme_constant_override("separation", 0)
	var panel := PanelContainer.new()
	panel.add_theme_stylebox_override("panel", AmTheme.box(AmTheme.col("PANEL"), 8, Color(tint, 0.5) if lv != "ok" else AmTheme.col("BORDER"), 1, 6))
	box.add_child(panel)
	var inner := VBoxContainer.new()
	inner.add_theme_constant_override("separation", 8)
	panel.add_child(inner)
	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 0)
	inner.add_child(row)
	var mark := Label.new()
	mark.text = RepoView.mark(lv)
	mark.custom_minimum_size.x = 26.0
	mark.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	mark.add_theme_color_override("font_color", tint)
	row.add_child(mark)
	var toggle := func() -> void:
		repos_open[rid] = not open
		repos_unfolding = rid if not open else ""
		_render_repos()
	var name := Button.new()  # the name unfolds the line, as the arrow does
	name.text = str(r["name"])
	name.flat = true
	name.alignment = HORIZONTAL_ALIGNMENT_LEFT
	name.clip_text = true
	name.custom_minimum_size.x = float(fit["name"])
	name.add_theme_font_override("font", AmTheme.ui_font(650))
	name.tooltip_text = str(r["url"])
	name.pressed.connect(toggle)
	row.add_child(name)
	# each column is a drawn piece (scripts/repo_widgets.gd): a chip, a sign that turns while the key is checked, a
	# branch, a dot per session, the sessions started day by day
	for c in RepoView.COLUMNS:
		if not fit["shown"].has(c[0]):
			continue
		var w := float(c[2])
		match str(c[0]):
			"host":
				row.add_child(RepoWidgets.HostChip.new(r, w))
			"key":
				row.add_child(RepoWidgets.KeyPill.new(r, now, w))
			"opens":
				row.add_child(RepoWidgets.OpensMark.new(r, w))
			"folder":
				row.add_child(RepoWidgets.FolderMark.new(r, w))
			"sessions":
				var dots: Array = RepoView.session_dots(r, by_id)
				var piece = RepoWidgets.SessionDots.new(dots, dots.map(func(d: Dictionary) -> Color: return activity_of(by_id.get(d["id"], {}))[0]), w)
				piece.picked.connect(_setup_open_session)
				row.add_child(piece)
			"used":
				row.add_child(RepoWidgets.StartedStrip.new(RepoView.started_days(r, now), RepoView.used_cell(r, now), w))
	var spring := Control.new()
	spring.size_flags_horizontal = SIZE_EXPAND_FILL
	row.add_child(spring)
	row.add_child(_small("New session", func() -> void:
		await _open_new()
		for i in f_repo.item_count:
			if str(f_repo.get_item_metadata(i)) == rid:
				f_repo.select(i)
				f_repo.item_selected.emit(i)
		f_name.text = str(r["name"]), "A new session on this repository, with its key"))
	var arrow := _small("▾" if open else "▸", toggle, "Its public key, where to add it, Check, Rotate, Disconnect, its folder")
	arrow.custom_minimum_size.x = 34.0
	row.add_child(arrow)
	if open:
		var details := _repo_details(r, tint, now)
		inner.add_child(details)
		if repos_unfolding == rid:  # just unfolded by a click: it comes in, it does not pop
			repos_unfolding = ""
			details.modulate.a = 0.0
			create_tween().tween_property(details, "modulate:a", 1.0, 0.16)
	return box


## What a line unfolds: why the key does not work when it does not, the public key and where to add it, the key's
## kind and age, the actions, the folder, the sessions.
func _repo_details(r: Dictionary, tint: Color, now: float) -> Control:
	var rid := str(r["id"])
	var wrap := MarginContainer.new()
	wrap.add_theme_constant_override("margin_left", 26)
	wrap.add_theme_constant_override("margin_bottom", 4)
	var v := VBoxContainer.new()
	v.add_theme_constant_override("separation", 6)
	wrap.add_child(v)
	if str(r["message"]) != "":
		var m := _wrap(str(r["message"]))
		m.add_theme_color_override("font_color", tint)
		m.add_theme_font_size_override("font_size", 12)
		v.add_child(m)
	var pub := str(r["public_key"])
	var keyrow := HBoxContainer.new()
	keyrow.add_theme_constant_override("separation", 6)
	v.add_child(keyrow)
	var key := LineEdit.new()
	key.text = pub
	key.editable = false
	key.size_flags_horizontal = SIZE_EXPAND_FILL
	key.add_theme_font_override("font", font)
	key.add_theme_font_size_override("font_size", 11)
	key.tooltip_text = "The PUBLIC key: safe to copy. The private key never leaves Agent Manager's data folder."
	keyrow.add_child(key)
	var help: Dictionary = RepoView.add_key_help(r)
	keyrow.add_child(_small("Copy the public key", func() -> void:
		DisplayServer.clipboard_set(pub)
		_toast("Public key copied. " + str(help["then"]).get_slice(".", 0) + ".")))
	if str(help["button"]) != "" and str(r.get("key_page", "")) != "":
		var page := str(r["key_page"])
		keyrow.add_child(_small(str(help["button"]), func() -> void: OS.shell_open(page), page))
	if str(r.get("host_kind", "")) == "github" and bool(repos_gh.get("can_add_keys", false)):   # Loop 42: in one click
		var write := CheckBox.new()
		write.text = "write access"
		write.button_pressed = true
		write.tooltip_text = "Lets agents push their branches with this key (GitHub's « Allow write access »)"
		keyrow.add_child(write)
		keyrow.add_child(_small("Add it with gh", func() -> void:
			_toast("gh adds the deploy key to %s…" % r["name"])
			var d := await engine.call_api("POST", "/repos/%s/deploy-key" % rid, {"write": write.button_pressed}, true, 90.0)
			if d.has("error"):
				_toast(str(d["error"]))
				return
			var dk: Dictionary = d.get("deploy_key", {})
			_toast("%s: deploy key %s%s · %s" % [r["name"], "on GitHub" if dk.get("found", false) else "not found on GitHub", (", may push" if dk.get("write", false) else ", read only") if dk.get("found", false) else "", d.get("repo", {}).get("status", "")])
			await _load_repos(), "gh adds this repository's own public key as its deploy key, then Agent Manager checks it. Your gh login is used; its token never passes here."))
	var then := _wrap(str(help["then"]))
	then.add_theme_font_size_override("font_size", 12)
	v.add_child(then)
	var about := _wrap("Key: %s   ·   %s   ·   added %s" % [RepoView.key_line(r, now), str(r["url"]), _date(float(r["created"]))])
	about.add_theme_font_size_override("font_size", 12)
	v.add_child(about)
	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 6)
	v.add_child(row)
	row.add_child(_small("Check", func() -> void:
		var c := await engine.call_api("POST", "/repos/%s/check" % rid, {})
		_toast("%s: %s" % [r["name"], c.get("status", c.get("error", ""))])
		await _load_repos(), "Tries this key on its host now (git ls-remote): nothing is changed there"))
	row.add_child(_small("Rotate the key", func() -> void:
		_confirm("Make a new key for %s? The old one stops being used here; delete it on %s." % [r["name"], RepoView.host_label(r)], func() -> void:
			await engine.call_api("POST", "/repos/%s/rotate" % rid, {})
			await _load_repos())))
	row.add_child(_small("Disconnect", func() -> void:
		_confirm("Disconnect %s? Its key is deleted here (delete it on %s too). Its sessions stay in History." % [r["name"], RepoView.host_label(r)], func() -> void:
			var d := await engine.call_api("POST", "/repos/%s/disconnect" % rid, {})
			_toast(str(d.get("reminder", d.get("error", ""))))
			repos_open.erase(rid)
			await _load_repos())))
	v.add_child(_repo_folder_row(r))
	# the map of its branches: the base line, each branch that has something of its own, its folder, its sessions
	var head := _muted("Branches and their folders")
	head.add_theme_font_override("font", AmTheme.ui_font(650))
	head.add_theme_font_size_override("font_size", 12)
	v.add_child(head)
	if repos_branches.has(rid):
		var by_id := {}
		var hues := {}
		for x in sessions:
			by_id[str(x["id"])] = x
			hues[str(x["id"])] = activity_of(x)[0]
		var map: Dictionary = RepoView.metro(repos_branches[rid], by_id)
		if not map["read"]:
			v.add_child(_muted(str(map["why"]).left(1).to_upper() + str(map["why"]).substr(1) + "."))
		else:
			var metro = RepoWidgets.Metro.new(map, hues, now)
			metro.name = "Metro_" + rid
			metro.picked.connect(_setup_open_session)
			v.add_child(metro)
	else:
		v.add_child(_muted("Reading the branches…"))
	if not repos_branches_at.has(rid) or Time.get_ticks_msec() - int(repos_branches_at[rid]) > 30000:
		_repos_ask_branches(rid)  # asked when the line is unfolded, then every half minute while it stays so
	var sess: Array = r.get("sessions", [])
	if not sess.is_empty():
		var l := _wrap("Sessions on it: " + ", ".join(sess.map(func(x: Dictionary) -> String: return str(x["name"]) + (" (archived)" if int(x["archived"]) == 1 else ""))))
		l.add_theme_font_size_override("font_size", 12)
		v.add_child(l)
	return wrap


## The branches of an unfolded repository, read by the engine from its folder (a few git commands: nothing is
## fetched). The line is drawn again when the answer comes.
func _repos_ask_branches(rid: String) -> void:
	repos_branches_at[rid] = Time.get_ticks_msec()
	var r := await engine.call_api("GET", "/repos/%s/branches" % rid, null, true, 30.0)
	repos_branches[rid] = {"read": false, "why": str(r["error"])} if r.has("error") else r
	if view == "repos":
		_render_repos()


## The top bar's « Repos » button carries a mark when a repository needs a hand; its tooltip says which.
func _render_repos_button() -> void:
	if not view_buttons.has("repos"):
		return
	var b: Dictionary = RepoView.button(repos_cache)
	var btn: Button = view_buttons["repos"]
	btn.tooltip_text = str(b["tip"])
	var tint: Variant = {"warn": AmTheme.col("WARN"), "bad": AmTheme.col("ERROR")}.get(b["level"])
	for c in ["font_color", "font_hover_color", "font_pressed_color", "font_hover_pressed_color", "font_focus_color"]:
		if tint == null:
			btn.remove_theme_color_override(c)
		else:
			btn.add_theme_color_override(c, tint)
	_fit_header()


## Where the repository lives on this computer: the owner's own clone or Agent Manager's copy, its origin, and
## « Change folder… » (then the old copy can be removed, after showing what is in it).
func _repo_folder_row(r: Dictionary) -> Control:
	var rid := str(r["id"])
	var f: Dictionary = r.get("folder", {})
	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 10)
	var shown := short_path(_win_path(str(f.get("path", ""))))
	var label := ""
	if shown == "":
		label = "Folder: Agent Manager clones it on first use"
	elif bool(f.get("managed", false)):
		label = "Folder: Agent Manager's copy · " + shown
	else:
		label = "Folder: yours · " + shown
	var l := Label.new()
	l.text = label
	l.add_theme_font_size_override("font_size", 13)
	row.add_child(l)
	var o := str(f.get("origin_state", ""))
	if o == "same":
		var ok := _muted("origin ✓")
		ok.add_theme_color_override("font_color", AmTheme.col("MINT"))
		row.add_child(ok)
	elif o == "missing":
		var w := _muted("no remote yet")
		w.add_theme_color_override("font_color", AmTheme.col("WARN"))
		row.add_child(w)
		row.add_child(_small("Add it as origin", func() -> void:
			var res := await engine.call_api("POST", "/repos/%s/origin" % rid, {})
			_toast(str(res["error"]) if res.has("error") else "origin added: " + str(r["url"]))
			await _load_repos(), "git remote add origin " + str(r["url"]) + " (nothing else is changed)"))
	elif o == "other":
		var x := _muted("origin is another repository: " + str(f.get("origin", "")))
		x.add_theme_color_override("font_color", AmTheme.col("ERROR"))
		row.add_child(x)
	var change := _small("Change folder…", func() -> void:
		_pick_folder_then(shown, func(dir: String) -> void:
			var res := await engine.call_api("POST", "/repos/%s/folder" % rid, {"path": dir})
			if res.has("error"):
				_toast(str(res["error"]))
				return
			_toast("%s now uses %s" % [r["name"], dir])
			if str(res.get("previous_copy", "")) != "":
				await _offer_remove_copy(str(res["previous_copy"]))
			await _load_repos()))
	change.tooltip_text = "Use your own clone of this repository (a git repository's top folder, or an empty folder)"
	row.add_child(change)
	return row


## On Windows, a WSL path of a Windows drive (/mnt/c/x) shown as the owner knows it (C:\x).
func _win_path(p: String) -> String:
	if engine.on_windows and p.length() > 6 and p.begins_with("/mnt/") and p[6] == "/":
		return p[5].to_upper() + ":\\" + p.substr(7).replace("/", "\\")
	return p


func _offer_remove_copy(copy: String) -> void:
	var c := await engine.call_api("POST", "/repos/copy/inspect", {"path": copy})
	if c.has("error"):
		return
	var what := "Nothing in it would be lost." if c.get("clean", false) else ("It holds work that would be LOST:\n" + str(c.get("report", "")).left(800))
	_confirm("Remove Agent Manager's old copy?\n%s\n\n%s" % [copy, what], func() -> void:
		var d := await engine.call_api("POST", "/repos/copy/remove", {"path": copy, "confirmed": true})
		_toast(str(d["error"]) if d.has("error") else "Old copy removed"))


func _confirm(text: String, done: Callable) -> void:
	confirm_dialog.dialog_text = text
	confirm_done = done
	confirm_dialog.popup_centered()


# ------------------------------------------------------------------ review (Loop 8)
func _review_view() -> Control:
	var root := HBoxContainer.new()
	root.add_theme_constant_override("separation", 10)
	var left := VBoxContainer.new()
	left.custom_minimum_size = Vector2(270, 0)
	root.add_child(left)
	var mode := OptionButton.new()
	for m in [["uncommitted", "Uncommitted changes"], ["session", "Since the session started"], ["branch", "Its branch vs the target"]]:
		mode.add_item(m[1])
		mode.set_item_metadata(mode.item_count - 1, m[0])
		if m[0] == review_mode:
			mode.select(mode.item_count - 1)
	mode.item_selected.connect(func(i: int) -> void:
		review_mode = str(mode.get_item_metadata(i))
		review_file = 0
		_load_review())
	left.add_child(mode)
	review_info = Label.new()
	review_info.add_theme_font_size_override("font_size", 12)
	review_info.add_theme_color_override("font_color", AmTheme.col("MUTED"))
	review_info.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	left.add_child(review_info)
	review_files = ItemList.new()
	review_files.size_flags_vertical = SIZE_EXPAND_FILL
	review_files.add_theme_font_override("font", font)
	review_files.add_theme_font_size_override("font_size", 12)
	review_files.item_selected.connect(func(i: int) -> void:
		review_file = i
		_render_review_file())
	left.add_child(review_files)
	var row := HBoxContainer.new()
	left.add_child(row)
	row.add_child(_small("Refresh", _load_review))
	row.add_child(_small("Comment the file…", func() -> void: _comment_on(_review_path(), 0, "")))
	review_send = Button.new()
	review_send.text = "Send review"
	review_send.tooltip_text = "The open comments, as one numbered request to the agent"
	review_send.pressed.connect(_send_review)
	left.add_child(review_send)
	var scroll := ScrollContainer.new()
	scroll.size_flags_horizontal = SIZE_EXPAND_FILL
	root.add_child(scroll)
	review_lines = VBoxContainer.new()
	review_lines.size_flags_horizontal = SIZE_EXPAND_FILL
	review_lines.add_theme_constant_override("separation", 0)
	scroll.add_child(review_lines)
	return root


func _review_path() -> String:
	var files: Array = review_data.get("files", [])
	return str(files[review_file]["path"]) if review_file < files.size() else ""


func _load_review() -> void:
	if selected == "" or review_files == null or not is_instance_valid(review_files):
		return
	var r := await engine.call_api("GET", "/sessions/%s/diff?mode=%s" % [selected, review_mode], null, true, 60.0)  # git on a large repository
	if not is_instance_valid(review_files):
		return
	if r.has("error"):
		review_data = {}
		review_info.text = str(r["error"])
		review_files.clear()
		for c in review_lines.get_children():
			c.queue_free()
		return
	review_data = r
	review_files.clear()
	var comments: Array = r.get("comments", [])
	for f in r["files"]:
		var n := comments.filter(func(c): return str(c["path"]) == str(f["path"]) and str(c["status"]) != "handled").size()
		var mark: String = {"added": "A", "deleted": "D", "renamed": "R"}.get(str(f["status"]), "M")
		review_files.add_item("%s %s  +%d −%d%s" % [mark, f["path"], int(f["additions"]), int(f["deletions"]), ("  ✎%d" % n) if n else ""])
	var open_n := comments.filter(func(c): return str(c["status"]) == "open").size()
	review_info.text = "%s · %d file(s) · +%d −%d%s" % [_session(selected).get("name", ""), (r["files"] as Array).size(), int(r.get("additions", 0)), int(r.get("deletions", 0)), ("\n" + str(r["note"])) if r.has("note") else ""]
	review_send.text = "Send review (%d)" % open_n
	review_send.disabled = open_n == 0
	if review_files.item_count > 0:
		review_file = mini(review_file, review_files.item_count - 1)
		review_files.select(review_file)
	_render_review_file()


func _render_review_file() -> void:
	for c in review_lines.get_children():
		c.queue_free()
	var files: Array = review_data.get("files", [])
	if review_file >= files.size():
		var none := Label.new()
		none.text = "No change to review." if review_data.has("files") else ""
		none.add_theme_color_override("font_color", AmTheme.col("MUTED"))
		review_lines.add_child(none)
		return
	var f: Dictionary = files[review_file]
	var comments: Array = (review_data.get("comments", []) as Array).filter(func(c): return str(c["path"]) == str(f["path"]))
	var title := Label.new()
	title.text = "%s%s" % [f["path"], ("   (renamed from %s)" % f["old_path"]) if str(f["status"]) == "renamed" else ""]
	title.add_theme_font_size_override("font_size", 15)
	title.add_theme_font_override("font", AmTheme.ui_font(650))
	review_lines.add_child(title)
	for c in comments.filter(func(x): return int(x["line"]) == 0):
		review_lines.add_child(_comment_card(c))
	if f.get("binary", false):
		review_lines.add_child(_muted("Binary file: not shown."))
	var plus := Color("3fb950", 0.16) if not AmTheme.is_light() else Color("2e7d32", 0.14)
	var minus := Color("f85149", 0.16) if not AmTheme.is_light() else Color("c62828", 0.12)
	for h in f["hunks"]:
		var hd := Label.new()
		hd.text = str(h["header"])
		hd.add_theme_font_override("font", font)
		hd.add_theme_font_size_override("font_size", 12)
		hd.add_theme_color_override("font_color", AmTheme.col("INFO"))
		review_lines.add_child(hd)
		for l in h["lines"]:
			var t := str(l["t"])
			var rowp := PanelContainer.new()
			rowp.add_theme_stylebox_override("panel", AmTheme.box(plus if t == "+" else (minus if t == "-" else Color(0, 0, 0, 0)), 0, Color(0, 0, 0, 0), 0, 1))
			rowp.mouse_filter = MOUSE_FILTER_STOP
			rowp.mouse_default_cursor_shape = CURSOR_POINTING_HAND
			rowp.tooltip_text = "Click to comment this line"
			var hb := HBoxContainer.new()
			hb.mouse_filter = MOUSE_FILTER_IGNORE
			rowp.add_child(hb)
			for n in [l["old"], l["new"]]:
				var nl := Label.new()
				nl.text = str(int(n)) if int(n) > 0 else ""
				nl.custom_minimum_size = Vector2(44, 0)
				nl.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
				nl.add_theme_font_override("font", font)
				nl.add_theme_font_size_override("font_size", 12)
				nl.add_theme_color_override("font_color", AmTheme.col("FAINT"))
				nl.mouse_filter = MOUSE_FILTER_IGNORE
				hb.add_child(nl)
			var code := Label.new()
			code.text = " %s %s" % [t if t != " " else " ", str(l["text"]).replace("\t", "    ")]
			code.add_theme_font_override("font", font)
			code.add_theme_font_size_override("font_size", 13)
			code.add_theme_color_override("font_color", AmTheme.col("TEXT"))
			code.mouse_filter = MOUSE_FILTER_IGNORE
			hb.add_child(code)
			var line_no := int(l["new"]) if int(l["new"]) > 0 else int(l["old"])
			var path := str(f["path"])
			var text := str(l["text"])
			rowp.gui_input.connect(func(e: InputEvent) -> void:
				if e is InputEventMouseButton and e.pressed and e.button_index == MOUSE_BUTTON_LEFT:
					_comment_on(path, line_no, text))
			review_lines.add_child(rowp)
			if t != "-":
				for c in comments.filter(func(x): return int(x["line"]) == int(l["new"]) and int(l["new"]) > 0):
					review_lines.add_child(_comment_card(c))
	if f.get("truncated", false):
		review_lines.add_child(_muted("… the rest of this file is not shown (too long)."))


func _comment_card(c: Dictionary) -> Control:
	var st := str(c["status"])
	var col: Color = {"open": AmTheme.col("WARN"), "sent": AmTheme.col("INFO"), "handled": AmTheme.col("FAINT")}.get(st, AmTheme.col("MUTED"))
	var card := PanelContainer.new()
	card.add_theme_stylebox_override("panel", AmTheme.box(Color(col, 0.10), 8, Color(col, 0.6), 1, 8))
	var h := HBoxContainer.new()
	card.add_child(h)
	var l := Label.new()
	l.text = "✎ %s   · %s" % [c["text"], {"open": "to send", "sent": "sent to the agent", "handled": "handled"}.get(st, st)]
	l.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	l.size_flags_horizontal = SIZE_EXPAND_FILL
	l.add_theme_font_size_override("font_size", 13)
	h.add_child(l)
	var cid := int(c["id"])
	if st == "open":
		h.add_child(_small("Delete", func() -> void: _set_comment({"id": cid, "delete": true})))
	elif st == "sent":
		h.add_child(_small("Handled", func() -> void: _set_comment({"id": cid, "status": "handled"})))
	return card


func _comment_on(path: String, line: int, code: String) -> void:
	if path == "":
		return
	_ask("Comment on %s%s" % [path, (":%d" % line) if line else ""], "", func(t: String) -> void:
		var r := await engine.call_api("POST", "/sessions/%s/comments" % selected, {"path": path, "line": line, "code": code, "text": t})
		if r.has("error"):
			status_label.text = str(r["error"])
		await _load_review())


func _set_comment(body: Dictionary) -> void:
	await engine.call_api("POST", "/sessions/%s/comment" % selected, body)
	await _load_review()


func _send_review() -> void:
	var r := await engine.call_api("POST", "/sessions/%s/review" % selected, {})
	if r.has("error"):
		status_label.text = str(r["error"])
		_toast(str(r["error"]))
		return
	_toast("Review sent to %s: %d point(s)" % [_session(selected).get("name", ""), int(r["sent"])])
	await _load_review()


# ------------------------------------------------------------------ palette
func open_palette() -> void:
	var items: Array = []
	for s in sessions:
		var sid := str(s["id"])
		items.append({"label": "Go to " + str(s["name"]), "hint": "%s · %s" % [s["tool_label"], activity_of(s)[1]], "run": select.bind(sid)})
		if str(s.get("activity", "")) == "approval":
			items.append({"label": "Approve " + str(s["name"]), "hint": str(s.get("message", "")).left(50), "run": func() -> void: _keys(sid, ["Enter"])})
		items.append({"label": "Reply to " + str(s["name"]), "hint": "without opening it", "run": func() -> void: _quick_reply(sid)})
	items.append({"label": "History", "hint": "every session and conversation · Ctrl+Shift+H", "run": set_view.bind("history")})
	items.append({"label": "Review the changes", "hint": "diff and line comments · Ctrl+Shift+R", "run": set_view.bind("review")})
	items.append({"label": "Repositories", "hint": "connected repositories and deploy keys", "run": set_view.bind("repos")})
	items.append({"label": "Orchestrator", "hint": "show or hide its panel · " + key_text("orchestrator"), "run": toggle_orchestrator})
	items.append({"label": "Keys", "hint": "your API keys: OpenAI (voice), Fly.io, Anthropic", "run": set_view.bind("keys")})
	items.append({"label": "Agent permissions", "hint": "every agent: level, file access, Claude Code's sandbox, git rights", "run": set_view.bind("permissions")})
	items.append({"label": "Usage", "hint": "tokens per session and per day, from the agents' logs", "run": set_view.bind("usage")})
	items.append({"label": "Cloud", "hint": "cloud machines: sandboxes, services, their public URL, connections, costs", "run": set_view.bind("sandboxes")})
	items.append({"label": "Experts", "hint": "skills and the experts made of them: launch one in a repository", "run": set_view.bind("experts")})
	items.append({"label": "MCP servers", "hint": "add one by its address, test it, start a session with it", "run": set_view.bind("mcp")})
	items.append({"label": "Dictate (hold %s)" % key_text("dictate"), "hint": "what you say is put together in the box; Enter there sends it all", "run": func() -> void: _toast("Hold %s and speak. Release, read it in the box, then Enter sends it all" % key_text("dictate"))})
	items.append({"label": "Voice command (hold %s)" % key_text("command"), "hint": "« approve Themes », « go to Docs », « who is waiting? »", "run": func() -> void: _toast("Hold %s and say a command" % key_text("command"))})
	items.append({"label": "Shortcuts", "hint": "change the keyboard shortcuts", "run": set_view.bind("shortcuts")})
	items.append({"label": "Connect other tools (MCP)", "hint": "Agent Manager's MCP for Claude Code, Codex, any MCP client", "run": set_view.bind("connect")})
	items.append({"label": "Setup check", "hint": "what the app stands on, from the ground up: found or not", "run": set_view.bind("setup")})
	items.append({"label": "New session", "hint": key_text("new"), "run": _open_new})
	items.append({"label": "New group", "hint": "", "run": func() -> void: _ask("New group", "", _new_group)})
	for v in [["focus", "Focus view", "Ctrl+Shift+F"], ["grid", "Grid view", "Ctrl+Shift+G"], ["board", "Board view", "Ctrl+Shift+B"]]:
		items.append({"label": v[1], "hint": v[2], "run": set_view.bind(v[0])})
	items.append({"label": "List: tiles" if density == "line" else "List: one session per line", "hint": "the session list on the left", "run": set_list.bind("tile" if density == "line" else "line")})
	items.append({"label": "Dictation box", "hint": "what you dictated, put together; Enter sends all of it", "run": func() -> void: _box_show(true)})
	if not voice_kept.is_empty():
		items.append({"label": "Send my last recording again", "hint": "%d piece%s that could not be written down" % [voice_kept.size(), "" if voice_kept.size() == 1 else "s"], "run": _resend_kept})
	for t in AmTheme.THEMES:
		items.append({"label": "Theme: " + AmTheme.LABELS[t], "hint": "", "run": set_theme_name.bind(t)})
	if selected != "":
		var sname := str(_session(selected).get("name", ""))
		var sid2 := selected
		if not SessionCard.plain(str(_session(selected).get("tool", ""))):
			items.append({"label": "Resume " + sname, "hint": "its own conversation", "run": func() -> void: _resume(sid2, "")})
			items.append({"label": "Fork " + sname, "hint": "a copy of the conversation", "run": func() -> void: _fork(sid2)})
		items.append({"label": "Archive " + sname, "hint": "kept in History", "run": func() -> void: _archive(sid2)})
		if not SessionCard.plain(str(_session(selected).get("tool", ""))):
			items.append({"label": "Wrap up " + sname, "hint": "its own summary, then archive", "run": func() -> void: _wrap_up(sid2)})
		items.append({"label": "Restart " + sname + " fresh", "hint": "a new conversation", "run": _restart})
		items.append({"label": "Rename " + str(_session(selected).get("name", "")), "hint": "", "run": func() -> void: _rename_session(selected)})
	palette.open(items)


# ------------------------------------------------------------------ actions
## The New session form follows the group's default permission level (« auto » when the group has none).
func _group_level_default() -> void:
	var gname := str(f_group.get_selected_metadata()) if f_group.item_count > 0 else ""
	var lv := "auto"
	for g in tree:
		if str(g["name"]) == gname and str(g.get("level", "")) != "":
			lv = str(g["level"])
	for i in f_level.item_count:
		if str(f_level.get_item_metadata(i)) == lv:
			f_level.select(i)


func _create() -> void:
	if str(f_level.get_selected_metadata()) == "full":
		_confirm("Start « %s » with no permission?\n\nIt will run every command and edit any file without asking you. Your keys, ~/.ssh and .env files stay out of reach of its file tools, but a script it runs could still read them. Use it on a project you trust, ideally in a worktree." % (f_name.text.strip_edges() if f_name.text.strip_edges() != "" else "this session"), _create_now)
		return
	await _create_now()


func _create_now() -> void:
	if str(f_where.get_selected_metadata()) == "sandbox":
		_toast("Starting a cloud sandbox… (about 30 seconds)")
	var name := f_name.text.strip_edges()
	if name == "":
		name = str(f_tool.get_item_text(f_tool.selected)).substr(3)
	var r := await engine.call_api("POST", "/sessions", {"name": name, "tool": f_tool.get_selected_metadata(), "cwd": f_cwd.text.strip_edges(), "group": str(f_group.get_selected_metadata()) if f_group.item_count > 0 else "", "worktree": f_worktree.button_pressed, "brain": f_brain.button_pressed, "brief": f_brief.button_pressed and not f_brief.disabled, "repo": str(f_repo.get_selected_metadata()) if f_repo.item_count > 0 else "", "host": str(f_where.get_selected_metadata()), "remote": f_remote.button_pressed and not f_remote.disabled, "document": f_document.button_pressed and not f_document.disabled, "level": str(f_level.get_selected_metadata()), "access": str(f_access.get_selected_metadata()), "secrets": _ticked_secrets(), "mcps": _ticked_mcps(), "first": f_first.text.strip_edges() if f_first != null and f_first.editable else ""}, true, 240.0 if str(f_where.get_selected_metadata()) == "sandbox" else 30.0)
	if r.has("error"):
		status_label.text = "Not started: " + str(r["error"])
		return
	await refresh()
	await select(str(r["id"]))


func _restart() -> void:
	if selected == "":
		return
	var r := await engine.call_api("POST", "/sessions/%s/restart" % selected)
	if _refused(r, selected):
		return
	if terms.has(selected):
		terms[selected].queue_free()
		terms.erase(selected)
	await refresh()
	await select(selected)


func _stop() -> void:
	if selected != "":
		var r := await engine.call_api("POST", "/sessions/%s/stop" % selected)
		if _refused(r, selected):
			return
		await refresh()


func _remove() -> void:
	if selected == "":
		return
	var sid := selected
	var nm := str(_session(sid).get("name", sid))
	_confirm("Remove « %s » and forget it?\nIts terminal is closed and it leaves the list and History. The agent's own conversation stays in Claude Code / Codex (claude --resume)." % nm, func() -> void:
		await _remove_now(sid))


## The engine said no (owner, 2026-11-14: « je fais remove and forget, puis il n'y a rien qui bouge »): before, the
## answer was dropped and nothing moved. Now the reason is said; a session that holds a cloud machine leads to that
## machine's line, where it can be destroyed first.
func _refused(r: Dictionary, sid: String) -> bool:
	if not r.has("error"):
		return false
	var why := str(r["error"])
	var sb = _session(sid).get("sandbox")
	if sb is Dictionary and "cloud sandbox" in why:
		_toast("« %s » runs its cloud machine: destroy the machine first (its line is open), then remove the session." % str(_session(sid).get("name", sid)))
		sbx_open[str(sb.get("id", ""))] = true
		set_view("sandboxes")
	else:
		_toast(why)
	return true


func _remove_now(sid: String) -> void:
	selected = sid
	var r := await engine.call_api("DELETE", "/sessions/%s" % selected)
	if _refused(r, sid):
		return
	if terms.has(selected):
		terms[selected].queue_free()
		terms.erase(selected)
	grid_ids.erase(selected)
	selected = ""
	await refresh()
	if sessions.size() > 0:
		await select(str(sessions[0]["id"]))
	else:
		_layout_view()


## Approve or Refuse from the queue: the card says so at once and fades out; the session shows « working » right away
## (the engine keeps it so until the agent's next event), and it comes back only if the agent asks again.
func _answer(id: String, keys: Array, card: PanelContainer, said: String) -> void:
	var ok: bool = str(keys[0]) == "Enter"
	var colour: Color = activity_of({"activity": "done"})[0] if ok else AmTheme.col("MUTED")
	for c in card.get_children():
		c.queue_free()
	var l := Label.new()
	l.text = said
	l.add_theme_font_override("font", AmTheme.ui_font(650))
	l.add_theme_color_override("font_color", colour)
	l.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	card.add_child(l)
	card.add_theme_stylebox_override("panel", AmTheme.box(Color(colour, 0.12), 10, colour, 1, 9))
	var s := _session(id)
	if s:
		s["activity"] = "working" if ok else "idle"
		last_activity[id] = s["activity"]
		if cards.has(id) and is_instance_valid(cards[id]):
			cards[id].flash(colour)
	var t := create_tween()
	t.tween_interval(0.9)
	t.tween_property(card, "modulate:a", 0.0, 0.35)
	t.tween_callback(func() -> void:
		tree_sig = ""
		_render_list())
	await _keys(id, keys)


func _trust(id: String, card: PanelContainer, who: String) -> void:
	# Loop 55: the owner's answer to Claude Code's trust question; the engine checks the folder on the screen first
	var r := await engine.call_api("POST", "/sessions/%s/trust" % id, {})
	if r.has("error"):
		status_label.text = str(r["error"])
		_toast(str(r["error"]))
		return
	var colour: Color = activity_of({"activity": "done"})[0]
	for c in card.get_children():
		c.queue_free()
	var l := Label.new()
	l.text = "✓  Folder trusted · %s starts" % who
	l.add_theme_font_override("font", AmTheme.ui_font(650))
	l.add_theme_color_override("font_color", colour)
	card.add_child(l)
	card.add_theme_stylebox_override("panel", AmTheme.box(Color(colour, 0.12), 10, colour, 1, 9))
	await get_tree().create_timer(0.8).timeout
	await refresh()


func _keys(id: String, keys: Array) -> void:
	var r := await engine.call_api("POST", "/sessions/%s/keys" % id, {"keys": keys})
	if r.has("error"):
		status_label.text = str(r["error"])
	await get_tree().create_timer(0.6).timeout
	await refresh()


func _quick_reply(id: String) -> void:
	_ask("Reply to " + str(_session(id).get("name", "")), "", func(t: String) -> void:
		var r := await engine.call_api("POST", "/sessions/%s/send" % id, {"text": t})
		if r.has("error"):
			status_label.text = str(r["error"])
		await refresh())


func _drop_on_group(gname: String, d: Dictionary) -> void:
	if d["type"] == "session":
		await _move(str(d["id"]), gname, 1 << 20)
	elif d["type"] == "group" and str(d["name"]) != gname:
		var names: Array = []
		for g in tree:
			if str(g["name"]) != "" and str(g["name"]) != str(d["name"]):
				names.append(str(g["name"]))
		names.insert(names.find(gname), str(d["name"]))
		tree.sort_custom(func(a, b): return names.find(str(a["name"])) < names.find(str(b["name"])))  # « no group » (not in names: -1) stays first
		_show_now()
		await _tell_engine("POST", "/groups/order", {"names": names})


func _move(id: String, gname: String, index: int) -> void:
	var cur := _session(id)
	if str(cur.get("grp", "")) == gname:
		for g in tree:
			if str(g["name"]) == gname:
				var at := (g["sessions"] as Array).map(func(x): return str(x["id"])).find(id)
				if at >= 0 and at < index:
					index -= 1
	# on screen at once: the session leaves its place and takes the new one; the engine is told after
	var moved := {}
	for g in tree:
		var from: Array = g["sessions"]
		for i in from.size():
			if str(from[i]["id"]) == id:
				moved = from[i]
				from.remove_at(i)
				break
	if not moved.is_empty():
		var target: Variant = null
		for g in tree:
			if str(g["name"]) == gname:
				target = g
		if target == null:
			target = {"name": gname, "folded": false, "level": "", "access": "", "sessions": []}
			tree.append(target)
		moved["grp"] = gname
		var into: Array = target["sessions"]
		into.insert(clampi(index, 0, into.size()), moved)
		_show_now()
	await _tell_engine("POST", "/sessions/%s/move" % id, {"group": gname, "index": index})


## A new group is in the list at once, empty; the engine is told after.
func _new_group(n: String) -> void:
	n = n.strip_edges()
	if n == "":
		return
	if not tree.any(func(g): return str(g["name"]) == n):
		tree.append({"name": n, "folded": false, "level": "", "access": "", "sessions": []})
		_show_now()
	await _tell_engine("POST", "/groups", {"name": n})


## The list shows a change the owner just made, before the engine has answered: creating a group, folding one, moving
## a session or a group took two calls to the engine before anything moved on screen (Loop 35).
func _show_now() -> void:
	local_stamp += 1
	sessions = []
	for g in tree:
		sessions.append_array(g["sessions"])
	tree_sig = ""
	_render_list()
	_render_header()


## Tells the engine what was just shown. A refusal is said in the status line; the refresh that follows puts the list
## back as it is in truth. While it waits, the 2-second refresh stays out of the way.
func _tell_engine(method: String, path: String, body: Dictionary) -> void:
	local_wait += 1
	var r := await engine.call_api(method, path, body)
	local_wait -= 1
	if r.has("error"):
		status_label.text = str(r["error"])
	await refresh()


func _build_menus() -> void:
	row_menu = PopupMenu.new()
	row_menu.add_item("Quick reply…", 5)
	row_menu.add_item("Show in grid", 6)
	row_menu.add_item("Rename…", 0)
	row_menu.add_item("Permissions…", 12)
	row_menu.add_separator()
	row_menu.add_item("Resume its conversation", 7)
	row_menu.add_item("Fork…", 8)
	row_menu.add_item("Finish its git branch…", 9)
	row_menu.add_item("Wrap up: its summary, then archive", 11)
	row_menu.add_item("Archive (kept in History)", 10)
	row_menu.add_check_item("Keep: never cleaned up", 13)   # Loop 57: the owner's pin
	move_menu = PopupMenu.new()
	move_menu.about_to_popup.connect(func() -> void:
		move_menu.clear()
		move_menu.add_item("(no group)")
		move_menu.set_item_metadata(0, "")
		for g in tree:
			if str(g["name"]) != "":
				move_menu.add_item(str(g["name"]))
				move_menu.set_item_metadata(move_menu.item_count - 1, str(g["name"])))
	move_menu.index_pressed.connect(func(i: int) -> void: _move(menu_target, str(move_menu.get_item_metadata(i)), 1 << 20))
	row_menu.add_submenu_node_item("Move to group", move_menu, 1)
	row_menu.add_separator()
	row_menu.add_item("Restart fresh", 2)
	row_menu.add_item("Stop", 3)
	row_menu.add_item("Remove and forget", 4)
	row_menu.about_to_popup.connect(func() -> void:
		var s := _session(menu_target)
		var agent := not SessionCard.plain(str(s.get("tool", "")))
		row_menu.set_item_disabled(row_menu.get_item_index(7), not agent)
		row_menu.set_item_disabled(row_menu.get_item_index(8), not agent)
		row_menu.set_item_disabled(row_menu.get_item_index(12), not agent)
		row_menu.set_item_disabled(row_menu.get_item_index(9), str(s.get("worktree", "")) == "")
		row_menu.set_item_disabled(row_menu.get_item_index(11), not agent or str(s.get("state", "")) != "running")
		row_menu.set_item_checked(row_menu.get_item_index(13), int(s.get("keep", 0)) == 1))
	row_menu.id_pressed.connect(_on_row_menu)
	add_child(row_menu)
	group_menu = PopupMenu.new()
	group_menu.add_item("Rename group…", 0)
	group_menu.add_item("Delete group (its sessions stay)", 1)
	group_menu.add_item("Default permission level…", 2)
	group_menu.add_item("Default file access…", 3)
	group_menu.id_pressed.connect(func(mid: int) -> void:
		var gname := menu_target
		if mid == 0:
			_ask("Rename group", gname, func(n: String) -> void:
				var r := await engine.call_api("POST", "/groups/%s/rename" % gname.uri_encode(), {"name": n})
				if r.has("error"):
					status_label.text = str(r["error"])
				await refresh())
		elif mid == 1:
			await engine.call_api("POST", "/groups/%s/delete" % gname.uri_encode(), {})
			await refresh()
		elif mid == 2:
			level_menu.popup(Rect2i(Vector2i(get_global_mouse_position()), Vector2i.ZERO))
		elif mid == 3:
			access_menu.popup(Rect2i(Vector2i(get_global_mouse_position()), Vector2i.ZERO)))
	add_child(group_menu)
	level_menu = PopupMenu.new()  # a group's default level for its new sessions
	level_menu.add_item("No default (auto)")
	level_menu.set_item_metadata(0, "")
	for k in LEVELS:
		level_menu.add_item(LEVELS[k][0])
		level_menu.set_item_metadata(level_menu.item_count - 1, k)
	level_menu.index_pressed.connect(func(i: int) -> void:
		var r := await engine.call_api("POST", "/groups/%s/level" % menu_target.uri_encode(), {"level": str(level_menu.get_item_metadata(i))})
		if r.has("error"):
			status_label.text = str(r["error"])
		else:
			_toast("New sessions in « %s »: %s" % [menu_target, str(level_menu.get_item_text(i))])
		await refresh())
	add_child(level_menu)
	access_menu = PopupMenu.new()  # Loop 31: a group's default file access for its new sessions
	access_menu.add_item("No default (open)")
	access_menu.set_item_metadata(0, "")
	for k in ACCESS:
		access_menu.add_item(ACCESS[k][0])
		access_menu.set_item_metadata(access_menu.item_count - 1, k)
	access_menu.index_pressed.connect(func(i: int) -> void:
		var r := await engine.call_api("POST", "/groups/%s/access" % menu_target.uri_encode(), {"access": str(access_menu.get_item_metadata(i))})
		if r.has("error"):
			status_label.text = str(r["error"])
		else:
			_toast("New sessions in « %s »: %s" % [menu_target, str(access_menu.get_item_text(i))])
		await refresh()
		if view == "permissions":
			_load_permissions())
	add_child(access_menu)
	theme_menu = PopupMenu.new()  # the themes left it for the « View » panel (Loop 36): it keeps the settings
	theme_menu.add_check_item("One session per line")
	list_item = theme_menu.item_count - 1
	theme_menu.set_item_metadata(list_item, "__list")
	theme_menu.set_item_checked(list_item, density == "line")
	theme_menu.add_separator()
	theme_menu.add_item("Usage…")
	theme_menu.set_item_metadata(theme_menu.item_count - 1, "__usage")
	theme_menu.add_item("Agent permissions…")
	theme_menu.set_item_metadata(theme_menu.item_count - 1, "__permissions")
	theme_menu.add_item("Keys…")
	theme_menu.set_item_metadata(theme_menu.item_count - 1, "__keys")
	theme_menu.add_item("Shortcuts…")
	theme_menu.set_item_metadata(theme_menu.item_count - 1, "__shortcuts")
	theme_menu.add_item("Connect other tools (MCP)…")
	theme_menu.set_item_metadata(theme_menu.item_count - 1, "__connect")
	theme_menu.add_item("Setup check…")
	theme_menu.set_item_metadata(theme_menu.item_count - 1, "__setup")
	theme_menu.index_pressed.connect(func(i: int) -> void:
		var m := str(theme_menu.get_item_metadata(i))
		if m == "__keys":
			set_view("keys")
		elif m in ["__shortcuts", "__connect", "__setup"]:
			set_view(m.substr(2))
		elif m == "__usage":
			set_view("usage")
		elif m == "__permissions":
			set_view("permissions")
		elif m == "__list":
			set_list("tile" if density == "line" else "line")
		else:
			set_theme_name(m))
	add_child(theme_menu)
	confirm_dialog = ConfirmationDialog.new()
	confirm_dialog.title = "Please confirm"
	confirm_dialog.dialog_autowrap = true
	confirm_dialog.min_size = Vector2i(460, 0)
	confirm_dialog.confirmed.connect(func() -> void:
		if confirm_done.is_valid():
			confirm_done.call())
	add_child(confirm_dialog)
	read_dialog = AcceptDialog.new()
	read_text = RichTextLabel.new()
	read_text.custom_minimum_size = Vector2(700, 460)
	read_text.selection_enabled = true
	read_text.add_theme_color_override("default_color", AmTheme.col("TEXT"))
	read_dialog.add_child(read_text)
	add_child(read_dialog)
	perm_dialog = ConfirmationDialog.new()
	var pv := VBoxContainer.new()
	pv.add_theme_constant_override("separation", 8)
	pv.custom_minimum_size = Vector2(460, 0)
	perm_level = OptionButton.new()
	pv.add_child(perm_level)
	perm_access = OptionButton.new()
	for k in ACCESS:
		perm_access.add_item("File access: " + ACCESS[k][0])
		perm_access.set_item_metadata(perm_access.item_count - 1, k)
		perm_access.set_item_tooltip(perm_access.item_count - 1, ACCESS[k][2])
	pv.add_child(perm_access)
	perm_rw = LineEdit.new()
	perm_rw.placeholder_text = "Extra folders, read and write (separate with ;)"
	pv.add_child(perm_rw)
	perm_ro = LineEdit.new()
	perm_ro.placeholder_text = "Extra folders, read only (separate with ;)"
	pv.add_child(perm_ro)
	perm_os = CheckBox.new()
	perm_os.text = "Contain shell commands too (Claude Code's sandbox)"
	pv.add_child(perm_os)
	perm_push = CheckBox.new()
	perm_push.text = "Enable git push"
	perm_push.tooltip_text = "Lifts Claude Code's deny rules on git push for this session. By default the orchestrator's sessions may not push; yours may."
	pv.add_child(perm_push)
	perm_merge = CheckBox.new()
	perm_merge.text = "Enable git merge and rebase"
	perm_merge.tooltip_text = "Lifts the deny rules on git merge and git rebase for this session."
	pv.add_child(perm_merge)
	perm_machines = CheckBox.new()   # Loop 46: for when the owner drives this agent from afar
	perm_machines.text = "Cloud machines without asking (create, destroy, expose)"
	perm_machines.tooltip_text = "Its requests for cloud machines (and those of the sessions under it) are done at once, not shown in « They wait for you ». The limits stay: its own machines, two per root session, your monthly budget, the secrets it holds."
	perm_machines.toggled.connect(func(on: bool) -> void:
		if perm_machines.has_meta("loading"):
			return
		var d := await engine.call_api("POST", "/sessions/%s/machines-auto" % menu_target, {"on": on})
		_toast(str(d.get("error", ("Its cloud machines now go without asking" if on else "Its cloud machines wait for your answer again")))))
	pv.add_child(perm_machines)
	perm_info = Label.new()
	perm_info.add_theme_color_override("font_color", AmTheme.col("MUTED"))
	perm_info.add_theme_font_size_override("font_size", 12)
	pv.add_child(perm_info)
	perm_dialog.add_child(pv)
	perm_dialog.add_button("At its next start", true, "next")
	perm_dialog.confirmed.connect(func() -> void: _apply_permissions("turn"))
	perm_dialog.custom_action.connect(func(action: StringName) -> void:
		perm_dialog.hide()
		_apply_permissions(str(action)))
	add_child(perm_dialog)
	finish_dialog = ConfirmationDialog.new()
	finish_dialog.title = "Finish this git branch"
	finish_dialog.ok_button_text = "Finish"
	var fv := VBoxContainer.new()
	fv.add_theme_constant_override("separation", 8)
	finish_info = Label.new()
	fv.add_child(finish_info)
	finish_merge = CheckBox.new()
	fv.add_child(finish_merge)
	finish_delete = CheckBox.new()
	finish_delete.text = "Delete the branch afterwards (only if merged)"
	finish_delete.button_pressed = true
	fv.add_child(finish_delete)
	finish_warn = Label.new()
	finish_warn.text = "The worktree folder is removed; the session goes to History. Uncommitted changes block this."
	finish_warn.add_theme_color_override("font_color", AmTheme.col("MUTED"))
	finish_warn.add_theme_font_size_override("font_size", 12)
	fv.add_child(finish_warn)
	finish_dialog.add_child(fv)
	finish_dialog.confirmed.connect(func() -> void:
		var id := menu_target
		var r := await engine.call_api("POST", "/sessions/%s/finish" % id, {"merge": finish_merge.button_pressed, "delete_branch": finish_delete.button_pressed})
		if r.has("error"):
			status_label.text = str(r["error"])
			return
		_toast("Finished %s%s" % [r["branch"], (" · merged into " + str(r["target"])) if r["merged"] else ""])
		if terms.has(id):
			terms[id].queue_free()
			terms.erase(id)
		if selected == id:
			selected = ""
		await refresh()
		_layout_view())
	add_child(finish_dialog)
	ask_dialog = ConfirmationDialog.new()
	ask_edit = LineEdit.new()
	ask_edit.custom_minimum_size = Vector2(340, 0)
	ask_dialog.add_child(ask_edit)
	ask_dialog.confirmed.connect(func() -> void:
		var v := ask_edit.text.strip_edges()
		if v != "" and ask_done.is_valid():
			ask_done.call(v))
	ask_edit.text_submitted.connect(func(_t: String) -> void:
		ask_dialog.hide()
		ask_dialog.confirmed.emit())
	add_child(ask_dialog)


func _on_row_menu(mid: int) -> void:
	if mid == 5:
		_quick_reply(menu_target)
		return
	if mid == 6:
		grid_ids.erase(menu_target)
		grid_ids.push_front(menu_target)
		grid_ids = grid_ids.slice(0, 4)
		await _ensure_terminal(menu_target)
		set_view("grid")
		return
	if mid == 0:
		_rename_session(menu_target)
		return
	if mid == 7:
		_resume(menu_target, "")
		return
	if mid == 8:
		_fork(menu_target)
		return
	if mid == 9:
		_open_finish(menu_target)
		return
	if mid == 10:
		_archive(menu_target)
		return
	if mid == 13:
		var kid := menu_target
		var on := int(_session(kid).get("keep", 0)) != 1
		var kr := await engine.call_api("POST", "/sessions/%s/keep" % kid, {"on": on})
		_toast(str(kr["error"]) if kr.has("error") else ("Kept: no client and no cleanup closes it" if on else "No longer pinned"))
		await refresh()
		return
	if mid == 11:
		_wrap_up(menu_target)
		return
	if mid == 12:
		_open_permissions(menu_target)
		return
	selected = menu_target
	if mid == 2:
		_restart()
	elif mid == 3:
		_stop()
	elif mid == 4:
		_remove()


func _ask(title: String, value: String, done: Callable) -> void:
	ask_dialog.title = title
	ask_edit.text = value
	ask_done = done
	ask_dialog.popup_centered()
	ask_edit.grab_focus()
	ask_edit.select_all()


func _rename_session(id: String) -> void:
	_ask("Rename session", str(_session(id).get("name", "")), func(n: String) -> void:
		var r := await engine.call_api("POST", "/sessions/%s/rename" % id, {"name": n})
		if r.has("error"):
			status_label.text = str(r["error"])
		await refresh())


# ------------------------------------------------------------------ Loop 15: setup check, shortcuts, connect other tools
func _page(rows: Array) -> Control:
	var scroll := ScrollContainer.new()
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	var box := VBoxContainer.new()
	box.size_flags_horizontal = SIZE_EXPAND_FILL
	box.add_theme_constant_override("separation", 10)
	for r in rows:
		if r is Button:
			r.size_flags_horizontal = SIZE_SHRINK_BEGIN
		box.add_child(r)
	scroll.add_child(box)
	return scroll


func _title(t: String) -> Label:
	var l := Label.new()
	l.text = t
	l.add_theme_font_size_override("font_size", 18)
	l.add_theme_font_override("font", AmTheme.ui_font(650))
	return l


func _wrap(t: String) -> Label:
	var l := _muted(t)
	l.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	return l


## The setup check (Loop 15), read from the ground up since Loop 36: Windows, WSL, the Linux distribution, the
## programs, the engine, the agents (scripts/setup_probe.gd). It only looks. The reading is done in a thread: it
## takes a few seconds, during which the window froze before.
func _setup_read() -> void:
	if setup_thread != null:
		setup_again = true
		return
	var root := engine.engine_root()
	var port := engine.port
	setup_thread = Thread.new()
	setup_thread.start(func() -> void:
		var f: Dictionary = setup_probe.read(root, port)
		_setup_done.call_deferred(f))
	get_tree().create_timer(20.0).timeout.connect(func() -> void:
		if setup_thread != null and view == "setup":
			status_label.text = "Still reading: Windows or WSL is slow to answer.")
	_setup_ask_host()
	_setup_ask_history()
	_setup_ask_provenance()


## Loop 63: the app tells the engine what it loaded; the engine checks it against that commit's own files.
func _send_app_provenance() -> void:
	var r := await engine.call_api("POST", "/provenance/app", app_prov)
	if not r.has("error"):
		app_prov["verified"] = r.get("verified", "unknown")


func _setup_ask_provenance() -> void:
	var r := await engine.call_api("GET", "/provenance") if engine.connected else {}
	setup_prov = {} if r.has("error") else r
	if view == "setup":
		_layout_view()


## The engine room's figures that only the engine knows. Asked aside: the page does not wait for them. When the
## dashboard is already on the page, only its figures move: the page is not laid out again (it would jump back to
## its top every five seconds).
func _setup_ask_host() -> void:
	var had := not setup_host.is_empty()
	var r := await engine.call_api("GET", "/host") if engine.connected else {}
	setup_host = {} if r.has("error") else r
	_render_ground_button()
	if view != "setup":
		return
	if had and not setup_host.is_empty() and is_instance_valid(setup_dash) and setup_dash.get_parent() != parking:
		setup_dash.set_host(setup_host)
	else:
		_layout_view()


## The same over time, for the span chosen. An answer for a span that is no longer the chosen one is dropped.
func _setup_ask_history() -> void:
	if not engine.connected:
		return
	var asked := setup_range
	var r: Dictionary = HostView.range_of(asked)
	var h := await engine.call_api("GET", "/host/history?seconds=%d&points=%d" % [r["seconds"], r["points"]])
	if asked != setup_range:
		return
	if h.has("error"):
		if is_instance_valid(setup_dash):
			setup_dash.history_failed()
		return
	setup_hist = h
	if is_instance_valid(setup_dash):
		setup_dash.set_history(h)


## The dashboard's tick, every 5 seconds while it is on screen: the figures of now each time, the history every
## 30 seconds (the engine reads every 30 seconds: asking more often would show nothing new).
func _setup_tick() -> void:
	if view != "setup" or not engine.connected:
		return
	setup_ticks += 1
	_setup_ask_host()
	if setup_ticks % 6 == 0:
		_setup_ask_history()


func _setup_pick_range(id: String) -> void:
	setup_range = id
	_save("host_range", id)
	_setup_ask_history()


## A running session clicked in the dashboard: the app shows it.
func _setup_open_session(id: String) -> void:
	for x in sessions:
		if str(x["id"]) == id:
			select(id)
			set_view("focus")
			return


func _setup_dashboard() -> Control:
	if not is_instance_valid(setup_dash):
		setup_dash = HostDash.new()
		setup_dash.set_range(setup_range)
		setup_dash.tick.connect(_setup_tick)
		setup_dash.range_picked.connect(_setup_pick_range)
		setup_dash.session_picked.connect(_setup_open_session)
	if setup_dash.get_parent() != null:
		setup_dash.get_parent().remove_child(setup_dash)
	setup_dash.set_all(setup_facts, setup_host, setup_hist)
	return setup_dash


func _setup_done(f: Dictionary) -> void:
	setup_thread.wait_to_finish()
	setup_thread = null
	setup_facts = f
	_render_ground_button()
	if setup_again:
		setup_again = false
		_setup_read()
	if view == "setup":
		_layout_view()


## « Check again »: reads again; then, when everything under the engine stands and the app is not connected to it,
## reaches an engine that answers after all (it took longer to start than the app waited: a cold WSL), or starts one
## when none is running.
func _setup_check_again() -> void:
	_setup_read()
	_layout_view()
	while setup_thread != null:
		await get_tree().process_frame
	if engine.connected:
		return
	for r in SetupProbe.ladder(setup_facts, false, setup_probe.on_windows):
		if r["id"] == "engine" and r["state"] == "no" and (r.get("start", false) or await engine._health()):
			status_label.text = "Starting the engine…"
			if await engine.connect_engine():
				status_label.text = "Engine started." if r.get("start", false) else "The engine answers."
				await refresh()
			else:
				status_label.text = "The engine did not start."
			_setup_read()
			if view == "setup":
				_layout_view()


func _setup_mark(r: Dictionary) -> Label:
	var state := str(r["state"])
	var mark := Label.new()
	mark.text = {"ok": "✓", "no": "✗" if r["required"] else "–", "warn": "!", "wait": "…", "after": "·"}[state]
	mark.add_theme_color_override("font_color", _setup_tint(r))
	return mark


func _setup_tint(r: Dictionary) -> Color:
	var state := str(r["state"])
	if state == "ok":
		return AmTheme.col("MINT")
	if state == "warn":
		return AmTheme.col("WARN")
	if state == "no" and r["required"]:
		return AmTheme.col("ERROR")
	return AmTheme.col("FAINT")


func _setup_rows() -> Array:
	var rungs: Array = SetupProbe.ladder(setup_facts, engine.connected, setup_probe.on_windows)
	var rows: Array = [_title(ground_name(false)), _section_label("Setup check")]
	var intro := "What Agent Manager GD stands on, from the ground up%s. It looks first, and changes nothing by itself: what it can install for you, it installs on your click, in a terminal you see." % (": Windows, WSL, then what runs inside WSL" if setup_probe.on_windows else "")
	# Every line is shown while something is missing, deserves a look or is still being read. When all stands, one
	# line of marks is enough: the page is then the engine room, and the ladder is one click away.
	var trouble: bool = rungs.any(func(r: Dictionary) -> bool: return str(r["state"]) in ["warn", "wait", "after"] or (str(r["state"]) == "no" and r["required"]))
	if trouble or setup_details:
		rows.append(_wrap(intro))
		var grid := GridContainer.new()
		grid.columns = 4
		grid.add_theme_constant_override("h_separation", 18)
		grid.add_theme_constant_override("v_separation", 8)
		for r in rungs:
			var state := str(r["state"])
			var tint := _setup_tint(r)
			grid.add_child(_setup_mark(r))
			var name := Label.new()
			name.text = str(r["name"])
			name.add_theme_font_override("font", AmTheme.ui_font(650))
			if state in ["wait", "after"]:
				name.add_theme_color_override("font_color", AmTheme.col("FAINT"))
			grid.add_child(name)
			var note := _wrap(("" if r["required"] else "optional · ") + str(r["note"]))
			note.custom_minimum_size.x = 430  # a fixed width: the way out of a missing line stays beside its sentence, not across the window
			if (state == "no" and r["required"]) or state == "warn":
				note.add_theme_color_override("font_color", tint)  # what is wrong is said in the colour of its mark
			grid.add_child(note)
			var how := _wrap(str(r["how"]))
			how.custom_minimum_size.x = 340
			how.size_flags_horizontal = SIZE_EXPAND_FILL
			grid.add_child(how)
		rows.append(grid)
	else:
		var flow := HFlowContainer.new()
		flow.name = "SetupMarks"
		flow.add_theme_constant_override("h_separation", 18)
		flow.add_theme_constant_override("v_separation", 6)
		for r in rungs:
			var pair := HBoxContainer.new()
			pair.add_theme_constant_override("separation", 6)
			pair.tooltip_text = ("" if r["required"] else "optional · ") + str(r["note"])
			pair.mouse_filter = Control.MOUSE_FILTER_STOP  # so the note shows when the pointer rests there
			pair.add_child(_setup_mark(r))
			var name := Label.new()
			name.text = str(r["name"])
			if str(r["state"]) != "ok":
				name.add_theme_color_override("font_color", AmTheme.col("FAINT"))
			pair.add_child(name)
			flow.add_child(pair)
		rows.append(flow)
	var verdict := SetupProbe.verdict(rungs) + ("  Looking again…" if setup_thread != null and not setup_facts.is_empty() else "")
	var actions := HBoxContainer.new()
	actions.add_theme_constant_override("separation", 8)
	if trouble or setup_details:
		rows.append(_wrap(verdict))
	else:
		actions.add_child(_muted(verdict))  # all stands: one line says it, with its buttons beside
	actions.add_child(_small("Check again", _setup_check_again))
	if not trouble:
		actions.add_child(_small("Show less" if setup_details else "Show every line", func() -> void:
			setup_details = not setup_details
			_layout_view(), "Each line with what it is for and where it was found."))
	rows.append(actions)
	# --- what the app can install on a click (Loop 36): the command is shown first and runs in a terminal on this page
	var packages: Array = SetupProbe.missing_packages(setup_facts)
	var busy: bool = is_instance_valid(setup_term) and setup_term.is_running()
	if not packages.is_empty() and not busy:
		var argv: Array = setup_install_argv.call(packages) if setup_install_argv.is_valid() else SetupProbe.install_argv(packages, engine.engine_root(), setup_probe.on_windows)
		rows.append(_wrap("The app can install %s for you, with the distribution's own package manager. It runs %s, in a terminal you see here:" % [", ".join(packages),
			"as the distribution's root (no Windows administrator, no password)" if setup_probe.on_windows else "through sudo, which asks for your password"]))
		var shown := _wrap(" ".join(argv))
		shown.add_theme_font_override("font", font)
		rows.append(shown)
		rows.append(_small("Install %s" % ", ".join(packages), _setup_run.bind(argv)))
	if is_instance_valid(setup_term):
		rows.append(_wrap(("Running: " if busy else "It ran: ") + setup_term_what))  # wrapped: a long command must not widen the page
		if setup_term.get_parent() != null:
			setup_term.get_parent().remove_child(setup_term)
		rows.append(setup_term)
		if not busy:
			rows.append(_small("Hide this terminal", func() -> void:
				setup_term.queue_free()
				setup_term = null
				_layout_view()))
	# --- the engine room (Loop 36): how the ground is doing. A dashboard when the engine answers: the figures of now,
	# the memory over time by session, the sessions. Without the engine, the few lines Windows alone can tell.
	# --- what is running (Loop 63): the app, the engine and the MCP servers, as measured when each started
	var gap0 := Control.new()
	gap0.custom_minimum_size.y = 10
	rows.append(gap0)
	rows.append(_section_label("What is running"))
	var card := ProvenanceCard.new()
	card.size_flags_horizontal = SIZE_EXPAND_FILL
	card.set_data(setup_prov, app_prov)
	rows.append(card)
	var room: Array = SetupProbe.engine_room(setup_facts, setup_host, setup_probe.on_windows)
	if not setup_facts.is_empty() and room.any(func(l: Dictionary) -> bool: return l["label"] != "Memory, sessions"):  # something real to say
		var gap := Control.new()
		gap.custom_minimum_size.y = 10
		rows.append(gap)
		rows.append(_section_label("Engine room"))
		rows.append(_wrap("How the ground under the engine is doing%s. It only reads." % (": this computer and WSL" if setup_probe.on_windows else "")))
		if not setup_host.is_empty():
			rows.append(_setup_dashboard())
			room = room.filter(func(l: Dictionary) -> bool: return str(l["label"]) in ["Folders", "Limits"])  # the tiles say the rest
		if not room.is_empty():
			var lines := GridContainer.new()
			lines.columns = 2
			lines.add_theme_constant_override("h_separation", 18)
			lines.add_theme_constant_override("v_separation", 8)
			for l in room:
				var label := Label.new()
				label.text = str(l["label"])
				label.add_theme_font_override("font", AmTheme.ui_font(650))
				label.size_flags_vertical = SIZE_SHRINK_BEGIN
				lines.add_child(label)
				var text := _wrap(str(l["text"]))
				text.custom_minimum_size.x = 430
				text.size_flags_horizontal = SIZE_EXPAND_FILL
				if l["warn"]:
					text.add_theme_color_override("font_color", AmTheme.col("WARN"))
				lines.add_child(text)
			rows.append(lines)
		if setup_probe.on_windows and bool(setup_facts.get("windows", {}).get("wsl", false)):
			rows.append(_small("Restart WSL…", _setup_restart_wsl, "Stops WSL entirely, every session with it, then starts the engine again. It asks first."))
	return rows


## Runs a command of the setup in a terminal on the page. When it ends, everything is read again, and the engine is
## started if it was the only thing missing.
func _setup_run(argv: Array) -> void:
	if is_instance_valid(setup_term):
		if setup_term.is_running():
			return
		setup_term.queue_free()
	var t = ClassDB.instantiate("VtTerminal")
	t.font = font
	t.font_size = 14
	_style_terminal(t)
	t.custom_minimum_size = Vector2(0, 280)
	t.size_flags_horizontal = SIZE_EXPAND_FILL
	parking.add_child(t)
	setup_term = t
	setup_term_what = " ".join(argv)
	t.size = Vector2(1000, 280)
	await get_tree().process_frame
	t.start(str(argv[0]), PackedStringArray(argv.slice(1)), "", PackedStringArray(["TERM=xterm-256color", "COLORTERM=truecolor"]))
	_layout_view()  # after the start: the page shows « Running », and no second « Install » to press
	t.grab_focus()  # sudo asks for a password there
	t.exited.connect(func(code: int) -> void:
		status_label.text = "Done." if code == 0 else "It ended with an error (exit %d): read what the terminal says." % code
		_setup_check_again())


## « Restart WSL… »: says what would stop, by name, then asks for a typed word. WSL's own command does the rest.
func _setup_restart_wsl() -> void:
	if setup_restart != null:
		return
	var live := []
	for x in sessions:
		if str(x.get("state", "")) == "running":
			live.append(str(x["name"]))
	var what := "no session is running here" if live.is_empty() else ("the %d session%s running here (%s)" % [live.size(), "" if live.size() == 1 else "s", ", ".join(live)])
	_confirm("Restart WSL?\n\nIt stops WSL entirely: %s, and anything else that runs in WSL (Docker, other terminals).\nConversations are kept: restart a session afterwards and it resumes.\n\nThe next box asks you to type « restart »." % what, func() -> void:
		_ask.call_deferred("Type « restart » to stop WSL now", "", func(word: String) -> void:
			if word.to_lower() != "restart":
				status_label.text = "WSL was not restarted."
				return
			_setup_do_restart()))


func _setup_do_restart() -> void:
	status_label.text = "Restarting WSL…"
	engine.connected = false
	setup_restart = Thread.new()
	setup_restart.start(func() -> void:
		var r: Dictionary = setup_probe.run(["wsl.exe", "--shutdown"])
		_setup_restarted.call_deferred(int(r["code"])))


func _setup_restarted(code: int) -> void:
	setup_restart.wait_to_finish()
	setup_restart = null
	if code != 0:
		status_label.text = "WSL did not stop (exit %d)." % code
	else:
		status_label.text = "WSL stopped. Starting the engine…"
		if await engine.connect_engine():
			status_label.text = "WSL restarted: the engine answers."
			await refresh()
		else:
			status_label.text = "WSL stopped, but the engine did not start: see the setup check."
	_setup_read()
	if view == "setup":
		_layout_view()


func _shortcut_rows() -> Array:
	var rows: Array = [_title("Shortcuts"),
		_wrap("Click a shortcut, then press the new keys (Escape cancels). In a terminal, Ctrl shortcuts act only with Shift added (Ctrl+Shift+K), so the terminal keeps its own keys. The voice keys are held: one key, no modifier.")]
	var grid := GridContainer.new()
	grid.columns = 2
	grid.add_theme_constant_override("h_separation", 18)
	for a in DEFAULT_KEYS:
		grid.add_child(_muted(str(KEY_LABELS[a])))
		var action: String = a
		var b := Button.new()
		b.text = "Press the new keys…" if key_capture == a else key_text(a)
		b.custom_minimum_size = Vector2(200, 0)
		b.pressed.connect(func() -> void:
			key_capture = action
			_layout_view())
		grid.add_child(b)
	rows.append(grid)
	rows.append(_small("Back to the defaults", func() -> void:
		for a in DEFAULT_KEYS:
			_save_key(a, DEFAULT_KEYS[a])
		_layout_view()))
	return rows


## The Agent Manager MCP for tools outside the app (Claude Code, Codex, any MCP client): they may look at sessions
## and start new ones; they can never type into a session (that stays with a session's own parent agent).
func connect_commands() -> Dictionary:
	var script := engine.engine_root().path_join("engine/mcp_agents.py")
	var cmd := ["wsl.exe", "-e", "python3", script] if engine.on_windows else ["python3", script]
	var cfg := {"mcpServers": {"agent-manager": {"command": cmd[0], "args": cmd.slice(1)}}}
	return {
		"claude": "claude mcp add --scope user agent-manager -- %s" % " ".join(cmd),
		"codex": "[mcp_servers.agent-manager]\ncommand = \"%s\"\nargs = %s" % [cmd[0], JSON.stringify(cmd.slice(1))],
		"json": JSON.stringify(cfg, "  "),
	}


func _connect_rows() -> Array:
	var c := connect_commands()
	var rows: Array = [_title("Connect other tools to Agent Manager (MCP)"),
		_wrap("Sessions inside Agent Manager already have it. Plug it into a tool you run elsewhere: it can list sessions, read their screens and state, and start new sessions; it can never type into a session or approve anything. Local only: it talks to the engine on this computer with its own token.")]
	for item in [["Claude Code (run in a terminal)", "claude"], ["Codex (~/.codex/config.toml)", "codex"], ["Any MCP client (JSON)", "json"]]:
		var h := Label.new()
		h.text = item[0]
		h.add_theme_font_override("font", AmTheme.ui_font(650))
		rows.append(h)
		var te := TextEdit.new()
		te.text = c[item[1]]
		te.editable = false
		te.custom_minimum_size = Vector2(0, 40 + 25 * te.text.count("\n"))
		te.scroll_fit_content_height = true
		te.add_theme_font_override("font", font)
		rows.append(te)
		var txt: String = c[item[1]]
		rows.append(_small("Copy", func() -> void:
			DisplayServer.clipboard_set(txt)
			_toast("Copied")))
	rows.append(HSeparator.new())
	rows.append(_title("Clients from outside: ChatGPT and others"))
	rows.append(_wrap("A tool that runs elsewhere and reaches this computer through a tunnel, like ChatGPT through OpenAI's tunnel (tunnel-client): no port is opened, the tunnel calls out. Each client has its own key, kept in Agent Manager's folder for the command the tunnel starts, and a level the engine checks on every call. « Reads »: the sessions, their state and their screens, secrets masked. « Drives »: also starts Claude Code or Codex sessions of its own in the repositories you tick, at most the level you choose, and writes only to those; never a shell, a cloud machine or a port; a governed terminal (allowlisted programs only) only if you tick « opens terminals » and allow programs in Repos; closing sessions (stop + History, never a delete) only if you choose it in its card. Remove it and it is cut at once."))
	clients_box = VBoxContainer.new()
	clients_box.add_theme_constant_override("separation", 10)
	clients_box.add_child(_muted("Reading the clients…"))
	rows.append(clients_box)
	return rows


func _load_clients() -> void:
	var r := await engine.call_api("GET", "/mcp-clients")
	var repos := await engine.call_api("GET", "/repos")
	var mcps := await engine.call_api("GET", "/mcp")
	var experts := await engine.call_api("GET", "/experts")
	var vault := await engine.call_api("GET", "/secrets")   # Loop 58: names only, a value never comes out
	if r.has("error"):
		_toast(str(r["error"]))
		return
	clients_last = {"clients": r.get("clients", []), "repos": repos.get("repos", []),
		"mcps": mcps.get("servers", []), "experts": experts.get("experts", []), "secrets": vault.get("secrets", [])}
	_render_clients()


func _render_clients() -> void:
	if clients_box == null or not is_instance_valid(clients_box) or view != "connect":
		return
	for c in clients_box.get_children():
		clients_box.remove_child(c)
		c.queue_free()
	var list: Array = clients_last.get("clients", [])
	for c in list:
		clients_box.add_child(_client_card(c, clients_last.get("repos", [])))
	if list.is_empty():
		var none := _muted("No client yet. Make one below (ChatGPT, « reads » to begin), then put its line in the tunnel's profile.")
		none.add_theme_color_override("font_color", AmTheme.col("FAINT"))
		clients_box.add_child(none)
	clients_box.add_child(_client_form())


func _client_card(c: Dictionary, repos: Array) -> Control:
	var cid := str(c["id"])
	var card := PanelContainer.new()
	card.add_theme_stylebox_override("panel", AmTheme.box(AmTheme.col("PANEL"), 10, AmTheme.col("BORDER"), 1, 8))
	var v := VBoxContainer.new()
	v.add_theme_constant_override("separation", 6)
	card.add_child(v)
	v.add_child(ClientWidgets.Card.new(c))
	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 8)
	v.add_child(row)
	var level := OptionButton.new()
	level.add_item("◉ Reads")
	level.add_item("▶ Drives")
	level.selected = 1 if str(c.get("level", "")) == "drive" else 0
	level.tooltip_text = "What it may do: read the sessions, or also start and drive sessions of its own"
	level.item_selected.connect(func(i: int) -> void:
		var res := await engine.call_api("POST", "/mcp-clients/%s/set" % cid, {"level": ["read", "drive"][i]})
		_toast(str(res["error"]) if res.has("error") else "%s now %s" % [str(c["name"]), ["reads", "drives"][i]])
		await _load_clients())
	row.add_child(level)
	var cap := OptionButton.new()
	for x in ["ask", "edits", "auto"]:
		cap.add_item("at most « %s »" % x)
	cap.selected = maxi(0, ["ask", "edits", "auto"].find(str(c.get("cap", "edits"))))
	cap.disabled = str(c.get("level", "")) != "drive"
	cap.tooltip_text = "The highest permission level of the sessions it starts (never « full »)"
	cap.item_selected.connect(func(i: int) -> void:
		var res := await engine.call_api("POST", "/mcp-clients/%s/set" % cid, {"cap": ["ask", "edits", "auto"][i]})
		_toast(str(res["error"]) if res.has("error") else "Its sessions start at most at « %s »" % ["ask", "edits", "auto"][i])
		await _load_clients())
	row.add_child(cap)
	var spacer := Control.new()
	spacer.size_flags_horizontal = SIZE_EXPAND_FILL
	row.add_child(spacer)
	row.add_child(_small("Remove…", func() -> void:
		_confirm("Remove the client %s?\nIts key is deleted: its next call is refused. Sessions it started keep running; they are yours." % str(c["name"]), func() -> void:
			await engine.call_api("POST", "/mcp-clients/%s/revoke" % cid, {})
			_toast("%s removed" % str(c["name"]))
			await _load_clients())))
	if str(c.get("level", "")) == "drive":
		var rl := HFlowContainer.new()
		rl.add_theme_constant_override("h_separation", 10)
		var head := _muted("Repositories where it may start sessions:")
		head.add_theme_font_size_override("font_size", 12)
		rl.add_child(head)
		var ticked: Array = c.get("repos", [])
		for r in repos:
			var cb := CheckBox.new()
			cb.text = str(r.get("name", r["id"]))
			cb.add_theme_font_size_override("font_size", 12)
			cb.button_pressed = str(r["id"]) in ticked
			var rid := str(r["id"])
			cb.toggled.connect(func(on: bool) -> void:
				var now: Array = (c.get("repos", []) as Array).duplicate()
				if on and not (rid in now):
					now.append(rid)
				elif not on:
					now.erase(rid)
				var res := await engine.call_api("POST", "/mcp-clients/%s/set" % cid, {"repos": now})
				_toast(str(res["error"]) if res.has("error") else ("%s may start sessions in %s" if on else "%s no longer starts sessions in %s") % [str(c["name"]), cb.text])
				await _load_clients())
			rl.add_child(cb)
		if repos.is_empty():
			rl.add_child(_muted("none connected yet (Repos)"))
		v.add_child(rl)
		v.add_child(_client_profile(c))
		v.add_child(_client_loans(c))
	var line := str(c.get("command", ""))
	var lh := _muted("The command the tunnel starts (its profile's mcp › commands › command):")
	lh.add_theme_font_size_override("font_size", 12)
	v.add_child(lh)
	var crow := HBoxContainer.new()
	crow.add_theme_constant_override("separation", 8)
	var te := LineEdit.new()
	te.text = line
	te.editable = false
	te.size_flags_horizontal = SIZE_EXPAND_FILL
	te.add_theme_font_override("font", font)
	crow.add_child(te)
	crow.add_child(_small("Copy", func() -> void:
		DisplayServer.clipboard_set(line)
		_toast("Copied: paste it for the tunnel")))
	v.add_child(crow)
	return card


# Loop 51b: what the client's sessions start with, said out loud and set here (a call may narrow it, never widen it)
func _set_client_profile(cid: String, change: Dictionary, done: String) -> void:
	var res := await engine.call_api("POST", "/mcp-clients/%s/set" % cid, {"profile": change})
	_toast(str(res["error"]) if res.has("error") else done)
	await _load_clients()


func _client_profile(c: Dictionary) -> Control:
	var cid := str(c["id"])
	var who := str(c["name"])
	var p: Dictionary = c.get("profile", {})
	var box := VBoxContainer.new()
	box.add_theme_constant_override("separation", 4)
	if bool(c.get("profile_legacy", false)):
		var legacy := HBoxContainer.new()
		legacy.add_theme_constant_override("separation", 8)
		var why := _muted("Made before Loop 51: its sessions start without Remote Control and do not document themselves in the Second Brain. Nothing changes until you choose.")
		why.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		why.size_flags_horizontal = SIZE_EXPAND_FILL
		why.add_theme_font_size_override("font_size", 12)
		why.add_theme_color_override("font_color", AmTheme.col("WARN"))
		legacy.add_child(why)
		legacy.add_child(_small("Use the new defaults", func() -> void:
			_set_client_profile(cid, {"accept_defaults": true}, "%s: its sessions now start with Remote Control and document themselves" % who),
			"Remote Control on, documenting on, the Second Brain on; its level stays at most its cap"))
		box.add_child(legacy)
	var row := HFlowContainer.new()
	row.add_theme_constant_override("h_separation", 10)
	var head := _muted("Its sessions start with:")
	head.add_theme_font_size_override("font_size", 12)
	row.add_child(head)
	var cap := str(c.get("cap", "edits"))
	var order := ["ask", "edits", "auto"]
	var levels := ["", "ask", "edits", "auto"]
	var lvl := OptionButton.new()
	lvl.add_item("its cap (%s)" % cap)
	for x in order:
		lvl.add_item("« %s »" % x)
	for i in range(1, 4):
		lvl.set_item_disabled(i, order.find(levels[i]) > order.find(cap))
	lvl.selected = maxi(0, levels.find(str(p.get("level", ""))))
	lvl.tooltip_text = "The level its sessions start at; never above its cap"
	lvl.item_selected.connect(func(i: int) -> void:
		_set_client_profile(cid, {"level": levels[i]}, "%s: its sessions start at %s" % [who, lvl.get_item_text(i)]))
	row.add_child(lvl)
	for item in [["brain", "Second Brain", "Each session gets its own key to the Second Brain (it proposes, you approve)"],
			["document", "documents itself", "Claude Code writes its journal in the Second Brain as it works"],
			["remote", "Remote Control", "Claude Code's Remote Control: you follow the session from claude.ai/code or the Claude app"]]:
		var cb := CheckBox.new()
		cb.text = item[1]
		cb.tooltip_text = item[2]
		cb.add_theme_font_size_override("font_size", 12)
		cb.button_pressed = bool(p.get(item[0], false))
		var key: String = item[0]
		var label: String = item[1]
		cb.toggled.connect(func(on: bool) -> void:
			_set_client_profile(cid, {key: on}, "%s: %s %s" % [who, label, "on" if on else "off"]))
		row.add_child(cb)
	var prov := CheckBox.new()   # Loop 53: a permission of its own, off by default, confirmed when turned on
	prov.text = "provisions repositories"
	prov.tooltip_text = "It may make new GitHub repositories in your root folders (Repos › Provisioning by clients), each connected with its own key"
	prov.add_theme_font_size_override("font_size", 12)
	prov.button_pressed = bool(p.get("provision", false))
	prov.toggled.connect(func(on: bool) -> void:
		if not on:
			_set_client_profile(cid, {"provision": false}, "%s no longer provisions repositories" % who)
			return
		prov.set_pressed_no_signal(false)
		_confirm("Let %s make new GitHub repositories under your account, in your root folders (Repos › Provisioning by clients)? Each gets its own key, added as its deploy key; nothing existing is touched." % who,
			func() -> void: _set_client_profile(cid, {"provision": true}, "%s may provision repositories" % who)))
	row.add_child(prov)
	var term := CheckBox.new()   # Loop 56: governed terminals, a permission of its own, off by default, confirmed when turned on
	term.text = "opens terminals"
	term.tooltip_text = "It may open governed terminals that run only the programs you allowlist, without a shell, in the repositories you open to them (Repos › Terminals for clients)"
	term.add_theme_font_size_override("font_size", 12)
	term.button_pressed = bool(p.get("terminal", false))
	term.toggled.connect(func(on: bool) -> void:
		if not on:
			_set_client_profile(cid, {"terminal": false}, "%s no longer opens terminals" % who)
			return
		term.set_pressed_no_signal(false)
		_confirm("Let %s open governed terminals? It runs only the programs you allowlist in Repos › Terminals for clients, one at a time, without a shell, inside the repositories you open to it; each command is checked, shown in its terminal and logged. An allowlisted program's own features are the program's: allowlist only programs you trust." % who,
			func() -> void: _set_client_profile(cid, {"terminal": true}, "%s may open governed terminals" % who)))
	row.add_child(term)
	var life := OptionButton.new()   # Loop 57: close, restore, clean up; off by default, the owner's sessions only when chosen
	life.add_theme_font_size_override("font_size", 12)
	for it in [["lifecycle: off", "off"], ["closes its sessions", "own"], ["closes its and yours", "owner"]]:
		life.add_item(it[0])
		life.set_item_metadata(life.item_count - 1, it[1])
	var cur_life := str(p.get("lifecycle", "off"))
	life.select(maxi(0, ["off", "own", "owner"].find(cur_life)))
	life.tooltip_text = "Whether it may close sessions (stop + History, never delete), restore them, resume them after a crash and clean up with a plan it shows first. Protected sessions are never closed: busy, services, Remote Control, uncommitted or unpushed work, cloud machines, loans, the ones you keep."
	life.item_selected.connect(func(i: int) -> void:
		var m := str(life.get_item_metadata(i))
		if m == "off":
			_set_client_profile(cid, {"lifecycle": "off"}, "%s no longer closes sessions" % who)
			return
		life.select(maxi(0, ["off", "own", "owner"].find(cur_life)))
		var what := "the sessions it started (and theirs)" if m == "own" else "the sessions it started and YOUR sessions too (never another client's)"
		_confirm("Let %s close %s? Closing stops a session and puts it in History, nothing is deleted; it can restore them, resume them after a crash and clean up with a plan it shows first and you confirm in words. Busy sessions, services, Remote Control, uncommitted or unpushed work, cloud machines, loans and the sessions you keep are never closed." % [who, what],
			func() -> void: _set_client_profile(cid, {"lifecycle": m}, "%s may close %s" % [who, "its sessions" if m == "own" else "its sessions and yours"])))
	row.add_child(life)
	box.add_child(row)
	for kind in [["mcps", "MCP servers it may give them:", clients_last.get("mcps", []), "none in ⌁ MCP yet"],
			["experts", "Experts it may launch:", clients_last.get("experts", []), "no expert yet"],
			["secrets", "Secrets it may give its sessions (by name; the value goes from your vault to the session, never to it):", clients_last.get("secrets", []), "none in Keys › vault yet"]]:
		var fl := HFlowContainer.new()
		fl.add_theme_constant_override("h_separation", 10)
		var h := _muted(kind[1])
		h.add_theme_font_size_override("font_size", 12)
		fl.add_child(h)
		var field: String = kind[0]
		var ticked: Array = p.get(field, [])
		for it in kind[2]:
			var nm := str(it.get("name", ""))
			var cb := CheckBox.new()
			cb.text = nm
			cb.add_theme_font_size_override("font_size", 12)
			cb.button_pressed = nm in ticked
			if field == "experts" and not (it.get("secrets", []) as Array).is_empty():
				cb.disabled = true
				cb.tooltip_text = "It needs secrets: a client never gets one, you launch it yourself"
			cb.toggled.connect(func(on: bool) -> void:
				var now: Array = ticked.duplicate()
				if on and not (nm in now):
					now.append(nm)
				elif not on:
					now.erase(nm)
				_set_client_profile(cid, {field: now}, ("%s may give %s" if on else "%s no longer gives %s") % [who, nm]))
			fl.add_child(cb)
		if (kind[2] as Array).is_empty():
			fl.add_child(_muted(kind[3]))
		box.add_child(fl)
	return box


# Loop 51c: sessions lent to the client (it takes one to write to it; you take it back at any time)
func _client_loans(c: Dictionary) -> Control:
	var cid := str(c["id"])
	var who := str(c["name"])
	var box := VBoxContainer.new()
	box.add_theme_constant_override("separation", 4)
	var lent: Array = c.get("lent", [])
	var lent_ids := []
	for loan in lent:
		var sid := str(loan.get("session_id", ""))
		lent_ids.append(sid)
		var s := _session(sid)
		var row := HBoxContainer.new()
		row.add_theme_constant_override("separation", 8)
		var l := _muted("⇄ lent: « %s » · %s" % [str(s.get("name", sid)), "it holds it now" if bool(loan.get("attached", false)) else "not taken yet"])
		l.add_theme_font_size_override("font_size", 12)
		l.size_flags_horizontal = SIZE_EXPAND_FILL
		row.add_child(l)
		row.add_child(_small("Take back", func() -> void:
			var res := await engine.call_api("POST", "/mcp-clients/%s/take-back" % cid, {"session": sid})
			_toast(str(res["error"]) if res.has("error") else "« %s » taken back: %s no longer writes to it" % [str(s.get("name", sid)), who])
			await _load_clients(), "Its next write is refused at once; the session keeps running"))
		box.add_child(row)
	var ticked: Array = c.get("repos", [])
	var order := ["ask", "edits", "auto"]
	var cap := order.find(str(c.get("cap", "edits")))
	var pick := OptionButton.new()
	pick.add_item("Lend a session…")
	var ids := [""]
	for s in sessions:
		if str(s.get("tool", "")) in ["claude", "codex"] and str(s.get("repo_id", "")) in ticked and not bool(s.get("archived", false)) \
				and str(s.get("role", "")) != "orchestrator" and s.get("sandbox") == null and not (str(s["id"]) in lent_ids) \
				and order.find(str(s.get("level", "auto"))) <= cap and order.find(str(s.get("level", "auto"))) >= 0:
			pick.add_item("« %s »" % str(s["name"]))
			ids.append(str(s["id"]))
	pick.tooltip_text = "Claude Code or Codex sessions in its repositories, at most its cap: it takes one and writes to it in words, in the same terminal"
	pick.disabled = ids.size() == 1
	pick.item_selected.connect(func(i: int) -> void:
		if i == 0:
			return
		var res := await engine.call_api("POST", "/mcp-clients/%s/lend" % cid, {"session": ids[i]})
		_toast(str(res["error"]) if res.has("error") else "Lent to %s: it can take it now (attach_session)" % who)
		await _load_clients())
	box.add_child(pick)
	return box


func _client_form() -> Control:
	var form := HBoxContainer.new()
	form.add_theme_constant_override("separation", 8)
	var fname := LineEdit.new()
	fname.placeholder_text = "name (like ChatGPT)"
	fname.custom_minimum_size = Vector2(200, 0)
	form.add_child(fname)
	var flevel := OptionButton.new()
	flevel.add_item("◉ Reads")
	flevel.add_item("▶ Drives")
	form.add_child(flevel)
	var hint := _muted("")
	hint.add_theme_font_size_override("font_size", 11)
	form.add_child(_small("+ Make a client", func() -> void:
		if fname.text.strip_edges() == "":
			hint.text = "a name first"
			return
		var res := await engine.call_api("POST", "/mcp-clients", {"name": fname.text.strip_edges(), "level": ["read", "drive"][flevel.selected]})
		if res.has("error"):
			hint.text = str(res["error"])
			return
		_toast("Client %s made: copy its line for the tunnel" % str(res.get("name", "")))
		await _load_clients()))
	form.add_child(hint)
	return form
