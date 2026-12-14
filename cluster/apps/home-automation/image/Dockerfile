FROM ghcr.io/home-assistant/home-assistant:2026.9.2@sha256:a1bc133af84ee6505fe2c266d9805b7c75b780dfdc188edfee3b11e8f3cd8efe

# Bake pinned custom integrations, Python wheel dependencies, and frontend
# assets at build time so pod startup runs offline with zero install scripts.
ARG HOMECONNECT_VERSION=1.0.6
ARG HOMECONNECT_URL=https://github.com/chris-mc1/homeconnect_local_hass/releases/download/1.0.6/homeconnect_ws.zip
ARG HOMECONNECT_SHA256=667537ee525e6c77e632e413eba3accdb8331d0f16ac66c93799416142f79bcb
ARG HOMECONNECT_WHEEL_URL=https://files.pythonhosted.org/packages/3b/dd/9ce23057a2721de96f4e69415af976bd9fba1bc267a75e2356cbca633f39/homeconnect_websocket-1.5.4-py3-none-any.whl
ARG HOMECONNECT_WHEEL_SHA256=ac5e599f66537458b4d92c1dcc85382ce757e60d884e545be56617e6439a25a1

ARG ONECTA_VERSION=4.6.19
ARG ONECTA_COMMIT=719600642d2e21f02d87f4a570ce4580849f87b1
ARG ONECTA_SHA256=1cf35a3d44dfa71cc552948bf958c583c321a9a87a2c0fb81258be3921670b1a

ARG HASS_OIDC_VERSION=1.4.0
ARG HASS_OIDC_URL=https://github.com/christiaangoossens/hass-oidc-auth/releases/download/v1.4.0/hass-oidc-auth.zip
ARG HASS_OIDC_SHA256=b0d27b8128ccc9bdca9f0962fd5fa44c5c790c34fa6c01851b73a8ac4b43a0fb

ARG MUSHROOM_URL=https://github.com/piitaya/lovelace-mushroom/releases/download/v5.2.3/mushroom.js
ARG MUSHROOM_SHA256=631668268e474d5357e0f17f161322499ea5c93a910431477e112653d7aa456b
ARG CARD_MOD_URL=https://raw.githubusercontent.com/thomasloven/lovelace-card-mod/v4.2.1/card-mod.js
ARG CARD_MOD_SHA256=5e7e71ad61796f59070f8c4621e69fa8e71a9864d0be0922bc4dbc72f990cd35

COPY onecta-application-credentials.py /tmp/onecta-application-credentials.py

RUN set -eux \
    && work="$(mktemp -d)" \
    && trap 'rm -rf "$work" /tmp/onecta-application-credentials.py' EXIT \
    && mkdir -p /opt/homelab-ha/custom_components/auth_oidc \
                /opt/homelab-ha/custom_components/homeconnect_ws \
                /opt/homelab-ha/custom_components/daikin_onecta \
                /opt/homelab-ha/www/lovelace \
    # 1. Home Connect Local wheel + custom component
    && curl -fsSL "${HOMECONNECT_WHEEL_URL}" -o "${work}/homeconnect_websocket-1.5.4-py3-none-any.whl" \
    && printf '%s  %s\n' "${HOMECONNECT_WHEEL_SHA256}" "${work}/homeconnect_websocket-1.5.4-py3-none-any.whl" | sha256sum -c - \
    && uv pip install --system --no-index --no-deps --no-cache "${work}/homeconnect_websocket-1.5.4-py3-none-any.whl" \
    && curl -fsSL "${HOMECONNECT_URL}" -o "${work}/homeconnect_ws.zip" \
    && printf '%s  %s\n' "${HOMECONNECT_SHA256}" "${work}/homeconnect_ws.zip" | sha256sum -c - \
    && python3 -c "import json, zipfile; z = zipfile.ZipFile('${work}/homeconnect_ws.zip'); z.extractall('/opt/homelab-ha/custom_components/homeconnect_ws'); m = json.load(open('/opt/homelab-ha/custom_components/homeconnect_ws/manifest.json')); assert m['version'] == '${HOMECONNECT_VERSION}'" \
    # 2. OIDC / SSO authentication custom component
    && curl -fsSL "${HASS_OIDC_URL}" -o "${work}/hass-oidc-auth.zip" \
    && printf '%s  %s\n' "${HASS_OIDC_SHA256}" "${work}/hass-oidc-auth.zip" | sha256sum -c - \
    && python3 -c "import json, zipfile; z = zipfile.ZipFile('${work}/hass-oidc-auth.zip'); z.extractall('/opt/homelab-ha/custom_components/auth_oidc'); m = json.load(open('/opt/homelab-ha/custom_components/auth_oidc/manifest.json')); assert m['domain'] == 'auth_oidc' and m['version'] == '${HASS_OIDC_VERSION}'" \
    # 3. Daikin Onecta custom component + direct OAuth callback override
    && curl -fsSL "https://codeload.github.com/jwillemsen/daikin_onecta/tar.gz/${ONECTA_COMMIT}" -o "${work}/onecta.tar.gz" \
    && printf '%s  %s\n' "${ONECTA_SHA256}" "${work}/onecta.tar.gz" | sha256sum -c - \
    && tar -xzf "${work}/onecta.tar.gz" -C "${work}" \
    && cp -R "${work}/daikin_onecta-${ONECTA_COMMIT}/custom_components/daikin_onecta/." /opt/homelab-ha/custom_components/daikin_onecta/ \
    && cp "${work}/daikin_onecta-${ONECTA_COMMIT}/LICENSE.TXT" /opt/homelab-ha/custom_components/daikin_onecta/LICENSE.TXT \
    && cp /tmp/onecta-application-credentials.py /opt/homelab-ha/custom_components/daikin_onecta/application_credentials.py \
    && python3 -c "import json, pathlib; m = json.load(open('/opt/homelab-ha/custom_components/daikin_onecta/manifest.json')); assert m['domain'] == 'daikin_onecta' and m['version'] == '${ONECTA_VERSION}'; [compile(p.read_bytes(), str(p), 'exec') for p in pathlib.Path('/opt/homelab-ha/custom_components').rglob('*.py')]" \
    # 4. Lovelace frontend card assets
    && curl -fsSL "${MUSHROOM_URL}" -o /opt/homelab-ha/www/lovelace/mushroom.js \
    && printf '%s  %s\n' "${MUSHROOM_SHA256}" /opt/homelab-ha/www/lovelace/mushroom.js | sha256sum -c - \
    && curl -fsSL "${CARD_MOD_URL}" -o /opt/homelab-ha/www/lovelace/card-mod.js \
    && printf '%s  %s\n' "${CARD_MOD_SHA256}" /opt/homelab-ha/www/lovelace/card-mod.js | sha256sum -c - \
    && chmod -R a+rX /opt/homelab-ha
