"""Patch mount precedence, safe name migration, old snapshots and real package readback."""
import ast
import gzip
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock
import zipfile

from test_existing_visions import ROOT, installer
import _ffr_deck_sync as sync
import _ffr_field_leader as leader
import _ffr_package_dependencies as deps
import _ffr_package_order as order
import _ffr_storage as storage
import _ffr_minimap as radar


def mount_order(name):
    # UE FPakPlatformFile::GetPakOrderFromPakFilePath + numeric patch rank.
    import re
    base = 4 if name.startswith('FFRS-') else 3
    if not name.endswith('_P.pak'): return base
    match = re.search(r'_(\d+)_P\.pak$', name)
    number = int(match[1]) + 1 if match and int(match[1]) >= 1 else 1
    return base + number * 100


class PackageOrderTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'engine'; self.root.mkdir()
        self.game = Path(self.temp.name) / 'game'
        self.dst = self.game / 'FFRS/Content/Paks/~mods'; self.dst.mkdir(parents=True)
        self.source = self.root / 'build/out'; self.source.mkdir(parents=True)
        (self.game / sync.MARKER).write_bytes(b'game marker')
        leader.atomic(self.root / leader.STAGE, b'{"schema":1,"files":{}}')
        self.record = {'placed': list(sync.LEGACY_PAKS), 'original': {}, 'installs': []}
        self.save(self.record)
        for old, new in zip(order.LEGACY_FILES, order.FILES):
            (self.dst / old).write_bytes(b'old installed ' + old.encode())
            (self.source / new).write_bytes(b'new build ' + new.encode())
        self.env = {'ROOT': str(self.root), 'MOD_FILES': list(order.FILES), 'MODS_REL': 'FFRS/Content/Paks/~mods',
            'os': os, 'json': json, 'time': SimpleNamespace(strftime=lambda _: '20261214_150000'),
            'game_running': lambda: False, 'game_paks': lambda: str(self.dst.parent),
            'ffrenv': SimpleNamespace(detect_game=lambda: str(self.game)),
            '_ffr_launch': SimpleNamespace(guard=lambda *a, **k: None),
            '_ffr_field_leader': leader, '_ffr_storage': storage}
        raw = gzip.decompress((ROOT / 'scripts/fixtures/existing_visions/server.py.gz').read_bytes())
        tree = ast.parse(installer.hook_server(raw))
        methods = [n for n in tree.body if isinstance(n, ast.FunctionDef)
                   and n.name in ('_game_state', '_save_game_state', '_game_root', 'install_files', 'restore_game')]
        exec(compile(ast.Module(body=methods, type_ignores=[]), 'pinned_priority_server', 'exec'), self.env)

    def save(self, record):
        leader.atomic(self.root / 'game_state.json', json.dumps(record).encode())

    def snapshot(self):
        return {p.relative_to(self.game).as_posix(): p.read_bytes() for p in self.game.rglob('*') if p.is_file()}

    def test_patch_ranking_reproduces_mixed_metadata_and_keeps_new_pair_together(self):
        self.assertEqual(mount_order('FFRS-Windows_0_P.pak'), 104)
        self.assertEqual(mount_order('zzz_EstherTsukiko_P.pak'), 103)
        self.assertEqual(mount_order(order.stem('EstherTsukiko') + '.pak'), 100003)
        for old, new in zip(order.LEGACY_FILES, order.FILES):
            self.assertEqual(order.canonical(old), new)
        # The dump requests package-import slot 40, in a table with 68 entries.
        # Selecting native metadata with only 38 pointers reads adjacent ID[2].
        package_import = 0x800000280000001e
        slot = (package_import >> 32) & 0x3fffffff
        self.assertEqual((slot, package_import & 0xffffffff), (40, 30))
        old = [(mount_order('FFRS-Windows_0_P.pak'), 38), (mount_order('zzz_EstherTsukiko_P.pak'), 68)]
        self.assertGreaterEqual(slot, max(old)[1])
        corrected = [old[0], (mount_order(order.stem('EstherTsukiko') + '.pak'), 68)]
        self.assertLess(slot, max(corrected)[1])
        self.assertEqual(slot - 38, 2)

    def test_real_server_migrates_and_keeps_rollback_original_restore_and_repeat_install(self):
        other = self.dst / 'another_mod.pak'; other.write_bytes(b'keep')
        old_bytes = {name: (self.dst / name).read_bytes() for name in order.LEGACY_FILES}
        log = []; result = self.env['install_files'](log.append)
        self.assertEqual(result['backup'], '20261214_150000')
        for old, new in zip(order.LEGACY_FILES, order.FILES):
            self.assertFalse((self.dst / old).exists())
            self.assertEqual((self.dst / new).read_bytes(), (self.source / new).read_bytes())
            self.assertEqual((self.root / 'backups' / result['backup'] / old).read_bytes(), old_bytes[old])
        record = json.loads((self.root / 'game_state.json').read_bytes())
        self.assertEqual(set(record['placed']), set(sync.PAKS))
        self.assertEqual(storage.plan(self.root, self.game)['backups'], 1)
        self.assertEqual(self.env['install_files']()['reused'], 3)
        self.env['restore_game'](result['backup'])
        for old, new in zip(order.LEGACY_FILES, order.FILES):
            self.assertEqual((self.dst / new).read_bytes(), old_bytes[old])
            self.assertFalse((self.dst / old).exists())
        self.env['restore_game']()
        self.assertEqual(self.snapshot(), {sync.MARKER: b'game marker',
                                         'FFRS/Content/Paks/~mods/another_mod.pak': b'keep'})

    def test_runtime_failure_keeps_old_names_and_their_verified_backups(self):
        before = self.snapshot()
        with mock.patch.object(leader, 'deploy', side_effect=OSError('runtime deployment failed')):
            with self.assertRaisesRegex(OSError, 'runtime deployment'): self.env['install_files']()
        for name in sync.LEGACY_PAKS:
            self.assertEqual((self.game / name).read_bytes(), before[name])
        record = json.loads((self.root / 'game_state.json').read_bytes())
        self.assertTrue(set(sync.LEGACY_PAKS).issubset(record['placed']))
        self.assertTrue((self.root / 'backups/20261214_150000' / order.LEGACY_FILES[0]).is_file())

    def test_copy_failure_keeps_old_packages_and_does_not_publish_migration(self):
        before = self.snapshot(); copy = shutil.copy2
        def fail(source, destination, **kwargs):
            if Path(source).parent == self.source: raise OSError('copy failed')
            return copy(source, destination, **kwargs)
        with mock.patch.object(shutil, 'copy2', side_effect=fail):
            with self.assertRaisesRegex(OSError, 'copy failed'): self.env['install_files']()
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(json.loads((self.root / 'game_state.json').read_bytes()), self.record)

    def test_stale_migration_preserves_changed_file_and_other_game(self):
        value = order.backup_legacy(self.game, self.dst, self.root / 'backups/20261214_150000')
        (self.dst / order.LEGACY_FILES[0]).write_bytes(b'edited during install')
        with self.assertRaisesRegex(ValueError, 'changed during'):
            order.retire(value, self.record, lambda *a: None, self.game, lambda _: None)
        self.assertTrue(all((self.dst / name).is_file() for name in order.LEGACY_FILES))
        other = self.game.with_name('other'); (other / 'FFRS/Content/Paks').mkdir(parents=True)
        self.assertFalse(order.legacy_present(other / 'FFRS/Content/Paks/~mods'))

    def test_mixed_rollback_sets_prefer_current_preimages_in_either_listing_order(self):
        self.env['install_files']()
        backup = self.root / 'backups/20261214_150000'
        for name in order.FILES: (backup / name).write_bytes(b'current-name preimage')
        for names in (order.ALL_FILES, order.ALL_FILES[::-1]):
            with mock.patch.object(Path, 'iterdir', return_value=iter(backup/name for name in names)):
                self.assertEqual(set(order.backup_files(backup)),set(order.FILES))
        self.env['restore_game'](backup.name)
        for name in order.FILES: self.assertEqual((self.dst/name).read_bytes(),b'current-name preimage')

    def test_failed_migration_ledger_restores_all_old_files(self):
        value = order.backup_legacy(self.game, self.dst, self.root / 'backups/20261214_150000')
        self.record['installs'] = [{}]
        previous = json.loads(json.dumps(self.record)); before = self.snapshot()
        with self.assertRaisesRegex(OSError, 'ledger full'):
            order.retire(value, self.record, mock.Mock(side_effect=OSError('ledger full')), self.game, lambda _: None)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.record, previous)

    def test_unrecorded_legacy_preimages_return_only_on_restore_original(self):
        self.record['placed'] = []; self.save(self.record)
        before = self.snapshot(); self.env['install_files']()
        record = json.loads((self.root / 'game_state.json').read_bytes())
        self.assertEqual(set(record['original']), set(sync.LEGACY_PAKS))
        self.assertEqual(storage.plan(self.root, self.game)['originalCount'], 1)
        self.env['restore_game']()
        self.assertEqual(self.snapshot(), before)

    def test_future_official_priority_and_linked_old_file_refuse_before_copies(self):
        future = self.dst.parent / 'FFRS-Windows_999_P.utoc'; future.write_bytes(b'future')
        before = self.snapshot()
        with self.assertRaisesRegex(RuntimeError, 'priority'): self.env['install_files']()
        self.assertEqual(self.snapshot(), before); future.unlink()
        target = self.dst / order.LEGACY_FILES[0]; target.unlink()
        outside = self.root / 'personal'; outside.write_bytes(b'keep')
        try: target.symlink_to(outside)
        except OSError: return
        with self.assertRaisesRegex(RuntimeError, 'links'): self.env['install_files']()
        self.assertEqual(outside.read_bytes(), b'keep')

    def test_packer_uses_same_name_as_companion_without_changing_mod_config(self):
        with mock.patch.object(sys, 'argv', ['wrapper', 'source', 'EstherTsukiko', '--install', '--game', 'game']), \
                mock.patch.object(deps.runpy, 'run_path') as run:
            seen = []
            run.side_effect = lambda *a, **k: seen.extend(sys.argv)
            deps.main()
            self.assertEqual(seen[2], 'EstherTsukiko_999')
            self.assertEqual(sys.argv[2], 'EstherTsukiko')
        self.assertEqual(order.stem('EstherTsukiko_999'), 'zzz_EstherTsukiko_999_P')
        self.assertIn('_ffr_package_order.py', installer.RESOURCES)
        raw=gzip.decompress((ROOT/'scripts/fixtures/existing_visions/server.py.gz').read_bytes())
        tree=ast.parse(installer.hook_server(raw))
        assignment=next(n for n in tree.body if isinstance(n,ast.Assign) and any(ast.unparse(t)=='MOD_FILES' for t in n.targets))
        configure=next(n for n in tree.body if isinstance(n,ast.Expr) and ast.unparse(n.value)=='_ffr_package_order.configure(globals())')
        self.assertGreater(configure.lineno,assignment.end_lineno)

    def test_radar_owned_and_manual_legacy_migration_keeps_hashes_and_ownership(self):
        for manual in (False, True):
            with self.subTest(manual=manual):
                for folder in (radar.PAKS, radar.PAKS + '~mods/'):
                    old_files = radar.LEGACY_HASHES | radar.LEGACY_COUNTER_HASHES
                    raw = radar.bundle() | radar.counter_bundle()
                    for old, new in radar.ALIASES.items(): (self.game / folder / old).write_bytes(raw[new])
                    if not manual:
                        sync.json_write(radar.ledger(self.root, self.game), {'schema':1, 'game':str(self.game),
                                        'files': {folder + name: digest for name,digest in old_files.items()}})
                    radar.upgrade(self.root, self.game)
                    self.assertTrue(radar.status(self.game)['counterEnabled'])
                    self.assertFalse(any((self.game / folder / name).exists() for name in old_files))
                    for name, data in raw.items(): self.assertEqual((self.game / folder / name).read_bytes(), data)
                    self.assertEqual(bool(radar.owned(self.root,self.game)['files']), not manual)
                    radar.deploy(radar.plan(self.root,self.game,False))

    def test_old_deck_snapshot_validates_original_names_then_migrates_owned_install(self):
        from test_deck_sync import fixture
        base = Path(self.temp.name) / 'deck-test'; base.mkdir()
        root, _, _, archive, manifest, _, game = fixture(base)
        old_manifest = json.loads(json.dumps(manifest))
        old_manifest['files'] = {old: manifest['files'][new] for old,new in zip(sync.LEGACY_PAKS,sync.PAKS)}
        old_zip = base / 'old.zip'
        with zipfile.ZipFile(archive) as current, zipfile.ZipFile(old_zip, 'w') as out:
            out.writestr('manifest.json', json.dumps(old_manifest))
            for old,new in zip(sync.LEGACY_PAKS,sync.PAKS): out.writestr('files/'+old,current.read('files/'+new))
        stage = base / 'old-stage'
        new_manifest = sync.validate_package(old_zip,stage)
        self.assertEqual(set(new_manifest['files']),set(sync.PAKS))
        old_stage = base / 'old-installed-stage'
        for old,new in zip(sync.LEGACY_PAKS,sync.PAKS):
            path=old_stage/old;path.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(stage/new,path)
        state = base / 'state'
        sync.install(state, game, old_stage, old_manifest, '', running=lambda:False)
        sync.install(state, game, stage, new_manifest, '', running=lambda:False)
        self.assertTrue(all((game/name).is_file() for name in sync.PAKS))
        self.assertFalse(any((game/name).exists() for name in sync.LEGACY_PAKS))
        sync.restore(state,running=lambda:False)
        self.assertFalse(any((game/name).exists() for name in sync.PAKS+sync.LEGACY_PAKS))

    def test_legacy_radar_ledger_failure_rolls_back_aliases_and_edits_are_preserved(self):
        raw = radar.bundle() | radar.counter_bundle()
        for old, new in radar.ALIASES.items(): (self.dst / old).write_bytes(raw[new])
        sync.json_write(radar.ledger(self.root,self.game), {'schema':1,'game':str(self.game),
                        'files':{radar.PAKS+'~mods/'+name: digest for name,digest in
                                 (radar.LEGACY_HASHES | radar.LEGACY_COUNTER_HASHES).items()}})
        before = self.snapshot()
        with mock.patch.object(sync, 'json_write', side_effect=OSError('ledger full')):
            with self.assertRaisesRegex(OSError, 'ledger full'): radar.upgrade(self.root,self.game)
        self.assertEqual(self.snapshot(),before)
        (self.dst / next(iter(radar.LEGACY_HASHES))).write_bytes(b'edited')
        before = self.snapshot()
        with self.assertRaisesRegex(ValueError,'edited'): radar.upgrade(self.root,self.game)
        self.assertEqual(self.snapshot(),before)

    def test_mixed_deck_alias_sets_are_refused_before_install(self):
        from test_deck_sync import fixture
        base=Path(self.temp.name)/'mixed-deck';base.mkdir()
        _,_,_,archive,manifest,*_ = fixture(base)
        mixed=base/'mixed.zip'
        with zipfile.ZipFile(archive) as current, zipfile.ZipFile(mixed,'w') as out:
            for name in current.namelist():
                if name=='manifest.json':
                    manifest['files'][sync.LEGACY_PAKS[0]]=manifest['files'].pop(sync.PAKS[0])
                    out.writestr(name,json.dumps(manifest))
                else: out.writestr(name.replace(sync.PAKS[0],sync.LEGACY_PAKS[0]),current.read(name))
        with self.assertRaisesRegex(sync.SyncError,'incomplete'):sync.validate_package(mixed,base/'staging')


if __name__ == '__main__': unittest.main()
