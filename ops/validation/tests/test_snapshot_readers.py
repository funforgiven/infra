"""Exercise the offline readers with torn and hostile scratch data."""
from contextlib import closing
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'cluster/infrastructure/velero/schedules/scripts'))
import history
import offline_catalog


class Readers(unittest.TestCase):
    def test_wal_only_table_and_read_only_source(self):
        with tempfile.TemporaryDirectory() as temp:
            database = Path(temp) / 'data'
            with closing(sqlite3.connect(database)) as db:
                db.execute('PRAGMA journal_mode=wal')
                db.execute('PRAGMA wal_autocheckpoint=0')
                db.execute('CREATE TABLE items (id INTEGER)')
                db.execute('INSERT INTO items VALUES (1)')
                db.commit()
                files = [database, Path(str(database) + '-wal')]
                before = [p.read_bytes() for p in files]
                offline_catalog.database(database, ('items',))
                self.assertEqual([p.read_bytes() for p in files], before)
                broken = Path(temp) / 'torn'
                broken.write_bytes(before[0])
                with self.assertRaises((ValueError, sqlite3.Error)):
                    offline_catalog.database(broken, ('items',))

    def test_bad_foreign_keys_and_links(self):
        with tempfile.TemporaryDirectory() as temp:
            database = Path(temp) / 'data'
            with closing(sqlite3.connect(database)) as db:
                db.executescript('CREATE TABLE parent(id INTEGER PRIMARY KEY);'
                                 'CREATE TABLE child(id INTEGER REFERENCES parent(id));'
                                 'INSERT INTO child VALUES (123);')
            with self.assertRaises(ValueError):
                offline_catalog.database(database)
            with closing(sqlite3.connect(database)) as db:
                db.executescript('DELETE FROM child;')
            offline_catalog.database(database)
            Path(str(database) + '-wal').symlink_to(database.with_name('missing'))
            with self.assertRaises(ValueError):
                offline_catalog.database(database)
            link = database.with_name('link')
            link.symlink_to(database)
            with self.assertRaises(ValueError):
                offline_catalog.regular(link)
            with self.assertRaises(ValueError):
                history.copy(link, link.with_name('copy'))

    def test_replay_only_copies_mutable_data_and_rejects_links(self):
        with tempfile.TemporaryDirectory() as root:
            src, dst = Path(root) / 'source', Path(root) / 'db'
            sealed = '01BX5ZZKBKACTAV9WEVGEMMVRZ'
            for directory in (sealed, 'wal'):
                (src / directory).mkdir(parents=True)
                (src / directory / 'file').write_bytes(b'data')
            history.copy(src, dst, blocks=True)
            self.assertTrue((dst / sealed / 'file').is_symlink())
            (dst / 'wal/file').write_bytes(b'replay')
            self.assertEqual((src / 'wal/file').read_bytes(), b'data')
            (src / sealed / 'link').symlink_to(src / 'wal/file')
            with self.assertRaises(ValueError):
                history.copy(src, Path(root) / 'other', blocks=True)

    def test_append_check_never_changes_source_or_accepts_persistent_damage(self):
        with tempfile.TemporaryDirectory() as root:
            source = Path(root)
            segment = source / 'wal/00000001'
            segment.parent.mkdir()
            segment.write_bytes(b'original')
            # Supply only the CLI exit statuses. The reader must not depend on its output.
            with patch.object(history, 'executable', return_value='promtool'):
                for before, after in ((1, 0), (0, 0), (1, 1), (-9, 0)):
                    with self.subTest(before=before, after=after), patch.object(
                            history.subprocess, 'run', side_effect=[Mock(returncode=before), Mock(returncode=after)]):
                        if (before, after) == (1, 0):
                            history.check_append(source)
                        else:
                            with self.assertRaises(ValueError):
                                history.check_append(source)
                        self.assertEqual(segment.read_bytes(), b'original')

    def test_fresh_server_cannot_mask_lost_history(self):
        loki = b'loki_ingester_wal_recovered_streams_total 5\n'
        logs = b'{"data":{"result":[{"values":[["1","test"]]}]}}'
        empty = b'{"data":{"result":[]}}'
        point = b'{"data":{"result":[{"value":[1,"1"]}]}}'
        metrics = b'prometheus_tsdb_wal_corruptions_total 0\nprometheus_tsdb_mmap_chunk_corruptions_total 0\n'
        with patch.object(history, 'get', side_effect=[metrics.replace(b' 0', b' 1', 1), point, point]):
            self.assertTrue(history.verify('prometheus', '1', first=True))
        for kind, data in [('loki', [loki, logs]), ('prometheus', [metrics, point, point])]:
            with patch.object(history, 'get', side_effect=data):
                history.verify(kind, '1')
        for kind, data in [
                ('loki', [loki, empty]),
                ('loki', [loki + b'loki_ingester_wal_corruptions_total{type="segment"} 1\n', logs]),
                ('prometheus', [metrics, empty, point]),
                ('prometheus', [metrics, point, empty]),
                ('prometheus', [metrics, point, point.replace(b'"1"', b'"120"')]),
                ('prometheus', [metrics.replace(b' 0', b' 1', 1), point, point]),
                ('prometheus', [metrics.splitlines(keepends=True)[1], point, point]),
                ('prometheus', [metrics.splitlines(keepends=True)[0], point, point]),
                ('prometheus', [metrics.replace(b'chunk_corruptions_total 0', b'chunk_corruptions_total 1'), point, point])]:
            with self.subTest(kind=kind, data=data), patch.object(history, 'get', side_effect=data):
                with self.assertRaises((IndexError, ValueError)):
                    history.verify(kind, '1')
