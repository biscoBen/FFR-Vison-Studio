"""Check the compatibility mapping and synthetic wire record with the real reader."""
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import urllib.request
import zipfile

from test_engine_particle_contract import ENGINE_SHA, bundled_assembly
from build_skill_schema_update import build as rebuild_profile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'assets/existing_visions/payload'))
import _ffr_skill_schema as schema

BASE_SHA='f12b5865691caf310a088ffaf73c86fc59d8c9e38f435757871fa19d993344c0'


@unittest.skipUnless(os.name=='nt' and os.environ.get('GITHUB_ACTIONS')=='true',
                     'Requires Windows CI and its checksum-verified native engine.')
class EngineSkillSchemaTests(unittest.TestCase):
    def test_real_native_reader_preserves_new_references_and_camera_fields(self):
        cache=Path(os.environ['RUNNER_TEMP'])/'ffr-studio-engine-cache'
        archive=cache/(ENGINE_SHA+'.zip')
        self.assertEqual(hashlib.sha256(archive.read_bytes()).hexdigest(),ENGINE_SHA)
        base=cache/(BASE_SHA+'.zip')
        if not base.is_file():
            with urllib.request.urlopen('https://ffbe.luminest.io/data/base-1.0.0.15.zip',timeout=45) as response:
                raw=response.read()
            self.assertEqual(hashlib.sha256(raw).hexdigest(),BASE_SHA)
            base.write_bytes(raw)
        self.assertEqual(hashlib.sha256(base.read_bytes()).hexdigest(),BASE_SHA)
        with zipfile.ZipFile(base) as z:
            names=[name for name in z.namelist() if name.endswith('Mappings.usmap')]
            self.assertEqual(len(names),1);mapping=z.read(names[0])
        self.assertEqual(hashlib.sha256(mapping).hexdigest(),schema.profile()['mappingBefore'])
        fixed=schema.transform(mapping)
        self.assertEqual(schema.transform(fixed,reverse=True),mapping)
        with zipfile.ZipFile(archive) as z:executable=z.read('bin/ffr-dt.exe')
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            for name in ['Newtonsoft.Json.dll','ZstdSharp.dll','UAssetAPI.dll']:
                (root/name).write_bytes(bundled_assembly(executable,name))
            (root/'Mappings.usmap').write_bytes(mapping)
            self.assertEqual(rebuild_profile(root/'Mappings.usmap'),schema.profile())
            (root/'Mappings-fixed.usmap').write_bytes(fixed)
            script=ROOT/'scripts/fixtures/skill_schema/native-record.ps1'
            result=subprocess.run(['pwsh','-NoProfile','-File',str(script),'-Root',str(root)],
                capture_output=True,text=True,timeout=60)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            self.assertIn('Seven-field native skill record passed.',result.stdout)


if __name__=='__main__':unittest.main()
