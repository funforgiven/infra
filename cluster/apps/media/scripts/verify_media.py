"""Read an isolated Navidrome snapshot without starting any media services."""
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile

from originals import entries, fingerprint


def require(ok):
    if not ok:
        raise ValueError('Invalid media recovery point')


def inspect_audio(root, path, size):
    relative = Path(path)
    require(not relative.is_absolute() and '..' not in relative.parts)
    source = root / relative
    require(source.resolve(strict=True) == source and source.is_file() and source.stat().st_size == size > 0)
    with source.open('rb') as stream:
        header = stream.read(12)
        require(len(header) == 12 and header.strip(b'\0'))
        # FLAC can start with an ID3v2 tag. Opus is wrapped in Ogg.
        if source.suffix.lower() == '.flac':
            require(header.startswith((b'fLaC', b'ID3')))
        if source.suffix.lower() == '.opus':
            require(header.startswith(b'OggS'))
        stream.seek(-1, 2)
        require(len(stream.read(1)) == 1)


def inspect_library(db, library):
    db.execute('PRAGMA trusted_schema=OFF')
    db.execute('PRAGMA query_only=ON')
    require(db.execute('PRAGMA integrity_check').fetchall() == [('ok',)])
    require(db.execute('PRAGMA foreign_key_check').fetchone() is None)
    totals = {}
    for label, sql in {
        'playlists': 'SELECT count(*) FROM playlist JOIN user ON owner_id=user.id',
        'playlist_tracks': 'SELECT count(*) FROM playlist_tracks',
        'listens': 'SELECT count(*) FROM scrobbles JOIN user ON user_id=user.id',
        'played': "SELECT count(*) FROM annotation WHERE item_type='media_file' AND play_count>0",
        'starred': "SELECT count(*) FROM annotation WHERE item_type='media_file' AND starred",
    }.items():
        totals[label] = db.execute(sql).fetchone()[0]
        require(totals[label] > 0)
    require(db.execute("""
        SELECT 1 FROM playlist_tracks t
        LEFT JOIN playlist p ON p.id=t.playlist_id
        LEFT JOIN media_file m ON m.id=t.media_file_id
        WHERE p.id IS NULL OR m.id IS NULL LIMIT 1
    """).fetchone() is None)
    totals['tracks'] = 0
    for path, size in db.execute('SELECT path, size FROM media_file WHERE missing=0'):
        inspect_audio(library, path, size)
        totals['tracks'] += 1
    require(totals['tracks'] > 0)
    return totals


def inspect_media(data, media):
    # Preserve the matching WAL. Rebuild the shared-memory index only on
    # temporary storage, never on the read-only recovered claim.
    with tempfile.TemporaryDirectory() as work:
        for filename in ('navidrome.db', 'navidrome.db-wal'):
            source = data / filename
            if not source.exists() and filename.endswith('-wal'):
                continue
            require(source.is_file() and not source.is_symlink())
            shutil.copyfile(source, Path(work) / filename)
        db = sqlite3.connect(Path(work) / 'navidrome.db')
        try:
            totals = inspect_library(db, media / 'library')
        finally:
            db.close()
    # Navidrome sees only the library subPath. Verify the entire Beets
    # claim was recovered, including uploads outside that subdirectory.
    for label in ('inbox', 'quarantine'):
        folder = media / label
        require(folder.is_dir() and not folder.is_symlink())
        totals[label] = 0
        for path, info in entries(folder):
            if path.is_file() and info.st_size:
                with path.open('rb') as stream:
                    require(stream.read(1))
                totals[label] += 1
    archive = media / 'originals'
    require(not archive.is_symlink())
    totals['original_batches'] = 0
    if archive.exists():
        for batch in archive.iterdir():
            require(fingerprint(batch) == batch.name)
            totals['original_batches'] += 1
    return totals


if __name__ == '__main__':
    try:
        print('Recovered media counts', inspect_media(Path('/data'), Path('/media')))
    except Exception:
        sys.exit('Media recovery failed. Inspect the isolated data without logging file or user details.')
