"""Bounded UE5.6 cooked-header reader; payloads are never decoded or changed."""
import struct
import functools
import json
import os
from pathlib import Path, PurePosixPath
import runpy
import subprocess
import sys
import tempfile


class Reader:
    def __init__(self, data):
        self.data = data
        self.pos = 0

    def take(self, size):
        if size < 0 or self.pos + size > len(self.data):
            raise ValueError('Truncated cooked package header')
        result = self.data[self.pos:self.pos + size]
        self.pos += size
        return result

    def values(self, fmt):
        return struct.unpack('<' + fmt, self.take(struct.calcsize('<' + fmt)))

    def integer(self):
        return self.values('i')[0]

    def count(self):
        result = self.integer()
        if not 0 <= result <= len(self.data):
            raise ValueError('Invalid cooked header array count')
        return result

    def string(self):
        size = self.integer()
        raw = self.take(size if size >= 0 else -size * 2)
        return raw.decode('utf-8' if size >= 0 else 'utf-16-le').rstrip('\0')


def legacy_dependencies(data):
    """Read export preload lists without usmap or export/property loading.

    Format: retoc v0.1.5 legacy_asset.rs, FLegacyPackageFileSummary and
    FObjectExport. Only the pinned SDK's cooked UE5.6 layout is accepted.
    """
    s = Reader(data)
    magic, legacy, ue3, ue4, ue5, licensee = s.values('I5i')
    if magic != 0x9e2a83c1 or legacy != -9 or ue4 not in (0, 522) or ue5 not in (0, 1017) or licensee != 0:
        raise ValueError('Unsupported cooked package version; expected UE5.6')
    s.take(20)  # Saved hash.
    header_size = s.integer()
    s.take(s.count() * 20)  # Custom versions: GUID and version.
    name = s.string()
    flags = s.values('I')[0]
    if not flags & 0x80000000 or not flags & 0x200:
        raise ValueError('Expected a cooked package with editor data filtered')
    s.take(24)  # Name map, soft object paths, gatherable text.
    exports, export_offset = s.values('2i')
    imports, import_offset = s.values('2i')
    cells = s.values('4i')
    if cells[0] or cells[2]:
        raise ValueError('Verse cell dependencies are not supported')
    s.take(24)  # Metadata, depends, soft packages, searchable names, thumbnails.
    s.take(s.count() * 8)  # Package generations.
    for _ in range(2):
        s.take(10)
        s.string()  # Saved-by and compatible engine versions.
    if s.values('2I') != (0, 0):
        raise ValueError('Legacy package compression is not supported')
    s.take(4)  # Package source.
    for _ in range(s.count()):
        s.string()
    s.take(16)  # Registry offset, bulk offset, world tile offset.
    s.take(s.count() * 4)  # Chunk IDs.
    preload_count, preload_offset = s.values('2i')
    stride = 96 if flags & 0x2000 else 112
    if not (s.pos <= export_offset <= len(data) and exports >= 0 and export_offset + exports * stride <= len(data)):
        raise ValueError('Invalid cooked export map bounds')
    if not (preload_count >= 0 and 0 <= preload_offset <= len(data) and preload_offset + 4 * preload_count <= len(data)):
        raise ValueError('Invalid cooked preload dependency bounds')
    if header_size != len(data):
        raise ValueError('Expected a complete split cooked header')
    preload = struct.unpack_from('<' + 'i' * preload_count, data, preload_offset)
    records = []
    self_exports = []
    for i in range(exports):
        first, *counts = struct.unpack_from('<5i', data, export_offset + i * stride + 76)
        if any(n < 0 for n in counts) or (first < 0 and sum(counts)) or (first >= 0 and first + sum(counts) > preload_count):
            raise ValueError('Invalid export preload dependency range')
        records.append((first, counts))
        if first < 0:
            continue
        # Legacy phase order: serialize/serialize, create/serialize,
        # serialize/create, create/create. A self create/serialize edge is safe.
        at = first + counts[0]
        selected = preload[at:at + counts[1]]
        if i + 1 in selected:
            self_exports.append(i)
    return {'name': name, 'exports': exports, 'imports': imports,
            'preload': list(preload), 'records': records, 'self_exports': self_exports}


