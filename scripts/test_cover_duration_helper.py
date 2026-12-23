"""Replay the returned array failure and verify the standalone read-only reader."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / 'scripts/reference/cover-duration'
FIXTURES = ROOT / 'scripts/fixtures'
NAMES = ['Disable Cover Duration.cmd', 'Read me.txt', 'main.lua',
         'Collect Cover Duration.cmd', 'Install Cover Duration.cmd', 'Cover Duration Diagnostics.ps1']
PWSH = shutil.which('powershell') or shutil.which('pwsh')


def lua_value(value):
    if isinstance(value, dict):
        return '{' + ','.join('[' + json.dumps(k) + ']=' + lua_value(v) for k, v in value.items()) + '}'
    if isinstance(value, list):
        return '{' + ','.join(lua_value(v) for v in value) + '}'
    return json.dumps(value)


class CoverDurationReaderTests(unittest.TestCase):
    def runtime(self, setup='', old=False):
        try:
            from lupa.lua54 import LuaRuntime
        except ImportError:
            self.skipTest('Lua 5.4 is required')
        returned = json.loads((FIXTURES / 'cover_duration_returned.json').read_bytes())
        lua = LuaRuntime()
        lua.execute('returnedFunctions=' + lua_value(returned['functions']) +
                    ';returnedProperties=' + lua_value(returned['properties']))
        lua.execute((FIXTURES / 'cover_duration_runtime.lua').read_text())
        if setup:
            lua.execute(setup)
        lua.execute((FIXTURES / 'cover_duration_v1.lua' if old else FOLDER / 'main.lua').read_text())
        return lua

    def test_actual_returned_reader_reproduces_all_twelve_array_failures(self):
        evidence = json.loads((FIXTURES / 'cover_duration_returned.json').read_bytes())
        self.assertEqual(hashlib.sha256((FIXTURES / 'cover_duration_v1.lua').read_bytes()).hexdigest(),
                         evidence['sourceScriptSha256'])
        lua = self.runtime(old=True)
        lua.execute('press();press();press()')
        messages = '\n'.join(lua.globals().messages.values())
        self.assertEqual(messages.count("attempt to call a nil value (method 'GetArrayNum')"),
                         evidence['arrayReadFailures'])
        self.assertEqual(lua.eval('FFRStudioCoverDurationObserver.captures'), evidence['captures'])
        self.assertEqual(lua.globals().lifeReads, 0)
        self.assertEqual(messages.count('partyParameters=4 | effects=0'), 3)

    def test_native_foreach_without_array_count_reads_live_values_and_holders(self):
        lua = self.runtime()
        lua.execute('press();check_reader()')
        self.assertEqual(lua.globals().lifeReads, 3)
        self.assertEqual(lua.globals().arrayReads, 4)

    def test_returned_lua_tables_and_wrapped_parameters_read_the_same_evidence(self):
        lua = self.runtime("arrayShape='table'")
        lua.execute('press();check_reader()')
        self.assertEqual(lua.globals().lifeReads, 3)

    def test_getter_reads_three_current_snapshots_instead_of_repeating_base_duration(self):
        lua = self.runtime()
        lua.execute('press();life=2;press();life=1;press()')
        for number in (3, 2, 1):
            self.assertTrue(lua.eval('contains')(f'id=19026 | type=Cover | baseTurns=2 | lifeTurns={number}'))
        self.assertEqual(lua.globals().lifeReads, 9)
        self.assertEqual(lua.eval('FFRStudioCoverDurationObserver.captures'), 3)

    def test_changed_lifetime_signature_does_not_call_an_incompatible_getter(self):
        lua = self.runtime('signatureBroken=true')
        lua.execute('press()')
        self.assertEqual(lua.globals().lifeReads, 0)
        self.assertTrue(lua.eval('contains')('lifeTurns=unavailable'))
        self.assertTrue(lua.eval('contains')('lifetimeReads=0'))

    def test_retiring_effect_and_one_unreadable_record_do_not_hide_other_effects(self):
        lua = self.runtime('effectFlags=0x8000')
        lua.execute('press()')
        self.assertEqual(lua.globals().lifeReads, 2)
        self.assertFalse(lua.eval('contains')('id=19026 | type=Cover'))
        lua = self.runtime('brokenRecord=true')
        lua.execute('press()')
        self.assertTrue(lua.eval('contains')('UNAVAILABLE | effect record'))
        self.assertTrue(lua.eval('contains')('id=19044 | type=ExtendEffectTurn'))
        self.assertEqual(lua.globals().lifeReads, 2)

    def test_no_battle_and_real_empty_effect_lists_are_distinguished_from_read_errors(self):
        lua = self.runtime('duringBattle=false')
        lua.execute('press()')
        self.assertTrue(lua.eval('contains')('NO_BATTLE'))
        self.assertEqual(lua.globals().arrayReads, 0)
        lua = self.runtime('emptyEffects=true')
        lua.execute('press()')
        self.assertTrue(lua.eval('contains')('arrayEntries=0'))
        self.assertFalse(lua.eval('contains')('UNAVAILABLE'))

    def test_array_bounds_stop_before_reading_a_257th_effect(self):
        lua = self.runtime('overflow=true')
        lua.execute('press()')
        self.assertTrue(lua.eval('contains')('Native array exceeds capture bounds'))
        self.assertEqual(lua.globals().lifeReads, 256)

    def test_only_keypresses_queue_work_and_four_snapshots_are_the_limit(self):
        lua = self.runtime()
        self.assertEqual(lua.globals().nativeReads, 0)
        lua.execute('keys[8]();keys[8]();assert(#queued==1 and nativeReads==0);flush()')
        lua.execute('press();press();press();local before=nativeReads;press();assert(nativeReads==before)')
        self.assertEqual(lua.eval('FFRStudioCoverDurationObserver.captures'), 4)

    def test_line_budget_is_shared_across_all_keypresses(self):
        lua = self.runtime()
        lua.execute('FFRStudioCoverDurationObserver.lines=1798;press();press()')
        self.assertLessEqual(lua.eval('FFRStudioCoverDurationObserver.lines'), 1800)
        self.assertTrue(lua.eval('contains')('total line budget reached'))

    def test_zip_contains_only_exact_reviewed_sources_and_valid_three_snapshot_instructions(self):
        with zipfile.ZipFile(FOLDER / 'Cover-Duration-Reference.zip') as archive:
            self.assertEqual(archive.namelist(), NAMES)
            self.assertIsNone(archive.testzip())
            for name in NAMES:
                self.assertEqual(archive.read(name), (FOLDER / name).read_bytes())
        readme = (FOLDER / 'Read me.txt').read_text()
        self.assertIn('reader 2', readme)
        self.assertIn('LID gets her next turn', readme)


@unittest.skipUnless(PWSH, 'PowerShell is required for standalone installer checks')
class CoverDurationInstallerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.game = self.root / "Full Game & user's folder"
        self.binary = self.game / 'FFRS/Binaries/Win64'
        self.mods = self.binary / 'ue4ss/Mods'
        self.mods.mkdir(parents=True)
        self.mod = self.mods / 'FFRStudioCoverDurationTrace'
        self.loader = self.binary / 'ue4ss/UE4SS.dll'
        self.loader.write_bytes(b'existing loader')
        self.other = self.mods / 'OtherMod/Scripts/main.lua'
        self.other.parent.mkdir(parents=True)
        self.other.write_bytes(b'preserve other mod')
        self.env = dict(os.environ, USERPROFILE=str(self.root), XDG_CACHE_HOME=str(self.root / 'cache'),
                        XDG_CONFIG_HOME=str(self.root / 'config'), XDG_DATA_HOME=str(self.root / 'data'))
        # Python launched by PS7 inherits its modules. Let Windows PowerShell
        # 5.1 construct its own standard module path (including Get-FileHash).
        self.env = {key: value for key, value in self.env.items() if key.upper() != 'PSMODULEPATH'}

    def run_helper(self, action, success=True, output=None):
        args = [PWSH, '-NoLogo', '-NoProfile', '-File', str(FOLDER / 'Cover Duration Diagnostics.ps1'),
                '-Action', action, '-GamePath', str(self.game), '-NoPrompt']
        if output:
            args += ['-OutputRoot', str(output)]
        result = subprocess.run(args, capture_output=True, text=True, env=self.env, timeout=30)
        self.assertEqual(result.returncode, 0 if success else 1, result.stdout + result.stderr)
        self.assertEqual(self.other.read_bytes(), b'preserve other mod')
        return result

    def test_upgrade_from_actual_old_reader_collect_and_disable_preserve_loader_and_other_mods(self):
        script = self.mod / 'Scripts/main.lua'
        script.parent.mkdir(parents=True)
        old = (FIXTURES / 'cover_duration_v1.lua').read_bytes()
        script.write_bytes(old)
        (self.mod / 'enabled.txt').write_bytes(b'')
        (self.mod / 'observer.json').write_text(json.dumps({'schema': 1,
            'owner': 'FFR Studio read-only cover duration observer v1',
            'scriptSha256': hashlib.sha256(old).hexdigest()}))
        self.run_helper('Install')
        self.assertEqual(script.read_bytes(), (FOLDER / 'main.lua').read_bytes())
        self.assertEqual(self.loader.read_bytes(), b'existing loader')
        record = json.loads((self.mod / 'observer.json').read_text(encoding='utf-8-sig'))
        self.assertEqual(record['scriptSha256'].lower(), hashlib.sha256(script.read_bytes()).hexdigest())
        (self.binary / 'ue4ss/UE4SS.log').write_text('[OtherMod] private unrelated log\n'
            '[FFR Cover Duration] READY | reader=2\n[FFR Cover Duration] EFFECT | lifeTurns=2\n' +
            ''.join(f'[FFR Cover Duration] CAPTURE | number={n} | reader=2\n'
                    f'[FFR Cover Duration] CAPTURE_END | number={n} | partyParameters=4 | effects=3 | '
                    f'relevant=3 | lifetimeReads=3 | reader=2 | lines=100\n' for n in (1, 2, 3)))
        output = self.root / 'output'
        self.run_helper('Collect', output=output)
        archive, = output.glob('*.zip')
        with zipfile.ZipFile(archive) as z:
            self.assertEqual(set(z.namelist()), {'report.json', 'cover-duration.txt'})
            log = z.read('cover-duration.txt').decode('utf-8-sig')
            self.assertIn('lifeTurns=2', log)
            self.assertNotIn('private unrelated log', log)
            report = json.loads(z.read('report.json').decode('utf-8-sig'))
            self.assertFalse(report['gameplayModified'])
            self.assertTrue(report['reader2Ready'])
            self.assertEqual(report['captures'], 3)
            self.assertEqual(report['liveDurationCaptures'], 3)
            self.assertEqual(report['observerReadFailures'], 0)
            self.assertEqual(report['observerWarnings'], [])
        self.run_helper('Disable')
        self.assertFalse((self.mod / 'enabled.txt').exists())
        self.assertEqual(script.read_bytes(), (FOLDER / 'main.lua').read_bytes())

    def test_edited_observer_is_preserved(self):
        self.run_helper('Install')
        script = self.mod / 'Scripts/main.lua'
        script.write_bytes(b'private edits')
        result = self.run_helper('Install', success=False)
        self.assertIn('Preserving an edited observer file', result.stdout)
        self.assertEqual(script.read_bytes(), b'private edits')

    def test_the_returned_failure_shape_is_reported_as_unreadable_not_missing_buffs(self):
        lines = ['[FFR Cover Duration] READY | F8 only; 4 captures maximum; no gameplay changes']
        for n in (1, 2, 3):
            lines.append(f'[FFR Cover Duration] CAPTURE | number={n}')
            lines.extend("[FFR Cover Duration] UNAVAILABLE | party effects | attempt to call a nil value (method 'GetArrayNum')" for _ in range(4))
            lines.append(f'[FFR Cover Duration] CAPTURE_END | number={n} | partyParameters=4 | effects=0 | lines=60')
        (self.binary / 'ue4ss/UE4SS.log').write_text('\n'.join(lines))
        output = self.root / 'output'
        result = self.run_helper('Collect', output=output)
        archive, = output.glob('*.zip')
        with zipfile.ZipFile(archive) as z:
            report = json.loads(z.read('report.json').decode('utf-8-sig'))
        self.assertFalse(report['reader2Ready'])
        self.assertEqual(report['captures'], 3)
        self.assertEqual(report['liveDurationCaptures'], 0)
        self.assertEqual(report['observerReadFailures'], 12)
        self.assertTrue(any('before repeating the battle' in value for value in report['observerWarnings']))
        self.assertIn('send this ZIP for diagnosis', result.stdout)

    def test_unknown_folder_and_missing_loader_are_preserved(self):
        self.mod.mkdir()
        (self.mod / 'mine.txt').write_bytes(b'unknown content')
        self.run_helper('Install', success=False)
        self.assertEqual((self.mod / 'mine.txt').read_bytes(), b'unknown content')
        shutil.rmtree(self.mod)
        self.loader.unlink()
        self.run_helper('Install', success=False)
        self.assertFalse(self.mod.exists())

    def test_output_inside_game_is_rejected_before_collection_writes(self):
        output = self.game / 'captures'
        self.run_helper('Collect', success=False, output=output)
        self.assertFalse(output.exists())

    @unittest.skipUnless(os.name == 'nt', 'Windows cmd.exe is required')
    def test_windows_launchers_isolate_inherited_modules_and_preserve_argument_paths(self):
        process_env = dict(self.env)
        process_env['PSModulePath'] = str(self.root / 'incompatible parent modules')
        output = self.root / 'output'
        for action in ('Install', 'Collect', 'Disable'):
            args = ['cmd.exe', '/d', '/c', 'call', str(FOLDER / f'{action} Cover Duration.cmd'),
                    '-GamePath', str(self.game), '-NoPrompt']
            if action == 'Collect':
                args += ['-OutputRoot', str(output)]
            result = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True,
                                    text=True, env=process_env, timeout=30)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertNotIn('ERROR:', result.stdout)
            if action == 'Install':
                self.assertEqual((self.mod / 'Scripts/main.lua').read_bytes(), (FOLDER / 'main.lua').read_bytes())
            elif action == 'Collect':
                self.assertEqual(len(list(output.glob('*.zip'))), 1)
            else:
                self.assertFalse((self.mod / 'enabled.txt').exists())
        self.assertEqual(self.loader.read_bytes(), b'existing loader')
        self.assertEqual(self.other.read_bytes(), b'preserve other mod')


if __name__ == '__main__':
    unittest.main()
