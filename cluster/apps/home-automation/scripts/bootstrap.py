#!/usr/bin/env python3
"""Seed missing state files and render runtime MQTT credentials."""
import datetime
import json
import os
from pathlib import Path
import shutil

os.umask(0o077)
state = Path('/state')
for name in ('home-assistant', 'matter', 'mosquitto', 'zigbee2mqtt'):
    (state / name).mkdir(exist_ok=True)
ha = state / 'home-assistant'
for name, initial in [('automations.yaml', '[]\n'), ('scripts.yaml', '{}\n'), ('scenes.yaml', '[]\n')]:
    if not (ha / name).exists():
        (ha / name).write_text(initial)
replacements = {
    '__CLUSTER_DOMAIN__': os.environ.get('CLUSTER_DOMAIN', 'example.invalid'),
    '__CLUSTER_TIMEZONE__': os.environ.get('CLUSTER_TIMEZONE', 'UTC'),
    '__CLUSTER_COUNTRY__': os.environ.get('CLUSTER_COUNTRY', 'US'),
    '__CLUSTER_CURRENCY__': os.environ.get('CLUSTER_CURRENCY', 'USD'),
}
for source, destination in [('configuration.yaml', ha / 'configuration.yaml'),
                            ('zigbee-configuration.yaml', state / 'zigbee2mqtt/configuration.yaml')]:
    if not destination.exists():
        rendered = (Path('/bootstrap') / source).read_text()
        for token, value in replacements.items():
            rendered = rendered.replace(token, value)
        destination.write_text(rendered)

# Reconcile declarative Zigbee2MQTT frontend origin after migrating off the HA subpath.
zigbee_config = state / 'zigbee2mqtt/configuration.yaml'
if zigbee_config.exists():
    domain = replacements['__CLUSTER_DOMAIN__']
    target_url = f'  url: https://zigbee.ops.{domain}/'
    lines = zigbee_config.read_text().splitlines()
    updated = []
    in_frontend = False
    saw_url = False
    for line in lines:
        if line and not line[0].isspace():
            if in_frontend and not saw_url:
                updated.append(target_url)
            in_frontend = line == 'frontend:'
            saw_url = False
            updated.append(line)
            continue
        if in_frontend:
            key = line.lstrip().split(':', 1)[0]
            if key in ('base_url', 'auth_token'):
                continue
            if key == 'url':
                updated.append(target_url)
                saw_url = True
                continue
        updated.append(line)
    if in_frontend and not saw_url:
        updated.append(target_url)
    new_text = '\n'.join(updated) + '\n'
    if new_text != zigbee_config.read_text():
        tmp = zigbee_config.with_suffix('.yaml.tmp')
        tmp.write_text(new_text)
        os.chmod(tmp, 0o600)
        os.replace(tmp, zigbee_config)

# Seed HTTP settings once in HA's 2026.9 storage schema; later changes belong to HA's UI.
(ha / '.storage').mkdir(exist_ok=True)
http = ha / '.storage/http'
if not http.exists():
    http.write_text(json.dumps({
        'version': 2, 'minor_version': 2, 'key': 'http',
        'data': {
            'stable': {
                'server_port': 8123, 'cors_allowed_origins': [],
                'use_x_forwarded_for': True,
                'trusted_proxies': [os.environ.get('CLUSTER_POD_CIDR', '10.244.0.0/16')],
                'ip_ban_enabled': True, 'login_attempts_threshold': 5,
                'ssl_profile': 'modern', 'use_x_frame_options': True,
                'created_at': datetime.datetime.now(datetime.UTC).isoformat(),
                'error': None, 'error_message': None,
            },
            'pending': None, 'yaml_migration_done': True,
        },
    }))

# Render declarative OIDC auth configuration whenever auth_oidc is baked into the image.
oidc_dir = Path('/oidc-credentials')
if (ha / 'custom_components/auth_oidc/manifest.json').exists() and (oidc_dir / 'client_id').exists():
    client_id = (oidc_dir / 'client_id').read_text().strip()
    client_secret = (oidc_dir / 'client_secret').read_text().strip()
    if not client_id or not client_secret:
        raise SystemExit('Invalid Home Assistant OIDC credential')
    domain = os.environ.get('CLUSTER_DOMAIN', 'example.invalid')
    brand = os.environ.get('CLUSTER_BRAND', 'Homelab')
    auth_oidc_path = ha / 'auth_oidc.yaml'
    auth_oidc_path.write_text(
        f'client_id: {json.dumps(client_id)}\n'
        f'client_secret: {json.dumps(client_secret)}\n'
        f'discovery_url: {json.dumps(f"https://id.{domain}/.well-known/openid-configuration")}\n'
        f'display_name: {json.dumps(f"{brand} ID")}\n'
        'id_token_signing_alg: RS256\n'
        'groups_scope: groups\n'
        'claims:\n'
        '  display_name: name\n'
        '  username: preferred_username\n'
        '  groups: groups\n'
        'roles:\n'
        '  admin: infra-admin\n'
        '  user: home-users\n'
        'features:\n'
        '  automatic_user_linking: true\n'
        '  automatic_person_creation: false\n'
        '  include_groups_scope: true\n'
        '  force_https: true\n'
        '  default_redirect: true\n'
        'network:\n'
        '  tls_verify: true\n'
    )
    os.chmod(auth_oidc_path, 0o600)
    ha_config = ha / 'configuration.yaml'
    config_text = ha_config.read_text()
    if not any(line.strip().startswith('auth_oidc:') for line in config_text.splitlines()):
        suffix = '' if config_text.endswith('\n') else '\n'
        ha_config.write_text(f'{config_text}{suffix}auth_oidc: !include auth_oidc.yaml\n')

credentials = Path('/credentials')
runtime = Path('/runtime')
runtime.mkdir(exist_ok=True)
# Mosquitto's ACL reader requires a regular file; projected ConfigMaps use symlinks.
for name in ('mosquitto.acl', 'mosquitto-nuki.acl'):
    shutil.copyfile(Path('/bootstrap') / name, runtime / name)
for filename, users in (
    ('mosquitto-passwords', ('homeassistant', 'zigbee2mqtt', 'monitoring')),
    ('nuki-passwords', ('nuki',)),
):
    with (runtime / filename).open('w') as output:
        for user in users:
            password = (credentials / f'{user}-password').read_text().strip()
            if not password or any(c in password for c in '\r\n:'):
                raise SystemExit('Invalid MQTT credential')
            output.write(f'{user}:{password}\n')
print('Initial configuration and runtime credentials prepared.')
