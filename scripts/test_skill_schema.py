"""Owned native-mapping compatibility, inverse restoration and safe refresh retry."""
import base64
import copy
import hashlib
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'assets/existing_visions/payload'))
import _ffr_skill_schema as schema


def digest(value):return hashlib.sha256(value).hexdigest()


def fixture_profile():
    before=b'native-map:old-layout:metadata'
    after=b'native-map:new-wire-layout:metadata'
    return {'mappingBefore':digest(before),'mappingAfter':digest(after),
            'nativeTable':{'uasset':digest(b'new header'),'uexp':digest(b'new exports')},
            'edits':[{'offset':11,'before':base64.b64encode(b'old-layout').decode(),
                      'after':base64.b64encode(b'new-wire-layout').decode()}]},before,after


class SkillSchemaTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.spec,self.before,self.after=fixture_profile()
        self.patch=mock.patch.object(schema,'profile',return_value=self.spec);self.patch.start();self.addCleanup(self.patch.stop)
        self.write(schema.MAPPING,self.before)
        self.write(schema.TABLE+'.uasset',b'new header')
        self.write(schema.TABLE+'.uexp',b'new exports')
        self.write('mods/EstherTsukiko/units.json',b'private roster')

    def write(self,name,raw):
        p=self.root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(raw);return p

    def test_verified_wire_patch_and_its_inverse_preserve_every_other_byte(self):
        self.assertEqual(schema.transform(self.before),self.after)
        self.assertEqual(schema.transform(self.after,reverse=True),self.before)
        for raw in [self.before+b'changed',self.after,b'unknown']:
            with self.assertRaisesRegex(ValueError,'unrecognized'):schema.transform(raw)
        altered=copy.deepcopy(self.spec);altered['edits'][0]['offset']+=1
        with self.assertRaisesRegex(ValueError,'bytes differ'):schema.transform(self.before,altered)

    def test_recognized_source_updates_once_without_changing_roster_or_native_assets(self):
        protected={p:p.read_bytes() for p in self.root.rglob('*') if p.is_file() and p!=self.root/schema.MAPPING}
        logs=[];self.assertTrue(schema.ensure(self.root,logs.append))
        path=self.root/schema.MAPPING;stamp=path.stat().st_mtime_ns
        self.assertEqual(path.read_bytes(),self.after)
        self.assertTrue(schema.ensure(self.root,logs.append))
        self.assertEqual(path.stat().st_mtime_ns,stamp);self.assertEqual(len(logs),1)
        self.assertEqual(protected,{p:p.read_bytes() for p in protected})

    def test_custom_mapping_is_preserved_and_other_native_sources_do_not_enable_patch(self):
        self.write(schema.MAPPING,b'custom mappings');self.assertFalse(schema.ensure(self.root))
        self.assertEqual((self.root/schema.MAPPING).read_bytes(),b'custom mappings')
        self.write(schema.MAPPING,self.before);self.write(schema.TABLE+'.uexp',b'other game exports')
        self.assertFalse(schema.ensure(self.root));self.assertEqual((self.root/schema.MAPPING).read_bytes(),self.before)

    def test_switching_away_restores_only_our_exact_mapping(self):
        schema.ensure(self.root);self.write(schema.TABLE+'.uexp',b'old game exports')
        self.assertFalse(schema.ensure(self.root));self.assertEqual((self.root/schema.MAPPING).read_bytes(),self.before)
        self.write(schema.MAPPING,self.after+b'custom');schema.ensure(self.root)
        self.assertEqual((self.root/schema.MAPPING).read_bytes(),self.after+b'custom')

    def test_changing_owned_mapping_invalidates_old_build_provenance(self):
        import _ffr_deck_sync as sync
        self.write(sync.VERIFIED,b'old snapshot verification')
        self.write('build/launch-game.json',b'old build fingerprint')
        schema.ensure(self.root)
        self.assertFalse((self.root/sync.VERIFIED).exists())
        self.assertFalse((self.root/'build/launch-game.json').exists())

    def test_partial_refresh_can_resume_only_for_matching_complete_extraction(self):
        identity={'sha256':'selected native game'}
        previous={'source':'Preparation incomplete','requestedGameIdentity':identity}
        setup=SimpleNamespace(REQUIRED_TABLES=['Asset/Skill/DT_SkillAsset', 'Skill/DT_SkillData'],TEMPLATE_VISIONS=[13110])
        self.assertFalse(schema.resumable(self.root,setup,previous,identity))
        self.write('extracted/legacy/FFRS/Content/Datatable/Skill/DT_SkillData.uasset',b'native table fixture')
        # A missing inventory or template sprite is retried, without discarding
        # the matching native tables from the failed preparation.
        self.assertTrue(schema.resumable(self.root,setup,previous,identity))
        self.assertFalse(schema.resumable(self.root,setup,previous,{'sha256':'another game'}))
        self.write(schema.MAPPING,b'custom partial mapping')
        self.assertFalse(schema.resumable(self.root,setup,previous,identity))


if __name__=='__main__':unittest.main()
