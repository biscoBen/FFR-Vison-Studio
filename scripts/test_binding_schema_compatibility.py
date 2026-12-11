"""Native binding audits accept only the two verified empty schema additions."""
import copy
import json
from pathlib import Path
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'assets/existing_visions/payload'))
from _ffr_native_skills import binding_digest, binding_matches, digest

ADDED={'_StudioPreservedSkillSequence3':'None','_StudioPreservedSkillSound4':'None'}


class BindingSchemaTests(unittest.TestCase):
    def row(self, identity=501311):
        return {'ID':identity,
                'LevelSequence':f'/Game/Sequencer/Battle/Skill/400310/{400311 if identity==501311 else 400312}/SEQ_Battle_{400311 if identity==501311 else 400312}_Master',
                'soundSequence':f'/Game/Sequencer/Battle/Skill/400310/{400311 if identity==501311 else 400312}/Track/SEQ_Battle_{400311 if identity==501311 else 400312}_Sound',
                'bChangeNearClipPlane':False,'NearClipPlane':10.0}

    def test_captured_grand_slash_routes_match_existing_audits_without_mutating_rows(self):
        policy=json.loads((ROOT/'assets/existing_visions/payload/sephira_native_presentations.json').read_bytes())['skills']['501310']
        for identity, expected in [(501311,policy['bindingSha256']),(501312,policy['originBinding']['sha256'])]:
            with self.subTest(identity=identity):
                old=self.row(identity);current=dict(old,**ADDED);before=copy.deepcopy(current)
                self.assertEqual(digest(old),expected)
                self.assertNotEqual(digest(current),expected)
                self.assertEqual(binding_digest(current),expected)
                self.assertEqual(binding_digest(old),expected)
                self.assertEqual(current,before)

    def test_changed_original_fields_and_unknown_additions_stay_strict(self):
        old=self.row();expected=digest(old)
        for field,value in [('ID',999),('LevelSequence','/Game/ChangedMaster'),
                            ('soundSequence','/Game/ChangedSound'),('bChangeNearClipPlane',True),
                            ('NearClipPlane',2.5),('newUnreviewedField','None')]:
            with self.subTest(field=field):
                row=dict(old,**ADDED);row[field]=value
                self.assertNotEqual(binding_digest(row),expected)

    def test_explicit_full_row_fingerprints_keep_the_existing_exact_match_behavior(self):
        for added in [ADDED,dict(ADDED,_StudioPreservedSkillSequence3='/Game/ExplicitlyAudited')]:
            row=dict(self.row(),**added);expected=digest(row)
            self.assertTrue(binding_matches(row,expected))
            changed=dict(row,NearClipPlane=2.5)
            self.assertFalse(binding_matches(changed,expected))

    def test_nonempty_partial_and_different_null_representations_are_not_normalized(self):
        old=self.row();expected=digest(old)
        for key in ADDED:
            for value in ['/Game/ActualAdditionalSequence','',None,{},'none']:
                with self.subTest(key=key,value=value):
                    row=dict(old,**ADDED);row[key]=value
                    self.assertNotEqual(binding_digest(row),expected)
            row=dict(old,**ADDED);row.pop(key)
            self.assertNotEqual(binding_digest(row),expected)


if __name__=='__main__':unittest.main()
