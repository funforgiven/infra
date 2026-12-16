#!/usr/bin/env python3
"""Qualify a Kopia recovery point using one-shot readers and UID-bound cleanup."""
import datetime as dt
import json
import os
from pathlib import Path
import re
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

VELERO = '/apis/velero.io/v1/namespaces/velero-v2'
ACCOUNT = Path('/var/run/secrets/kubernetes.io/serviceaccount')
# Source namespace, app name, pod name pattern, volume -> scratch PVC.
SUITES = {
    'games': [
        ('backup-qualification', 'backup-canary', 'backup-canary-[a-z0-9-]+', {'data': 'drill-canary'}),
        ('games', 'factorio', 'factorio-0', {'data': 'drill-factorio'}),
        ('games', 'valheim', 'valheim-0', {'data': 'drill-valheim'}),
        ('games', 'beamng-earth', 'beamng-earth-0', {'data': 'drill-beamng'}),
    ],
    'media': [
        ('media', 'navidrome', 'navidrome-0', {'media': 'drill-library', 'data': 'drill-navidrome'}),
    ],
    'home-automation': [
        ('home-automation', 'home-assistant', 'home-assistant-0', {'backups': 'drill-automation'}),
        ('home-automation', 'openthread-border-router', 'openthread-border-router-0', {'backups': 'drill-thread'}),
    ],
}


