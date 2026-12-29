"""Write level actor batches using native templates or existing instance fields."""

from collections import defaultdict
from collections.abc import Mapping
from contextlib import ExitStack
from difflib import get_close_matches

from ._brief import brief
from .draft import _set_properties
from .errors import UsageError


_AXES = ("translation", "rotation", "scale")


def _invalid(message):
    return UsageError(code="work_placement_invalid", message=message)


def _catalog(work, opened, file, name):
    """Index only the selected native class. No global scan or cache across drafts."""
    key = ["actors", name]
    at = work._at(opened, key, file)

    def describe(path):
        response = work._check(work._client.asset.find(at=dict(at, key=path), want="rules"))
        rule = response.get("rule")
        if not isinstance(rule, Mapping) or response.get("next_page"):
            raise _invalid(f"{path}: inspect the native rules. {brief(response)}")
        return rule

    index = defaultdict(list)
    actor = describe(key)
    for owner in ("", *actor.get("default_components", {})):
        rule = describe(key + ["components", owner]) if owner else actor
        for group, fields in rule.get("fields", {}).items():
            for field in fields:
                index[field].append((owner, group))
    return index


def _implicit_owners(actor, owners):
    """Match the native default-component scope when the instance also exports editor helpers."""
    if len(owners) < 2:
        return owners
    components = actor.get("components", {})
    runtime = []
    for owner, group in owners:
        if owner:
            props = components.get(owner, {}).get("properties", {})
            flag = next((fields["bIsEditorOnly"] for fields in props.values() if "bIsEditorOnly" in fields), None)
            # A partial profile may not describe this distinction. Never infer it from a class name.
            if not isinstance(flag, Mapping) or not isinstance(flag.get("value"), bool):
                return owners
            if flag["value"]:
                continue
        runtime.append((owner, group))
    return runtime or owners


def _group(name, properties, index, actor):
    """Use the same implicit scope as creation. Explicit selectors address all editable fields."""
    grouped = {}
    for selector, value in properties.items():
        if isinstance(selector, str):
            field, owners = selector, _implicit_owners(actor, index.get(selector, []))
        elif isinstance(selector, tuple) and len(selector) == 2 and all(isinstance(v, str) for v in selector):
            owner, field = selector
            owners = [pair for pair in index.get(field, []) if pair[0] == owner]
        else:
            raise _invalid(f"{name}: use a field name or (component, field).")
        if len(owners) != 1:
            choices = owners or index.get(field) or get_close_matches(str(field), index)
            raise _invalid(f"{name}.{selector}: need one editable field. Owners/groups or nearby names: "
                           f"{choices}. Use (component, field), ('', field) for actor, or inspect full-profile rules.")
        owner, group = owners[0]
        target = grouped.setdefault(owner, {}).setdefault(group, {})
        if field in target:
            raise _invalid(f"{name}.{selector}: the same field was supplied twice.")
        target[field] = value
    return grouped


def _write_actor(actor, spec, name, index):
    for field in _AXES:
        if field in spec:
            transform = actor.setdefault("state", {}).setdefault("transform", {})
            transform.setdefault(field, {})["components"] = list(spec[field])
    if spec.get("properties"):
        grouped = _group(name, spec["properties"], index, actor)
        for owner, fields in grouped.items():
            dest = actor.setdefault("components", {}).setdefault(owner, {}) if owner else actor
            _set_properties(dest, fields)


def _index(actor, work, opened, path, name, catalogs):
    """Exported instances carry field declarations. Pending rows contain only
    user values, so use the same profile-specific native catalog as insertion.
    """
    index = defaultdict(list)
    declared = False
    components = actor.get("components", {})
    for owner, row in (("", actor), *components.items()):
        if row.get("$delete"):
            continue
        for group, fields in row.get("properties", {}).items():
            for field, prop in fields.items():
                if isinstance(prop, Mapping):
                    declared |= "kind" in prop
                    if "value" in prop and prop.get("editable", True):
                        index[field].append((owner, group))

    kind = actor.get("class")
    if declared or not isinstance(kind, str) or not kind:
        return index
    if kind not in catalogs:
        catalogs[kind] = _catalog(work, opened, path, name)
    for field, choices in catalogs[kind].items():
        for owner, group in choices:
            row = components.get(owner, {}) if owner else actor
            if row.get("$delete") or field in row.get("properties", {}).get(group, {}):
                continue
            index[field].append((owner, group))
    return index


def _templates(work, opened, kinds, file):
    """Keep UE's selection, canonical class and insertion file together."""
    unique = list(dict.fromkeys(kinds))
    if not unique:
        return {}
    rows = work.addable(opened, ["actors"], unique, file=file)
    if len(rows) != len(unique) or any(not row.get("entry") or row.get("needs") or row.get("choose") for row in rows):
        raise _invalid("Resolve the class selection with addable and draft.add. " + brief(rows))
    return dict(zip(unique, rows))


