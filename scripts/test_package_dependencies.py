"""Cooked source dependency preservation and failure before installation."""
import ast
import importlib.util
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'assets/existing_visions/payload'))
import _ffr_package_dependencies as deps


def legacy_fixture(unversioned=True):
    def string(value):
        raw = value.encode() + b'\0'
        return struct.pack('<i', len(raw)) + raw
    flags = 0x80000200 | (0x2000 if unversioned else 0)
    data = bytearray(struct.pack('<I5i', 0x9e2a83c1, -9, 0, 0, 0, 0) + bytes(20) + bytes(8))
    data += string('/Game/Test/Dependency') + struct.pack('<I', flags) + bytes(24)
    export_location = len(data)
    data += struct.pack('<4i', 2, 0, 0, 0) + bytes(16) + bytes(24) + bytes(4)
    data += (bytes(10) + string('')) * 2 + bytes(16) + bytes(16) + bytes(4)
    preload_location = len(data)
    data += bytes(8) + bytes(16)
    offset = len(data)
    stride = 96 if unversioned else 112
    exports = bytearray(stride * 2)
    # Export 1 must exist before loading itself and its child, export 2.
    struct.pack_into('<5i', exports, 76, 0, 0, 2, 0, 0)
    struct.pack_into('<5i', exports, stride + 76, 2, 0, 1, 0, 0)
    preload_offset = offset + len(exports)
    data += exports + struct.pack('<3i', 1, 2, 2)
    struct.pack_into('<i', data, 44, len(data))
    struct.pack_into('<i', data, export_location + 4, offset)
    struct.pack_into('<2i', data, preload_location, 3, preload_offset)
    return bytes(data), offset, preload_offset


def zen_fixture():
    export_map = 60
    commands = export_map + 144
    headers = commands + 32
    entries = headers + 40
    names = entries + 8
    header_size = names + 7
    fields = [0, header_size, 0, 0, 0x80002200, 900, 60, 60,
              export_map, commands, headers, entries, names, commands, commands]
    raw = bytearray(struct.pack('<15I', *fields)) + bytearray(144 + 32)
    raw += struct.pack('<i4I', 0, 1, 0, 1, 0)
    raw += struct.pack('<i4I', 2, 0, 0, 0, 0)
    raw += struct.pack('<2i', 2, 2) + b'names!\0'
    raw += b'opaque export and bulk data: \x00\xff\x01'
    return bytes(raw)