def request(method, path, body=None, missing_ok=False):
    server = 'https://' + os.environ['KUBERNETES_SERVICE_HOST'] + ':' + os.environ['KUBERNETES_SERVICE_PORT_HTTPS']
    context = ssl.create_default_context(cafile=ACCOUNT / 'ca.crt')
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(server + path, data=data, method=method,
                                 headers={'Authorization': 'Bearer ' + (ACCOUNT / 'token').read_text().strip(),
                                          'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req, context=context, timeout=30) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        if missing_ok and error.code == 404:
            return None
        raise RuntimeError(f'Kubernetes {method} returned HTTP {error.code}') from None


def listed(resource, selector, root=VELERO):
    return request('GET', root + '/' + resource + '?' + urllib.parse.urlencode({'labelSelector': selector}))['items']


def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def wait_for(check, seconds):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if check():
            return
        time.sleep(5)
    raise TimeoutError('Restore qualification timed out')


def release(location, uid):
    request('DELETE', location, {'preconditions': {'uid': uid}, 'propagationPolicy': 'Foreground'})
    wait_for(lambda: request('GET', location, missing_ok=True) is None, 120)


def latest_backup(selected, schedule='services-daily'):
    if selected:
        backup = request('GET', VELERO + '/backups/' + urllib.parse.quote(selected, safe=''))
    else:
        backups = listed('backups', f'velero.io/schedule-name in ({schedule},intraday-{schedule})')
        require(backups, 'No scheduled backup')
        backup = max(backups, key=lambda b: b['metadata']['creationTimestamp'])
    spec, status = backup['spec'], backup.get('status', {})
    protected = 'secrets' in spec.get('excludedResources', [])
    hooks = status.get('hookStatus', {})
    if schedule == 'services-daily':
        # Factorio, Valheim, Home Assistant, Thread and Muse prepare consistent data.
        require(spec.get('defaultVolumesToFsBackup') and hooks.get('hooksAttempted', 0) >= 5,
                'Incomplete filesystem capture')
    else:
        protected |= spec.get('includedResources') == ['persistentvolumeclaims', 'persistentvolumes']
        require(spec['snapshotMoveData'] and
                status['backupItemOperationsAttempted'] == status['backupItemOperationsCompleted'] > 0,
                'Incomplete snapshot backup')
    require(spec['storageLocation'] == 'default' and protected,
            'Expected a protected backup')
    require(status.get('phase') == 'Completed' and not status.get('errors')
            and not status.get('warnings') and not hooks.get('hooksFailed')
            and status['progress']['totalItems'] == status['progress']['itemsBackedUp'] > 0,
            'Backup incomplete or failed')
    start = dt.datetime.fromisoformat(status['startTimestamp'])
    end = dt.datetime.fromisoformat(status['completionTimestamp'])
    now = dt.datetime.now(dt.UTC)
    require(start <= end <= now and now - start < dt.timedelta(days=1), 'Stale or future backup')
    return backup


def transfers(suite, backup):
    records = listed('podvolumebackups', 'velero.io/backup-name=' + backup['metadata']['name'])
    result = {}
    for source, _, pattern, volumes in SUITES[suite]:
        require(source in backup['spec']['includedNamespaces'], 'Missing namespace')
        matching = [p for p in records if p['spec']['pod']['namespace'] == source
                    and re.fullmatch(pattern, p['spec']['pod']['name'])]
        require(len(matching) == len(volumes) and {p['spec']['volume'] for p in matching} == set(volumes),
                'Missing, duplicate or unexpected volume')
        for p in matching:
            meta, status = p['metadata'], p['status']
            require(meta['labels']['velero.io/backup-uid'] == backup['metadata']['uid']
                    and meta['labels']['velero.io/pvc-uid'] and status['phase'] == 'Completed'
                    and status['snapshotID'] and status['progress']['totalBytes'] == status['progress']['bytesDone'] > 0,
                    'No usable filesystem snapshot')
            target = source + '-restore'
            key = (target, p['spec']['pod']['name'], p['spec']['volume'])
            result[key] = (volumes[p['spec']['volume']], p)
    return result


def path(ns, kind, name):
    return f'/api/v1/namespaces/{ns}/{kind}/{name}'


def owned(resource, restore):
    meta = resource['metadata']
    require(meta['labels']['velero.io/restore-name'] == restore['metadata']['name']
            and meta['labels']['velero.io/backup-name'] == restore['spec']['backupName']
            and meta.get('uid') and not meta.get('ownerReferences'), 'Foreign resource in scratch namespace')
    return meta['uid']


def verify(pod, claims):
    spec = pod['spec']
    require(spec.get('automountServiceAccountToken') is False and spec['restartPolicy'] == 'Never'
            and not any(spec.get(k) for k in ['hostNetwork', 'hostPID', 'hostIPC'])
            and not pod['metadata'].get('annotations', {}).get('k8s.v1.cni.cncf.io/networks'),
            'Pod isolation violation')
    helper, = spec['initContainers']
    reader, = spec['containers']
    require(helper['name'] == 'restore-wait' and reader['name'] == 'verify'
            and all(c['securityContext']['allowPrivilegeEscalation'] is False
                    and not c['securityContext'].get('privileged') for c in (reader, helper)),
            'Unexpected verifier or restore helper')
    actual = {v['name']: v['persistentVolumeClaim']['claimName'] for v in spec['volumes'] if 'persistentVolumeClaim' in v}
    readonly = {v['name'] for v in reader['volumeMounts'] if v.get('readOnly')}
    require(actual == claims and claims.keys() <= readonly, 'Unexpected or writable verifier volume')
    phase = pod.get('status', {}).get('phase')
    require(phase != 'Failed', 'Offline verification failed')
    return phase == 'Succeeded'


def check_bytes(claim, backup_bytes, progress, reader):
    restored = progress['bytesDone']
    require(restored == progress['totalBytes'] > 0, 'Incomplete restore progress')
    if claim == 'drill-valheim':
        # Kopia's cached-entry fast path includes symlink text in the
        # snapshot size. Neither new symlinks nor restore stats count it.
        status, = reader['status']['containerStatuses']
        result = status['state']['terminated']
        proof = re.fullmatch(r'files=(\d+) link=(\d+)', result.get('message', ''))
        require(result['exitCode'] == 0 and proof and int(proof[1]) == restored
                and int(proof[2]) == len('/data/server/linux64/steamclient.so')
                and backup_bytes in (restored, restored + int(proof[2])),
                'Valheim file and symlink sizes do not reconcile')
    else:
        require(restored == backup_bytes, 'Unexpected restored byte count')


def start_restore(name, suite, backup, mapping, apps=None):
    resources = ['persistentvolumeclaims', 'persistentvolumes']
    spec = {
        'backupName': backup['metadata']['name'], 'includedNamespaces': sorted(mapping),
        'namespaceMapping': mapping, 'includedResources': resources,
        'includeClusterResources': False, 'restorePVs': True,
        'resourceModifier': {'kind': 'ConfigMap', 'name': 'qualification-readers' if apps else 'csi-drill-volumes'},
    }
    if apps:
        resources.insert(0, 'pods')
        spec['labelSelector'] = {'matchExpressions': [
            {'key': 'app.kubernetes.io/name', 'operator': 'In', 'values': apps}]}
    restore = request('POST', VELERO + '/restores', {
        'apiVersion': 'velero.io/v1', 'kind': 'Restore', 'spec': spec,
        'metadata': {'name': name, 'namespace': 'velero-v2', 'labels': {'backup.homelab.internal/qualification': suite}},
    })

    def progress():
        obj = request('GET', VELERO + '/restores/' + name)
        status = obj.get('status', {})
        require(obj['metadata']['uid'] == restore['metadata']['uid'] and
                all(obj['spec'].get(k) == v for k, v in spec.items()), 'Restore changed')
        require(status.get('phase') not in ('Failed', 'PartiallyFailed', 'FailedValidation')
                and not status.get('warnings') and not status.get('errors'), 'Velero restore unsuccessful')
        if status.get('phase') == 'Completed':
            require(status['progress']['totalItems'] == status['progress']['itemsRestored'] > 0,
                    'Incomplete restore')
        return status

    return restore, progress


def qualify(suite, job, selected=None):
    backup = latest_backup(selected)
    expected = transfers(suite, backup)
    mapping = {ns: ns + '-restore' for ns, *_ in SUITES[suite]}
    pods = {}
    claims = {}
    for (ns, pod, vol), (claim, _) in expected.items():
        pods.setdefault((ns, pod), {})[vol] = claim
        claims[ns, claim] = None
    if suite == 'home-automation':
        # Velero discovers dependencies before rewriting pods. State placeholders
        # may be created but must never provision a volume or reach a reader.
        for prefix in ('automation', 'thread'):
            claims['home-automation-restore', prefix + '-state'] = None
    for kind, objects in [('pods', pods), ('persistentvolumeclaims', claims)]:
        for ns, name in objects:
            require(request('GET', path(ns, kind, name), missing_ok=True) is None,
                    'Scratch target already exists; inspect ownership and the previous Restore')

    restore, progress = start_restore(job, suite, backup, mapping, [app for _, app, *_ in SUITES[suite]])
    uid = restore['metadata']['uid']
    wait_for(lambda: progress().get('phase') == 'Completed', 2700)
    downloads = listed('podvolumerestores', 'velero.io/restore-name=' + job)
    require(len(downloads) == len(expected), 'Incomplete transfer set')
    cleanup = {}
    for (ns, pod), mounts in pods.items():
        location = path(ns, 'pods', pod)
        reader = request('GET', location)
        cleanup[location] = owned(reader, restore)
        wait_for(lambda: verify(request('GET', location), mounts), 900)
    for ns, name in claims:
        location = path(ns, 'persistentvolumeclaims', name)
        placeholder = name.endswith('-state')
        claim = request('GET', location, missing_ok=placeholder)
        if claim is None:
            continue
        storage = 'media-restore' if name == 'drill-library' else 'automation-restore'
        require(claim['spec']['storageClassName'] == storage, 'Unexpected scratch storage')
        require(bool(claim['spec'].get('volumeName')) != placeholder, 'Unexpected scratch binding')
        cleanup[location] = owned(claim, restore)
    for download in downloads:
        ref, status = download['spec'], download['status']
        labels = download['metadata']['labels']
        ns, pod = ref['pod']['namespace'], ref['pod']['name']
        name, saved = expected.pop((ns, pod, ref['volume']))
        claim_uid = cleanup[path(ns, 'persistentvolumeclaims', name)]
        location = path(ns, 'pods', pod)
        reader = request('GET', location)
        require(owned(reader, restore) == cleanup[location] and verify(reader, pods[ns, pod])
                and labels['velero.io/restore-uid'] == uid and labels['velero.io/pvc-uid'] == claim_uid
                and labels['velero.io/pod-uid'] == cleanup[path(ns, 'pods', pod)]
                and claim_uid != saved['metadata']['labels']['velero.io/pvc-uid']
                and ref['snapshotID'] == saved['status']['snapshotID'] and status['phase'] == 'Completed',
                'Restored source or owner does not match')
        check_bytes(name, saved['status']['progress']['bytesDone'], status['progress'], reader)
    # No deletes until every read and provenance check has passed. Pods go first.
    for location, resource_uid in cleanup.items():
        release(location, resource_uid)
    print(f'Verified {len(downloads)} offsite volumes and released scratch claims for {suite}')


if __name__ == '__main__':
    qualify(sys.argv[1], os.environ['JOB_NAME'], os.environ.get('BACKUP_NAME'))
