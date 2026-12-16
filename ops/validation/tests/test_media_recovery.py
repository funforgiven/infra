from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'cluster/apps/media/scripts'))
sys.path.insert(0, str(ROOT / 'cluster/infrastructure/velero/schedules/scripts'))
from originals import fingerprint
from verify_media import inspect_media


class MediaRecovery(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.data = self.root / 'data'
        for folder in ('data', 'library', 'inbox', 'quarantine', 'originals/batch'):
            (self.root / folder).mkdir(parents=True)
        self.track = self.root / 'library/song.flac'
        self.track.write_bytes(b'fLaC' + b'0' * 12)
        (self.root / 'quarantine/duplicate').write_bytes(b'duplicate')
        original = self.root / 'originals/batch'
        (original / 'raw').write_bytes(b'original')
        self.batch = original.rename(original.with_name(fingerprint(original)))
        self.db = sqlite3.connect(self.data / 'navidrome.db')
        self.addCleanup(self.db.close)
        self.db.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE media_file(id, path, size, missing);
            CREATE TABLE user(id);
            CREATE TABLE playlist(id, owner_id);
            CREATE TABLE playlist_tracks(playlist_id, media_file_id);
            CREATE TABLE scrobbles(user_id);
            CREATE TABLE annotation(item_type, play_count, starred);
            INSERT INTO media_file VALUES (1,'song.flac',16,0),(2,'unavailable',10,1);
            INSERT INTO user VALUES (7);
            INSERT INTO playlist VALUES (4,7);
            INSERT INTO playlist_tracks VALUES (4,1);
            INSERT INTO scrobbles VALUES (7);
            INSERT INTO annotation VALUES ('media_file',2,1);
        """)

    def test_reads_history_from_wal_and_whole_volume_without_writing(self):
        before = {p: p.read_bytes() for p in self.data.iterdir()}
        stats = inspect_media(self.data, self.root)
        self.assertEqual(stats, dict(playlist_tracks=1, playlists=1, listens=1, played=1, starred=1,
                                     tracks=1, inbox=0, quarantine=1, original_batches=1))
        self.assertEqual(before, {p: p.read_bytes() for p in self.data.iterdir()})
        (self.batch / 'raw').write_bytes(b'modified')
        with self.assertRaises(ValueError):
            inspect_media(self.data, self.root)

    def test_rejects_truncated_track_wrong_container_and_path_escape(self):
        for invalid in (b'fLaC', b'wrong' + b'0' * 11):
            self.track.write_bytes(invalid)
            with self.assertRaises(ValueError):
                inspect_media(self.data, self.root)
        self.db.executescript("UPDATE media_file SET path='../quarantine/duplicate', size=9 WHERE id=1;")
        with self.assertRaises(ValueError):
            inspect_media(self.data, self.root)

    def test_rejects_missing_history_and_orphans(self):
        self.db.executescript("INSERT INTO playlist_tracks VALUES (4,42);")
        with self.assertRaises(ValueError):
            inspect_media(self.data, self.root)
        self.db.executescript("DELETE FROM playlist_tracks WHERE media_file_id=42; DELETE FROM scrobbles;")
        with self.assertRaises(ValueError):
            inspect_media(self.data, self.root)
