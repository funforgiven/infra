#!/usr/bin/env python3
"""Qualify CSI data movement. Never restore a workload or access production volumes."""
import os

from qualify import VELERO, latest_backup, listed, owned, path, release, request, require, wait_for

PYTHON = 'docker.io/python:3.14.6-alpine3.23@sha256:b165067c5afc37fa5608a3c05609cc3d51aafd808a30fbfd822ee594fef55ad4'
AUDIO = 'docker.io/library/postgres:15.19-alpine@sha256:a2c20749c564b4eb73a77bfda626f8a3cde1bbfae020fb97c616a00cdc1a2181'
HARBOR = 'docker.io/goharbor/harbor-db@sha256:2d53a7f581b9fce06971d2ba10d84a3a76bd92e7f60bb5323a96064963cf236d'
TOOLS = {
    'prometheus': 'quay.io/prometheus/prometheus@sha256:64f71bb84e03c855948418b0fc5dea53e9543d8e3fc9931598f583805507f05e',
    'loki': 'docker.io/grafana/loki@sha256:87f0a067673756a3cede1bcbf0c74875f7df9b09fddb53e399d0c576f756cfcc',
    'alertmanager': 'quay.io/prometheus/alertmanager@sha256:9e082985f56f4c8c9f724e18f2288c6708f472e56a5286b8863d080434ea065d',
}
# One namespace at a time. Each row is a separate reader so large copies
# never share scratch space or compete with one another for memory.
SUITES = {
    'media': ('volume-snapshots', 'media', [
        ('media', 1000, '768Mi', '384Mi', {'beets-data': '/beets', 'koito-data': '/koito'}),
        ('audio', 70, '2Gi', '1Gi', {'audiomuse-postgres-dumps': '/dumps'}),
    ]),
    'home-automation': ('volume-snapshots', 'home', [
        ('home', 1000, '2Gi', '1Gi', {'automation-state': '/state', 'thread-state': '/radio'}),
    ]),
    'sroster': ('volume-snapshots', 'sroster', [
        ('sroster', 65532, '5Gi', '4Gi', {'sroster-data': '/data'}),
    ]),
    'harbor': ('harbor-state', 'harbor', [
        ('harbor', 999, '3Gi', '2Gi', {'harbor-database': '/db', 'harbor-registry': '/registry'}),
    ]),
    'services-observability': ('observability-history', 'history', [
        ('grafana', 472, '1Gi', '512Mi', {'kube-prometheus-stack-grafana': '/data'}),
        ('alertmanager', 1000, '1Gi', '512Mi', {
            'alertmanager-kube-prometheus-stack-alertmanager-db-alertmanager-kube-prometheus-stack-alertmanager-0': '/source'}),
        ('loki', 10001, '6Gi', '3Gi', {'storage-loki-0': '/source'}),
        ('prometheus', 1000, '8Gi', '4Gi', {
            'prometheus-kube-prometheus-stack-prometheus-db-prometheus-kube-prometheus-stack-prometheus-0': '/source'}),
    ]),
}


