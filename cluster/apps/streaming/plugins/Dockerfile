FROM docker.io/python:3.14.6-alpine3.23@sha256:b165067c5afc37fa5608a3c05609cc3d51aafd808a30fbfd822ee594fef55ad4 AS extract

ARG SHOKOFIN_URL=https://github.com/ShokoAnime/Shokofin/releases/download/v6.1.1/shoko_6.1.1.0_for_12.y.z.zip
ARG SHOKOFIN_SHA256=352c7e8397d45a3548eab31fd0a4c6487c05438b22d755662f78802da6d485d8

ARG OIDC_URL=https://github.com/aussierk/jellyfin-plugin-oidc/releases/download/v2.1.0.1/oidc-rbac.zip
ARG OIDC_SHA256=d0afd34ba2ab3da6484278a20ece2b1dab47e5394b2fb4b5d99f73a1e01c9b2d

ARG SHOKO_ANILIST_URL=https://github.com/ShokoAnime/Shoko.Plugin.Anilist/releases/download/v1.5.3/AniList-v1.5.3-any.zip
ARG SHOKO_ANILIST_SHA256=13e0fb7529cfb247f13f01b655625ae85640c43840c6a72630b2d2781cb3e6e6d

RUN python3 - <<'PY'
import hashlib, os, pathlib, urllib.request, zipfile

items = [
    (os.environ["SHOKOFIN_URL"], os.environ["SHOKOFIN_SHA256"], pathlib.Path("/out/jellyfin/Shokofin_6.1.1.0")),
    (os.environ["OIDC_URL"], os.environ["OIDC_SHA256"], pathlib.Path("/out/jellyfin/SSO-OIDC-Authentication_2.1.0.1")),
    (os.environ["SHOKO_ANILIST_URL"], os.environ["SHOKO_ANILIST_SHA256"], pathlib.Path("/out/shoko/AniList")),
]

for url, expected_sha, dest in items:
    req = urllib.request.Request(url, headers={"User-Agent": "homelab-streaming-plugins-build/1.0"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = resp.read()
    actual_sha = hashlib.sha256(data).hexdigest()
    if actual_sha != expected_sha:
        raise RuntimeError(f"SHA256 mismatch for {url}: got {actual_sha}, expected {expected_sha}")
    tmp = pathlib.Path("/tmp/plugin.zip")
    tmp.write_bytes(data)
    dest.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(tmp) as zf:
        zf.extractall(dest)
    tmp.unlink()
    for p in dest.rglob("*"):
        os.chmod(p, 0o755 if p.is_dir() else 0o644)
    os.chmod(dest, 0o755)
PY

FROM scratch
COPY --from=extract /out /
