"""Stable group and command identities, including Beta.2's name-based groups."""

from unicodedata import normalize
from uuid import NAMESPACE_URL, uuid4, uuid5

from .const import DOMAIN

NAME_LIMIT = 100


def label(value):
    if not isinstance(value, str):
        raise ValueError("invalid_name")
    value = normalize("NFC", value.strip())
    if not 1 <= len(value) <= NAME_LIMIT or any(
        ord(char) < 32 or 0xD800 <= ord(char) <= 0xDFFF for char in value
    ):
        raise ValueError("invalid_name")
    return value


def name_key(name):
    return normalize("NFC", name).casefold()


def group_for_name(data, name):
    needle = name_key(name)
    return next(
        (key for key, value in data["groups"].items() if name_key(value) == needle),
        None,
    )


def new_group(data, name, *, key=None):
    name = label(name)
    if group_for_name(data, name) is not None or key in data["groups"]:
        raise ValueError("group_exists")
    key = key or uuid4().hex
    data["groups"][key] = name
    return key


def get_group(data, key):
    if key not in data["groups"]:
        raise ValueError("group_unavailable")
    return data["groups"][key]


def resolve_group(data, group):
    """Accept a stable ID or the Beta.2 action's group name."""
    if group in data["groups"]:
        return group
    name = label(group)
    key = group_for_name(data, name)
    return key if key is not None else new_group(data, name)


def available_name(name, taken):
    """Generate a visible suffix when preserving pre-existing duplicate names."""
    if name_key(name) not in taken:
        return name
    index = 2
    while True:
        suffix = f" ({index})"
        candidate = name[: NAME_LIMIT - len(suffix)] + suffix
        if name_key(candidate) not in taken:
            return candidate
        index += 1


def migrate_groups(data):
    """Preserve every Beta.2 command ID, even when its display name collides."""
    if "groups" in data:
        return data
    data["groups"] = {}
    names_by_group = {}
    original_groups = {}
    for command in data["commands"].values():
        group = command["group"].strip()
        if group not in original_groups:
            taken = {name_key(value) for value in data["groups"].values()}
            name = available_name(group, taken)
            key = uuid5(NAMESPACE_URL, f"{DOMAIN}/groups/{name_key(name)}").hex
            data["groups"][key] = name
            original_groups[group] = key
            names_by_group[key] = set()
        key = original_groups[group]
        names = names_by_group[key]
        name = available_name(command["name"], names)
        names.add(name_key(name))
        command.update(group=key, name=name)
    return data


def group_commands(data, group):
    return {
        key: item for key, item in data["commands"].items() if item["group"] == group
    }


def put_command(data, key, group, name, signal):
    get_group(data, group)
    name = label(name)
    needle = name_key(name)
    if any(
        other != key and name_key(item["name"]) == needle
        for other, item in group_commands(data, group).items()
    ):
        raise ValueError("command_exists")
    data["commands"][key] = {"name": name, "group": group, "signal": signal}


def require_command(data, key):
    if key not in data["commands"]:
        raise ValueError("command_unavailable")
    return data["commands"][key]


def guard_delete(data, keys):
    keys = set(keys)
    if any(
        keys.intersection(item.get("actions", {}).values())
        for item in data["virtual"].values()
    ):
        raise ValueError("command_in_use")
