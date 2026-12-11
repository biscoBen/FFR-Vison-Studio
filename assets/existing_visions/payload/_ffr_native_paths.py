"""Handle the native Chara/Summon spelling without changing generated paths."""
import copy
import hashlib
import json
from pathlib import Path


def alternate(value):
    value = str(value).replace('\\', '/')
    for before, after in (('Chara/summon/', 'Chara/Summon/'),
                          ('Chara/Summon/', 'Chara/summon/')):
        if before in value: return value.replace(before, after, 1)
    return None


def scopes(values):
    result = []
    for value in values:
        for candidate in (str(value), alternate(value)):
            if candidate is not None and candidate not in result: result.append(candidate)
    return result


def source_file(value):
    """Windows resolves either spelling; also support case-sensitive test hosts."""
    other = alternate(value)
    if other and not Path(value).is_file() and Path(other).is_file(): return other
    return str(value)


def command(cmd, root, tool):
    args = list(map(str, cmd))
    # The SDK extraction script accepts repeated scopes and invokes retoc once
    # for each. Avoid relying on a particular retoc version's repeated options.
    if any(arg.replace('\\', '/').rsplit('/', 1)[-1] == 'extract_legacy.py' for arg in args):
        requested = [args[i + 1] for i, arg in enumerate(args[:-1]) if arg == '--filter']
        for scope in scopes(requested):
            if scope not in requested: args.extend(['--filter', scope])
        return args
    prefix = list(map(str, tool))
    if not prefix or args[:len(prefix)] != prefix: return args
    tail = args[len(prefix):]
    if not tail: return args
    positions = {'make-ss6': (4, 5, 6), 'make-texture': (6, 7, 8)}
    if tail[0] in positions:
        old, new, insert = positions[tail[0]]
        if len(tail) <= new: return args
        other = alternate(tail[old])
        alias = other + '=' + tail[new] if other else None
        if alias and alias not in tail:
            # Prefix aliases must precede the SDK's generic donor-ID rename.
            tail.insert(insert, alias)
        tail[1] = source_file(tail[1])
        return prefix + tail
    if tail[0] != 'patch' or len(tail) < 2: return args
    try: original = json.loads(Path(tail[1]).read_text(encoding='utf-8-sig'))
    except (OSError, ValueError): return args
    if not isinstance(original, dict): return args
    plan = copy.deepcopy(original)
    for clone in plan.get('clones', []):
        if not isinstance(clone, dict): continue
        source, target = clone.get('from'), clone.get('to')
        if not isinstance(source, str) or not isinstance(target, str): continue
        other = alternate(source)
        if not other: continue
        new_pkg = '/Game/' + target.removeprefix('FFRS/Content/')
        renames = clone.setdefault('rename', [])
        if not isinstance(renames, list): continue
        for spelling in reversed(scopes([source])):
            alias = ['/Game/' + spelling.removeprefix('FFRS/Content/'), new_pkg]
            if alias not in renames: renames.insert(0, alias)
        legacy = plan.get('legacyRoot')
        if isinstance(legacy, str):
            path = Path(legacy) / (source + '.uasset')
            actual = source_file(path)
            if actual != str(path): clone['from'] = Path(actual).relative_to(legacy).with_suffix('').as_posix()
    if plan == original: return args
    raw = json.dumps(plan, sort_keys=True, separators=(',', ':')).encode()
    import _ffr_deck_sync as sync
    output = sync.checked(root, 'build/native-paths/' + hashlib.sha256(raw).hexdigest()[:24] + '.json')
    if not output.is_file() or output.read_bytes() != raw: sync.atomic(output, raw)
    tail[1] = str(output)
    return prefix + tail


def template_files(uid, kind):
    # Projects for all three motion donors; texture templates come from Cloud.
    suffixes = ('', '_tex', '_normal', '_mreo') if uid == 13110 and kind == 'summon' else (
        ('', '_tex') if uid == 13110 else ('',))
    return [f'FFRS/Content/Chara/{kind}/summon{uid}/summon{uid}{suffix}{extension}'
            for suffix in suffixes for extension in ('.uasset', '.uexp')]


def missing_templates(legacy, uid, kind):
    return [name for name in template_files(uid, kind)
            if not (Path(legacy) / name).is_file() or (Path(legacy) / name).stat().st_size == 0]


def extract_templates(setup, paks, log):
    """Retry absent packages even when retoc left their directory behind."""
    import subprocess
    import tempfile
    import shutil
    for uid in getattr(setup, 'TEMPLATE_VISIONS', (13108, 13110, 13125)):
        for kind in ('summon', 'menu'):
            missing = missing_templates(setup.LEGACY, uid, kind)
            if not missing: continue
            scope = f'Chara/{kind}/summon{uid}/'
            reports = []
            for selected in scopes([scope]):
                log('Preparing native sprite templates: ' + selected)
                with tempfile.TemporaryDirectory(prefix='ffr-template-') as temporary:
                    result = subprocess.run([setup.ffrenv.RETOC, 'to-legacy', '--no-shaders', '--filter', selected,
                                             str(paks), temporary], capture_output=True, text=True,
                                            encoding='utf-8', errors='replace')
                    reports.append((result.stdout or '') + '\n' + (result.stderr or ''))
                    if result.returncode:
                        raise ValueError('Native sprite extraction failed for ' + selected + ': ' + reports[-1][-1600:])
                    converted = Path(temporary) / ('FFRS/Content/' + selected)
                    required = [Path(name).name for name in template_files(uid, kind)]
                    if not all((converted / name).is_file() and (converted / name).stat().st_size > 0 for name in required):
                        continue
                    # Store the derived files at the SDK's canonical disk path.
                    # Native package names inside the assets remain unchanged.
                    destination = Path(setup.LEGACY) / ('FFRS/Content/' + scope)
                    destination.mkdir(parents=True, exist_ok=True)
                    for source in converted.iterdir():
                        if source.is_file(): shutil.copyfile(source, destination / source.name)
                break
            missing = missing_templates(setup.LEGACY, uid, kind)
            if missing:
                raise ValueError('Required native sprite templates are missing: ' + ', '.join(missing)
                                 + '\nConverter output: ' + '\n'.join(reports)[-1800:])
