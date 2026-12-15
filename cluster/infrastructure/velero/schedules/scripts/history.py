#!/usr/bin/env python3
"""Replay a disposable history copy with the pinned server, accessible only on loopback."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request

DATA = Path('/tmp/history')
BIN = {'prometheus': 'usr/bin/prometheus', 'loki': 'usr/bin/loki', 'alertmanager': 'bin/alertmanager'}
HOST = '127.0.0.1:9090'


def check(condition):
    if not condition:
        raise ValueError('History check failed')


def copy(src, dst, *, blocks=False, immutable=False):
    if src.is_symlink():
        raise ValueError('Unexpected symbolic link')
    if src.is_dir():
        dst.mkdir()
        for entry in src.iterdir():
            if entry.name not in ('lost+found', 'lock', 'queries.active'):
                # Sealed Prometheus blocks are immutable. Link their files to
                # the read-only volume. Replay only the mutable head in RAM.
                sealed = blocks and entry.is_dir() and re.fullmatch('[0-9A-HJKMNP-TV-Z]{26}', entry.name)
                copy(entry, dst / entry.name, immutable=immutable or sealed)
    elif src.is_file():
        if immutable:
            dst.symlink_to(src)
        else:
            shutil.copyfile(src, dst)
    else:
        raise ValueError('Invalid history file')


def launch(kind):
    tool = Path('/tmp') / kind
    shutil.copyfile(Path('/tools') / BIN[kind], tool)
    tool.chmod(0o500)
    config = Path('/tmp/config.yaml')
    if kind == 'loki':
        config.write_text(json.dumps({
            'auth_enabled': False, 'analytics': {'reporting_enabled': False},
            'server': {'http_listen_address': '127.0.0.1', 'http_listen_port': 9090,
                       'grpc_listen_address': '127.0.0.1'},
            'common': {'path_prefix': str(DATA), 'instance_addr': '127.0.0.1', 'replication_factor': 1,
                       'ring': {'kvstore': {'store': 'inmemory'}},
                       'storage': {'filesystem': {'chunks_directory': str(DATA / 'chunks'),
                                                  'rules_directory': str(DATA / 'rules')}}},
            'schema_config': {'configs': [{'from': '2024-04-01', 'store': 'tsdb', 'object_store': 'filesystem',
                                          'schema': 'v13', 'index': {'prefix': 'loki_index_', 'period': '24h'}}]},
        }))
        return [str(tool), '-config.file=' + str(config)]
    args = [str(tool), '--config.file=' + str(config), '--web.listen-address=' + HOST]
    if kind == 'prometheus':
        config.write_text('scrape_configs: []\n')
        return args + ['--storage.tsdb.path=' + str(DATA), '--storage.tsdb.retention.time=8760h']
    config.write_text('route: {receiver: offline}\nreceivers: [{name: offline}]\n')
    return args + ['--storage.path=' + str(DATA), '--cluster.listen-address=', '--data.retention=8760h']


def get(path, **params):
    url = 'http://' + HOST + path + '?' + urllib.parse.urlencode(params)
    with urllib.request.urlopen(url, timeout=45) as response:
        return response.read()


def ready(process, kind):
    deadline = time.monotonic() + 480
    while process.poll() is None and time.monotonic() < deadline:
        try:
            get('/ready' if kind == 'loki' else '/-/ready')
            return
        except OSError:
            time.sleep(2)
    raise RuntimeError('Server unavailable')


def torn_tail(source, diagnostic):
    # A live CSI snapshot can end midway through a multi-page append. The
    # pinned reader reports this at EOF. Repair anywhere else discards data.
    segments = sorted(p for p in (source / 'wal').iterdir() if p.name.isdigit())
    last = segments[-1]
    size = last.stat().st_size
    errors = re.findall(rb'corruption in segment (\S+) at (\d+): ([^"\n]+)', diagnostic)
    return size > 0 and errors == [(os.fsencode(DATA / 'wal' / last.name), str(size).encode(), b'last record is torn')]


def verify(kind, captured, diagnostic):
    metrics = get('/metrics').decode()
    if kind == 'prometheus':
        check(captured)
        result = json.loads(get('/api/v1/query', query='count(last_over_time(up[24h]))'))
        check(float(result['data']['result'][0]['value'][1]) > 0)
        # A readable old block alone doesn't qualify a fresh checkpoint.
        recent = json.loads(get('/api/v1/query', query='time()-max(timestamp(up == 1))', time=captured))
        check(0 <= float(recent['data']['result'][0]['value'][1]) < 120)
        check(re.search(r'^prometheus_tsdb_mmap_chunk_corruptions_total 0$', metrics, re.M))
        if not re.search(r'^prometheus_tsdb_wal_corruptions_total 0$', metrics, re.M):
            check(re.search(r'^prometheus_tsdb_wal_corruptions_total 1$', metrics, re.M))
            check(torn_tail(Path('/source/prometheus-db'), os.pread(diagnostic.fileno(), 1 << 20, 0)))
            return True
    elif kind == 'loki':
        corruptions = re.findall(r'^loki_ingester_wal_corruptions_total(?:\{.*\})? (\S+)', metrics, re.M)
        check(all(float(count) == 0 for count in corruptions))
        check(re.search(r'^loki_ingester_wal_recovered_streams_total [1-9]', metrics, re.M))
        result = json.loads(get('/loki/api/v1/query_range', query='{namespace=~".+"}', since='24h', limit=1))
        check(result['data']['result'][0]['values'])
    else:
        check(re.search(r'^alertmanager_nflog_maintenance_errors_total 0$', metrics, re.M))
        check((DATA / 'nflog').stat().st_size and isinstance(json.loads(get('/api/v2/silences')), list))


def main(kind, captured=None):
    os.chdir('/tmp')
    print('Copying', kind, flush=True)
    source = Path('/source') / {'alertmanager': 'alertmanager-db', 'prometheus': 'prometheus-db', 'loki': ''}[kind]
    copy(source, DATA, blocks=kind == 'prometheus')
    args = launch(kind)
    print('Starting', kind, flush=True)
    for attempt in range(2):
        with tempfile.TemporaryFile() as log, subprocess.Popen(
                args, stdout=subprocess.DEVNULL, stderr=log if kind == 'prometheus' else subprocess.DEVNULL,
                env={'HOME': '/tmp', 'GOMAXPROCS': '2'}) as server:
            try:
                ready(server, kind)
                print('Checking', kind, flush=True)
                replay_again = verify(kind, captured, log)
            finally:
                server.terminate()
                try:
                    server.wait(timeout=30)
                except subprocess.TimeoutExpired:
                    server.kill()
        if not replay_again:
            break
        check(attempt == 0)
        print('Incomplete final append at WAL EOF. Checking clean restart.', flush=True)
    print('Verified', kind, flush=True)


if __name__ == '__main__':
    try:
        main(*sys.argv[1:])
    except Exception as error:
        print('History failed', type(error).__name__)
        sys.exit(1)
