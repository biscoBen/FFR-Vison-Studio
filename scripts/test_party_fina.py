"""Exercise the intro-only party path with synthetic native data and the bundled seat."""
import base64
import copy
import json
from pathlib import Path
import shutil
import struct
import tempfile
import unittest
from unittest.mock import patch
from PIL import Image
from test_existing_visions import ROOT, party
from test_party_characters import intro_fina, generator_env
import _ffr_party_fina as intro


def field(name, value):
    return {'Name': name, 'Value': value}


def record(**fields):
    return {'Value': [field(k, v) for k, v in fields.items()]}


def project(animations, parts=(), cells=()):
    """Serialize synthetic cell maps and float keys in native SsValue order."""
    data = bytearray()
    def key(tag, t, value):
        if tag == 'Cell':
            name = value.encode('ascii') + b'\0'
            data.extend(struct.pack('<iii4siii4si', 2, 0, 0, intro.motion.MAP_HEADER,
                                    0, 1, 0, intro.motion.NAME_HEADER, len(name)) + name)
            kind = 'HashType'
        else:
            data.extend(struct.pack('<f', value))
            kind = 'FloatType'
        return record(Time=t, IpType='None', Value=[field('Type', kind), field('Bool_temp', bool(value))])
    clips = [record(AnimationName=a['name'], Settings=[field('Fps', a['fps']), field('FrameCount', a['frameCount'])],
                    PartAnimes=[record(PartName=name, Attributes=[record(Tag=tag, Key=[key(tag, *k) for k in keys])
                                for tag, keys in attrs.items()]) for name, attrs in a['parts'].items()])
             for a in animations]
    model = [record(ArrayIndex=i, PartName=p['name'], ParentIndex=p['parent'], Type=p['type']) for i, p in enumerate(parts)]
    pack = record(AnimeList=clips, Model=[field('PartList', model), field('MeshList', []), field('BoneList', [])])
    return {'NameMap': ['mapId', 'name'], 'Exports': [{'Extras': base64.b64encode(data).decode(),
            'Data': [field('AnimeList', [pack]), field('CellmapList', [record(Cells=cells)])]}]}