class DependencyTests(unittest.TestCase):
    def test_cooked_reader_handles_tagged_and_unversioned_headers(self):
        for flag in (True, False):
            raw, _, _ = legacy_fixture(flag)
            result = deps.legacy_dependencies(raw)
            self.assertEqual(result['self_exports'], [0, 1])
            self.assertEqual(result['preload'], [1, 2, 2])
            self.assertEqual(result['records'], [(0, [0, 2, 0, 0]), (2, [0, 1, 0, 0])])

    def test_bad_version_and_dependency_range_are_refused(self):
        raw, export, _ = legacy_fixture()
        for offset, value in ((4, -8), (export + 76, 100)):
            broken = bytearray(raw)
            struct.pack_into('<i', broken, offset, value)
            with self.assertRaises(ValueError):
                deps.legacy_dependencies(bytes(broken))
        with self.assertRaises(ValueError):
            deps.legacy_dependencies(raw[:-1])

    def test_restore_keeps_commands_payload_and_other_dependencies(self):
        raw = zen_fixture()
        repaired, added = deps.restore_self_dependencies(raw, [0, 1])
        self.assertEqual(added, 2)
        self.assertEqual(repaired[60:236], raw[60:236])
        self.assertEqual(struct.unpack_from('<i4I', repaired, 236), (0, 1, 0, 2, 0))
        self.assertEqual(struct.unpack_from('<i4I', repaired, 256), (3, 0, 0, 1, 0))
        self.assertEqual(struct.unpack_from('<4i', repaired, 276), (2, 1, 2, 2))
        old_size = struct.unpack_from('<I', raw, 4)[0]
        new_size = struct.unpack_from('<I', repaired, 4)[0]
        self.assertEqual(new_size, old_size + 8)
        self.assertEqual(repaired[new_size:], raw[old_size:])
        self.assertEqual(deps.restore_self_dependencies(repaired, [0, 1]), (repaired, 0))
        self.assertEqual(deps.restore_self_dependencies(raw, []), (raw, 0))

    def test_invalid_zen_ranges_and_mismatched_exports_are_refused(self):
        raw = zen_fixture()
        with self.assertRaises(ValueError):
            deps.restore_self_dependencies(raw, [2])
        broken = bytearray(raw)
        struct.pack_into('<I', broken, 48, len(raw) + 100)
        with self.assertRaises(ValueError):
            deps.restore_self_dependencies(broken, [0])

    def test_failed_verification_cannot_publish_partial_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            utoc = root / 'mod.utoc'
            utoc.write_bytes(b'old TOC')
            utoc.with_suffix('.ucas').write_bytes(b'old UCAS')
            utoc.with_suffix('.pak').write_bytes(b'loose movie companion')
            chunk = 'a' * 22 + '01'
            def run(cmd, **kwargs):
                if cmd[1] == 'unpack-raw':
                    raw = Path(cmd[3]); (raw / 'chunks').mkdir(parents=True)
                    (raw / 'chunks' / chunk).write_bytes(zen_fixture())
                    (raw / 'manifest.json').write_text(json.dumps({
                        'version': 'ReplaceIoChunkHashWithIoHash', 'mount_point': '../../../',
                        'chunk_paths': {chunk: '../../../FFRS/Content/Test.uasset'}}))
                elif cmd[1] == 'pack-raw':
                    Path(cmd[3]).write_bytes(b'new TOC')
                    Path(cmd[3]).with_suffix('.ucas').write_bytes(b'new UCAS')
                else:
                    raise subprocess.CalledProcessError(1, cmd, stderr='hash failure')
                return subprocess.CompletedProcess(cmd, 0)
            with self.assertRaises(subprocess.CalledProcessError):
                deps.repair_container('retoc', root, utoc, {'ffrs/content/test.uasset': [0]}, run)
            self.assertEqual(utoc.read_bytes(), b'old TOC')
            self.assertEqual(utoc.with_suffix('.ucas').read_bytes(), b'old UCAS')
            self.assertEqual(utoc.with_suffix('.pak').read_bytes(), b'loose movie companion')
            self.assertEqual(list(root.glob('package-deps-*')), [])

    def test_failed_conversion_and_unrelated_commands_are_not_rewritten(self):
        original = mock.Mock(return_value=subprocess.CompletedProcess([], 1))
        with mock.patch.object(deps, 'source_dependencies', return_value={'x': [0]}), mock.patch.object(deps, 'repair_container') as repair:
            deps.runner(original)(['retoc', 'to-zen', '--version', 'UE5_6', 'source', 'out'])
            repair.assert_not_called()
            deps.runner(original)(['retoc', 'list', 'game.utoc'])
            self.assertEqual(original.call_count, 2)

    def test_builder_uses_scoped_packer_without_changing_sdk_source_set(self):
        spec = importlib.util.spec_from_file_location('dep_installer', ROOT / 'assets/existing_visions/install_existing_visions.py')
        installer = importlib.util.module_from_spec(spec); spec.loader.exec_module(installer)
        source = (ROOT / 'scripts/fixtures/crystal_fina/make_vision_mod.py').read_bytes()
        patched = installer.hook_builder(source).decode('utf-8-sig')
        ast.parse(patched)
        self.assertIn('_ffr_package_dependencies.py', patched)
        self.assertEqual(len(installer.SOURCES), 3)
        self.assertIn('_ffr_package_dependencies.py', installer.RESOURCES)


@unittest.skipUnless(os.name == 'nt' and os.environ.get('GITHUB_ACTIONS') == 'true',
                     'Requires Windows CI and the checksum-verified SDK cache.')
