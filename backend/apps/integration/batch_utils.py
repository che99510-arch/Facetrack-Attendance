"""
SQLite-safe batched upsert helpers (preserving PostgreSQL compatibility).

Django 4.2's ``bulk_create(update_conflicts=True)`` raises NotSupportedError on
SQLite even though PostgreSQL supports ON CONFLICT DO UPDATE. This module
implements a vendor-portable batched upsert that works identically on SQLite
and PostgreSQL:

  1. Deduplicates incoming rows in memory by composite ``lookup_fields``.
  2. Fetches existing rows in bounded chunks (``batch_size``) well below
     SQLite's 999-parameter variable ceiling.
  3. Inserts new rows via ``bulk_create(batch_size=...)`` and updates modified
     rows via ``bulk_update(batch_size=...)``.
  4. Falls back per-row ``update_or_create`` inside a savepoint if a concurrent
     insert triggers an ``IntegrityError``.
"""
from __future__ import annotations

from typing import Dict, Iterable, List, Sequence, Tuple

from django.db import IntegrityError, connection, transaction
from django.db.models import Model, Q


def all_fields_required(lookup_fields: Sequence[str], update_fields: Sequence[str]) -> List[str]:
    return list(dict.fromkeys(list(lookup_fields) + list(update_fields)))


def batched_upsert(
    model: type[Model],
    lookup_fields: Sequence[str],
    update_fields: Sequence[str],
    rows: Iterable[Dict],
    batch_size: int = 200,
    defaults: Dict | None = None,
    count_unchanged_as_updated: bool = False,
) -> Tuple[int, int, List[str], List[str]]:
    """
    Upsert ``rows`` into ``model`` safely on both SQLite and PostgreSQL.

    Args:
        model: Django model class.
        lookup_fields: Field names that uniquely identify a row (e.g.
            ``('institution_id', 'student_id')``).
        update_fields: Non-key fields to create and update on existing rows.
        rows: Iterable of dicts containing lookup fields + update fields.
        batch_size: Maximum chunk size per SQL batch (default 200; safe for SQLite).
        defaults: Optional extra fields applied on create AND update when absent.

    Returns:
        (created_count, updated_count, created_pks, updated_pks)
    """
    lookup_fields = tuple(lookup_fields)
    update_fields = tuple(update_fields)
    extra_defaults = dict(defaults or {})

    # Deduplicate incoming rows by lookup key (last write wins).
    deduped: Dict[Tuple, Dict] = {}
    for raw in rows:
        item = dict(extra_defaults)
        item.update(raw)
        key = tuple(item.get(f) for f in lookup_fields)
        if any(v is None or v == '' for v in key):
            continue
        deduped[key] = item

    if not deduped:
        return 0, 0, [], []

    keys = list(deduped.keys())
    existing_map: Dict[Tuple, Model] = {}

    # Chunked lookup — avoids SQLite SQLITE_MAX_VARIABLE_NUMBER limits.
    with transaction.atomic():
        for idx in range(0, len(keys), batch_size):
            chunk = keys[idx:idx + batch_size]
            q = Q()
            for key_tuple in chunk:
                q |= Q(**dict(zip(lookup_fields, key_tuple)))
            qs = model.objects.filter(q)
            for obj in qs:
                obj_key = tuple(getattr(obj, f) for f in lookup_fields)
                existing_map[obj_key] = obj

        to_create: List[Model] = []
        to_create_keys: List[Tuple] = []
        to_update: List[Model] = []
        created_pks: List[str] = []
        updated_pks: List[str] = []

        for key, item in deduped.items():
            obj = existing_map.get(key)
            if obj is None:
                to_create_keys.append(key)
                create_data = dict(item)
                for f in all_fields_required(lookup_fields, update_fields):
                    create_data.setdefault(f, None)
                to_create.append(model(**create_data))
            else:
                changed = False
                for f in update_fields:
                    if f in item and getattr(obj, f) != item[f]:
                        setattr(obj, f, item[f])
                        changed = True
                if changed:
                    to_update.append(obj)
                elif count_unchanged_as_updated:
                    updated_pks.append(str(obj.pk))

        # Batched bulk_create with IntegrityError savepoint fallback (SQLite + Postgres safe).
        if to_create:
            for idx in range(0, len(to_create), batch_size):
                batch_objs = to_create[idx:idx + batch_size]
                batch_keys = to_create_keys[idx:idx + batch_size]
                try:
                    with transaction.atomic():
                        created_objs = model.objects.bulk_create(batch_objs, batch_size=batch_size)
                        created_pks.extend(str(o.pk) for o in created_objs)
                except IntegrityError:
                    # Concurrent insert or unique-constraint edge case: per-row fallback.
                    for key in batch_keys:
                        item = deduped[key]
                        lkp = dict(zip(lookup_fields, key))
                        upd = {f: item[f] for f in update_fields if f in item}
                        obj, created = model.objects.update_or_create(
                            **lkp, defaults=upd,
                        )
                        if created:
                            created_pks.append(str(obj.pk))
                        else:
                            updated_pks.append(str(obj.pk))

        # Batched bulk_update for changed rows.
        if to_update and update_fields:
            for idx in range(0, len(to_update), batch_size):
                batch_objs = to_update[idx:idx + batch_size]
                model.objects.bulk_update(
                    batch_objs,
                    fields=list(update_fields),
                    batch_size=batch_size,
                )
                updated_pks.extend(str(o.pk) for o in batch_objs)

    return len(created_pks), len(updated_pks), created_pks, updated_pks


def db_backend_vendor() -> str:
    """Return active Django DB vendor string ('sqlite', 'postgresql', etc.)."""
    return getattr(connection, 'vendor', 'unknown')