def intro_sources():
    def clip(name, length, *keys):
        return {'name': name, 'fps': 60, 'frameCount': length, 'parts': {'part_0': {'Cell': keys}}}
    clips = [clip('openarmidle2', 49, (0, 'rest'), (16, 'idle2'), (32, 'rest')),
             clip('openarmopeneye2', 65, (0, 'rest'), (30, 'eyes')),
             clip('curlup2', 73, (0, 'turn'), (26, 'flinch'), (45, 'curled')),
             clip('magicattack6', 91, (0, 'charge'), (66, 'shot'), (80, 'follow')),
             clip('down6', 49, (0, 'fall1'), (16, 'fall2'), (32, 'fall3')),
             clip('sit_pose2', 6, (0, 'jacket'))]
    names = sorted({name for c in clips for _, name in c['parts']['part_0']['Cell']})
    def xy(x, y):
        return [field('Vector2D', {'X': x, 'Y': y})]
    cells = [record(CellName=name, Pos=xy(32 * (i % 6), 52 * (i // 6)), Size=xy(30, 50),
                    Pivot=xy(0, .02)) for i, name in enumerate(names)]
    size = 256 * 512 * 4
    data = bytearray(84 + size + 24)
    data[60:72] = b'PF_B8G8R8A8\0'
    struct.pack_into('<II', data, 44, 256, 512)
    struct.pack_into('<I', data, 76, 1)
    struct.pack_into('<III', data, 84 + size, 256, 512, 1)
    return project(clips, cells=cells), {'Exports': [{'Extras': base64.b64encode(data).decode()}]}


class PartyFinaTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = root = Path(tmp.name)
        self.u = intro_fina()
        self.sheet = Path(self.u['ffbe']['dir']) / ('unit_anime_' + party.FINA + '.png')
        (root / self.sheet).parent.mkdir(parents=True)
        shutil.copyfile(ROOT / 'assets/crystal_fina' / self.sheet, root / self.sheet)
        self.battle = root / 'build/sprites/party_1003/battle'
        self.sources = intro_sources()
        self.extracts = []
        self.outputs = []
        self.env = generator_env(root, self.run_tool)

    def run_tool(self, args):
        if args[1] == '--filter':
            self.assertEqual(args[-1], 'Chara/Field_Unit/pc0030/pc0030_01/pc0030_01')
            self.extracts.append(args[-1])
            for ext in ('.uasset', '.uexp', '_tex.uasset', '_tex.uexp'):
                path = self.root / 'legacy/FFRS/Content' / (args[-1] + ext)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.touch()
        elif args[1] == 'tojson':
            view = {'pc0030_01': self.sources[0], 'pc0030_01_tex': self.sources[1],
                    'unit0030': getattr(self, 'readback', None)}[Path(args[2]).stem]
            Path(args[3]).write_text(json.dumps(view), encoding='utf-8-sig')
        elif args[1] == 'make-ss6':
            self.spec = json.loads(Path(args[3]).read_bytes())
            self.readback = project(self.spec['animations'], self.spec['model']['parts'])
            self.outputs.append(Path(args[4]).stem)
        elif args[1] == 'make-texture':
            self.assertEqual(args[4:6], ['256', '512'])
            self.outputs.append(Path(args[6]).stem)
        else:
            self.fail(str(args))

    def test_party_motions_and_original_seat_without_vision_or_glass(self):
        original = copy.deepcopy(self.u)
        party.generate(self.u, self.env)
        self.assertEqual(self.u, original)
        self.assertEqual(self.outputs, ['unit0030', 'unit0030_tex', 'unit0030_normal', 'unit0030_mreo'])
        self.assertEqual(self.spec['animePackName'], 'unit0030')
        parts = {p['name'] for p in self.spec['model']['parts']}
        self.assertEqual(parts, {'root', 'part_0', 'NULL_Head', 'NULL_Center', 'NULL_Weapon', 'NULL_SKL000000_Magic'})
        clips = {a['name']: a for a in self.spec['animations']}
        self.assertEqual(set(clips), set(('idle command Lock cushion step_front step_back attack_A attack_B attack_C '
            'attack_D attack_E M_attack01 M_attack02 magic_idle magic_attack LB1_before LB1 jump dying dead win '
            'win_Loop Rankup Rankup_Loop Setup death reverse_death reverse_dying attack_B_pose attack_B_reverse').split()))
        for a in clips.values():
            self.assertEqual(a['fps'], 60)
            self.assertEqual(set(a['parts']), parts)
            for channels in a['parts'].values():
                for keys in channels.values():
                    ticks = [t for t, _ in keys]
                    self.assertEqual(ticks, sorted(set(ticks)))
                    self.assertEqual(ticks[0], 0)
                    self.assertLess(ticks[-1], a['frameCount'])
        def body(name):
            return clips[name]['parts']['part_0']
        self.assertEqual(body('dying')['Cell'], [[0, intro.SEATED]])
        self.assertEqual(body('dying')['Imgfliph'], [[0, 0.0]])
        self.assertEqual(body('dying')['Posy'], [[0, 0.0]])
        self.assertEqual(body('dying'), body('reverse_dying'))
        self.assertEqual(clips['dying']['frameCount'], 96)
        scales = [v for _, v in body('dying')['Scly']]
        self.assertEqual((scales[0], scales[-1], min(scales)), (1, 1, 1))
        self.assertAlmostEqual((max(scales) - 1) * 33, 1, places=3)
        self.assertEqual(clips['dying']['parts']['NULL_Head']['Posy'],
                         [[t, 33 * v] for t, v in body('dying')['Scly']])
        self.assertEqual(body('death')['Cell'], [[0, 'fall1'], [3, 'fall2'], [5, 'curled'], [8, intro.KNOCKOUT]])
        self.assertEqual(clips['death']['frameCount'], 11)
        self.assertEqual(body('death')['Posy'][-1], [8, 0.0])
        self.assertEqual(body('death')['Imgfliph'], [[0, 1.0], [8, 0.0]])
        self.assertEqual(body('death')['Scly'], [[0, 1.0]])
        self.assertEqual(clips['death']['parts']['NULL_Head']['Posx'][-1], [8, -12.0])
        self.assertEqual(clips['death']['parts']['NULL_Head']['Posy'][-1], [8, 20.0])
        self.assertEqual(body('death'), body('dead'))
        self.assertEqual(body('death'), body('reverse_death'))
        self.assertEqual(body('magic_attack')['Cell'][0], [0, 'shot'])
        self.assertEqual(body('idle')['Cell'][0], [0, 'rest'])
        self.assertNotIn('jacket', json.dumps(clips).replace(intro.SEATED, ''))
        for name in clips.keys() - {'dead', 'death', 'reverse_death'}:
            self.assertNotIn(intro.KNOCKOUT, json.dumps(clips[name]))
        for name in clips.keys() - {'dying', 'reverse_dying'}:
            self.assertNotIn(intro.SEATED, json.dumps(clips[name]))
        with Image.open(self.root / self.sheet) as raw:
            frame = raw.convert('RGBA').crop((1080, 1430, 1200, 1560))
            frame = frame.crop(frame.getbbox())
        with Image.open(self.battle / 'atlas.png') as atlas:
            self.assertEqual(frame.size, (36, 37))
            self.assertEqual(atlas.crop((0, 330, 36, 367)).tobytes(), frame.tobytes())
            ko = next(c for c in self.spec['cells'] if c['name'] == intro.KNOCKOUT)
            self.assertEqual(ko['pivot'], [0, -.5])
            self.assertEqual(ko['size'], [48, 20])
            x, y = ko['pos']
            with Image.open(intro.KNOCKOUT_FILE) as sprite:
                rgba = sprite.convert('RGBA')
                self.assertEqual(rgba.getbbox(), (0, 0, 48, 20))
                self.assertEqual(rgba.getchannel('A').getextrema(), (0, 255))
                self.assertEqual(atlas.crop((x, y, x+48, y+20)).tobytes(), rgba.tobytes())
            self.assertEqual(atlas.tobytes('raw', 'BGRA'), (self.battle / 'tex.bgra').read_bytes())
        self.assertEqual((self.battle / 'normal.bc5').stat().st_size, 256 * 512)
        self.assertEqual((self.battle / 'mreo.bgra').stat().st_size, 256 * 512 * 4)
        party.generate(self.u, self.env)
        self.assertEqual(len(self.extracts), 1)

    def test_readback_rejects_lost_knockout_pose_and_moved_effect_socket(self):
        party.generate(self.u, self.env)
        for part, tag, replacement in [('part_0', 'Cell', 'rest'), ('NULL_Head', 'Posy', 99.0)]:
            clips = copy.deepcopy(self.spec['animations'])
            death = next(a for a in clips if a['name'] == 'death')
            death['parts'][part][tag][-1][1] = replacement
            self.readback = project(clips, self.spec['model']['parts'])
            with self.subTest(part=part), self.assertRaisesRegex(ValueError, 'serialization: death/'):
                intro.verify(self.env, self.battle, Path('unit0030.uasset'), self.spec)

    def test_changed_sources_fail_before_building_an_incorrect_replacement(self):
        self.sources[0]['Exports'][0]['Extras'] = ''
        with self.assertRaisesRegex(ValueError, 'Truncated'):
            party.generate(self.u, self.env)
        (self.root / self.sheet).unlink()
        with self.assertRaisesRegex(ValueError, 'seated frame'):
            party.generate(self.u, self.env)
        self.assertEqual(self.outputs, [])

    def test_missing_art_and_conflicting_atlas_rejected_before_serializing(self):
        with patch.object(intro, 'KNOCKOUT_FILE', self.root / 'absent.png'):
            with self.assertRaisesRegex(ValueError, 'knockout sprite is missing'):
                party.generate(self.u, self.env)
        cells = [{'pos': [47, 409], 'size': [16, 16]}]
        with self.assertRaisesRegex(ValueError, 'no longer fits'):
            intro._add_knockout(Image.new('RGBA', (256, 512)), cells)
        self.assertEqual(self.outputs, [])


if __name__ == '__main__':
    unittest.main()