class NativePackagingTests(unittest.TestCase):
    def test_real_sdk_packer_and_prepared_companion_share_corrected_priority(self):
        from test_engine_particle_contract import ENGINE_SHA
        import hashlib
        import _ffr_package_order as order
        archive = Path(os.environ['RUNNER_TEMP']) / 'ffr-studio-engine-cache' / (ENGINE_SHA + '.zip')
        self.assertEqual(hashlib.sha256(archive.read_bytes()).hexdigest(), ENGINE_SHA)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); tools = root / 'tools'; tools.mkdir()
            retoc = tools / 'retoc.exe'
            with zipfile.ZipFile(archive) as sdk:
                retoc.write_bytes(sdk.read('tools/retoc/retoc.exe'))
                (tools / 'build_mod.py').write_bytes(sdk.read('tools/build_mod.py'))
            for name in ('_ffr_package_dependencies.py', '_ffr_package_order.py', '_ffr_deck_sync.py'):
                (tools / name).write_bytes((ROOT / 'assets/existing_visions/payload' / name).read_bytes())
            (tools / 'ffrenv.py').write_text('RETOC = ' + repr(str(retoc)) + '\ndef detect_game(): return None\n')
            source = root / 'source'; source.mkdir()
            with zipfile.ZipFile(ROOT / 'assets/existing_visions/payload/evasion_stats.zip') as bundle:
                bundle.extractall(source)
            output = root / 'build/out'; output.mkdir(parents=True)
            # A valid reviewed companion PAK (not a mock command) must survive.
            with zipfile.ZipFile(ROOT / 'assets/existing_visions/payload/minimap_treasure.zip') as bundle:
                companion = bundle.read('MinimapShowTreasure_P.pak')
            (output / (order.stem('EstherTsukiko') + '.pak')).write_bytes(companion)
            result = subprocess.run([sys.executable, str(tools / '_ffr_package_dependencies.py'),
                str(source), 'EstherTsukiko'], check=True, capture_output=True, text=True)
            self.assertIn('restored 23 source', result.stdout)
            self.assertEqual({p.name for p in output.iterdir()}, set(order.FILES))
            self.assertEqual((output / (order.stem('EstherTsukiko') + '.pak')).read_bytes(), companion)
            subprocess.run([str(retoc), 'verify', str(output / order.FILES[0])], check=True, capture_output=True)
            subprocess.run([str(retoc), 'unpack-raw', str(output / order.FILES[0]),
                str(root / 'readback')], check=True, capture_output=True)
            manifest = json.loads((root / 'readback/manifest.json').read_bytes())
            self.assertEqual(len(manifest['chunk_paths']), 4)
            for chunk in manifest['chunk_paths']:
                self.assertTrue((root / 'readback/chunks' / chunk).is_file())

    def test_real_packer_preserves_23_widget_edges_and_opaque_payloads(self):
        from test_engine_particle_contract import ENGINE_SHA
        import hashlib
        archive = Path(os.environ['RUNNER_TEMP']) / 'ffr-studio-engine-cache' / (ENGINE_SHA + '.zip')
        self.assertEqual(hashlib.sha256(archive.read_bytes()).hexdigest(), ENGINE_SHA)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            retoc = root / 'retoc.exe'
            with zipfile.ZipFile(archive) as sdk:
                retoc.write_bytes(sdk.read('tools/retoc/retoc.exe'))
            source = root / 'source'; source.mkdir()
            with zipfile.ZipFile(ROOT / 'assets/existing_visions/payload/evasion_stats.zip') as bundle:
                bundle.extractall(source)
            before = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in source.rglob('*') if p.is_file()}
            old = root / 'baseline' / 'same.utoc'; old.parent.mkdir()
            command = [str(retoc), 'to-zen', '--version', 'UE5_6', str(source), str(old)]
            subprocess.run(command, check=True, capture_output=True, text=True)
            companion = old.with_suffix('.pak').read_bytes()
            new = root / 'corrected' / old.name; new.parent.mkdir()
            command[-1] = str(new)
            result = deps.runner(subprocess.run)(command, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0)
            self.assertEqual(new.with_suffix('.pak').read_bytes(), companion)
            for name, toc in (('old', old), ('new', new)):
                subprocess.run([str(retoc), 'unpack-raw', str(toc), str(root / name)], check=True, capture_output=True)
            old_manifest = json.loads((root / 'old/manifest.json').read_bytes())
            new_manifest = json.loads((root / 'new/manifest.json').read_bytes())
            self.assertEqual(old_manifest, new_manifest)
            expected = deps.source_dependencies(source)
            self.assertEqual(sum(map(len, expected.values())), 23)
            for chunk, path in old_manifest['chunk_paths'].items():
                original = (root / 'old/chunks' / chunk).read_bytes()
                actual = (root / 'new/chunks' / chunk).read_bytes()
                wanted = expected.get(path[9:].casefold(), [])
                corrected, count = deps.restore_self_dependencies(original, wanted)
                self.assertEqual(actual, corrected)
                self.assertEqual(deps.restore_self_dependencies(actual, wanted), (actual, 0))
            self.assertEqual(before, {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in source.rglob('*') if p.is_file()})


if __name__ == '__main__':
    unittest.main()
