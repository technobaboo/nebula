import os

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


class NebulaPreferences(bpy.types.AddonPreferences):
	bl_idname = __package__

	def draw(self, context):
		col = self.layout.column()
		lib = library()
		col.label(text=f"Asset library: {lib.name if lib else 'not registered'}", icon='ASSET_MANAGER')
		col.operator(NEBULA_OT_register_asset_library.bl_idname)
		col.operator(NEBULA_OT_publish_assets.bl_idname)


def menu(self, context):
	self.layout.operator(NEBULA_OT_publish_assets.bl_idname)


classes = (NEBULA_OT_register_asset_library, NEBULA_OT_publish_assets, NebulaPreferences)


def register():
	for c in classes:
		bpy.utils.register_class(c)
	bpy.types.TOPBAR_MT_file_external_data.append(menu)


def unregister():
	bpy.types.TOPBAR_MT_file_external_data.remove(menu)
	for c in reversed(classes):
		bpy.utils.unregister_class(c)
