"""Full backup of one student's records as JSON, and restoring it into any account."""
import json
from datetime import timezone as utc_zone

from django.core.exceptions import ValidationError
from django.core.serializers.json import DjangoJSONEncoder
from django.db import models, transaction
from django.utils import timezone

from .registry import BACKUP_ORDER, BY_KEY

FORMAT = "dayline-backup-1"


def export(user):
    data = {"format": FORMAT, "made_at": timezone.now(), "records": {}}
    for key in BACKUP_ORDER:
        model = BY_KEY[key].model
        rows = []
        many = [f.name for f in model._meta.many_to_many]
        for obj in model.objects.of(user).order_by("pk").prefetch_related(*many):
            row = {f.attname: f.value_from_object(obj) for f in model._meta.concrete_fields
                   if f.name != "user"}
            row.update({name: [o.pk for o in getattr(obj, name).all()] for name in many})
            rows.append(row)
        data["records"][key] = rows
    return json.dumps(data, cls=DjangoJSONEncoder, ensure_ascii=False, indent=1)


@transaction.atomic
def restore(user, text):
    """Replace this student's records with the backup. All of it works, or none of it."""
    try:
        data = json.loads(text)
        records = data["records"]
        if data["format"] != FORMAT or not isinstance(records, dict):
            raise ValueError
    except (ValueError, KeyError, TypeError):
        raise ValidationError("This is not a Dayline backup file.")
    for key in reversed(BACKUP_ORDER):
        BY_KEY[key].model.objects.of(user).delete()
    made, later, total = {}, [], 0
    try:
        for key in BACKUP_ORDER:
            model = BY_KEY[key].model
            ids = made.setdefault(model, {})
            for row in records.get(key, []):
                obj, many = model(user=user), {}
                for f in model._meta.concrete_fields:
                    if f.name in ("user", "id") or f.attname not in row:
                        continue
                    value = row[f.attname]
                    if isinstance(f, models.ForeignKey):
                        if value is not None and f.related_model is model:
                            later.append((obj, f.attname, value))
                            value = None
                        elif value is not None:
                            value = made.get(f.related_model, {}).get(value)
                    else:
                        value = f.to_python(value)
                        if isinstance(f, models.DateTimeField) and value \
                                and timezone.is_naive(value):
                            value = value.replace(tzinfo=utc_zone.utc)
                    setattr(obj, f.attname, value)
                obj.clean_fields(exclude=["user"])
                obj.save()
                ids[row["id"]] = obj.pk
                total += 1
                for f in model._meta.many_to_many:
                    many[f.name] = row.get(f.name, [])
                if any(many.values()):
                    later.append((obj, many, None))
        for obj, what, value in later:
            if isinstance(what, dict):
                for name, old_ids in what.items():
                    related = made[type(obj)._meta.get_field(name).related_model]
                    getattr(obj, name).set([related[i] for i in old_ids if i in related])
            else:
                type(obj).objects.filter(pk=obj.pk).update(
                    **{what: made[type(obj)].get(value)})
    except (KeyError, TypeError, ValueError, AttributeError, ValidationError) as error:
        raise ValidationError(f"The backup could not be read, so nothing changed. ({error})")
    return total
