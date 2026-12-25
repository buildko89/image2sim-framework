extends Node3D
## af godot が置いたスクリプト。ロータを回し、`-- --selftest` で回転方向を確かめる（C# 不要）。

@export var search_root: NodePath
@export var rotor_names: PackedStringArray
@export var directions: PackedInt32Array   ## +1 = 上から見て反時計回り
@export var speed := 40.0                  ## rad/s

var rotors: Array[Node3D] = []
var selftest := false
var shot := ""
var elapsed := 0.0


func _ready() -> void:
	for a in OS.get_cmdline_user_args():
		if a == "--selftest": selftest = true
		elif a.begins_with("--screenshot="): shot = a.trim_prefix("--screenshot=")
	var root := get_node(search_root)
	for n in rotor_names:
		var r := root.find_child(n, true, false) as Node3D
		if r == null:
			push_error("Node not found: %s" % n)
			get_tree().quit(1)
			return
		rotors.append(r)
	if selftest: _selftest()


func _spin(i: int, angle: float) -> void:
	rotors[i].rotate_object_local(Vector3.UP, directions[i] * angle)


func _process(delta: float) -> void:
	if selftest or rotors.is_empty(): return
	for i in rotors.size(): _spin(i, speed * delta)
	elapsed += delta
	if shot != "" and elapsed > 1.5:
		get_viewport().get_texture().get_image().save_png(shot)
		get_tree().quit()


func _selftest() -> void:
	# 1 発ずつ回し、GLB に書かれた回転方向と合い、ほかのロータが動かないことを見る
	var ok := 0
	for i in rotors.size():
		var before := rotors.map(func(r): return r.global_transform.basis)
		_spin(i, 0.2)
		var moved := []
		for k in rotors.size():
			if not rotors[k].global_transform.basis.is_equal_approx(before[k]): moved.append(k)
		var turned: float = before[i].x.signed_angle_to(rotors[i].global_transform.basis.x, Vector3.UP)
		var extras: Dictionary = rotors[i].get_meta("extras", {})
		var want: String = extras.get("rotation_direction", "")
		var good: bool = moved == [i] and want == ("ccw" if turned > 0.0 else "cw")
		if good: ok += 1
		print("  %s want=%s turned=%.2f %s" % [rotor_names[i], want, turned, "OK" if good else "NG"])
	print("SELFTEST: %d/%d OK" % [ok, rotors.size()])
	get_tree().quit(0 if ok == rotors.size() else 1)