def _update(work, opened, actors, file, *, merge=False):
    # Actor names are local to a level. Inspect the actual shards before any write.
    if file is None:
        levels = work._client.draft(opened).root.get("levels", {})
        files = list(dict.fromkeys(f for level in levels.values() for f in level["actor_files"]))
    else:
        files = [file]
    found = set()
    selected = {}
    catalogs = {}
    # A merge is opt-in. Never infer a new class from a key or an omitted actor
    # from the remainder of the level. Compare resolved paths, not display names.
    types = {}
    if merge:
        kinds = []
        for name, spec in actors.items():
            if not isinstance(spec, Mapping):
                raise _invalid(f"{name}: use an actor specification.")
            if "type" in spec:
                if not isinstance(spec["type"], str) or not spec["type"].strip():
                    raise _invalid(f"{name}: supply a non-empty placeable class name.")
                kinds.append(spec["type"])
        types = _templates(work, opened, kinds, file)
    destination = next(iter(types.values()))["into"]["file"] if types else None
    target = None
    for path in files:
        doc = work._client.draft(opened, file=path)
        if path == destination:
            target = doc
        rows = doc.root.get("actors", {})
        keys = actors.keys() & rows.keys()
        if not keys:
            continue
        for name in sorted(keys):
            if name in found:
                raise _invalid(f"{name}: multiple actors. Choose file= from the level's actor_files.")
            found.add(name)
            spec = actors[name]
            if spec == {"$delete": True} and spec["$delete"] is True:
                rows[name] = {"$delete": True}
                continue
            row = rows[name]
            if merge and "type" in spec:
                template = types[spec["type"]]["entry"]
                declared = next(iter(template.values())).get("class")
                if not declared or declared != row.get("class"):
                    raise _invalid(f"{name}: existing class {row.get('class')!r} does not match "
                                   f"{spec['type']!r}. Keep the class or use a new key.")
            allowed = {*_AXES, "properties"}
            if merge:
                allowed.add("type")
            if (not isinstance(spec, Mapping) or not spec or spec.keys() - allowed
                    or not isinstance(spec.get("properties", {}), Mapping)):
                raise _invalid(f"{name}: use translation, rotation, scale, properties or {{'$delete': True}}.")
            if row.get("$delete"):
                raise _invalid(f"{name}: this actor is marked for deletion in the local draft.")
            index = _index(row, work, opened, path, name, catalogs) if spec.get("properties") else None
            _write_actor(row, spec, name, index)
        selected[path] = doc
    new = {name: spec for name, spec in actors.items() if name not in found}
    missing = sorted(name for name, spec in new.items() if not merge or "type" not in spec)
    if missing:
        raise _invalid(f"Missing from the selected draft: {missing[:6]}. Check the current actor keys and scope.")
    if new:
        if target is None:
            raise _invalid("Insertion file is outside the selected actor files. Reopen the level and select file=.")
        _validate_new(new)
        selected[destination] = target
    changed = []
    with ExitStack() as rollback:
        for doc in selected.values():
            before = doc._original
            if new and doc is target:
                _insert(work, opened, doc, destination, new, types)
            else:
                doc.save()
            if doc._original != before:
                rollback.callback(doc._replace, before)
                changed.append(doc.path)
        rollback.pop_all()
    return changed


def _validate_new(actors):
    for name, spec in actors.items():
        if not isinstance(name, str) or not name:
            raise _invalid("Use a non-empty actor key.")
        if not isinstance(spec, Mapping) or not isinstance(spec.get("type"), str) or not spec["type"]:
            raise _invalid(f"{name}: supply type with the placeable class name.")
        extra = spec.keys() - {"type", *_AXES, "properties"}
        if extra or not isinstance(spec.get("properties", {}), Mapping):
            raise _invalid(f"{name}: use type, translation, rotation, scale and properties. Extra: {extra}.")


def place(work, opened, actors, file, update):
    if not isinstance(actors, Mapping) or not actors:
        raise _invalid("Use {new_actor_name: dict(type=..., translation=..., properties=...)}.")
    work.notices = []
    if update:
        if not all(isinstance(name, str) and name for name in actors):
            raise _invalid("Use existing actor keys from the level.")
        return _update(work, opened, actors, file, merge=update == "merge")
    _validate_new(actors)
    types = _templates(work, opened, (spec["type"] for spec in actors.values()), file)
    # Use the insertion address from the same lookup as draft.add, even on a sharded level.
    file = next(iter(types.values()))["into"]["file"]
    document = work._client.draft(opened, file)
    return _insert(work, opened, document, file, actors, types)


def _insert(work, opened, document, file, actors, types):
    # Only one declaration per class needs to be visible for the native
    # descriptions. Large repeated batches must not be re-parsed per lookup.
    examples = {}
    for name, spec in actors.items():
        kind = spec["type"]
        if spec.get("properties") and kind not in examples:
            document.add(types[kind], name)
            examples[kind] = name

    with document._staged():
        catalogs = {kind: _catalog(work, opened, file, name) for kind, name in examples.items()}
        for name, spec in actors.items():
            kind = spec["type"]
            actor = (document.root["actors"][name] if examples.get(kind) == name
                     else document.add(types[kind], name))
            _write_actor(actor, spec, name, catalogs.get(kind))
    return document
