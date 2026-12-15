#!/usr/bin/env python3
"""Replay a disposable history copy with the pinned server, accessible only on loopback."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import urllib.parse
import urllib.request

DATA = Path('/tmp/history')
BIN = {'prometheus': 'usr/bin/prometheus', 'loki': 'usr/bin/loki', 'alertmanager': 'bin/alertmanager'}
HOST = '127.0.0.1:9090'


def check(condition):
    if not condition:
        raise ValueError('History check failed')


def copy(src, dst):
    if src.is_symlink():
        raise ValueError('Unexpected symbolic link')
    if src.is_dir():
        dst.mkdir()
        for entry in src.iterdir():
            if entry.name not in ('lost+found', 'lock', 'queries.active'):
                copy(entry, dst / entry.name)
    elif src.is_file():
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


def verify(kind):
    metrics = get('/metrics').decode()
    if kind == 'prometheus':
        check(re.search(r'^prometheus_tsdb_wal_corruptions_total 0$', metrics, re.M))
        result = json.loads(get('/api/v1/query', query='count(last_over_time(up[24h]))'))
        check(float(result['data']['result'][0]['value'][1]) > 0)
    elif kind == 'loki':
        corruptions = re.findall(r'^loki_ingester_wal_corruptions_total(?:\{.*\})? (\S+)', metrics, re.M)
        check(all(float(count) == 0 for count in corruptions))
        check(re.search(r'^loki_ingester_wal_recovered_streams_total [1-9]', metrics, re.M))
        result = json.loads(get('/loki/api/v1/query_range', query='{namespace=~".+"}', since='24h', limit=1))
        check(result['data']['result'][0]['values'])
    else:
        check(re.search(r'^alertmanager_nflog_maintenance_errors_total 0$', metrics, re.M))
        check((DATA / 'nflog').stat().st_size and isinstance(json.loads(get('/api/v2/silences')), list))


def main(kind):
    os.chdir('/tmp')
    print('Copying', kind, flush=True)
    copy(Path('/source') / {'alertmanager': 'alertmanager-db', 'prometheus': 'prometheus-db', 'loki': ''}[kind], DATA)
    args = launch(kind)
    print('Starting', kind, flush=True)
    with subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                          env={'HOME': '/tmp', 'GOMAXPROCS': '2'}) as server:
        try:
            ready(server, kind)
            print('Checking', kind, flush=True)
            verify(kind)
        finally:
            server.terminate()
            try:
                server.wait(timeout=30)
            except subprocess.TimeoutExpired:
                server.kill()
    print('Verified', kind, flush=True)


if __name__ == '__main__':
    try:
        main(sys.argv[1])
    except Exception as error:
        print('History failed', type(error).__name__)
        sys.exit(1)
