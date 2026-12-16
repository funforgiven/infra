"""Exercise the rendered readers with hostile pod fields and incomplete recovery points."""
import copy
import datetime as dt
import json
from pathlib import Path
import re
import sys
import unittest
from unittest.mock import patch

import jsonpatch
import yaml

ROOT = Path(__file__).resolve().parents[3]
SCHEDULES = ROOT / 'cluster/infrastructure/velero/schedules'
sys.path.insert(0, str(SCHEDULES / 'scripts'))
sys.path.insert(0, str(ROOT / 'ops/validation'))
import csi_drill
import qualify
from manifests import key, render


class Qualification(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.objects = {key(o): o for o in render('kustomize', SCHEDULES)}
        config = cls.objects['ConfigMap', 'velero-v2', 'qualification-readers']
        cls.rules = yaml.safe_load(config['data']['resource-modifiers.yaml'])['resourceModifierRules']

    def modify(self, kind, source, name, obj):
        for rule in self.rules:
            match = rule['conditions']
            if (match['groupResource'] != kind or source not in match['namespaces']
                    or not re.fullmatch(match.get('resourceNameRegex', '.*'), name)):
                continue
            operations = []
            for p in rule['patches']:
                op = dict(p)
                op['op'] = op.pop('operation')
                if op.get('value', '').startswith(('{', '[')):
                    op['value'] = json.loads(op['value'])
                operations.append(op)
            obj = jsonpatch.apply_patch(obj, operations)
        return obj

    def test_only_the_pinned_reader_and_unprivileged_helper_survive(self):
        workloads = {**self.objects}
        for app in ('factorio', 'valheim', 'beamng-earth', 'home-automation', 'media'):
            workloads.update({key(o): o for o in render('kustomize', ROOT / 'cluster/apps' / app)})
        for suite in qualify.SUITES.values():
            for source, app, _, volumes in suite:
                canary = app == 'backup-canary'
                pod = app + ('-a123-b123' if canary else '-0')
                template = workloads['Deployment' if canary else 'StatefulSet', source, app]['spec']['template']
                for owner in (True, False):
                    with self.subTest(pod=pod, owner=owner):
                        original = copy.deepcopy(template)
                        meta = original['metadata']
                        if owner:
                            meta['ownerReferences'] = [{'kind': 'StatefulSet', 'uid': 'old'}]
                        meta['annotations'] = {'k8s.v1.cni.cncf.io/networks': 'production'}
                        helper = {'name': 'restore-wait', 'image': 'velero', 'args': ['restore-uid'],
                                  'volumeMounts': [{'name': vol, 'mountPath': '/restores/' + vol} for vol in volumes],
                                  'securityContext': {'privileged': True}}
                        original['spec'].update(nodeName='production', hostNetwork=True, hostPID=True)
                        original['spec'].setdefault('initContainers', []).insert(0, helper)
                        reader = self.modify('pods', source, pod, original)
                        actual = reader['spec']
                        self.assertNotIn('nodeName', actual)
                        self.assertNotIn('helper', reader)
                        self.assertEqual(reader['metadata']['annotations'], {})
                        self.assertEqual(reader['metadata']['ownerReferences'], [])
                        self.assertFalse(any({'secret', 'hostPath', 'projected'}.intersection(v) for v in actual['volumes']))
                        for volume in actual['volumes']:
                            if 'emptyDir' in volume:
                                self.assertEqual(volume['emptyDir']['medium'], 'Memory')
                                self.assertTrue(volume['emptyDir']['sizeLimit'])
                        self.assertRegex(actual['containers'][0]['image'], r'@sha256:[a-f0-9]{64}$')
                        safe = {'runAsNonRoot': True, 'runAsUser': 1000, 'runAsGroup': 1000,
                                'allowPrivilegeEscalation': False, 'readOnlyRootFilesystem': True,
                                'capabilities': {'drop': ['ALL']}}
                        self.assertEqual([dict(helper, securityContext=safe)], actual['initContainers'])
                        self.assertEqual(safe, actual['containers'][0]['securityContext'])
                        reader['status'] = {'phase': 'Succeeded'}
                        self.assertTrue(qualify.verify(reader, volumes))
                        actual['containers'][0]['volumeMounts'][0]['readOnly'] = False
                        with self.assertRaises(RuntimeError):
                            qualify.verify(reader, volumes)

    def test_only_scratch_claims_can_bind(self):
        for source, names in {'home-automation': ['automation-state', 'thread-state', 'automation-backups', 'thread-backups'],
                              'games': ['data-factorio-0', 'data-valheim-0', 'data-beamng-earth-0'],
                              'media': ['navidrome-data', 'media-library'],
                              'backup-qualification': ['backup-canary']}.items():
            for name in names:
                for bound in (False, True):
                    with self.subTest(claim=name, bound=bound):
                        claim = {'metadata': {'name': name, 'annotations': {'selected-node': 'production'}},
                                 'spec': {'storageClassName': 'ceph-block', 'dataSource': {'name': 'production'},
                                          'resources': {'requests': {'storage': '5Gi'}}}}
                        if bound:
                            claim['spec']['volumeName'] = 'production'
                        obj = self.modify('persistentvolumeclaims', source, name, claim)
                        mode, storage = ('ReadWriteMany', 'media-restore') if name == 'media-library' else (
                            'ReadWriteOnce', 'automation-restore')
                        self.assertEqual(obj['spec'], {'storageClassName': storage,
                            'accessModes': [mode], 'resources': {'requests': {'storage': '5Gi'}}})
                        self.assertEqual({}, obj['metadata']['annotations'])
                        self.assertEqual(obj['metadata']['name'].startswith('drill-'), not name.endswith('-state'))

    def test_latest_must_be_fresh_and_complete(self):
        now = dt.datetime.now(dt.UTC)
        stamp = (now - dt.timedelta(hours=1)).isoformat()
        good = {'spec': {'storageLocation': 'default', 'excludedResources': ['secrets'], 'defaultVolumesToFsBackup': True},
                'metadata': {'creationTimestamp': stamp}, 'status': {'phase': 'Completed',
                'startTimestamp': stamp, 'completionTimestamp': stamp, 'hookStatus': {'hooksAttempted': 5},
                'progress': {'totalItems': 3, 'itemsBackedUp': 3}}}
        for change in [{'phase': 'PartiallyFailed'}, {'phase': 'InProgress'}, {'errors': 1}, {'warnings': 1},
                       {'hookStatus': {}}, {'hookStatus': {'hooksAttempted': 4}},
                       {'hookStatus': {'hooksAttempted': 5, 'hooksFailed': 1}},
                       {'startTimestamp': (now - dt.timedelta(days=2)).isoformat()},
                       {'completionTimestamp': (now + dt.timedelta(minutes=1)).isoformat()},
                       {'progress': {'totalItems': 3, 'itemsBackedUp': 2}}]:
            bad = copy.deepcopy(good)
            bad['metadata']['creationTimestamp'] = now.isoformat()
            bad['status'].update(change)
            with patch.object(qualify, 'listed', return_value=[good, bad]), self.assertRaises(RuntimeError):
                qualify.latest_backup(None)
        with patch.object(qualify, 'listed', return_value=[good]):
            self.assertEqual(qualify.latest_backup(None), good)
        for spec in [{'defaultVolumesToFsBackup': False}, {'excludedResources': []}]:
            bad = dict(good, spec={**good['spec'], **spec})
            with patch.object(qualify, 'listed', return_value=[bad]), self.assertRaises(RuntimeError):
                qualify.latest_backup(None)

    def test_restore_completion_requires_clean_status_and_unchanged_spec(self):
        backup = {'metadata': {'name': 'point'}}
        with patch.object(qualify, 'request') as api:
            api.return_value = {'metadata': {'uid': 'new'}}
            _, progress = qualify.start_restore('run', 'media', backup, {'media': 'media-restore'}, ['navidrome'])
            result = copy.deepcopy(api.call_args.args[2])
            result['metadata']['uid'] = 'new'
            result['status'] = {'phase': 'Completed', 'progress': {'totalItems': 3, 'itemsRestored': 3}}
            api.return_value = result
            self.assertEqual(progress()['phase'], 'Completed')
            for field, change in [('metadata', {'uid': 'another'}), ('spec', {'resourceModifier': {}}),
                                  ('status', {'warnings': 1}), ('status', {'phase': 'PartiallyFailed'}),
                                  ('status', {'progress': {'itemsRestored': 2, 'totalItems': 3}})]:
                api.return_value = copy.deepcopy(result)
                api.return_value[field].update(change)
                with self.assertRaises(RuntimeError):
                    progress()

    def test_csi_readers_and_permissions_are_scratch_only(self):
        expected = {'drill-' + label for _, label, _ in csi_drill.SUITES.values()}
        bindings = {ns for (kind, ns, name), obj in self.objects.items()
                    if kind == 'RoleBinding' and obj['roleRef']['name'] == 'csi-restore-reader'}
        self.assertEqual(bindings, expected)
        self.assertEqual({r for rule in self.objects['ClusterRole', '', 'csi-restore-reader']['rules']
                          for r in rule['resources']}, {'pods', 'persistentvolumeclaims', 'podtemplates'})
        self.assertEqual([rule['verbs'] for rule in self.objects['ClusterRole', '', 'csi-restore-reader']['rules']
                          if 'podtemplates' in rule['resources']], [['get']])
        for source, (schedule, label, readers) in csi_drill.SUITES.items():
            target = 'drill-' + label
            self.assertIn(source, self.objects['Schedule', 'velero-v2', schedule]['spec']['template']['includedNamespaces'])
            config = self.objects['ConfigMap', target, 'csi-checks']['data']
            for reader in readers:
                spec = self.objects['PodTemplate', target, 'read-' + reader]['template']['spec']
                process, = spec['containers']
                volumes = {v['name']: v for v in spec['volumes']}
                self.assertIn(Path(process['command'][-2]).name, config)
                self.assertRegex(process['image'], r'@sha256:[a-f0-9]{64}$')
                if reader in ('loki', 'prometheus', 'alertmanager'):
                    self.assertRegex(volumes['tools']['image']['reference'], r'@sha256:[a-f0-9]{64}$')
                self.assertEqual(reader, process['command'][-1])
                self.assertEqual(set(volumes), {m['name'] for m in process['volumeMounts']})
                for mount in process['volumeMounts']:
                    volume = volumes[mount['name']]
                    if 'emptyDir' in volume:
                        self.assertEqual(volume['emptyDir']['medium'], 'Memory')
                        self.assertTrue(volume['emptyDir']['sizeLimit'])
                        self.assertEqual(process['resources']['limits']['memory'],
                                         process['resources']['requests']['memory'])
                    else:
                        self.assertTrue(mount['readOnly'])
                    if 'persistentVolumeClaim' in volume:
                        self.assertTrue(volume['persistentVolumeClaim']['readOnly'])
                self.assertFalse(spec['automountServiceAccountToken'])
                self.assertTrue(process['securityContext']['readOnlyRootFilesystem'])

    def test_csi_rejects_partial_wrong_owner_and_mixed_recovery_points(self):
        restore = {'metadata': {'uid': 'new', 'name': 'test'}}
        good = {'metadata': {'labels': {'velero.io/restore-uid': 'new'}, 'ownerReferences': [{'uid': 'new'}]},
                'spec': {'targetVolume': {'pvc': 'data', 'namespace': 'drill-home'}, 'sourceNamespace': 'home-automation',
                         'snapshotID': 'copy', 'snapshotSize': 42, 'backupStorageLocation': 'default'},
                'status': {'phase': 'Completed', 'progress': {'totalBytes': 42, 'bytesDone': 42}}}
        saved = {'data': ('source-id', 'copy', 42)}

        def check(rows):
            with patch.object(csi_drill, 'transfers', return_value=rows):
                csi_drill.verify_downloads(restore, 'home-automation', 'drill-home', saved)

        check([good])
        for rows in ([], [good, good]):
            with self.assertRaises(RuntimeError):
                check(rows)
        for part, change in [('spec', {'sourceNamespace': 'other'}), ('spec', {'snapshotID': 'earlier'}),
                             ('spec', {'targetVolume': {'pvc': 'data', 'namespace': 'home-automation'}}),
                             ('status', {'progress': {'totalBytes': 42, 'bytesDone': 41}}),
                             ('metadata', {'ownerReferences': [{'uid': 'foreign'}]}),
                             ('status', {'phase': 'Failed'})]:
            row = copy.deepcopy(good)
            row[part].update(change)
            with self.assertRaises(RuntimeError):
                check([row])

    def test_only_accounted_symlink_bytes_pass(self):
        terminated = {'exitCode': 0, 'message': 'files=400 link=35'}
        reader = {'status': {'containerStatuses': [{'state': {'terminated': terminated}}]}}
        progress = {'totalBytes': 400, 'bytesDone': 400}
        for total in (400, 435):
            qualify.check_bytes('drill-valheim', total, progress, reader)
        for claim, total, proof in [('drill-valheim', 434, 'files=400 link=35'),
                                    ('drill-valheim', 436, 'files=400 link=35'),
                                    ('drill-valheim', 435, 'files=399 link=35'),
                                    ('drill-valheim', 435, 'files=400 link=34'),
                                    ('drill-valheim', 400, ''),
                                    ('drill-factorio', 435, 'files=400 link=35')]:
            terminated['message'] = proof
            with self.assertRaises(RuntimeError):
                qualify.check_bytes(claim, total, progress, reader)
        with self.assertRaises(RuntimeError):
            qualify.check_bytes('drill-canary', 400, dict(progress, totalBytes=401), reader)

    def test_foreign_objects_are_never_recycled(self):
        restore = {'metadata': {'name': 'ours'}, 'spec': {'backupName': 'point'}}
        metadata = {'uid': 'expected', 'labels': {'velero.io/restore-name': 'ours', 'velero.io/backup-name': 'point'}}
        self.assertEqual(qualify.owned({'metadata': metadata}, restore), 'expected')
        for changed in [{'ownerReferences': [{'uid': 'foreign'}]}, {'labels': dict(metadata['labels'], **{'velero.io/restore-name': 'other'})}]:
            with self.assertRaises(RuntimeError):
                qualify.owned({'metadata': dict(metadata, **changed)}, restore)
