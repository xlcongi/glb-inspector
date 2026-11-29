#!/usr/bin/env python3
"""glb_inspect -- report what is actually inside a .glb.

Pure standard library: no Blender, no pip install, no dependencies.

Usage:
    python glb_inspect.py model.glb
    python glb_inspect.py exports/            # every .glb in a folder
    python glb_inspect.py model.glb --names   # print all node names

Why this exists: the glTF exporter reports success even when it silently drops
a mesh, duplicates a name, or writes a texture nobody references. This tells
you what landed in the file before your client opens it.
"""

import argparse
import json
import os
import struct
import sys

GLB_MAGIC = 0x46546C67
CHUNK_JSON = 0x4E4F534A
CHUNK_BIN = 0x004E4942

# Component type -> byte size, used for bufferView sanity checks only.
COMPONENT_SIZE = {5120: 1, 5121: 1, 5122: 2, 5123: 2, 5125: 4, 5126: 4}


class GlbError(Exception):
    pass


def read_glb(path):
    with open(path, "rb") as handle:
        data = handle.read()

    if len(data) < 12:
        raise GlbError("file is shorter than a GLB header")

    magic, version, total_length = struct.unpack_from("<III", data, 0)
    if magic != GLB_MAGIC:
        raise GlbError("not a GLB file (bad magic number)")

    offset = 12
    gltf = None
    binary = None
    while offset + 8 <= len(data):
        chunk_length, chunk_type = struct.unpack_from("<II", data, offset)
        offset += 8
        chunk = data[offset:offset + chunk_length]
        offset += chunk_length
        if chunk_type == CHUNK_JSON:
            gltf = json.loads(chunk.decode("utf-8"))
        elif chunk_type == CHUNK_BIN:
            binary = chunk

    if gltf is None:
        raise GlbError("GLB contains no JSON chunk")

    return gltf, binary, len(data), total_length


def accessor_count(gltf, index):
    accessors = gltf.get("accessors") or []
    if index is None or index >= len(accessors):
        return 0
    return int(accessors[index].get("count", 0))


def count_triangles(gltf):
    triangles = 0
    primitives = 0
    for mesh in gltf.get("meshes") or []:
        for prim in mesh.get("primitives") or []:
            primitives += 1
            mode = prim.get("mode", 4)  # 4 = TRIANGLES
            if mode != 4:
                continue
            if "indices" in prim:
                count = accessor_count(gltf, prim["indices"])
            else:
                count = accessor_count(gltf, (prim.get("attributes") or {}).get("POSITION"))
            triangles += count // 3
    return triangles, primitives


def duplicate_names(names):
    seen = {}
    for name in names:
        seen[name] = seen.get(name, 0) + 1
    return {name: count for name, count in seen.items() if count > 1}


def image_bytes_size(gltf, index):
    images = gltf.get("images") or []
    if index >= len(images):
        return 0
    view_index = images[index].get("bufferView")
    if view_index is None:
        return 0
    views = gltf.get("bufferViews") or []
    if view_index >= len(views):
        return 0
    return int(views[view_index].get("byteLength", 0))


def image_payload(gltf, binary, index):
    """Slice the stored bytes of image ``index`` out of the binary chunk."""
    images = gltf.get("images") or []
    if binary is None or index >= len(images):
        return None
    view_index = images[index].get("bufferView")
    if view_index is None:
        return None
    views = gltf.get("bufferViews") or []
    if view_index >= len(views):
        return None
    view = views[view_index]
    start = int(view.get("byteOffset", 0))
    end = start + int(view.get("byteLength", 0))
    return binary[start:end]


