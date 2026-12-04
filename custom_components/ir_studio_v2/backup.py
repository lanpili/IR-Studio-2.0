"""Admin-only full backup and atomic, non-overwriting restore."""

import gzip
import hmac
import json
import zlib
from hashlib import sha256
from io import BytesIO

from aiohttp.web import HTTPRequestEntityTooLarge, Response, json_response
from homeassistant.components.http import require_admin
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.http import KEY_HASS, HomeAssistantView

from .const import DOMAIN
from .groups import label, name_key
from .library import (
    BUNDLED_ID,
    MAX_CATALOGS,
    MAX_COMMANDS,
    identifier,
    normalize_document,
)
from .virtual import KINDS

URL = f"/api/{DOMAIN}/backup"
FORMAT = f"{DOMAIN}.backup"
MAX_UPLOAD = 16 * 1024 * 1024
MAX_DECODED = 128 * 1024 * 1024
COLLECTIONS = ("groups", "commands", "catalogs", "catalog_sources", "virtual")


def encode_backup(library):
    raw = json.dumps(
        {"format": FORMAT, "version": 1, "data": library},
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    ).encode()
    if len(raw) > MAX_DECODED:
        raise ValueError("backup_too_large")
    archive = gzip.compress(raw, compresslevel=6, mtime=0)
    if len(archive) > MAX_UPLOAD:
        raise ValueError("backup_too_large")
    return archive


def decode_backup(raw):
    try:
        if raw.startswith(b"\x1f\x8b"):
            with gzip.GzipFile(fileobj=BytesIO(raw)) as stream:
                raw = stream.read(MAX_DECODED + 1)
        if len(raw) > MAX_DECODED:
            raise ValueError("backup_too_large")
        document = json.loads(raw)
    except (
        OSError,
        EOFError,
        zlib.error,
        UnicodeError,
        json.JSONDecodeError,
        RecursionError,
    ) as err:
        raise ValueError("backup_invalid") from err
    if (
        not isinstance(document, dict)
        or document.get("format") != FORMAT
        or document.get("version") != 1
        or not isinstance(data := document.get("data"), dict)
        or not isinstance(data.get("virtual"), dict)
        or len(data["virtual"]) > 100
        or not isinstance(data.get("excluded"), list)
    ):
        raise ValueError("backup_invalid")
    safe = normalize_document(
        {
            "format": DOMAIN,
            "version": 2,
            **{key: data.get(key) for key in COLLECTIONS if key != "virtual"},
        }
    )
    safe["virtual"] = data["virtual"]
    safe["excluded"] = sorted({identifier(key) for key in data["excluded"]})
    return safe


