"""Check updated sprite paths against the pinned SDK and native rename method."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock
import zipfile

from test_engine_particle_contract import ENGINE_SHA, bundled_assembly
import test_native_paths as fixture_paths
import _ffr_native_paths as paths

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(os.name == 'nt' and os.environ.get('GITHUB_ACTIONS') == 'true',
                     'Requires Windows CI and the checksum-verified SDK archive.')
class EngineNativePathTests(unittest.TestCase):
    def archive(self):
        file = Path(os.environ['RUNNER_TEMP'])/'ffr-studio-engine-cache'/(ENGINE_SHA+'.zip')
        self.assertEqual(hashlib.sha256(file.read_bytes()).hexdigest(), ENGINE_SHA)
        return zipfile.ZipFile(file)

    def test_original_sdk_missing_check_clears_after_native_uppercase_template_recovery(self):
        with self.archive() as archive:
            source = archive.read('tools/devui/setup.py').decode('utf-8-sig')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            env = SimpleNamespace(ROOT=str(root), DATA=str(root/'data'), RETOC='fixture-retoc',
                                  USMAP=str(root/'extracted/Mappings.usmap'), detect_game=lambda: 'native-game')
            namespace = {'__file__': str(root/'tools/devui/setup.py'), '__name__': 'sdk_template_check'}
            with mock.patch.dict(sys.modules, {'ffrenv': env}): exec(compile(source, 'pinned-sdk-setup.py', 'exec'), namespace)
            setup = SimpleNamespace(**namespace)
            setup.TEMPLATE_VISIONS = [13110]
            namespace['EXTRACT_FILTERS'] = ['Chara/summon/summon13110']
            empty = root/'extracted/legacy/FFRS/Content/Chara/summon/summon13110'
            empty.mkdir(parents=True)
            with mock.patch.object(subprocess, 'run', side_effect=AssertionError('SDK skips an existing folder')):
                namespace['_extract']('paks', lambda _: None)
            self.assertIn('the template sprites', namespace['missing']())
            calls = []
            converter = fixture_paths.NativePathTests().converter(setup, 'Summon', calls)
            with mock.patch.object(subprocess, 'run', side_effect=converter):
                paths.extract_templates(setup, 'paks', lambda _: None)
            self.assertNotIn('the template sprites', namespace['missing']())
            self.assertIn('Chara/Summon/summon13110/', calls)
            for kind in ('summon', 'menu'):
                self.assertEqual(paths.missing_templates(setup.LEGACY, 13110, kind), [])

    def test_real_native_rename_maps_both_spellings_before_generic_donor_id_changes(self):
        with self.archive() as archive: executable = archive.read('bin/ffr-dt.exe')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ['Newtonsoft.Json.dll', 'UAssetAPI.dll', 'ffr-dt.dll']:
                (root/name).write_bytes(bundled_assembly(executable, name))
            old = '/Game/Chara/summon/summon13110/summon13110'
            target = '/Game/Studio/Party/CaseFixture/CaseFixture'
            cmd = paths.command(['reader', 'make-ss6', 'source', 'spec', 'out', old, target,
                                 'summon13110=CaseFixture', '--usmap', 'map'], root, ['reader'])
            rules = [value.split('=', 1) for value in cmd[7:cmd.index('--usmap')]]
            (root/'input.json').write_text(json.dumps({'old': old, 'target': target, 'renames': rules}))
            script = ROOT/'scripts/fixtures/native_paths/rename.ps1'
            result = subprocess.run(['pwsh', '-NoProfile', '-File', str(script), '-Root', str(root)],
                                    capture_output=True, text=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
            self.assertIn('Native source-prefix aliases passed.', result.stdout)


if __name__ == '__main__': unittest.main()