def restore_self_dependencies(data, exports):
    """Restore explicit source create-before-serialize self edges only.

    Preserve every import, export, export command order, payload byte and bulk
    reference. The existing create->serialize graph order is never changed.
    """
    if not exports:
        return data, 0
    if len(data) < 60:
        raise ValueError('Truncated Zen package summary')
    fields = list(struct.unpack_from('<15I', data))
    _, header_size, _, _, _, _, _, _, export_map, bundles, dep_headers, dep_entries, names, cell_imports, cell_exports = fields
    if not (60 <= export_map <= bundles <= dep_headers <= dep_entries <= names <= header_size <= len(data)):
        raise ValueError('Invalid Zen dependency section bounds')
    if cell_imports != bundles or cell_exports != bundles:
        raise ValueError('Verse cell maps are not supported')
    if (bundles - export_map) % 72 or (names - dep_entries) % 4:
        raise ValueError('Invalid Zen export/dependency record sizes')
    export_count = (bundles - export_map) // 72
    if dep_entries - dep_headers != export_count * 20 or any(type(i) is not int or not 0 <= i < export_count for i in exports):
        raise ValueError('Source and Zen export maps differ')
    entries = struct.unpack_from('<' + 'i' * ((names - dep_entries) // 4), data, dep_entries)
    replacement = []
    headers = bytearray()
    added = 0
    selected = set(exports)
    for i in range(export_count):
        first, *counts = struct.unpack_from('<i4I', data, dep_headers + i * 20)
        if first < 0 or first + sum(counts) > len(entries):
            raise ValueError('Invalid Zen dependency bundle range')
        new_first = len(replacement)
        for phase in range(4):
            part = list(entries[first:first + counts[phase]])
            first += counts[phase]
            if phase == 2 and i in selected and i + 1 not in part:
                part.insert(0, i + 1)
                counts[phase] += 1
                added += 1
            replacement.extend(part)
        headers.extend(struct.pack('<i4I', new_first, *counts))
    if not added:
        return data, 0
    delta = added * 4
    fields[1] += delta
    fields[12] += delta
    summary = bytearray(data[:dep_headers])
    struct.pack_into('<15I', summary, 0, *fields)
    result = bytes(summary) + headers + struct.pack('<' + 'i' * len(replacement), *replacement) + data[names:]
    if result[header_size + delta:] != data[header_size:]:
        raise ValueError('Zen dependency repair changed export payload bytes')
    return result, added


def source_dependencies(root):
    result = {}
    for path in sorted(Path(root).rglob('*')):
        if path.suffix.lower() not in ('.uasset', '.umap'):
            continue
        record = legacy_dependencies(path.read_bytes())
        if record['self_exports']:
            key = path.relative_to(root).as_posix().casefold()
            if key in result:
                raise ValueError('Duplicate cooked package path: ' + key)
            result[key] = record['self_exports']
    return result


def repair_container(retoc, source, utoc, needed, run=subprocess.run):
    """Retain source dependency edges after to-zen, before any install copy.

    retoc owns the container indexes, hashes, alignment and package store. Its
    raw round trip preserves the package paths and companion PAK. Temporary
    chunks are removed on success or failure, never retained as build caches.
    """
    if not needed:
        return 0
    utoc = Path(utoc)
    with tempfile.TemporaryDirectory(prefix='package-deps-', dir=utoc.parent) as directory:
        work = Path(directory)
        raw = work / 'raw'
        def invoke(*args):
            return run([str(retoc), *map(str, args)], check=True, capture_output=True,
                       text=True, encoding='utf-8', errors='replace')
        invoke('unpack-raw', utoc, raw)
        manifest = json.loads((raw / 'manifest.json').read_text(encoding='utf-8'))
        if manifest.get('version') != 'ReplaceIoChunkHashWithIoHash' or manifest.get('mount_point') != '../../../':
            raise ValueError('Unsupported IoStore container; dependencies were not rewritten')
        found = set()
        changed = 0
        for chunk, path in manifest['chunk_paths'].items():
            if not isinstance(path, str) or not path.startswith('../../../'):
                raise ValueError('Invalid cooked package mount path')
            relative = PurePosixPath(path[9:])
            if relative.is_absolute() or '..' in relative.parts or '\\' in path:
                raise ValueError('Cooked package path escapes the build')
            key = relative.as_posix().casefold()
            if key not in needed:
                continue
            if len(chunk) != 24 or any(c not in '0123456789abcdef' for c in chunk):
                raise ValueError('Invalid raw package chunk ID')
            found.add(key)
            package = raw / 'chunks' / chunk
            before = package.read_bytes()
            after, count = restore_self_dependencies(before, needed[key])
            if count:
                package.write_bytes(after)
                changed += count
        if found != set(needed):
            raise ValueError('Cooked packages with preload dependencies were omitted: ' + ', '.join(sorted(set(needed) - found)))
        if not changed:
            return 0
        packed = work / utoc.name
        invoke('pack-raw', raw, packed)
        # Verify hashes over every rewritten/unchanged chunk before publishing
        # either output file. Existing build_mod.py performs install afterwards.
        invoke('verify', packed)
        for suffix in ('.ucas', '.utoc'):
            if not packed.with_suffix(suffix).is_file():
                raise ValueError('Incomplete corrected IoStore package')
        for suffix in ('.ucas', '.utoc'):
            os.replace(packed.with_suffix(suffix), utoc.with_suffix(suffix))
    print('Package dependencies: restored ' + str(changed) + ' source create-before-serialize edges.', flush=True)
    return changed


def runner(original):
    @functools.wraps(original)
    def run(cmd, *args, **kwargs):
        command = list(map(str, cmd))
        if len(command) != 6 or command[1:4] != ['to-zen', '--version', 'UE5_6']:
            return original(cmd, *args, **kwargs)
        needed = source_dependencies(Path(command[4]))
        result = original(cmd, *args, **kwargs)
        if result.returncode == 0:
            repair_container(command[0], command[4], command[5], needed, original)
        return result
    return run


def main():
    # Change only the output package name, never the roster/config directory.
    # Source, --install and --game arguments keep their native meanings.
    packer = Path(__file__).with_name('build_mod.py')
    import _ffr_package_order as order
    previous_argv = sys.argv[:]
    if len(sys.argv) >= 3:
        sys.argv[2] = order.build_name(sys.argv[2])
    original = subprocess.run
    subprocess.run = runner(original)
    try:
        sys.argv[0] = str(packer)
        runpy.run_path(str(packer), run_name='__main__')
    finally:
        subprocess.run = original
        sys.argv[:] = previous_argv


if __name__ == '__main__':
    main()
