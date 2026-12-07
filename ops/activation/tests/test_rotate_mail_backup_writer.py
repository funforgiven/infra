import argparse
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from reconcile_services_backblaze import KeySpec, REQUIRED_CAPABILITIES
from reconcile_support import ReconcileError
import rotate_mail_backup_writer as rotation
from sops_credentials import SopsCredentialStore


class MailBackupRotationTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.root = base / 'repo'
        (self.root / 'secrets').mkdir(parents=True)
        self.args = argparse.Namespace(action='stage', repository_root=self.root,
                                       stage_directory=base/'stage', bootstrap_directory=base/'issuer',
                                       identity=base/'test-key.txt')
        subprocess.run(['age-keygen', '-pq', '-o', str(self.args.identity)], check=True, stderr=subprocess.DEVNULL)
        recipient = subprocess.check_output(['age-keygen', '-y', str(self.args.identity)])
        (self.root / 'secrets/keys').mkdir(parents=True)
        (self.root/'secrets/keys/recovery-age.pub').write_bytes(recipient)
        self.enterContext(patch.dict(os.environ, SOPS_AGE_KEY_FILE=str(self.args.identity)))
        self.spec = KeySpec('mail-writer', 'services/hosts/mail-aws/', tuple(REQUIRED_CAPABILITIES),
                            Path('secrets/backup.sops.yaml'), 'MAIL_AWS_BACKUP_B2_APPLICATION_KEY_ID', 'mail-key')
        self.old = ['previous-id', 'private-previous-value']
        self.new = ['candidate-id', 'private-candidate-value']
        self.document = self.root/self.spec.secret_file
        data = {self.spec.id_credential: self.old[0], self.spec.key_credential: self.old[1], 'OTHER': 'keep-me'}
        self.document.write_bytes(subprocess.check_output(
            ['sops', 'encrypt', '--age', recipient.decode().strip(), '--input-type', 'json', '--output-type', 'yaml', '/dev/stdin'],
            input=json.dumps({'stringData': data}).encode()))
        self.contract = SimpleNamespace(keys=[self.spec], bucket_name='bucket', master_id_file='id', master_key_file='key')
        self.enterContext(patch.object(rotation.BackupContract, 'load', return_value=self.contract))
        self.issuer = Mock(account_id='account')
        self.issuer.bucket.return_value = {'bucketName':'bucket', 'accountId':'account', 'bucketId':'bucket-id'}
        self.issuer.keys.return_value = [{'keyName':self.spec.name, 'applicationKeyId':self.old[0],
                                          'namePrefix':self.spec.prefix, 'bucketIds':['bucket-id'],
                                          'capabilities':list(REQUIRED_CAPABILITIES)}]
        self.issuer.create_key.return_value = self.new
        self.writer = Mock(account_id='account', allowed={'buckets':[{'id':'bucket-id', 'name':'bucket'}],
                           'namePrefix':self.spec.prefix, 'capabilities':list(REQUIRED_CAPABILITIES)})
        self.args.bootstrap_directory.mkdir(mode=0o700)
        for field in ('id','key'):
            path = self.args.bootstrap_directory/field
            path.write_text('issuer-'+field)
            path.chmod(0o600)
        def authorize(identity, key):
            if (identity,key)==('issuer-id','issuer-key'):
                return self.issuer
            self.assertIn([identity,key], [self.old, self.new])
            return self.writer
        self.enterContext(patch.object(rotation, 'BackblazeClient', side_effect=authorize))

    def run_action(self, action):
        self.args.action = action
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rotation.run(self.args)
        for secret in (self.old[1], self.new[1], 'issuer-key'):
            self.assertNotIn(secret, out.getvalue())

    def test_stage_resume_select_and_rollback(self):
        before = self.document.read_bytes()
        self.run_action('stage')
        self.run_action('stage')
        self.issuer.create_key.assert_called_once_with('bucket-id', self.spec)
        self.assertEqual(self.document.read_bytes(), before)
        ciphertext = (self.args.stage_directory/'mail-writer.json.age').read_bytes()
        self.assertTrue(ciphertext.startswith(b'age-encryption.org/v1'))
        self.assertNotIn(self.new[1].encode(), ciphertext)
        self.run_action('select')
        self.run_action('select')
        self.assertEqual(rotation.read_pair(SopsCredentialStore(self.root), self.spec), self.new)
        self.run_action('rollback')
        self.run_action('rollback')
        store = SopsCredentialStore(self.root)
        self.assertEqual(rotation.read_pair(store, self.spec), self.old)
        self.assertEqual(store.read(self.spec.secret_file, 'OTHER'), 'keep-me')
        self.issuer.delete_key.assert_not_called()
        self.issuer.update_bucket_policy.assert_not_called()

    def test_refuses_different_stored_id_or_extra_capability(self):
        self.issuer.keys.return_value[0]['applicationKeyId'] = 'unrelated'
        with self.assertRaises(ReconcileError): self.run_action('stage')
        self.issuer.keys.return_value[0]['applicationKeyId'] = self.old[0]
        self.writer.allowed['capabilities'].append('shareFiles')
        with self.assertRaises(ReconcileError): self.run_action('stage')
        self.issuer.create_key.assert_not_called()

    def test_interrupted_issuance_will_not_retry_blindly(self):
        self.issuer.create_key.side_effect = ReconcileError('timeout')
        with self.assertRaises(ReconcileError): self.run_action('stage')
        with self.assertRaisesRegex(ReconcileError, 'interrupted'): self.run_action('stage')
        self.issuer.create_key.assert_called_once()
        self.issuer.delete_key.assert_not_called()
