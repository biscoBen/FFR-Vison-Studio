"""Native-table recipe contracts, not a simulation of the game's C++ ticking."""
import ast
import copy
import gzip
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'assets/existing_visions/payload'))
import _ffr_cover_duration as cover
import _ffr_testing as testing


def inputs():
    return json.loads(gzip.decompress((ROOT / 'scripts/fixtures/sephira_challenges/rows.json.gz').read_bytes()))


def build(data, operations):
    return {rel: cover.resolved(data[rel], plan) for rel, plan in operations.items()}


class CoverDurationPatchTests(unittest.TestCase):
    def setUp(self):
        self.data = inputs()
        self.rows = lambda rel: copy.deepcopy(self.data[rel])

    def test_two_turn_cover_with_guard_clock_and_both_extenders_preserves_shared_effects(self):
        operations = {}; cover.prepare(operations, self.rows)
        built = build(self.data, operations)
        fx = {row['ID']: row for row in built[cover.EFFECT].values()}
        native = {row['ID']: row for row in self.data[cover.EFFECT].values()}
        self.assertEqual(fx[197840], dict(native[19026], ID=197840, proceedTiming='ActionBegin'))
        self.assertEqual(fx[197840]['effectEndActionNum'], 2)
        self.assertIn('2 turns', cover.DESCRIPTION)
        for sid, eid, private, flag in ((1336, 19044, 197841, 1), (1401, 19043, 197842, -1)):
            self.assertEqual(fx[private]['ParamList'], [1, 2, 197840, flag] + [-1] * 11)
            key, original = cover.source(self.rows, cover.PASSIVE, sid)
            expected = copy.deepcopy(original); expected['effectBundleList'][1]['effectId'] = private
            self.assertEqual(built[cover.PASSIVE][key], expected)
            self.assertEqual(fx[eid], native[eid])
        for key, original in self.data[cover.EFFECT].items():
            self.assertEqual(built[cover.EFFECT][key], original)
        key, original = cover.source(self.rows, cover.SKILL, 400390)
        expected = copy.deepcopy(original)
        expected['effectBundleList'][0]['effectId'] = 197840; expected['Description'] = cover.DESCRIPTION
        self.assertEqual(built[cover.SKILL][key], expected)
        self.assertEqual({k for k in operations}, {cover.SKILL, cover.EFFECT, cover.PASSIVE})

    def test_composed_custom_edits_named_passives_and_native_boss_copies(self):
        sk, _ = cover.source(self.rows, cover.SKILL, 400390)
        pk, _ = cover.source(self.rows, cover.PASSIVE, 1336)
        operations = {
            cover.SKILL: {'asset': 'FFRS/Content/Datatable/' + cover.SKILL, 'add': [
                {'row': 'private boss cover', 'cloneFrom': sk, 'set': {'ID': 299390}}],
                'set': [{'row': sk, 'set': {'Cost': 17, 'effectBundleList[7].effectId': 1019}}]},
            cover.PASSIVE: {'asset': 'FFRS/Content/Datatable/' + cover.PASSIVE, 'add': [
                {'row': 'named acumen', 'cloneFrom': pk, 'set': {'ID': 299336, 'Name': 'Private Acumen'}},
                {'row': 'derived acumen', 'cloneFrom': 'named acumen', 'set': {'ID': 299337}}],
                'set': [{'row': pk, 'set': {'equipCost': 35}}]}}
        cover.prepare(operations, self.rows); built = build(self.data, operations)
        self.assertEqual(built[cover.SKILL][sk]['Cost'], 17)
        self.assertEqual(built[cover.SKILL][sk]['effectBundleList'][7]['effectId'], 1019)
        self.assertEqual(built[cover.SKILL]['private boss cover']['effectBundleList'][0]['effectId'], 19026)
        self.assertEqual(built[cover.PASSIVE][pk]['equipCost'], 35)
        self.assertEqual(built[cover.PASSIVE]['named acumen']['effectBundleList'][0]['effectId'], 19044)
        self.assertEqual(built[cover.PASSIVE]['named acumen']['effectBundleList'][1]['effectId'], 197841)
        self.assertEqual(built[cover.PASSIVE]['derived acumen']['effectBundleList'][1]['effectId'], 197841)
        original = copy.deepcopy(operations)
        cover.prepare(operations, self.rows); self.assertEqual(operations, original)

    def test_changed_native_templates_fail_before_mutating_shared_recipe(self):
        cases = [(cover.EFFECT, 19026, {'proceedTiming': 'SomeoneActionBegin'}),
                 (cover.EFFECT, 1383, {'effectEndActionNum': 2}),
                 (cover.EFFECT, 19037, {'ParamList': [1, 3, -1] + [-1] * 12}),
                 (cover.EFFECT, 19044, {'ParamList': [2, 3, -1, 1] + [-1] * 11})]
        for rel, sid, changes in cases:
            with self.subTest(sid=sid):
                data = copy.deepcopy(self.data)
                key, _ = cover.source(lambda r: data[r], rel, sid); data[rel][key].update(changes)
                operations = {'unrelated': {'add': [], 'set': [{'keep': True}]}}
                before = copy.deepcopy(operations)
                with self.assertRaisesRegex(ValueError, 'changed'):
                    cover.prepare(operations, lambda r: data[r])
                self.assertEqual(operations, before)

    def test_collisions_conflicting_edits_and_missing_sources_fail_closed(self):
        for location in ('native', 'recipe', 'skill edit', 'passive edit', 'missing', 'private mutation'):
            with self.subTest(location=location):
                data = copy.deepcopy(self.data); operations = {}
                if location == 'native': data[cover.EFFECT]['occupied'] = {'ID': 197840}
                if location == 'recipe':
                    operations[cover.EFFECT] = {'add': [{'row': 'occupied', 'cloneFrom': 'x', 'set': {'ID': 197841}}], 'set': []}
                if location.endswith('edit'):
                    rel, sid = (cover.SKILL, 400390) if location == 'skill edit' else (cover.PASSIVE, 1336)
                    key, _ = cover.source(self.rows, rel, sid)
                    field = 'effectBundleList[0].effectId' if rel == cover.SKILL else 'effectBundleList[1].effectId'
                    operations[rel] = {'add': [], 'set': [{'row': key, 'set': {field: 12345}}]}
                if location == 'missing':
                    key, _ = cover.source(self.rows, cover.EFFECT, 19037); del data[cover.EFFECT][key]
                if location == 'private mutation':
                    cover.prepare(operations, self.rows)
                    operations[cover.EFFECT]['set'].append({'row': 'Studio_CoverDuration_Cover', 'set': {'effectEndActionNum': 99}})
                before = copy.deepcopy(operations)
                with self.assertRaises((ValueError, KeyError)): cover.prepare(operations, lambda r: data[r])
                self.assertEqual(operations, before)

    def test_actual_row_readback_rejects_missing_bonuses_clock_and_unrelated_damage_changes(self):
        operations = {}; cover.prepare(operations, self.rows); built = build(self.data, operations)
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); patch = root / 'build/visions_mod/patch.json'
            patch.parent.mkdir(parents=True); patch.write_text(json.dumps({'tables': list(operations.values())}))
            def export(command, **_):
                rel = next(r for r in operations if command[2].replace('\\', '/').endswith(r + '.uasset'))
                Path(command[3]).write_text(json.dumps({'rows': built[rel]}), encoding='utf-8-sig')
            with mock.patch('_ffr_build_cache.subprocess_run', side_effect=export):
                cover.verify(root, ['ffr-dt'], 'mapping', self.rows)
                for rel, key, field, value in [
                    (cover.EFFECT, 'Studio_CoverDuration_Cover', 'effectEndActionNum', 1),
                    (cover.EFFECT, 'Studio_CoverDuration_Cover', 'proceedTiming', 'BeginTurn'),
                    (cover.EFFECT, 'Studio_CoverDuration_197842', 'ParamList', [0] * 15),
                    (cover.SKILL, cover.source(self.rows, cover.SKILL, 400390)[0], 'Cost', 99)]:
                    old = built[rel][key][field]; built[rel][key][field] = value
                    with self.assertRaises(ValueError): cover.verify(root, ['ffr-dt'], 'mapping', self.rows)
                    built[rel][key][field] = old

    def test_builder_applies_after_challenges_and_checks_before_sprites(self):
        from test_existing_visions import installer, fina_installer
        source = (ROOT / 'scripts/fixtures/crystal_fina/make_vision_mod.py').read_bytes()
        tree = ast.parse(installer.hook_builder(fina_installer.hook_builder(source)))
        main = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'main')
        calls = [ast.unparse(n) for n in main.body]
        prep = next(i for i, n in enumerate(calls) if n.startswith('_ffr_cover_duration.prepare('))
        check = next(i for i, n in enumerate(calls) if n.startswith('_ffr_cover_duration.verify('))
        patch = next(i for i, n in enumerate(calls) if n.startswith('patch ='))
        self.assertLess(prep, patch); self.assertLess(patch, check)
        self.assertLess(check, next(i for i, n in enumerate(calls) if n.startswith('todo =')))
        self.assertIn('_ffr_cover_duration.py', installer.RESOURCES)


if __name__ == '__main__': unittest.main()
