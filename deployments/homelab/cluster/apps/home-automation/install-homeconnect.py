"""Install Home Connect Local on the HA configuration volume. Run in the HA container."""

import hashlib
from importlib import metadata
import json
import os
from pathlib import Path
import subprocess
import sys
import sysconfig
import tempfile
from urllib.request import urlopen
from zipfile import ZipFile

from packaging.requirements import Requirement

RELEASE = 'https://github.com/chris-mc1/homeconnect_local_hass/releases/download/1.0.6/homeconnect_ws.zip'
WHEEL = ('https://files.pythonhosted.org/packages/3b/dd/'
         '9ce23057a2721de96f4e69415af976bd9fba1bc267a75e2356cbca633f39/'
         'homeconnect_websocket-1.5.4-py3-none-any.whl')


def download(url, checksum, directory):
    with urlopen(url, timeout=60) as response:
        data = response.read(4 * 1024 * 1024)
    if hashlib.sha256(data).hexdigest() != checksum:
        raise ValueError('Home Connect download checksum mismatch')
    path = directory / url.rsplit('/', 1)[1]
    path.write_bytes(data)
    return path


def install():
    os.umask(0o077)
    config = Path('/config')
    components = config / 'custom_components'
    components.mkdir(exist_ok=True)
    target = components / 'homeconnect_ws'
    site = sysconfig.get_path('purelib', scheme='posix_user', vars={'userbase': str(config / 'deps')})
    sys.path.insert(0, site)
    # These dependencies ship with the HA image. Keep its existing versions.
    for spec in ('aiohttp>=3.10', 'xmltodict>=0.13.0', 'pycryptodome>=3.21.0'):
        req = Requirement(spec)
        if metadata.version(req.name) not in req.specifier:
            raise RuntimeError(f'HA image requires a compatible {spec}')
    if target.exists() and json.loads((target / 'manifest.json').read_text())['version'] != '1.0.6':
        raise RuntimeError('Existing Home Connect Local version differs from the pin')

    with tempfile.TemporaryDirectory(dir=config) as work:
        staging = Path(work)
        try:
            installed = metadata.version('homeconnect-websocket')
        except metadata.PackageNotFoundError:
            installed = None
        if installed != '1.5.4':
            wheel = download(WHEEL, 'ac5e599f66537458b4d92c1dcc85382ce757e60d884e545be56617e6439a25a1', staging)
            subprocess.run([sys.executable, '-m', 'uv', 'pip', 'install', '--no-index', '--no-deps',
                            '--no-cache', '--link-mode', 'copy', '--target', site, str(wheel)], check=True)
        if not target.exists():
            archive = download(RELEASE, '667537ee525e6c77e632e413eba3accdb8331d0f16ac66c93799416142f79bcb', staging)
            component = staging / 'homeconnect_ws'
            with ZipFile(archive) as zipped:
                zipped.extractall(component)
            component.rename(target)
    print('Home Connect Local 1.0.6 is installed on the configuration volume.')


if __name__ == '__main__':
    install()
