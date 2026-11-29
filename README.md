# glb_inspect

One-file Python script that tells you what is actually inside a `.glb`.

No Blender. No `pip install`. No dependencies — standard library only.

```bash
python glb_inspect.py model.glb
```

```
==================================================================
SM_002.glb
==================================================================
  size            2.9 KB (2928 bytes)
  generator       Khronos glTF Blender I/O v4.2.83
  nodes           1
  meshes          0  (0 primitives)
  triangles       0
  materials       0
  textures        0  (0 images)
  ! no geometry - this imports as an empty object
```

## Why this exists

The glTF exporter reports success even when it silently drops a mesh, leaves
duplicate node names, or writes a texture nothing references. You find out when
the client opens the file.

This prints what landed in the file, before anyone else sees it.

## What it reports

- file size and binary chunk size, plus the generator string
- node count, mesh count, primitive count, triangle count
- material count, texture count
- **warnings for the things that break deliveries**:
  - no geometry (empty mesh that exported "successfully")
  - duplicate node names (the ones that become `Cube.001` downstream)
  - node names over 63 characters
  - non-ASCII node names
- embedded image dimensions (PNG and JPEG headers)

## Install

Nothing to install. Python 3.7+ is enough.

```bash
git clone https://github.com/xlcongi/glb-inspector
cd glb-inspector
python glb_inspect.py your_model.glb
```

Works on Windows, macOS and Linux.

## Usage

```bash
# one file
python glb_inspect.py model.glb

# every .glb in a folder
python glb_inspect.py exports/

# print every node name
python glb_inspect.py model.glb --names
```

Exit code is `0` when every file was read, `1` when at least one failed — so it
can be dropped into a CI step as-is.

## Scope

Read-only. It never modifies your files.

It does not open `.gltf` + external textures, only self-contained `.glb`.

---

## Related

If you also need to *fix* those names — sequential numbering, delivery checks,
one `.glb` per object — that is a separate Blender add-on:

**Batch Rename & glTF Export** — https://xlcongi.gumroad.com/l/wiixl

## License

MIT. Use it, fork it, ship it inside your own tools.
