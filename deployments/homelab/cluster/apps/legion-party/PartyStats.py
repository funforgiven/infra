"""Read-only phBot telemetry. Configure the HTTPS destination in Config/PartyStats.json."""

import json
import re
import ssl
import threading
import time
from pathlib import Path
from urllib import error, parse, request

from phBot import (
    get_active_skills,
    get_character_data,
    get_config_dir,
    get_inventory,
    get_mastery,
    get_monsters,
    get_party,
    get_profile,
    get_storage,
    get_training_area,
    get_zone_name,
    log,
)

CONFIG = Path(get_config_dir()) / "PartyStats.json"
next_report = 0
worker = None
outcome = None
last_message = 0
WEAPONS = {
    "EU_SWORD": "Warrior",
    "EU_TSWORD": "Warrior",
    "EU_AXE": "Warrior",
    "EU_TSTAFF": "Wizard",
    "EU_STAFF": "Cleric",
    "EU_HARP": "Bard",
    "EU_DARKSTAFF": "Warlock",
    "EU_CROSSBOW": "Rogue",
    "EU_DAGGER": "Rogue",
    "CH_BLADE": "Blade",
    "CH_SWORD": "Sword",
    "CH_TBLADE": "Glaive",
    "CH_SPEAR": "Spear",
    "CH_BOW": "Bow",
}


def equipment(item):
    if item and item.get("name"):
        return item["name"] + (f" +{item['plus']}" if item.get("plus") else "")


def collect(me):
    bag = get_inventory() or {}
    slots = bag.get("items") or []
    weapon = slots[6] if len(slots) > 6 else None
    shield = slots[7] if len(slots) > 7 else None
    code = (weapon or {}).get("servername") or ""
    role = next(
        (
            role
            for family, role in WEAPONS.items()
            if code.startswith("ITEM_" + family + "_")
        ),
        None,
    )
    area = get_training_area() or {}
    party = {p["name"] for p in (get_party() or {}).values() if p.get("name")}
    data = {
        key: me.get(key)
        for key in (
            "name",
            "server",
            "level",
            "hp",
            "hp_max",
            "mp",
            "mp_max",
            "sp",
            "dead",
            "x",
            "y",
            "gold",
        )
    }
    data.update(
        version=1,
        at=int(time.time()),
        xp=me.get("current_exp"),
        max_xp=me.get("max_exp"),
        profile=get_profile(),
        camp=area.get("name"),
        radius=area.get("radius"),
        zone=get_zone_name(me["region"]),
        role=role,
        weapon=equipment(weapon),
        shield=equipment(shield),
        party_size=len(party | {me["name"]}),
        masteries={
            v["name"]: v["level"]
            for v in (get_mastery() or {}).values()
            if v.get("name") and v.get("level")
        },
        buffs=sorted(
            {v["name"] for v in (get_active_skills() or {}).values() if v.get("name")}
        ),
    )
    mobs = {}
    for mob in (get_monsters() or {}).values():
        name = (mob.get("name") or "").strip()
        if name:
            mobs[name] = mobs.get(name, 0) + 1
    data["mobs"] = sorted(mobs, key=mobs.get, reverse=True)[:4]
    if slots:
        capacity = bag.get("size") or len(slots)
        occupied = sum(
            1 for item in slots[13:capacity] if item and item.get("servername")
        )
        data["free_slots"] = max(0, capacity - 13 - occupied)
        data["durability"] = min(
            (
                i["durability"]
                for i in slots[:8]
                if i and isinstance(i.get("durability"), (int, float))
            ),
            default=None,
        )
        data["potions"] = {
            stat.lower(): sum(
                i.get("quantity", 0)
                for i in slots[13:]
                if i
                and re.match(
                    rf"^ITEM_(ETC_{stat}_POTION|(?:MALL|EVENT)_{stat}_SUPERSET)_",
                    i.get("servername") or "",
                )
            )
            for stat in ("HP", "MP")
        }
    storage = get_storage() or {}
    if storage.get("size") and storage.get("items"):
        data["bank_gold"] = storage.get("gold")
    return data


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def send(data):
    global outcome
    try:
        config = json.loads(CONFIG.read_text(encoding="utf-8-sig"))
        endpoint = config["endpoint"]
        url = parse.urlsplit(endpoint)
        if (
            url.scheme != "https"
            or not url.hostname
            or url.username
            or url.password
            or url.fragment
        ):
            raise ValueError("HTTPS endpoint required")

        def relative(name):
            return CONFIG.parent / config[name]

        token = relative("token_file").read_text(encoding="ascii").strip()
        if len(token) < 32:
            raise ValueError("missing publisher token")
        headers = {"Content-Type": "application/json", "X-Stats-Key": token}
        if config.get("kubernetes_proxy") is True:
            headers["Authorization"] = "Bearer " + token
        context = ssl.create_default_context(
            cafile=str(relative("ca_file")) if config.get("ca_file") else None
        )
        client = request.build_opener(
            NoRedirect(), request.HTTPSHandler(context=context)
        )
        req = request.Request(
            endpoint,
            json.dumps(data, allow_nan=False).encode(),
            headers=headers,
            method="POST",
        )
        with client.open(req, timeout=8) as response:
            outcome = "sent" if response.status in (200, 202, 204) else "rejected"
    except error.HTTPError as exc:
        outcome = f"HTTP {exc.code}"
    except (KeyError, TypeError, ValueError, OSError, RuntimeError) as exc:
        outcome = type(exc).__name__


def event_loop():
    global next_report, worker, last_message, outcome
    now = time.monotonic()
    if now < next_report or (worker and worker.is_alive()):
        return
    next_report = now + 20
    if outcome and outcome != "sent" and now - last_message >= 120:
        log("PartyStats: report unavailable (" + outcome + ")")
        last_message = now
    if not CONFIG.is_file():
        return
    try:
        me = get_character_data() or {}
        if me.get("name") and me.get("server") and me.get("level"):
            payload = collect(me)
            worker = threading.Thread(target=send, args=(payload,), daemon=True)
            worker.start()
    except Exception as exc:  # noqa: BLE001 - isolate phBot callback failures from the game loop
        outcome = type(exc).__name__