def pod(ns, run, kind, user, memory, disk, claims):
    image = {'audio': AUDIO, 'harbor': HARBOR}.get(kind, PYTHON)
    volumes, mounts = [], []

    def mount(location, read_only=True, **volume):
        key = 'vol-' + str(len(volumes))
        volumes.append(dict(volume, name=key))
        mounts.append({'name': key, 'mountPath': location, 'readOnly': read_only})

    for claim, location in claims.items():
        mount(location, persistentVolumeClaim={'claimName': claim, 'readOnly': True})
    if kind == 'consumer':
        command = ['sleep', '3600']
    else:
        mount('/checks', configMap={'name': 'csi-checks'})
        # Disk-backed emptyDir shares the control-plane filesystem with etcd.
        mount('/tmp', False, emptyDir={'medium': 'Memory', 'sizeLimit': disk})
        if kind in TOOLS:
            mount('/tools', image={'reference': TOOLS[kind], 'pullPolicy': 'IfNotPresent'})
        command = (['python', '-I', '/checks/' + ('history.py' if kind in TOOLS else 'offline_catalog.py'), kind]
                   if image == PYTHON else ['sh', '/checks/verify-db.sh', kind])
    limits = {'cpu': '1', 'memory': memory, 'ephemeral-storage': '64Mi'}
    return {
        'apiVersion': 'v1', 'kind': 'Pod',
        'metadata': {'name': 'read-' + kind, 'namespace': ns, 'labels': {'backup.homelab.internal/run': run}},
        'spec': {
            'automountServiceAccountToken': False, 'enableServiceLinks': False, 'restartPolicy': 'Never',
            'activeDeadlineSeconds': 3600, 'terminationGracePeriodSeconds': 10,
            'securityContext': {'runAsNonRoot': True, 'seccompProfile': {'type': 'RuntimeDefault'}},
            'volumes': volumes, 'containers': [{
                'name': 'verify', 'image': image, 'command': command, 'volumeMounts': mounts,
                'securityContext': {'runAsUser': user, 'runAsGroup': user, 'allowPrivilegeEscalation': False,
                                    'readOnlyRootFilesystem': True, 'capabilities': {'drop': ['ALL']}},
                'resources': {'limits': limits, 'requests': dict(limits, cpu='100m')},
            }],
        },
    }


def transfers(resource, selector):
    root = VELERO.replace('/v1/', '/v2alpha1/')
    return listed(resource, selector, root)


def snapshots(source, readers, backup):
    uploads = transfers('datauploads', 'velero.io/backup-name=' + backup['metadata']['name'])
    expected = {claim for *_, mounts in readers for claim in mounts}
    result = {}
    require(len(uploads) == backup['status']['backupItemOperationsCompleted']
            and source in backup['spec']['includedNamespaces'], 'Missing source or data upload')
    for row in uploads:
        spec, status, labels = row['spec'], row['status'], row['metadata']['labels']
        if spec['sourceNamespace'] != source:
            continue
        claim = spec['sourcePVC']
        require(claim not in result and labels['velero.io/backup-uid'] == backup['metadata']['uid']
                and spec['backupStorageLocation'] == 'default' and labels['velero.io/pvc-uid']
                and status['phase'] == 'Completed' and status['snapshotID']
                and status['progress']['bytesDone'] == status['progress']['totalBytes'] > 0,
                'Missing or invalid data upload')
        result[claim] = (labels['velero.io/pvc-uid'], status['snapshotID'], status['progress']['bytesDone'])
    require(set(result) == expected, 'Unexpected snapshot set')
    return result


def verify_downloads(restore, source, ns, saved):
    name, uid = restore['metadata']['name'], restore['metadata']['uid']
    downloads = transfers('datadownloads', 'velero.io/restore-name=' + name)
    seen = set()
    for row in downloads:
        spec, status, meta = row['spec'], row['status'], row['metadata']
        target = spec['targetVolume']
        claim = target['pvc']
        require(claim in saved and claim not in seen, 'Unexpected download')
        seen.add(claim)
        _, snapshot, size = saved[claim]
        require(meta['labels']['velero.io/restore-uid'] == uid and meta['ownerReferences'][0]['uid'] == uid
                and spec['backupStorageLocation'] == 'default' and spec['sourceNamespace'] == source
                and target['namespace'] == ns and spec['snapshotID'] == snapshot and status['phase'] == 'Completed'
                and status['progress']['bytesDone'] == status['progress']['totalBytes'] == spec['snapshotSize'] == size,
                'Downloaded snapshot, identity or size does not match')
    require(seen == saved.keys(), 'Incomplete download set')


