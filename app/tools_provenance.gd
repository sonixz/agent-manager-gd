extends SceneTree
## Loop 63: prints AppProvenance.measure() as JSON (tests compare it with engine/provenance.py). Reads only.
##   godot --headless --path app --script res://tools_provenance.gd

func _init() -> void:
	var AppProvenance = load("res://modules/provenance/app_provenance.gd")
	print("PROVENANCE " + JSON.stringify(AppProvenance.measure()))
	quit()
