"""Low-poly demo scene for Pocket Render.

Executed by Blender through engine/run_job.py. It builds a floating beveled
cube with a cream marker, an orbit ring, a plinth, and a round stage.
"""

import math

import bpy
from mathutils import Vector


def make_material(name, color, roughness=0.5, metallic=0.0):
    material = bpy.data.materials.new(name)
    material.use_nodes = True
    nodes = material.node_tree.nodes
    shader = nodes.get("Principled BSDF")
    if shader is None:
        shader = next(node for node in nodes if node.type == "BSDF_PRINCIPLED")
    shader.inputs["Base Color"].default_value = (*color, 1.0)
    shader.inputs["Roughness"].default_value = roughness
    shader.inputs["Metallic"].default_value = metallic
    return material


def add_bevel(obj, width, segments=2, angle_degrees=30):
    modifier = obj.modifiers.new("Soft edges", "BEVEL")
    modifier.width = width
    modifier.segments = segments
    modifier.limit_method = "ANGLE"
    modifier.angle_limit = math.radians(angle_degrees)
    return modifier


def add_area_light(scene, name, location, target, energy, size, color):
    data = bpy.data.lights.new(name, type="AREA")
    data.energy = energy
    data.shape = "DISK"
    data.size = size
    data.color = color
    obj = bpy.data.objects.new(name, data)
    scene.collection.objects.link(obj)
    obj.location = location
    direction = Vector(target) - Vector(location)
    obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    return obj


def build():
    scene = bpy.context.scene
    scene.render.fps = 12
    scene.frame_start = 1
    scene.frame_end = 25

    try:
        bpy.context.preferences.edit.keyframe_new_interpolation_type = "LINEAR"
    except Exception:
        pass

    world = bpy.data.worlds.new("Warm paper world")
    world.use_nodes = True
    background = next(
        node for node in world.node_tree.nodes if node.type == "BACKGROUND"
    )
    background.inputs["Color"].default_value = (0.78, 0.72, 0.62, 1.0)
    background.inputs["Strength"].default_value = 0.5
    scene.world = world

    stage_material = make_material("Warm stage", (0.62, 0.55, 0.45), roughness=0.86)
    plinth_material = make_material("Charcoal plinth", (0.024, 0.023, 0.021), roughness=0.4)
    cube_material = make_material("Signal orange", (0.95, 0.11, 0.025), roughness=0.32)
    cream_material = make_material("Cream", (0.9, 0.8, 0.62), roughness=0.4)
    ring_material = make_material("Ivory ring", (0.92, 0.86, 0.72), roughness=0.3)

    bpy.ops.mesh.primitive_cylinder_add(
        vertices=96, radius=3.5, depth=0.08, location=(0.0, 0.0, -0.04)
    )
    stage = bpy.context.active_object
    stage.name = "Stage"
    stage.data.materials.append(stage_material)

    bpy.ops.mesh.primitive_cylinder_add(
        vertices=64, radius=2.35, depth=0.3, location=(0.0, 0.0, 0.15)
    )
    plinth = bpy.context.active_object
    plinth.name = "Plinth"
    plinth.data.materials.append(plinth_material)
    add_bevel(plinth, 0.035, segments=2, angle_degrees=40)

    bpy.ops.mesh.primitive_cube_add(size=2.0, location=(0.0, 0.0, 1.55))
    cube = bpy.context.active_object
    cube.name = "Hero cube"
    cube.rotation_euler = (math.radians(20), math.radians(10), 0.0)
    cube.data.materials.append(cube_material)
    add_bevel(cube, 0.09, segments=2, angle_degrees=30)
    bpy.context.view_layer.update()

    bpy.ops.mesh.primitive_uv_sphere_add(
        segments=24, ring_count=12, radius=0.28, location=(0.55, -0.55, 2.72)
    )
    marker = bpy.context.active_object
    marker.name = "Cream marker"
    marker.data.materials.append(cream_material)
    bpy.ops.object.shade_smooth()
    marker.parent = cube
    marker.matrix_parent_inverse = cube.matrix_world.inverted()

    bpy.ops.mesh.primitive_torus_add(
        major_radius=1.95,
        minor_radius=0.055,
        major_segments=40,
        minor_segments=6,
        location=(0.0, 0.0, 1.55),
    )
    ring = bpy.context.active_object
    ring.name = "Orbit ring"
    ring.data.materials.append(ring_material)

    cube.rotation_euler = (math.radians(20), math.radians(10), 0.0)
    cube.keyframe_insert(data_path="rotation_euler", frame=1)
    cube.rotation_euler = (math.radians(20), math.radians(10), math.tau)
    cube.keyframe_insert(data_path="rotation_euler", frame=25)

    ring.rotation_euler = (math.radians(64), 0.0, 0.0)
    ring.keyframe_insert(data_path="rotation_euler", frame=1)
    ring.rotation_euler = (math.radians(64), 0.0, -math.tau)
    ring.keyframe_insert(data_path="rotation_euler", frame=25)

    camera_data = bpy.data.cameras.new("Camera")
    camera = bpy.data.objects.new("Camera", camera_data)
    scene.collection.objects.link(camera)
    camera.location = (8.6, -8.6, 7.4)
    direction = Vector((0.0, 0.0, 1.35)) - camera.location
    camera.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    camera.data.type = "ORTHO"
    camera.data.ortho_scale = 8.0
    scene.camera = camera

    add_area_light(
        scene,
        "Key light",
        (5.5, -6.5, 9.0),
        (0.0, 0.0, 1.4),
        800.0,
        5.0,
        (1.0, 0.92, 0.82),
    )
    add_area_light(
        scene,
        "Fill light",
        (-6.0, -3.0, 5.0),
        (0.0, 0.0, 1.4),
        320.0,
        6.0,
        (0.72, 0.82, 1.0),
    )
    add_area_light(
        scene,
        "Rim light",
        (2.0, 6.5, 7.0),
        (0.0, 0.0, 1.5),
        650.0,
        4.0,
        (1.0, 0.72, 0.5),
    )

    scene.frame_set(1)


if __name__ == "__main__":
    build()
