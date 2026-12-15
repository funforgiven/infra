"""Original files must be recoverable independently from an interrupted import."""
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'cluster/apps/media/scripts'))
import originals


class OriginalUploads(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.inbox = self.root / 'inbox'
        self.album = self.inbox / 'an album'
        self.album.mkdir(parents=True)
        self.song = self.album / 'track.flac'
        self.song.write_bytes(b'original upload')
        self.pending = self.root / '.beets-pending'
        self.work = self.pending / 'inbox'
        self.archive = self.root / 'originals'
        self.key = originals.fingerprint(self.inbox)

    def quiet(self):
        for path in self.inbox.rglob('*'):
            os.utime(path, (1, 1))

    def test_idempotent_upload_and_retry_after_partial_retag(self):
        self.assertFalse(originals.prepare(self.root))
        for attempt in range(2):
            self.quiet()
            self.assertTrue(originals.prepare(self.root))
            working = self.work / self.song.relative_to(self.inbox)
            working.write_bytes(b'new tags')
            new = self.inbox / 'later'
            new.touch()
            self.assertTrue(originals.prepare(self.root))
            self.assertTrue(new.exists())
            self.assertEqual(working.read_bytes(), b'new tags')
            self.assertEqual(list(self.archive.iterdir()), [self.archive / self.key])
            self.assertEqual(originals.fingerprint(self.archive / self.key), self.key)
            shutil.rmtree(self.pending)
            new.unlink()
            shutil.copytree(self.archive / self.key, self.inbox, dirs_exist_ok=True)

    def test_incomplete_copy_never_publishes(self):
        self.quiet()

        def incomplete(source, destination, **kwargs):
            destination.mkdir()
            (destination / 'an album').mkdir()
            (destination / 'an album/track.flac').write_bytes(b'truncated')

        with patch.object(shutil, 'copytree', incomplete), self.assertRaises(ValueError):
            originals.prepare(self.root)
        self.assertFalse(self.archive.exists())
        self.assertFalse((self.pending / 'ready').exists())
        self.assertTrue(originals.prepare(self.root))
        self.assertEqual(originals.fingerprint(self.archive / self.key), self.key)
        (self.archive / self.key / 'an album/track.flac').write_bytes(b'wrong')
        with self.assertRaises(ValueError):
            originals.prepare(self.root)

    def test_stalled_atomic_upload_and_links_are_never_imported(self):
        partial = self.album / '.sftpgo-upload.pending'
        partial.touch()
        self.quiet()
        self.assertFalse(originals.prepare(self.root))
        partial.unlink()
        link = self.album / 'link'
        for make_link in (link.symlink_to, link.hardlink_to):
            make_link(self.song)
            self.quiet()
            with self.assertRaises(ValueError):
                originals.prepare(self.root)
            link.unlink()
        self.assertTrue(self.song.exists())
        self.assertFalse(self.pending.exists())
