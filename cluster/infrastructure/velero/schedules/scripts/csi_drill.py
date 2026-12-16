#!/usr/bin/env python3
"""Qualify CSI data movement. Never restore a workload or access production volumes."""
import os

from qualify import VELERO, latest_backup, listed, owned, path, release, request, require, wait_for

# Read each rendered PodTemplate once before requesting a restore.
SUITES = {
    'media': ('volume-snapshots', 'media', ['media', 'audio']),
    'home-automation': ('volume-snapshots', 'home', ['home']),
    'sroster': ('volume-snapshots', 'sroster', ['sroster']),
    'harbor': ('harbor-state', 'harbor', ['harbor']),
    'services-observability': ('observability-history', 'history', ['grafana', 'alertmanager', 'loki', 'prometheus']),
}


def transfers(resource, selector):
    root = VELERO.replace('/v1/', '/v2alpha1/')
    return listed(resource, selector, root)


def snapshots(source, readers, backup):
    uploads = transfers('datauploads', 'velero.io/backup-name=' + backup['metadata']['name'])
    expected = {v['persistentVolumeClaim']['claimName'] for reader in readers.values()
                for v in reader['volumes'] if 'persistentVolumeClaim' in v}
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
    schedule, label, checks = SUITES[source]
    ns, run = 'drill-' + label, job + '-' + label
    backup = latest_backup(None, schedule)
    readers = {kind: request('GET', path(ns, 'podtemplates', 'read-' + kind))['template']['spec']
               for kind in checks}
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

    def claim_ids(*phases):
        result = {}
        for obj in request('GET', claims)['items']:
            claim, phase = obj['metadata']['name'], obj['status']['phase']
            uid = owned(obj, restore)
            require(claim in saved and uid != saved[claim][0] and obj['spec']['storageClassName'] == 'drill-csi'
                    and 'velero.io/dynamic-pv-restore' in obj['spec']['selector']['matchLabels']
                    and phase in phases and bool(obj['spec'].get('volumeName')) == (phase == 'Bound'),
                    'Foreign or incomplete PVC')
            result[claim] = uid
        return result

    # Velero schedules its own mover. A small download may already have bound.
    def registered():
        progress()
        return claim_ids('Pending', 'Bound').keys() == saved.keys()

    wait_for(registered, 180)
    ids = claim_ids('Pending', 'Bound')
    require(ids.keys() == saved.keys(), 'Scratch claims changed')
    wait_for(lambda: progress().get('phase') == 'Completed', 3300)
    status = progress()
    require(status['progress']['totalItems'] == status['progress']['itemsRestored'] > 0
            and status['restoreItemOperationsCompleted'] == status['restoreItemOperationsAttempted'] == len(saved)
            and ids == claim_ids('Bound'), 'Incomplete or replaced restore')
    verify_downloads(restore, source, ns, saved)

    def success():
        current = request('GET', location)
        state = current.get('status', {})
        require(current['metadata']['uid'] == uid and state.get('phase') != 'Failed', 'Reader failed or replaced')
        return state.get('phase') == 'Succeeded'

    for kind, pod_spec in readers.items():
        if kind == 'prometheus':
            pod_spec['containers'][0]['args'] = [backup['status']['startTimestamp']]
        probe = request('POST', pods, {
            'apiVersion': 'v1', 'kind': 'Pod', 'spec': pod_spec,
            'metadata': {'name': 'read-' + kind, 'namespace': ns, 'labels': {'backup.homelab.internal/run': run}},
        })
        location, uid = pods + '/' + probe['metadata']['name'], probe['metadata']['uid']
        wait_for(success, 3600)
        release(location, uid)
    require(not request('GET', pods)['items'] and ids == claim_ids('Bound'), 'Unexpected scratch owner')
    for claim, uid in ids.items():
        release(claims + '/' + claim, uid)
    print('Verified', label, len(ids), 'volumes, bytes', sum(v[2] for v in saved.values()), flush=True)


if __name__ == '__main__':
    for source in SUITES:
        qualify(source, os.environ['JOB_NAME'])
