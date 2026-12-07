#!/usr/bin/env python3
"""Stage the GCP mail B2 writer and select its old or new pair in repository SOPS."""

import argparse
import fcntl
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile

from reconcile_services_backblaze import BackblazeClient, BackupContract, MasterCredentialFiles, _key_matches
from reconcile_support import ReconcileError
from runtime_contract import ContractError, repository_root
from sops_credentials import SopsCredentialError, SopsCredentialStore


def read_pair(store, spec):
    values = [store.read(spec.secret_file, field) for field in (spec.id_credential, spec.key_credential)]
    if not all(isinstance(value, str) and value for value in values):
        raise ReconcileError("Mail writer ID or key is absent from SOPS")
    return values


def verify_pair(pair, scope, spec):
    client = BackblazeClient(*pair)
    allowed = client.allowed
    if (client.account_id != scope['account']
            or allowed.get('buckets') != [{'id': scope['bucketId'], 'name': scope['bucket']}]
            or allowed.get('namePrefix') != spec.prefix
            or set(allowed.get('capabilities', ())) != set(spec.capabilities)):
        raise ReconcileError("B2 did not confirm the exact account, bucket, mail prefix and writer capabilities")


def issue(issuer, scope, spec, old_pair, record_intent):
    named = [item for item in issuer.keys() if item.get('keyName') == spec.name]
    if (len(named) != 1 or named[0].get('applicationKeyId') != old_pair[0]
            or not _key_matches(named[0], scope['bucketId'], spec)):
        raise ReconcileError("The issuer inventory and SOPS must identify exactly one matching mail writer. "
                             "If a previous create was interrupted, reconcile the extra key before retrying.")
    verify_pair(old_pair, scope, spec)
    record_intent()
    candidate = list(issuer.create_key(scope['bucketId'], spec))
    if not all(isinstance(value, str) and value for value in candidate) or candidate[0] == old_pair[0]:
        raise ReconcileError("B2 did not return a distinct mail writer")
    return candidate


def sealed_checkpoint(path, recipient_file, identity_file, document=None):
    if document is not None:
        encrypted = subprocess.run(['age', '-R', str(recipient_file)], input=json.dumps(document).encode(),
                                   stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True).stdout
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
            out.write(encrypted)
            out.flush()
            os.fsync(out.fileno())
        os.replace(out.name, path)
        directory = os.open(path.parent, os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    result = subprocess.run(['age', '-d', '-i', str(identity_file), str(path)], stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, check=True)
    return json.loads(result.stdout)


def select_pair(root, spec, current, desired):
    if current == desired:
        return
    target = root / spec.secret_file
    before = target.read_bytes()
    # sops set edits individual fields. Make both changes and verify them before publishing either.
    with tempfile.TemporaryDirectory(dir=target.parent) as directory:
        parent = Path(directory)
        pending = parent / target.name
        pending.write_bytes(before)
        store = SopsCredentialStore(parent)
        if [store.read(Path(target.name), field) for field in (spec.id_credential, spec.key_credential)] != current:
            raise ReconcileError('Mail writer changed during selection')
        store.write(Path(target.name), dict(zip((spec.id_credential, spec.key_credential), desired, strict=True)))
        if target.read_bytes() != before:
            raise ReconcileError('The shared SOPS document changed during selection; retry with the current copy')
        os.chmod(pending, stat.S_IMODE(target.stat().st_mode))
        os.replace(pending, target)


def run(args):
    root = repository_root(args.repository_root)
    contract = BackupContract.load(root)
    spec, = [item for item in contract.keys if item.id_credential == 'MAIL_AWS_BACKUP_B2_APPLICATION_KEY_ID']
    recipient_file = root / 'secrets/keys/recovery-age.pub'
    public = subprocess.run(['age-keygen', '-y', str(args.identity)], check=True, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL).stdout.strip()
    if not public.startswith(b'age1pq1') or public != recipient_file.read_bytes().strip():
        raise ReconcileError('Recovery identity does not match the repository hybrid recipient')
    state = args.stage_directory
    if state.resolve().is_relative_to(root.resolve()):
        raise ReconcileError('Use a private stage directory outside the repository')
    state.mkdir(mode=0o700, exist_ok=True)
    descriptor = os.open(state, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(descriptor)
        if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
            raise ReconcileError('Stage directory must be owner-only mode 0700')
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        current = read_pair(SopsCredentialStore(root), spec)
        path = state / 'mail-writer.json.age'
        if path.is_symlink():
            raise ReconcileError('Stage file must not be a symlink')
        if not path.exists():
            if args.action != 'stage':
                raise ReconcileError('Stage the mail writer first')
            files = MasterCredentialFiles(args.bootstrap_directory, contract.master_id_file, contract.master_key_file)
            issuer = BackblazeClient(*files.read())
            bucket = issuer.bucket(contract.bucket_name)
            if bucket.get('bucketName') != contract.bucket_name or bucket.get('accountId') != issuer.account_id:
                raise ReconcileError('Issuer did not find the expected bucket in its own account')
            scope = {'account': issuer.account_id, 'bucketId': bucket['bucketId'], 'bucket': contract.bucket_name,
                     'prefix': spec.prefix, 'writer': spec.name}
            checkpoint = {'scope': scope, 'previous': current, 'candidate': None}

            def record_intent():
                if sealed_checkpoint(path, recipient_file, args.identity, checkpoint) != checkpoint:
                    raise ReconcileError('Cannot verify encrypted issuance intent')

            checkpoint['candidate'] = issue(issuer, scope, spec, current, record_intent)
            if sealed_checkpoint(path, recipient_file, args.identity, checkpoint) != checkpoint:
                raise ReconcileError('Could not verify recovery-encrypted checkpoint')
        checkpoint = sealed_checkpoint(path, recipient_file, args.identity)
        scope = checkpoint['scope']
        if (scope['bucket'], scope['prefix'], scope['writer']) != (contract.bucket_name, spec.prefix, spec.name):
            raise ReconcileError('Checkpoint scope does not match repository mail contract')
        candidate, previous = checkpoint['candidate'], checkpoint['previous']
        if candidate is None:
            raise ReconcileError('Issuance was interrupted before the candidate was saved. '
                                 'Inspect the canonical B2 key inventory before starting another rotation.')
        if candidate[0] == previous[0] or current not in (candidate, previous):
            raise ReconcileError('Checkpoint does not match the current mail writer in SOPS')
        desired = previous if args.action == 'rollback' else candidate
        verify_pair(desired, scope, spec)
        if args.action != 'stage':
            select_pair(root, spec, current, desired)
    finally:
        os.close(descriptor)
    print({'stage': 'Candidate verified and retained in the recovery-encrypted checkpoint.',
           'select': 'Candidate selected in repository SOPS.',
           'rollback': 'Previous writer selected in repository SOPS.'}[args.action])


def main():
    intake = Path.home() / '.local/state/infra-rotation-intake/backblaze'
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('stage', 'select', 'rollback'))
    parser.add_argument('--repository-root', type=Path)
    parser.add_argument('--bootstrap-directory', type=Path, default=intake)
    parser.add_argument('--stage-directory', type=Path, default=intake / 'mail-gcp')
    parser.add_argument('--identity', type=Path, default=Path.home() / '.config/sops/age/recovery-pq.txt')
    args = parser.parse_args()
    try:
        run(args)
    except (ReconcileError, ContractError, SopsCredentialError) as error:
        print(f'error: {error}', file=sys.stderr)
        return 1
    except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError):
        print('error: could not verify credentials, encrypted checkpoint or local files', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
