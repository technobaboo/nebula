import math

import bpy
import numpy as np
from bpy.props import EnumProperty, IntProperty
from bpy_extras.io_utils import ExportHelper
from mathutils import Euler, Matrix

# the splat material draws size as 4 sigma
SIGMA = 0.25
SH_C0 = 0.28209479177387814
GEOMETRY = {'MESH', 'CURVE', 'CURVES', 'SURFACE', 'FONT', 'META', 'POINTCLOUD', 'VOLUME', 'GREASEPENCIL'}


def read(attr, prop, width, n):
	a = np.empty(n * width, dtype=np.float32)
	attr.data.foreach_get(prop, a)
	return a.reshape(n, width) if width > 1 else a


def orientations(attrs, n):
	a = attrs.get("orientation")
	if a is None:
		q = np.zeros((n, 4), np.float32)
		q[:, 0] = 1
		return q
	if a.data_type == 'QUATERNION':
		return read(a, "value", 4, n)
	# Set Gaussian Orientation stores a vector, which is the rotation as euler
	e = read(a, "vector", 3, n)
	return np.array([Euler(v).to_quaternion() for v in e], np.float32)


def rotations(q):
	q = q / np.linalg.norm(q, axis=1, keepdims=True)
	w, x, y, z = q.T
	return np.stack([
		np.stack([1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)], -1),
		np.stack([2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)], -1),
		np.stack([2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)], -1),
	], 1)


def colors(attrs, n):
	a = attrs.get("color")
	if a is None:
		return np.ones((n, 4), np.float32)
	if a.data_type in ('FLOAT_COLOR', 'BYTE_COLOR'):
		return read(a, "color", 4, n)
	c = np.ones((n, 4), np.float32)
	c[:, :3] = read(a, "vector", 3, n)
	return c


def srgb(c):
	c = np.maximum(c, 0)
	return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)


def gather(obj, depsgraph, to_world):
	geo = obj.evaluated_get(depsgraph).evaluated_geometry()
	pc = geo.pointcloud
	if pc is None or not len(pc.points):
		return None
	n = len(pc.points)
	attrs = pc.attributes

	if "size" in attrs:
		size = read(attrs["size"], "vector", 3, n)
	elif "radius" in attrs:
		size = np.repeat(read(attrs["radius"], "value", 1, n)[:, None], 3, 1)
	else:
		size = np.ones((n, 3), np.float32)

	M = np.array(to_world @ obj.matrix_world)
	pos = read(attrs["position"], "vector", 3, n) @ M[:3, :3].T + M[:3, 3]

	# transform the covariance rather than the axes, so non uniform scale and mirroring stay correct
	R = rotations(orientations(attrs, n))
	cov = np.einsum('nij,nj,nkj->nik', R, (size * SIGMA) ** 2, R)
	cov = M[:3, :3] @ cov @ M[:3, :3].T
	var, axes = np.linalg.eigh(cov)
	axes[np.linalg.det(axes) < 0, :, 0] *= -1
	quat = np.array([Matrix(a.tolist()).to_quaternion() for a in axes], np.float32)

	c = colors(attrs, n)
	alpha = np.clip(c[:, 3], 1e-5, 1 - 1e-5)
	return np.hstack([
		pos,
		np.zeros((n, 3)),
		(srgb(c[:, :3]) - 0.5) / SH_C0,
		np.log(alpha / (1 - alpha))[:, None],
		np.log(np.sqrt(np.maximum(var, 1e-16))),
		quat,
	])


class EXPORT_OT_gaussian_splat_ply(bpy.types.Operator, ExportHelper):
	bl_idname = "export_scene.gaussian_splat_ply"
	bl_label = "Export Gaussian Splatting PLY"
	bl_description = "Export visible gaussian point clouds as a 3DGS PLY"
	filename_ext = ".ply"

	export_format: EnumProperty(
		name="Format",
		items=[
			('BINARY', "Binary", "binary_little_endian, what most viewers expect"),
			('ASCII', "ASCII", "human readable"),
		],
		default='BINARY',
	)
	sh_degree: IntProperty(name="SH Degree", default=3, min=0, max=3, description="higher bands are written as zeros")

	def execute(self, context):
		depsgraph = context.evaluated_depsgraph_get()
		# blender is z up, 3dgs is y down
		to_world = Matrix.Rotation(math.radians(90), 4, 'X')
		chunks, failed = [], []
		for obj in context.scene.objects:
			if obj.type not in GEOMETRY or not obj.visible_get(view_layer=context.view_layer):
				continue
			try:
				d = gather(obj, depsgraph, to_world)
			except Exception as e:
				failed.append(f"{obj.name}: {e}")
				continue
			if d is not None:
				chunks.append(d)

		if not chunks:
			self.report({'WARNING'}, "No gaussian point clouds to export")
			return {'CANCELLED'}

		d = np.vstack(chunks)
		rest = 3 * ((self.sh_degree + 1) ** 2 - 1)
		d = np.hstack([d[:, :9], np.zeros((len(d), rest)), d[:, 9:]]).astype('<f4')

		props = ["x", "y", "z", "nx", "ny", "nz", "f_dc_0", "f_dc_1", "f_dc_2"]
		props += [f"f_rest_{i}" for i in range(rest)]
		props += ["opacity", "scale_0", "scale_1", "scale_2", "rot_0", "rot_1", "rot_2", "rot_3"]
		fmt = "binary_little_endian" if self.export_format == 'BINARY' else "ascii"
		header = f"ply\nformat {fmt} 1.0\nelement vertex {len(d)}\n" + "".join(f"property float {p}\n" for p in props) + "end_header\n"

		with open(self.filepath, "wb") as f:
			f.write(header.encode())
			if self.export_format == 'BINARY':
				d.tofile(f)
			else:
				np.savetxt(f, d, fmt="%.7g")

		if failed:
			self.report({'WARNING'}, f"Exported {len(d)} gaussians, skipped {len(failed)} objects: " + "; ".join(failed))
		else:
			self.report({'INFO'}, f"Exported {len(d)} gaussians")
		return {'FINISHED'}


def menu(self, context):
	self.layout.operator(EXPORT_OT_gaussian_splat_ply.bl_idname, text="Gaussian Splatting PLY (.ply)")


def register():
	bpy.utils.register_class(EXPORT_OT_gaussian_splat_ply)
	bpy.types.TOPBAR_MT_file_export.append(menu)


def unregister():
	bpy.types.TOPBAR_MT_file_export.remove(menu)
	bpy.utils.unregister_class(EXPORT_OT_gaussian_splat_ply)
