class_name AppProvenance
extends RefCounted
## Loop 63: what this app loaded, measured when it starts, never guessed later from the checkout (which moves while the
## app runs: a merge into main does not change an app already open).
##  - From source (Godot --path app): a digest of app/**/*.gd, *.tscn and project.godot, the same one the engine
##    computes from a commit's blobs (engine/provenance.py), and the commit HEAD named at start, read from .git's own
##    files (no git on Windows needed). The engine then says whether the two agree.
##  - An exported build: BUILD.json beside the executable (written by tools/build_release.sh), or « unknown ».
## Nothing here reads a secret.


static func measure() -> Dictionary:
	var started := Time.get_unix_time_from_system()
	var out := {"component": "app", "kind": "unknown", "version": null, "commit": null, "commit_from": null,
		"code_sha256": null, "started_iso": Time.get_datetime_string_from_system(false, true), "started": started,
		"root": "", "godot": Engine.get_version_info().get("string", "")}
	if OS.has_feature("template"):
		var dir := OS.get_executable_path().get_base_dir()
		out["root"] = dir
		var b: Variant = JSON.parse_string(FileAccess.get_file_as_string(dir.path_join("BUILD.json")))
		if b is Dictionary:
			out["kind"] = "export"
			out["version"] = b.get("version", null)
			if str(b.get("commit", "")) != "":
				out["commit"] = str(b["commit"])
				out["commit_from"] = "BUILD.json"
		return out
	var app_dir := ProjectSettings.globalize_path("res://").trim_suffix("/")
	var repo := app_dir.get_base_dir()
	out["root"] = repo
	out["kind"] = "source"
	out["code_sha256"] = digest(files(app_dir))
	var c := head_commit(repo)
	if c != "":
		out["commit"] = c
		out["commit_from"] = ".git HEAD at start"
	return out


## {"app/…": bytes} for the files the digest covers, as engine/provenance.py wanted("app", …) chooses them.
static func files(app_dir: String) -> Dictionary:
	var out := {}
	_walk(app_dir, "app", out)
	return out


static func _walk(abs_dir: String, rel: String, out: Dictionary) -> void:
	var d := DirAccess.open(abs_dir)
	if d == null:
		return
	d.include_hidden = true
	for sub in d.get_directories():
		if not sub.begins_with("."):
			_walk(abs_dir.path_join(sub), rel + "/" + sub, out)
	for f in d.get_files():
		var r := rel + "/" + f
		if r == "app/project.godot" or f.ends_with(".gd") or f.ends_with(".tscn"):
			out[r] = FileAccess.get_file_as_bytes(abs_dir.path_join(f))


## The same digest as engine/provenance.py digest(): per file sha256 (carriage returns left out), then path + NUL +
## that, in path order.
static func digest(files_map: Dictionary) -> String:
	var keys: Array = files_map.keys()
	keys.sort()
	var h := HashingContext.new()
	h.start(HashingContext.HASH_SHA256)
	for rel in keys:
		var raw: PackedByteArray = files_map[rel]
		var body := raw.get_string_from_utf8().replace("\r", "").to_utf8_buffer() if raw.has(13) else raw
		var inner := HashingContext.new()
		inner.start(HashingContext.HASH_SHA256)
		if body.size() > 0:
			inner.update(body)
		h.update(str(rel).to_utf8_buffer())
		h.update(PackedByteArray([0]))
		h.update(inner.finish())
	return h.finish().hex_encode()


## The commit HEAD names, from .git's files: a folder, or a worktree's « gitdir: » file (a WSL path on Windows).
static func head_commit(repo: String) -> String:
	var git := repo.path_join(".git")
	if FileAccess.file_exists(git):
		var line := FileAccess.get_file_as_string(git).strip_edges()
		if not line.begins_with("gitdir:"):
			return ""
		git = local_path(line.substr(7).strip_edges())
		if git.is_relative_path():
			git = repo.path_join(git).simplify_path()
	elif not DirAccess.dir_exists_absolute(git):
		return ""
	var head := FileAccess.get_file_as_string(git.path_join("HEAD")).strip_edges()
	if head.length() >= 40 and head.is_valid_hex_number():
		return head
	if not head.begins_with("ref: "):
		return ""
	var ref := head.substr(5).strip_edges()
	var common := git
	if FileAccess.file_exists(git.path_join("commondir")):
		var cd := FileAccess.get_file_as_string(git.path_join("commondir")).strip_edges()
		common = local_path(cd) if not cd.is_relative_path() or cd.begins_with("/") else git.path_join(cd).simplify_path()
	for base in [git, common]:
		var loose := FileAccess.get_file_as_string(str(base).path_join(ref)).strip_edges()
		if loose.length() >= 40 and loose.is_valid_hex_number():
			return loose
	for l in FileAccess.get_file_as_string(common.path_join("packed-refs")).split("\n"):
		var parts := l.strip_edges().split(" ")
		if parts.size() == 2 and parts[1] == ref and parts[0].length() >= 40:
			return parts[0]
	return ""


## /mnt/c/… (a path git wrote from WSL) as C:/… when the app runs on Windows.
static func local_path(p: String) -> String:
	if OS.get_name() == "Windows" and p.begins_with("/mnt/") and p.length() > 6 and (p.length() == 6 or p[6] == "/"):
		return p[5].to_upper() + ":" + p.substr(6)
	return p


static func short(p: Variant) -> String:
	if not (p is Dictionary) or (p as Dictionary).is_empty():
		return "unknown"
	var c := str(p.get("commit", "")) if p.get("commit") != null else ""
	return " · ".join([str(p.get("kind", "unknown")), str(p.get("version")) if p.get("version") != null else "version unknown",
		c.substr(0, 7) if c != "" else "commit unknown", str(p.get("verified", "unknown"))])