def plan_restore(studio, current, backup, validator):
    """Compute what can be added and report conflicts without writing storage."""
    incoming = {
        **backup,
        "virtual": {},
    }
    # Validate the backup's own references before consulting the target library.
    for key, record in backup["virtual"].items():
        identifier(key)
        if not isinstance(record, dict) or record.get("kind") not in KINDS:
            raise ValueError("backup_invalid")
        identifier(record.get("device"))
        label(record.get("name"))
        for field in ("subtype", "group", "catalog"):
            if field in record and not isinstance(record[field], str):
                raise ValueError("backup_invalid")
        catalog = record.get("catalog")
        if (
            record["kind"] == "climate"
            and catalog != BUNDLED_ID
            and catalog not in backup["catalogs"]
        ):
            raise ValueError("invalid_catalog")
        actions = record.get("actions", {})
        if not isinstance(actions, dict):
            raise ValueError("backup_invalid")
        for uid in actions.values():
            identifier(uid)
        buttons = record.get("button_ids", {})
        if not isinstance(buttons, dict):
            raise ValueError("backup_invalid")
        for uid in buttons.values():
            identifier(uid)
        validated = validator(studio, backup, key, record, record)
        if validated.get("button_ids", {}) != buttons:
            raise ValueError("backup_invalid")
        incoming["virtual"][key] = validated

    conflicts = []
    merged = {field: {**current[field]} for field in COLLECTIONS}
    merged["excluded"] = sorted(set(current["excluded"]) | set(incoming["excluded"]))
    for kind in COLLECTIONS:
        for key, record in incoming[kind].items():
            if key in merged[kind] and merged[kind][key] != record:
                conflicts.append({"kind": kind, "id": key})
            else:
                merged[kind][key] = record

    def unique(values, kind):
        seen = set()
        for key, value in values:
            if value in seen:
                conflicts.append({"kind": kind, "id": key})
            seen.add(value)

    unique(((key, name_key(name)) for key, name in merged["groups"].items()), "groups")
    unique(
        (
            (key, (item["group"], name_key(item["name"])))
            for key, item in merged["commands"].items()
        ),
        "commands",
    )
    unique(
        (
            (key, uid)
            for key, item in merged["virtual"].items()
            for uid in item.get("button_ids", {}).values()
        ),
        "virtual",
    )
    for kind, limit in (
        ("commands", MAX_COMMANDS),
        ("catalogs", MAX_CATALOGS),
        ("virtual", 100),
    ):
        if len(merged[kind]) > limit:
            conflicts.append({"kind": kind, "id": "library_limit"})
    # Existing devices keep their bindings even when an exclusion in the file disagrees.
    for uid in set(incoming["excluded"]) - set(current["excluded"]):
        if any(record["device"] == uid for record in current["virtual"].values()):
            conflicts.append({"kind": "excluded", "id": uid})

    missing = [
        {"id": key, "name": record["name"], "emitter": record["device"]}
        for key, record in incoming["virtual"].items()
        if not (emitter := studio.blaster.get(record["device"]))
        or not emitter.present
        or not emitter.emitter
        or record["device"] in merged["excluded"]
    ]
    return merged, {
        "added": {
            kind: len(set(merged[kind]) - set(current[kind]))
            for kind in (*COLLECTIONS, "excluded")
        },
        "conflicts": conflicts[:100],
        "conflict_count": len(conflicts),
        "missing_emitters": missing,
    }


class BackupView(HomeAssistantView):
    """Transfer large backups over authenticated HTTP, independently of WS limits."""

    url = URL
    name = f"api:{DOMAIN}:backup"
    max_body_size = MAX_UPLOAD

    def __init__(self, get_studio, validator):
        self.get_studio = get_studio
        self.validator = validator

    @require_admin
    async def get(self, request):
        hass = request.app[KEY_HASS]
        try:
            studio = self.get_studio(hass)
            body = await hass.async_add_executor_job(encode_backup, studio.library.data)
        except (ValueError, HomeAssistantError) as err:
            return json_response({"error": str(err)}, status=400)
        return Response(
            body=body,
            content_type="application/gzip",
            headers={
                "Cache-Control": "no-store",
                "Content-Disposition": "attachment; filename=ir-studio-backup.json.gz",
            },
        )

    @require_admin
    async def post(self, request):
        hass = request.app[KEY_HASS]
        action = request.query.get("action")
        if action not in {"preview", "restore"}:
            return json_response({"error": "backup_invalid"}, status=400)
        try:
            studio = self.get_studio(hass)
            body = await request.read()
            backup = await hass.async_add_executor_job(decode_backup, body)
            digest = sha256(body).hexdigest()

            def token():
                return hmac.new(
                    studio.library.revision.encode(), digest.encode(), "sha256"
                ).hexdigest()

            if action == "preview":
                _, report = plan_restore(
                    studio, studio.library.data, backup, self.validator
                )
                return json_response({**report, "token": token()})

            previous = studio.library.data
            report = None

            def edit(library):
                nonlocal report
                if not hmac.compare_digest(
                    request.headers.get("X-IR-Studio-Preview", ""), token()
                ):
                    raise ValueError("backup_preview_changed")
                merged, report = plan_restore(studio, library, backup, self.validator)
                if report["conflict_count"]:
                    raise ValueError("backup_conflict")
                library.update(merged)

            await studio.library.change(edit, verify=True)
            studio.sync_restored(previous)
            return json_response(report)
        except HTTPRequestEntityTooLarge:
            return json_response({"error": "backup_too_large"}, status=413)
        except (ValueError, HomeAssistantError) as err:
            return json_response({"error": str(err)}, status=400)
