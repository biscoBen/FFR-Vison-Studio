"""Keep mod chunks and their package-store entries above official patch metadata."""
import copy
from pathlib import Path
import re
import shutil
import stat

import _ffr_deck_sync as sync

PATCH = sync.PATCH
FILES = tuple(Path(name).name for name in sync.PAKS)
LEGACY_FILES = tuple(Path(name).name for name in sync.LEGACY_PAKS)
ALL_FILES = FILES + LEGACY_FILES


def build_name(name):
    return name if name.endswith('_' + str(PATCH)) else name + '_' + str(PATCH)


def stem(name):
    return 'zzz_' + build_name(name) + '_P'


def canonical(name):
    return dict(zip(LEGACY_FILES, FILES)).get(name, name)


def backup_files(directory):
    names = [path.name for path in Path(directory).iterdir()]
    # A failed prior migration can leave both generations in one rollback set.
    # The active current-name preimage wins, independent of directory order.
    return [name for name in names if name not in LEGACY_FILES or canonical(name) not in names]


def configure(env):
    if set(env['MOD_FILES']) not in (set(FILES), set(LEGACY_FILES)):
        raise RuntimeError('Unsupported mod package names; update Studio before installing.')
    env['MOD_FILES'] = list(FILES)


def check_game(game):
    # UE adds (N + 1) * 100 to numeric _N_P packages; official FFRS-* files
    # also have one extra base-order point. Fail rather than repeat a mismatch
    # if a future official patch reaches our reserved priority.
    paks = sync.checked(game, 'FFRS/Content/Paks')
    for path in paks.iterdir() if paks.is_dir() else ():
        match = re.fullmatch(r'FFRS-.*_(\d+)_P\.(?:pak|utoc)', path.name, re.I)
        if match and int(match[1]) >= PATCH:
            raise RuntimeError('This game patch needs a newer Studio package priority. Update Studio before installing.')


def legacy_present(destination):
    return any((Path(destination) / name).exists() for name in LEGACY_FILES)


def backup_legacy(game, destination, backup):
    """Back up exact former Studio names before copying new files; never follow links."""
    check_game(game)
    destination, backup = Path(destination), Path(backup)
    found = {}
    for name in LEGACY_FILES:
        path = sync.checked(destination, name)
        if not path.exists():
            continue
        if not stat.S_ISREG(path.lstat().st_mode):
            raise ValueError('An old Studio package is not a regular file: ' + name)
        found[name] = sync.sha(path)
    # Validate all destinations before creating any migration backup.
    for name in found:
        target = sync.checked(backup, name)
        if target.exists():
            raise ValueError('A migration backup already exists. Try the installation again.')
    for name, digest in found.items():
        target = sync.checked(backup, name)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(sync.checked(destination, name), target)
        if sync.sha(target) != digest:
            raise ValueError('An old Studio package changed while backing it up. Its installed files were preserved.')
    return {'destination': destination, 'backup': backup, 'hashes': found, 'files': list(found)}


def retire(value, record, save, game, log):
    """Retire old names only after package copies and runtime deployment succeed."""
    if not value['files']:
        return
    destination, backup = value['destination'], value['backup']
    for name, digest in value['hashes'].items():
        if sync.sha(sync.checked(destination, name)) != digest or sync.sha(sync.checked(backup, name)) != digest:
            raise ValueError('An old Studio package changed during installation; its files were preserved.')
    previous = copy.deepcopy(record)
    removed = []
    try:
        for name in value['files']:
            relative = 'FFRS/Content/Paks/~mods/' + name
            if relative not in record['placed'] and relative not in record.get('original', {}):
                record.setdefault('original', {})[relative] = backup.name + '/' + name
            sync.checked(destination, name).unlink()
            removed.append(name)
            record['placed'] = [entry for entry in record['placed'] if entry != relative]
        record['installs'][-1]['retired'] = value['files']
        save(record, game)
    except BaseException:
        for name in removed:
            sync.copy_atomic(sync.checked(backup, name), sync.checked(destination, name))
        record.clear()
        record.update(previous)
        raise
    log('  Updated package priority; previous Studio packages retained in backups/' + backup.name + '.')


def restored(record, restored, game):
    """Older rollback sets deploy under current names and remain removable on restore."""
    for relative in restored:
        if relative not in record['placed']:
            record['placed'].append(relative)
    for old, new in zip(sync.LEGACY_PAKS, sync.PAKS):
        if new in restored:
            sync.checked(game, old).unlink(missing_ok=True)
            record['placed'] = [name for name in record['placed'] if name != old]
