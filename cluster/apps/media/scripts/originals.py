"""Seal a quiet upload batch before Beets moves or retags any of it."""
import hashlib
import os
from pathlib import Path
import shutil
import stat
import sys
import time


def entries(root):
    for entry in sorted(root.iterdir()):
        info = entry.lstat()
        directory = stat.S_ISDIR(info.st_mode)
        if not directory and not (stat.S_ISREG(info.st_mode) and info.st_nlink == 1):
            raise ValueError('Only plain files and directories can be imported')
        yield entry, info
        if directory:
            yield from entries(entry)


def fingerprint(root):
    # Include the original album hierarchy, independent of timestamps.
    if root.is_symlink() or not root.is_dir():
        raise ValueError('Expected a plain directory')
    digest = hashlib.sha256()
    for path, info in entries(root):
        if not stat.S_ISREG(info.st_mode):
            continue
        if path.name.startswith('.sftpgo-upload'):
            raise ValueError('Unexpected file in batch')
        digest.update(os.fsencode(path.relative_to(root)) + b'\0')
        with path.open('rb') as stream:
            digest.update(hashlib.file_digest(stream, 'sha256').digest())
    return digest.hexdigest()


def upload_bytes(root):
    return sum(info.st_size for _, info in entries(root) if stat.S_ISREG(info.st_mode))


def prepare(media, limit):
    inbox = media / 'inbox'
    staging = media / '.beets-pending'
    work = staging / 'inbox'
    ready = staging / 'ready'
    originals = media / 'originals'
    if any(p.is_symlink() for p in (inbox, staging, work, originals, ready, staging / 'copy', staging / 'next')):
        raise ValueError('Unexpected link in staging paths')
    if ready.exists():
        # A failed import can leave only part of the working set. Never
        # replace its originals or archive the partially retagged files.
        key = ready.read_text()
        if len(key) != 64 or any(c not in '0123456789abcdef' for c in key):
            raise ValueError('Invalid original batch')
        if fingerprint(originals / key) != key:
            raise ValueError('Originals do not match the batch')
        work.mkdir(exist_ok=True)
        return True

    if not work.exists() or not any(work.iterdir()):
        # The SFTPGo mount itself must stay in place. Claim only the
        # observed entries. Later uploads stay in the next batch.
        batch = list(inbox.iterdir())
        if not batch:
            return False
        cutoff = time.time() - 120
        if any(p.name.startswith('.sftpgo-upload') or info.st_mtime > cutoff for p, info in entries(inbox)):
            return False
        work.mkdir(parents=True, exist_ok=True)
        for entry in batch:
            entry.rename(work / entry.name)

    key = fingerprint(work)
    destination = originals / key
    if not destination.exists():
        # The Forbid CronJob is the only publisher. Never evict a previous
        # original to admit new music. Leave the pending input untouched.
        used = upload_bytes(originals) if originals.exists() else 0
        if used + upload_bytes(work) > limit:
            raise OverflowError('Originals budget reached')
        # A killed copy resumes outside the published originals tree.
        partial = staging / 'copy'
        shutil.copytree(work, partial, symlinks=True, dirs_exist_ok=True)
        if fingerprint(partial) != key or fingerprint(work) != key:
            raise ValueError('Copy verification failed')
        originals.mkdir(exist_ok=True)
        partial.rename(destination)
    elif fingerprint(destination) != key:
        raise ValueError('Conflicting original batch')
    stamp = staging / 'next'
    stamp.write_text(key)
    stamp.replace(ready)
    return True


if __name__ == '__main__':
    try:
        limit = int(os.environ['ORIGINALS_LIMIT_GIB']) * 1024**3
        print('ready' if prepare(Path(sys.argv[1]), limit) else 'waiting')
    except OverflowError:
        sys.exit('Originals budget reached. Review the pending upload and backup before increasing the limit.')
    except Exception:
        sys.exit('Upload preservation failed. Check the pending batch and available storage.')
