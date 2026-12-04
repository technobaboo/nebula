# nebula
Blender tool to make gaussian splats with geometry nodes.

## Setup

The `extensions/nebula_gaussians` folder is a Blender extension (5.3+) that handles the viewport preview, PLY export and the asset library.

1. In Preferences → Get Extensions → Repositories, add a local repository pointing at this repo's `extensions` folder.
2. Enable **Nebula Gaussians**.
3. In the extension's preferences hit **Register Asset Library**. The node groups and materials now show up in the asset browser under **Nebula Gaussians**.

## Usage

Gaussians in Blender are simply point cloud data with custom attributes matching the 3DGS ply format (without spherical harmonics for now):

- `color`, color with alpha as opacity
- `scale`, the standard deviation (sigma) along each local axis, same as 3DGS and Blender's own gaussian splats
- `orientation`, a quaternion
- `normal`

To see them, put **Render Gaussian Splats** as a modifier on the object with the gaussians. It projects every gaussian from the **Viewport Camera** node, which is the viewport while previewing and the active camera when rendering. The extension keeps a proxy camera in sync with the viewport for this, and creates one outside any scene if a file is missing it.

Other helpful node groups include:

1. Gaussian (just makes a gaussian manually)
2. Set Gaussian Attributes (if you have existing points this is much more efficient)
3. Gaussian Line (give a start and end point, color and thickness, and it'll draw a nice gaussian for you)
4. Gaussian Polyline (any mesh with edges will be turned into a gaussian line wireframe, with vertex colors for the gaussian colors)
5. Gaussian Curve Adaptive (gaussians along a curve, shortened on bends so they hug the curve and long on straights so the ends jet out. Curve radius determines line thickness)
6. Gaussian Curve (the older version, one gaussian per segment no matter the curvature)
7. Mesh2Gaussian (edges become lines and faces become flat gaussians)
8. Jitter (slightly moves gaussians randomly to produce a turbulent effect)
9. Gaussian Wiggle (moves gaussians over time)
10. Gaussian Heating (adds emission to gaussians according to temperature, making them realistically heat up)
11. Gaussian Bloom, Gaussian Vector Blur, Gaussian Vacuum and friends for effects

## Export

File → Export → **Gaussian Splatting PLY** writes every visible gaussian point cloud as a standard 3DGS ply (binary or ascii), converted to y down.

## Editing the assets

`nebula.blend` is where the node groups get worked on. After changing them, run File → External Data → **Publish Gaussian Assets**, which writes everything marked as an asset in the file into `extensions/nebula_gaussians/assets/gaussians.blend`. Assets get appended, so a file that already has a copy keeps the old one, and dragging the asset in again makes a `.001` copy next to it.

## Quirks

Because this is using geometry nodes, gaussians are billboarded cards so Blender can render them like mesh particles. Each card reaches out to 3 sigma, like other splat renderers.

This means all processing for gaussians is done on CPU except for rendering them, despite being instanced. This is unavoidable as long as Geometry Nodes calculates on CPU.

Speaking of which... due to Blender's quirks (geonodes will run on hidden objects) you must enable "Disable in Viewport" in the outliner panel's filters and disable that for each object you do not want geonodes to process!

Every object with Render Gaussian Splats re-evaluates whenever the viewport moves, since the proxy camera moves with it. The splats also trail the view by a frame while orbiting, because the proxy only updates after the viewport has drawn.
