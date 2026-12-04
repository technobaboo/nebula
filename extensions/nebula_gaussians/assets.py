import os
import re

import bpy

LIBRARY = "Nebula Gaussians"
DIR = os.path.join(os.path.dirname(__file__), "assets")
BUNDLE = os.path.join(DIR, "gaussians.blend")


def library():
	return next((l for l in bpy.context.preferences.filepaths.asset_libraries if os.path.normpath(bpy.path.abspath(l.path)) == os.path.normpath(DIR)), None)


class NEBULA_OT_register_asset_library(bpy.types.Operator):
	bl_idname = "nebula.register_asset_library"
	bl_label = "Register Asset Library"
	bl_description = "Add the bundled gaussian node groups and materials to the asset libraries"

	def execute(self, context):
		lib = library() or context.preferences.filepaths.asset_libraries.new(name=LIBRARY, directory=DIR)
		# the proxy sync writes to the proxy camera, which link and pack would make read only
		lib.import_method = 'APPEND'
		context.preferences.is_dirty = True
		return {'FINISHED'}


class NEBULA_OT_publish_assets(bpy.types.Operator):
	bl_idname = "nebula.publish_assets"
	bl_label = "Publish Gaussian Assets"
	bl_description = "Write every node group and material marked as an asset in this file into the bundled asset library"

	def invoke(self, context, event):
		return context.window_manager.invoke_confirm(self, event, message=f"Overwrite {BUNDLE}?")

	def execute(self, context):
		ids = {i for coll in (bpy.data.node_groups, bpy.data.materials) for i in coll if i.asset_data and not i.library}
		if not ids:
			self.report({'WARNING'}, "Nothing in this file is marked as an asset")
			return {'CANCELLED'}
		os.makedirs(DIR, exist_ok=True)
		# uncompressed so git can store each publish as a delta
		bpy.data.libraries.write(BUNDLE, ids, fake_user=True, compress=False)
		if bpy.ops.asset.library_refresh.poll():
			bpy.ops.asset.library_refresh()
		self.report({'INFO'}, f"Published {len(ids)} assets")
		return {'FINISHED'}


def base(name):
	return re.sub(r"\.\d{3}$", "", name)


def plain(v):
	if isinstance(v, (str, bpy.types.ID)) or not hasattr(v, "__len__"):
		return v
	return tuple(v)


def snapshot(trees, mats):
	# socket identifiers can differ between versions, so values are kept by name
	mods = [
		(m, {i.name: plain(getattr(m.properties.inputs, i.identifier).value) for i in sockets(m.node_group)})
		for o in bpy.data.objects if not o.library
		for m in o.modifiers if m.type == 'NODES' and m.node_group in trees
	]
	nodes = [
		(n, {s.name: plain(s.default_value) for s in n.inputs if not s.is_linked and hasattr(s, "default_value")})
		for t in (*bpy.data.node_groups, *(m.node_tree for m in bpy.data.materials if m.node_tree and m not in mats))
		if not t.library and t not in trees
		for n in t.nodes if getattr(n, "node_tree", None) in trees
	]
	return mods, nodes


def sockets(tree):
	return [i for i in tree.interface.items_tree if i.item_type == 'SOCKET' and i.in_out == 'INPUT' and i.socket_type != 'NodeSocketGeometry']


def restore(mods, nodes):
	for m, vals in mods:
		ids = {i.name: i.identifier for i in sockets(m.node_group)}
		for k, v in vals.items():
			if k in ids:
				try:
					getattr(m.properties.inputs, ids[k]).value = v
				except (TypeError, ValueError):
					pass
	for n, vals in nodes:
		for s in n.inputs:
			if s.name in vals and not s.is_linked and hasattr(s, "default_value"):
				try:
					s.default_value = vals[s.name]
				except (TypeError, ValueError):
					pass


class NEBULA_OT_update_assets(bpy.types.Operator):
	bl_idname = "nebula.update_assets"
	bl_label = "Update Gaussian Assets"
	bl_description = "Replace the node groups and materials in this file with the published versions of the same name"
	bl_options = {'REGISTER', 'UNDO'}

	@classmethod
	def poll(cls, context):
		return os.path.isfile(BUNDLE)

	def invoke(self, context, event):
		return context.window_manager.invoke_confirm(self, event, message="Replace this file's gaussian node groups and materials with the published ones?")

	def execute(self, context):
		D = bpy.data
		colls = {"node_groups": D.node_groups, "materials": D.materials}
		with D.libraries.load(BUNDLE) as (src, _):
			published = {k: set(getattr(src, k)) for k in colls}
		old = {k: {i.name: i for i in c if not i.library and i.name in published[k]} for k, c in colls.items()}
		if not any(old.values()):
			self.report({'INFO'}, "Nothing in this file comes from the published assets")
			return {'CANCELLED'}

		before = {i.as_pointer() for c in (D.node_groups, D.materials, D.objects, D.cameras) for i in c}
		mods, nodes = snapshot(set(old["node_groups"].values()), set(old["materials"].values()))
		with D.libraries.load(BUNDLE) as (_, dst):
			for k, ids in old.items():
				setattr(dst, k, list(ids))

		new = lambda c: [i for i in c if i.as_pointer() not in before]
		# keep this file's own proxy and anything else the assets pull along that already exists here
		for o in new(D.objects):
			mine = next((x for x in D.objects if x is not o and not x.library and x.name == base(o.name)), None)
			if mine:
				data = o.data
				o.user_remap(mine)
				D.objects.remove(o)
				if isinstance(data, bpy.types.Camera) and not data.users:
					D.cameras.remove(data)

		replaced = 0
		for k, c in colls.items():
			for n in new(c):
				prev = old[k].pop(base(n.name), None)
				if prev is None:
					if n.asset_data:
						n.asset_clear()
					continue
				fake, asset = prev.use_fake_user, prev.asset_data is not None
				prev.user_remap(n)
				prev.use_fake_user = False
				c.remove(prev)
				n.name = base(n.name)
				n.use_fake_user = fake
				if n.asset_data and not asset:
					n.asset_clear()
				replaced += 1

		restore(mods, nodes)
		for lib in [l for l in D.libraries if os.path.normpath(bpy.path.abspath(l.filepath)) == os.path.normpath(BUNDLE) and not l.users_id]:
			D.libraries.remove(lib)
		self.report({'INFO'}, f"Updated {replaced} assets")
		return {'FINISHED'}


class NebulaPreferences(bpy.types.AddonPreferences):
	bl_idname = __package__

	def draw(self, context):
		col = self.layout.column()
		lib = library()
		col.label(text=f"Asset library: {lib.name if lib else 'not registered'}", icon='ASSET_MANAGER')
		col.operator(NEBULA_OT_register_asset_library.bl_idname)
		col.operator(NEBULA_OT_publish_assets.bl_idname)


def menu(self, context):
	self.layout.operator(NEBULA_OT_update_assets.bl_idname)
	self.layout.operator(NEBULA_OT_publish_assets.bl_idname)


classes = (NEBULA_OT_register_asset_library, NEBULA_OT_update_assets, NEBULA_OT_publish_assets, NebulaPreferences)


def register():
	for c in classes:
		bpy.utils.register_class(c)
	bpy.types.TOPBAR_MT_file_external_data.append(menu)


def unregister():
	bpy.types.TOPBAR_MT_file_external_data.remove(menu)
	for c in reversed(classes):
		bpy.utils.unregister_class(c)