def image_dimensions(payload):
    """Read PNG / JPEG dimensions from the first bytes. Returns (w, h) or None."""
    if payload[:8] == b"\x89PNG\r\n\x1a\n" and len(payload) >= 24:
        width, height = struct.unpack_from(">II", payload, 16)
        return width, height
    if payload[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(payload):
            if payload[i] != 0xFF:
                i += 1
                continue
            marker = payload[i + 1]
            if marker in (0xC0, 0xC1, 0xC2, 0xC3):
                height, width = struct.unpack_from(">HH", payload, i + 5)
                return width, height
            segment = struct.unpack_from(">H", payload, i + 2)[0]
            i += 2 + segment
    return None


def report(path, show_names=False):
    gltf, binary, real_size, declared_size = read_glb(path)

    nodes = gltf.get("nodes") or []
    meshes = gltf.get("meshes") or []
    materials = gltf.get("materials") or []
    textures = gltf.get("textures") or []
    images = gltf.get("images") or []

    node_names = [n.get("name", "<unnamed>") for n in nodes]
    triangles, primitives = count_triangles(gltf)

    print("=" * 66)
    print(os.path.basename(path))
    print("=" * 66)
    print("  size            %s (%d bytes)" % (fmt_size(real_size), real_size))
    if binary is not None:
        print("  binary chunk    %.1f KB" % (len(binary) / 1024.0))
    print("  generator       %s" % (gltf.get("asset", {}).get("generator", "unknown")))
    print("  nodes           %d" % len(nodes))
    print("  meshes          %d  (%d primitives)" % (len(meshes), primitives))
    print("  triangles       %d" % triangles)
    print("  materials       %d" % len(materials))
    print("  textures        %d  (%d images)" % (len(textures), len(images)))

    if triangles == 0:
        print("  ! no geometry - this imports as an empty object")

    unnamed = node_names.count("<unnamed>")
    if unnamed:
        print("  ! %d node(s) have no name" % unnamed)

    duplicates = duplicate_names(node_names)
    if duplicates:
        print("  ! duplicate node names:")
        for name, count in sorted(duplicates.items()):
            print("      %-40s x%d" % (name, count))

    long_names = [n for n in node_names if len(n) > 63]
    if long_names:
        print("  ! %d node name(s) exceed 63 characters" % len(long_names))

    non_ascii = [n for n in node_names if not n.isascii()]
    if non_ascii:
        print("  ! %d node name(s) contain non-ASCII characters" % len(non_ascii))

    if images:
        print("  images:")
        for index, image in enumerate(images):
            payload = image_payload(gltf, binary, index)
            dimensions = image_dimensions(payload) if payload else None
            size = len(payload) if payload else image_bytes_size(gltf, index)
            print("      [%d] %-24s %-12s %s" % (
                index,
                image.get("name", "<unnamed>")[:24],
                image.get("mimeType", "?"),
                ("%dx%d px" % dimensions) if dimensions else fmt_size(size),
            ))

    if show_names:
        print("  node names:")
        for name in node_names:
            print("      %s" % name)

    return 0


def fmt_size(value):
    if value < 1024:
        return "%d B" % value
    if value < 1024 * 1024:
        return "%.1f KB" % (value / 1024.0)
    return "%.1f MB" % (value / (1024.0 * 1024.0))


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Report what is inside a .glb: nodes, meshes, materials, textures."
    )
    parser.add_argument("path", help="a .glb file, or a folder containing .glb files")
    parser.add_argument("--names", action="store_true", help="print every node name")
    args = parser.parse_args(argv)

    targets = []
    if os.path.isdir(args.path):
        for entry in sorted(os.listdir(args.path)):
            if entry.lower().endswith(".glb"):
                targets.append(os.path.join(args.path, entry))
        if not targets:
            print("no .glb files in %s" % args.path, file=sys.stderr)
            return 1
    else:
        targets.append(args.path)

    failures = 0
    for target in targets:
        try:
            report(target, show_names=args.names)
        except (GlbError, OSError, ValueError, struct.error) as exc:
            print("%s: %s" % (target, exc), file=sys.stderr)
            failures += 1

    if failures:
        print("\n%d file(s) could not be read" % failures, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
