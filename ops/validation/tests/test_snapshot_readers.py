"""Exercise the offline readers with torn and hostile scratch data."""
from contextlib import closing
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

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
            link = database.with_name('link')
            link.symlink_to(database)
            with self.assertRaises(ValueError):
                offline_catalog.regular(link)
            with self.assertRaises(ValueError):
                history.copy(link, link.with_name('copy'))

    def test_fresh_server_cannot_mask_lost_history(self):
        for kind, metric, result, corrupt in (
                ('loki', b'loki_ingester_wal_recovered_streams_total 5\n',
                 b'{"data":{"result":[{"values":[["1","test"]]}]}}',
                 b'loki_ingester_wal_corruptions_total{type="segment"} 1\n'),
                ('prometheus', b'prometheus_tsdb_wal_corruptions_total 0\n',
                 b'{"data":{"result":[{"value":[1,"1"]}]}}',
                 b'prometheus_tsdb_wal_corruptions_total 1\n')):
            with self.subTest(kind=kind):
                with patch.object(history, 'get', side_effect=[metric, result]):
                    history.verify(kind)
                with patch.object(history, 'get', side_effect=[metric, b'{"data":{"result":[]}}']):
                    with self.assertRaises((IndexError, ValueError)):
                        history.verify(kind)
                with patch.object(history, 'get', side_effect=[metric + corrupt if kind == 'loki' else corrupt, result]):
                    with self.assertRaises(ValueError):
                        history.verify(kind)
