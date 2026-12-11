"""Use both native battle-path spellings while keeping generated package paths."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'assets/existing_visions/payload'))
import _ffr_native_paths as paths


class NativePathTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.tool = ['reader']

    def test_extraction_scope_variants_are_bounded_and_idempotent(self):
        cmd = ['engine.exe', '--run', 'tools/extract_legacy.py', '--filter', 'Chara/summon/summon13110/']
        result = paths.command(cmd, self.root, self.tool)
        self.assertEqual(result, cmd + ['--filter', 'Chara/Summon/summon13110/'])
        self.assertEqual(paths.command(result, self.root, self.tool), result)
        menu = ['python', 'tools/extract_legacy.py', '--filter', 'Chara/menu/summon13110/']
        self.assertEqual(paths.command(menu, self.root, self.tool), menu)
        self.assertEqual(cmd[-1], 'Chara/summon/summon13110/')

    def test_source_prefix_alias_precedes_the_generic_id_rename(self):
        for op, before in [('make-ss6', ['native.uasset', 'spec.json', 'out.uasset']),
                           ('make-texture', ['native.uasset', 'tex.bgra', '4', '4', 'out.uasset'])]:
            with self.subTest(op=op):
                old = '/Game/Chara/summon/summon13110/summon13110'
                target = '/Game/Studio/Party/Test/Test'
                cmd = [*self.tool, op, *before, old, target, 'summon13110=Test', '--usmap', 'map']
                result = paths.command(cmd, self.root, self.tool)
                alias = paths.alternate(old) + '=' + target
                self.assertLess(result.index(alias), result.index('summon13110=Test'))
                self.assertEqual(result[result.index(old) + 1], target)
                self.assertEqual(paths.command(result, self.root, self.tool), result)
                for original in [old, paths.alternate(old)]:
                    actual = original + '_tex'
                    for rule in result[result.index(target) + 1:result.index('--usmap')]:
                        a, b = rule.split('=', 1); actual = actual.replace(a, b)
                    # Native Rename applies the declared old/new pair first.
                    if original == old: actual = target + '_tex'
                    self.assertEqual(actual, target + '_tex')

    def test_unrelated_reader_and_generated_output_paths_are_unchanged(self):
        cmd = ['reader', 'rows', '/Chara/summon/native.uasset', 'rows.json', '--usmap', 'map']
        self.assertEqual(paths.command(cmd, self.root, self.tool), cmd)
        cmd = ['other', 'make-ss6', 'in', 'spec', 'out', '/Game/Chara/summon/a/a', '/Game/Test']
        self.assertEqual(paths.command(cmd, self.root, self.tool), cmd)

    def test_clone_plan_keeps_inputs_and_adds_native_case_aliases_before_generic_renames(self):
        source = 'FFRS/Content/Chara/summon/summon13110/summon13110'
        target = 'FFRS/Content/Studio/Party/Accepted/Accepted'
        original = {'legacyRoot': str(self.root/'legacy'), 'outRoot': str(self.root/'out'),
                    'tables': [{'asset': 'Unrelated', 'set': [{'ID': 1}]}],
                    'clones': [{'from': source, 'to': target, 'rename': [['summon13110', 'Accepted']]}]}
        src = self.root/'plan.json'; src.write_text(json.dumps(original))
        raw = src.read_bytes()
        result = paths.command(['reader', 'patch', str(src), '--usmap', 'map'], self.root, self.tool)
        output = Path(result[2]); plan = json.loads(output.read_bytes())
        self.assertNotEqual(output, src); self.assertEqual(src.read_bytes(), raw)
        self.assertEqual(plan['tables'], original['tables'])
        self.assertEqual(plan['clones'][0]['to'], target)
        self.assertEqual(plan['clones'][0]['rename'][-1], ['summon13110', 'Accepted'])
        self.assertEqual(len(plan['clones'][0]['rename']), 3)
        self.assertEqual(paths.command(result, self.root, self.tool), result)

    def test_case_sensitive_source_files_resolve_without_renaming_native_content(self):
        native = self.root/'FFRS/Content/Chara/Summon/summon13110/summon13110.uasset'
        native.parent.mkdir(parents=True); native.write_bytes(b'original native header')
        requested = str(native).replace('Chara/Summon/', 'Chara/summon/')
        expected = requested if Path(requested).is_file() else str(native)
        self.assertEqual(paths.source_file(requested), expected)
        self.assertEqual(native.read_bytes(), b'original native header')

    def setup_templates(self):
        return SimpleNamespace(LEGACY=str(self.root/'legacy'), TEMPLATE_VISIONS=[13110],
                               ffrenv=SimpleNamespace(RETOC='retoc'))

    def converter(self, setup, actual_kind, calls, *, fail=False, partial=False):
        def convert(cmd, **kwargs):
            selected = cmd[cmd.index('--filter') + 1]; calls.append(selected)
            if fail: return subprocess.CompletedProcess(cmd, 1, '', 'native converter failed')
            if f'Chara/{actual_kind}/' in selected or 'Chara/menu/' in selected:
                kind = 'menu' if 'Chara/menu/' in selected else 'summon'
                for name in paths.template_files(13110, kind):
                    if partial and name.endswith('_tex.uexp'): continue
                    actual = name.replace('Chara/summon/', f'Chara/{actual_kind}/')
                    out = Path(cmd[-1]) / actual
                    out.parent.mkdir(parents=True, exist_ok=True); out.write_bytes(('native ' + name).encode())
            return subprocess.CompletedProcess(cmd, 0, 'converted matching assets', '')
        return convert

    def test_updated_case_extracts_required_files_and_does_not_skip_an_empty_directory(self):
        setup = self.setup_templates(); calls = []
        base = Path(setup.LEGACY)/'FFRS/Content/Chara/summon/summon13110'
        base.mkdir(parents=True)
        with mock.patch.object(subprocess, 'run', side_effect=self.converter(setup, 'Summon', calls)):
            paths.extract_templates(setup, 'native-paks', lambda _: None)
        self.assertEqual(calls, ['Chara/summon/summon13110/', 'Chara/Summon/summon13110/', 'Chara/menu/summon13110/'])
        self.assertEqual(paths.missing_templates(setup.LEGACY, 13110, 'summon'), [])
        self.assertEqual(paths.missing_templates(setup.LEGACY, 13110, 'menu'), [])
        protected = {p: p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        with mock.patch.object(subprocess, 'run', side_effect=AssertionError('Already verified template files')):
            paths.extract_templates(setup, 'native-paks', lambda _: None)
        self.assertEqual(protected, {p: p.read_bytes() for p in protected})

    def test_old_case_still_works_without_second_battle_conversion(self):
        setup = self.setup_templates(); calls = []
        with mock.patch.object(subprocess, 'run', side_effect=self.converter(setup, 'summon', calls)):
            paths.extract_templates(setup, 'native-paks', lambda _: None)
        self.assertEqual(calls, ['Chara/summon/summon13110/', 'Chara/menu/summon13110/'])

    def test_missing_sidecar_and_converter_errors_stop_with_the_exact_cause(self):
        setup = self.setup_templates()
        for fail, expected in [(False, '_tex.uexp'), (True, 'native converter failed')]:
            with self.subTest(fail=fail), mock.patch.object(subprocess, 'run',
                    side_effect=self.converter(setup, 'Summon', [], fail=fail, partial=True)):
                with self.assertRaisesRegex(ValueError, expected):
                    paths.extract_templates(setup, 'native-paks', lambda _: None)
                self.assertTrue(paths.missing_templates(setup.LEGACY, 13110, 'summon'))


if __name__ == '__main__': unittest.main()