def qualify(source, job):
    schedule, label, readers = SUITES[source]
    ns, run = 'drill-' + label, job + '-' + label
    backup = latest_backup(None, schedule)
    saved = snapshots(source, readers, backup)
    pods = path(ns, 'pods', '').rstrip('/')
    claims = path(ns, 'persistentvolumeclaims', '').rstrip('/')
    require(not request('GET', pods)['items'] and not request('GET', claims)['items'],
            'Inspect existing scratch resources before retrying')
    spec = {'backupName': backup['metadata']['name'], 'includedNamespaces': [source],
            'includedResources': ['persistentvolumeclaims', 'persistentvolumes'],
            'namespaceMapping': {source: ns}, 'includeClusterResources': False, 'restorePVs': True,
            'resourceModifier': {'kind': 'ConfigMap', 'name': 'csi-drill-volumes'}}
    restore = request('POST', VELERO + '/restores', {
        'apiVersion': 'velero.io/v1', 'kind': 'Restore', 'spec': spec,
        'metadata': {'name': run, 'labels': {'backup.homelab.internal/qualification': 'csi-' + label}},
    })

    def progress():
        obj = request('GET', VELERO + '/restores/' + run)
        status = obj.get('status', {})
        require(obj['metadata']['uid'] == restore['metadata']['uid'] and
                all(obj['spec'].get(k) == v for k, v in spec.items()), 'Restore changed')
        require(status.get('phase') not in ('Failed', 'PartiallyFailed', 'FailedValidation')
                and not status.get('warnings') and not status.get('errors'), 'CSI restore unsuccessful')
        return status

    def claim_ids(phase):
        rows = request('GET', claims)['items']
        result = {}
        for obj in rows:
            claim = obj['metadata']['name']
            uid = owned(obj, restore)
            require(claim in saved and uid != saved[claim][0] and obj['spec']['storageClassName'] == 'drill-csi'
                    and 'velero.io/dynamic-pv-restore' in obj['spec']['selector']['matchLabels']
                    and obj['status']['phase'] == phase and bool(obj['spec'].get('volumeName')) == (phase == 'Bound'),
                    'Foreign, pre-bound or incomplete PVC')
            result[claim] = uid
        return result

    def pending():
        progress()
        return claim_ids('Pending').keys() == saved.keys()

    wait_for(pending, 180)
    ids = claim_ids('Pending')
    require(ids.keys() == saved.keys(), 'Scratch claims changed')
    # WaitForFirstConsumer needs a scheduler decision before Velero's own
    # download PVC can bind. No recovered applications are started.
    mounts = {claim: '/target/' + str(i) for i, claim in enumerate(ids)}
    consumer = request('POST', pods, pod(ns, run, 'consumer', 1000, '64Mi', '16Mi', mounts))
    wait_for(lambda: progress().get('phase') == 'Completed', 3300)
    status = progress()
    require(status['progress']['totalItems'] == status['progress']['itemsRestored'] > 0
            and status['restoreItemOperationsCompleted'] == status['restoreItemOperationsAttempted'] == len(saved)
            and ids == claim_ids('Bound'), 'Incomplete or replaced restore')
    verify_downloads(restore, source, ns, saved)
    release(pods + '/read-consumer', consumer['metadata']['uid'])

    def success():
        current = request('GET', location)
        state = current.get('status', {})
        require(current['metadata']['uid'] == uid and state.get('phase') != 'Failed', 'Reader failed or replaced')
        return state.get('phase') == 'Succeeded'

    for reader in readers:
        probe = pod(ns, run, *reader)
        if reader[0] == 'prometheus':
            probe['spec']['containers'][0]['args'] = [backup['status']['startTimestamp']]
        obj = request('POST', pods, probe)
        location, uid = pods + '/' + obj['metadata']['name'], obj['metadata']['uid']
        wait_for(success, 3600)
        release(location, uid)
    require(not request('GET', pods)['items'] and ids == claim_ids('Bound'), 'Unexpected scratch owner')
    for claim, uid in ids.items():
        release(claims + '/' + claim, uid)
    print('Verified', label, len(ids), 'volumes, bytes', sum(v[2] for v in saved.values()), flush=True)


if __name__ == '__main__':
    for source in SUITES:
        qualify(source, os.environ['JOB_NAME'])
