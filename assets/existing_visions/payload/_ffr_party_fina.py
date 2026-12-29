"""Battle-only party Fina, built from the player's introductory body project."""
import json
import math
from pathlib import Path

import _ffr_crystal_cave as cave
import _ffr_fina_motion as motion
import _ffr_party as party

SEATED = 'original_jacket_free_seated'


def _project(path, dump, env):
    env['run'](env['FFRDT'] + ['tojson', str(path), str(dump), '--usmap', env['USMAP']])
    return json.loads(dump.read_text(encoding='utf-8-sig'))


def _animations(clips, cells):
    """Map original stepped cells to party actions, leaving battle events to the game."""
    by_name = {cell['name']: cell for cell in cells}
    if len(by_name) != len(cells):
        raise ValueError('Duplicate Fina cell names.')
    idle = motion.stitch(clips, 'idle', [('openarmidle2', 49)])
    cast = motion.stitch(clips, 'cast', [('openarmopeneye2', 65), ('curlup2', 73), ('magicattack6', 91)])
    fall = motion.stitch(clips, 'fall', [('down6', 49)])
    shot = motion.SHOT_SOURCE_FRAME
    if not any(t == shot for t, _ in cast['parts']['part_0']['Cell']):
        raise ValueError('The introductory Fina shot pose changed.')
    for source in (idle, cast, fall):
        keys = source['parts']['part_0']['Cell']
        if (not keys or keys[0][0] != 0 or any(name not in by_name for _, name in keys)
                or any(a[0] >= b[0] for a, b in zip(keys, keys[1:]))):
            raise ValueError('Invalid introductory Fina motion: ' + source['name'])

    def sample(source, start, stop, length):
        # Include the active cell at the cut, even if the cut is between native keys.
        keys = source['parts']['part_0']['Cell']
        return [next(cell for time, cell in reversed(keys) if time <= start + t * (stop - start) // length)
                for t in range(length)]

    def track(values):
        return [[t, value] for t, value in enumerate(values) if not t or value != values[t - 1]]

    def action(name, frames, *, mirror=False, height=None):
        length = len(frames)
        origins, heads, centers = [], [], []
        for t, frame in enumerate(frames):
            cell = by_name[frame]
            h = cell['size'][1]
            pivot = cell['pivot'][1] * h
            # The native open-arm origin is 22 with the feet four pixels below
            # zero. Lift the free body just clear of the floor. During descent,
            # follow the changing pivots down to the supplied seated foot origin.
            y = 26.0 if height is None else height(t, h, pivot)
            origins.append(y)
            centers.append(y - pivot)
            heads.append(y - pivot + h / 2)
        parts = {
            'root': {'Hide': [[0, 0.0]]},
            'part_0': {'Cell': track(frames), 'Posx': [[0, 0.0]], 'Posy': track(origins),
                       'Posz': [[0, 1.0]], 'Sclx': [[0, 1.0]], 'Scly': [[0, 1.0]],
                       'Hide': [[0, 0.0]], 'Imgfliph': [[0, float(mirror)]]},
        }
        for socket, x in (('NULL_Head', 0), ('NULL_Center', 0), ('NULL_Weapon', 20), ('NULL_SKL000000_Magic', 0)):
            parts[socket] = {'Posx': [[0, float(x)]], 'Posy': track(heads if socket == 'NULL_Head' else centers)}
        return {'name': name, 'fps': 60, 'frameCount': length, 'isSetup': name == 'Setup',
                'canvas': [320.0, 320.0], 'pivot': [0.0, 0.0], 'parts': parts}

    hover = sample(idle, 0, 49, 49)
    ready = sample(cast, 0, 65, 65)
    windup = sample(cast, 0, shot, motion.PREP_FRAMES)
    release = sample(cast, shot, cast['frameCount'], motion.RELEASE_FRAMES)
    turn = sample(cast, 65, 65 + 40, 12)
    # The intro has no weapon swings. Lead physical actions into the same
    # outstretched hands. Spell releases already have a separate preparation.
    strike = sample(cast, 65 + 73, shot, 16) + release
    yield action('idle', hover)
    yield action('command', ready)
    yield action('Lock', ready[-1:])
    yield action('cushion', turn + turn[::-1], mirror=True)
    yield action('step_front', turn, mirror=True)
    yield action('step_back', turn[::-1], mirror=True)
    for letter in 'ABCDE':
        yield action('attack_' + letter, strike, mirror=True)
    for name in ('M_attack01', 'M_attack02', 'magic_attack'):
        yield action(name, release, mirror=True)
    yield action('magic_idle', windup, mirror=True)
    yield action('LB1_before', ready, mirror=True)
    yield action('LB1', sample(cast, 65, cast['frameCount'], cast['frameCount'] - 65), mirror=True)
    yield action('jump', turn, mirror=True)
    # Keep wounded Fina curled and breathing instead of replaying the whole
    # turn or using the jacketed sit_pose2. The game requests death on KO.
    curl = sample(cast, 65 + 50, 65 + 73, 24)
    yield action('dying', curl + curl[::-1], mirror=True,
                 height=lambda t, h, pivot: h / 2 + pivot + math.sin(math.pi * t / 47) ** 2)
    # Fina's party death window is 11 ticks at 60 Hz. Land on frame 174 of
    # the bundled sheet and stay there until the battle player changes clips.
    yield action('dead', sample(fall, 0, 49, 8) + [SEATED] * 3, mirror=True,
                 height=lambda t, h, pivot: h / 2 + pivot + 6 - 10 * (t / 8) ** 2 if t < 8 else 0.0)
    for name in ('win', 'Rankup'):
        yield action(name, ready)
        yield action(name + '_Loop', hover)
    yield action('Setup', hover[:1])


def prepare(u, env, battle):
    root = Path(env['ROOT'])
    sheet = root / u['ffbe']['dir'] / ('unit_anime_' + party.FINA + '.png')
    if not sheet.is_file():
        raise ValueError('The bundled Crystal Fina seated frame is missing. Reinstall the Studio update.')
    rel = cave.TEST_SPRITE.removeprefix('/Game/')
    paths = [Path(env['LEGACY']) / 'FFRS/Content' / (rel + suffix + '.uasset') for suffix in ('', '_tex')]
    required = [p.with_suffix(s) for p in paths for s in ('.uasset', '.uexp')]
    if not all(p.is_file() for p in required):
        env['run'](env['ffrenv'].py(str(root / 'tools/extract_legacy.py'), '--filter', rel))
    for path in required:
        if not path.is_file():
            raise ValueError('Missing introductory Fina battle source: ' + path.name)
    view, texture = [_project(p, battle / (p.stem + '.json'), env) for p in paths]
    atlas, cells = motion.body_atlas(view, texture, sheet)
    if atlas.size != (256, 512):
        raise ValueError('Unexpected introductory Fina atlas size.')
    animations = list(_animations(motion.decode(view), cells))
    model = {'parts': [{'name': name, 'parent': -1 if name == 'root' else 0,
                        'type': 'Normal' if name == 'part_0' else 'Null'} for name in animations[0]['parts']]}
    spec = {'pixelSize': list(atlas.size), 'model': model, 'cells': cells, 'animations': animations}
    party.party_motions(spec)
    atlas.save(battle / 'atlas.png')
    (battle / 'tex.bgra').write_bytes(atlas.tobytes('raw', 'BGRA'))
    w, h = atlas.size
    (battle / 'normal.bc5').write_bytes(bytes((128, 128, 0, 0, 0, 0, 0, 0)) * (2 * (w // 4) * (h // 4)))
    (battle / 'mreo.bgra').write_bytes(bytes((0, 120, 60, 0)) * w * h)
    return spec


def verify(env, battle, dest, spec):
    """Decode the private, serialized SS6 project before packing its textures."""
    view = _project(dest, battle / 'unit0030-verified.json', env)
    motion.verify_model(view, spec)
    decoded = motion.verify_image_mirroring(view, spec)
    for clip in spec['animations']:
        name = clip['name']
        actual = decoded[name]
        if actual['fps'] != clip['fps'] or actual['frameCount'] != clip['frameCount']:
            raise ValueError('Fina battle timing changed during serialization: ' + name)
        for part, channels in clip['parts'].items():
            for tag, keys in channels.items():
                readback = actual['parts'][part].get(tag, [])
                if tag == 'Cell':
                    matches = readback == [[t, {'mapId': 0, 'name': cell}] for t, cell in keys]
                else:
                    matches = len(keys) == len(readback) and all(
                        a == b and math.isclose(x, y, abs_tol=1e-5)
                        for (a, x), (b, y) in zip(keys, readback))
                if not matches:
                    raise ValueError(f'Fina battle track changed during serialization: {name}/{part}/{tag}')
