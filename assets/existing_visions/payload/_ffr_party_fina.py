"""Battle-only party Fina, built from the player's introductory body project."""
import json
import math
from pathlib import Path

import _ffr_crystal_cave as cave
import _ffr_fina_motion as motion
import _ffr_party as party

SEATED = 'original_jacket_free_seated'
KNOCKOUT = 'party_fina_knockout'
KNOCKOUT_FILE = Path(__file__).with_name('fina_party_knockout.png')


def _add_knockout(atlas, cells):
    """Only the party model needs the extra, left-facing floor pose."""
    from PIL import Image
    if not KNOCKOUT_FILE.is_file():
        raise ValueError('The Fina knockout sprite is missing. Reinstall the Studio update.')
    with Image.open(KNOCKOUT_FILE) as image:
        pose = image.convert('RGBA')
    x, y = 0, 390
    w, h = pose.size
    if (w, h) != (48, 20) or not pose.getbbox():
        raise ValueError('Unexpected Fina knockout sprite.')
    if (x + w > atlas.width or y + h > atlas.height
            or any(c['pos'][0] < x + w and c['pos'][0] + c['size'][0] > x
                   and c['pos'][1] < y + h and c['pos'][1] + c['size'][1] > y for c in cells)
            or atlas.crop((x, y, x + w, y + h)).getbbox()):
        raise ValueError('The Fina knockout sprite no longer fits the unused native atlas space.')
    atlas.paste(pose, (x, y))
    cells.append({'name': KNOCKOUT, 'pos': [x, y], 'size': [w, h], 'pivot': [0.0, -0.5]})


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

    def action(name, frames, *, mirror=False):
        length = len(frames)
        origins, heads, centers = [], [], []
        scales, flips, head_x = [], [], []
        for t, frame in enumerate(frames):
            cell = by_name[frame]
            h = cell['size'][1]
            pivot = cell['pivot'][1] * h
            y, scale = 26.0, 1.0
            if frame == SEATED:
                # Frame 174's pivot is at the floor, just above its shadow.
                # Raise the crown by a single pixel without lifting the seat.
                y = 0.0
                scale += math.sin(math.pi * t / (length - 1)) ** 2 / (h / 2 - pivot)
            elif frame == KNOCKOUT:
                y = 0.0
            elif name == 'dead':
                y = h / 2 + pivot + max(0.0, 6 - 10 * (t / 8) ** 2)
            origins.append(y)
            scales.append(scale)
            # The native descent faces right. Both custom cells already face left.
            flips.append(float(mirror and frame not in (SEATED, KNOCKOUT)))
            centers.append(y - pivot * scale)
            heads.append(y + (h / 2 - pivot) * scale)
            head_x.append(-12.0 if frame == KNOCKOUT else 0.0)
        parts = {
            'root': {'Hide': [[0, 0.0]]},
            'part_0': {'Cell': track(frames), 'Posx': [[0, 0.0]], 'Posy': track(origins),
                       'Posz': [[0, 1.0]], 'Sclx': [[0, 1.0]], 'Scly': track(scales),
                       'Hide': [[0, 0.0]], 'Imgfliph': track(flips)},
        }
        parts['NULL_Head'] = {'Posx': track(head_x), 'Posy': track(heads)}
        for socket, x in (('NULL_Center', 0), ('NULL_Weapon', 20), ('NULL_SKL000000_Magic', 0)):
            parts[socket] = {'Posx': [[0, float(x)]], 'Posy': track(centers)}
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
    yield action('dying', [SEATED] * 96)
    # The last down6 cell throws her head back to the right. Fold forward
    # into the left-facing landing instead, keeping the 11-tick death window.
    descent = sample(fall, 0, 32, 5) + sample(cast, 65 + 50, 65 + 73, 3)
    yield action('dead', descent + [KNOCKOUT] * 3, mirror=True)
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
    _add_knockout(atlas, cells)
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
