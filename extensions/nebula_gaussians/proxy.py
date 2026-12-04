import bpy
from bpy.app.handlers import persistent

KEY = "viewport_proxy_sync"
GROUP = "Viewport Camera"


def slots():
	for g in bpy.data.node_groups:
		if not g.name.startswith(GROUP):
			continue
		for n in g.nodes:
			if n.bl_idname == 'GeometryNodeSwitch' and n.input_type == 'OBJECT':
				yield n.inputs['True']


def proxies():
	return {s.default_value for s in slots() if s.default_value and s.default_value.type == 'CAMERA' and not s.default_value.library}


def ensure():
	for s in slots():
		if s.default_value is None and not s.id_data.library:
			cam = bpy.data.objects.new("Viewport_Camera_Proxy", bpy.data.cameras.new("Viewport_Camera_Proxy"))
			s.default_value = cam


def sync():
	r3d = bpy.context.region_data
	space = bpy.context.space_data
	state = bpy.app.driver_namespace.get(KEY)
	if r3d is None or state is None:
		return

	w = r3d.window_matrix
	snap = (tuple(map(tuple, r3d.view_matrix)), r3d.is_perspective, space.lens, space.clip_start, space.clip_end, w[0][0], w[1][1])
	# each viewport only writes when it moved itself, so two open viewports can't keep overwriting each other
	region = bpy.context.region.as_pointer()
	if state["last"].get(region) == snap:
		return
	state["last"][region] = snap

	m = r3d.view_matrix.inverted()
	for cam in proxies():
		cam.matrix_world = m
		d = cam.data
		d.clip_start = space.clip_start
		d.clip_end = space.clip_end
		d.sensor_fit = 'AUTO'
		# the viewport lens behaves like a 72mm sensor
		d.sensor_width = 72
		if r3d.is_perspective:
			d.type = 'PERSP'
			d.lens = space.lens
		else:
			d.type = 'ORTHO'
			d.ortho_scale = 2 / min(w[0][0], w[1][1])


def enable():
	disable()
	bpy.app.driver_namespace[KEY] = {
		"handle": bpy.types.SpaceView3D.draw_handler_add(sync, (), 'WINDOW', 'POST_VIEW'),
		"last": {},
	}


def disable():
	state = bpy.app.driver_namespace.pop(KEY, None)
	if state:
		bpy.types.SpaceView3D.draw_handler_remove(state["handle"], 'WINDOW')


@persistent
def on_load(_):
	ensure()
	state = bpy.app.driver_namespace.get(KEY)
	if state:
		state["last"].clear()


class VIEW3D_OT_enable_viewport_sync(bpy.types.Operator):
	bl_idname = "view3d.enable_viewport_sync"
	bl_label = "Enable Viewport Camera Sync"
	bl_description = "Keep the viewport camera proxy following the 3D viewport"

	def execute(self, context):
		enable()
		return {'FINISHED'}


class VIEW3D_OT_disable_viewport_sync(bpy.types.Operator):
	bl_idname = "view3d.disable_viewport_sync"
	bl_label = "Disable Viewport Camera Sync"
	bl_description = "Stop the viewport camera proxy from following the 3D viewport"

	def execute(self, context):
		disable()
		return {'FINISHED'}


classes = (VIEW3D_OT_enable_viewport_sync, VIEW3D_OT_disable_viewport_sync)


def register():
	for c in classes:
		bpy.utils.register_class(c)
	bpy.app.handlers.load_post.append(on_load)
	# bpy.data is off limits while registering
	bpy.app.timers.register(ensure, first_interval=0)
	enable()


def unregister():
	disable()
	if on_load in bpy.app.handlers.load_post:
		bpy.app.handlers.load_post.remove(on_load)
	for c in reversed(classes):
		bpy.utils.unregister_class(c)
