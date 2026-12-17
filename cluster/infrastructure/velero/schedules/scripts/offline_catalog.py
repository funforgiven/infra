#!/usr/bin/env python3
"""Read only scratch files. Replay SQLite WAL on a private, disposable copy."""
from contextlib import closing
import json
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
import zipfile


def check(condition):
    if not condition:
        raise ValueError('Invalid recovery data')


def regular(path):
    check(path.resolve(strict=True) == path and path.is_file() and path.stat().st_size > 0)
    return path


def database(path, tables=(), *, inspect=None):
    with tempfile.TemporaryDirectory(dir='/tmp') as tmp:
        copy = Path(tmp) / 'database'
        shutil.copyfile(regular(path), copy)
        for suffix in ('-wal', '-journal'):
            sidecar = path.with_name(path.name + suffix)
            check(not sidecar.is_symlink())
            if sidecar.exists() and sidecar.stat().st_size:
                shutil.copyfile(regular(sidecar), str(copy) + suffix)
        with closing(sqlite3.connect(copy)) as db:
            db.execute('PRAGMA trusted_schema=OFF')
            db.execute('PRAGMA query_only=ON')
            check(db.execute('PRAGMA integrity_check').fetchall() == [('ok',)])
            check(db.execute('PRAGMA foreign_key_check').fetchone() is None)
            count = db.execute("SELECT count(*) FROM sqlite_master WHERE type='table'").fetchone()[0]
            check(count)
            print('SQLite tables', count, flush=True)
            for table in tables:
                rows = db.execute('SELECT count(*) FROM ' + table).fetchone()[0]
                check(rows)
                print('Verified rows', rows, flush=True)
            if inspect:
                return inspect(db)


def media():
    database(Path('/beets/library.db'), ('items', 'albums'))
    database(Path('/koito/koito.db'), ('users', 'tracks', 'listens'))
    records = 0
    for path in Path('/koito/archives').rglob('*.zip'):
        with zipfile.ZipFile(regular(path)) as archive:
            check(sum(x.file_size for x in archive.infolist()) < 500 << 20 and archive.testzip() is None)
            for item in archive.namelist():
                if 'listens/' in item and item.endswith('.jsonl'):
                    with archive.open(item) as stream:
                        for line in stream:
                            if line.strip():
                                check(isinstance(json.loads(line), dict))
                                records += 1
    check(records)
    print('Archived listens', records)


def home():
    root = Path('/state/home-assistant')
    for name in ('configuration.yaml', '.storage/http', '.storage/core.config_entries'):
        regular(root / name)
    for name in ('http', 'core.config_entries'):
        check('data' in json.loads((root / '.storage' / name).read_bytes()))
    regular(Path('/state/zigbee2mqtt/configuration.yaml'))
    database(root / 'home-assistant_v2.db', ('states',))
    # OTBR's settings are root-only. The coordinated archive drill validates
    # the dataset and its hashes separately. Never elevate this reader.
    settings = [p for p in Path('/radio/thread').rglob('*') if p.is_file()]
    check(settings and all(regular(p).stat().st_mode & 0o077 == 0 for p in settings))
    print('Protected settings files', len(settings))


def main(suite):
    if suite == 'media':
        media()
    elif suite == 'home':
        home()
    elif suite == 'streaming':
        regular(Path('/jellyfin/config/system.xml'))
        for pattern in ('jellyfin/data/jellyfin.db', 'shoko/**/*.db3', 'anibridge/anibridge.db', 'infinidysk/*.sqlite'):
            catalogs = list(Path('/').glob(pattern))
            check(catalogs)
            for path in catalogs:
                database(path)
    elif suite == 'sroster':
        database(Path('/data/sroster.sqlite3'))
    elif suite == 'grafana':
        database(Path('/data/grafana.db'), ('migration_log',))
    else:
        raise ValueError()


if __name__ == '__main__':
    try:
        main(sys.argv[1])
    except Exception as error:
        print('Offline reader failed', type(error).__name__)
        sys.exit(1)
