from datetime import timedelta

from celery import shared_task
from django.utils import timezone

from . import services


@shared_task
def send_reminders():
    return services.run()


@shared_task
def empty_old_bin():
    """Deleted records can be restored for 30 days, then they are gone."""
    from django.contrib.contenttypes.models import ContentType

    from apps.core.models import Attachment
    from apps.core.registry import MODULES
    limit = timezone.now() - timedelta(days=30)
    for module in reversed(MODULES):
        rows = module.model.objects.filter(deleted_at__lt=limit)
        ids = list(rows.values_list("pk", flat=True))
        for item in Attachment.objects.filter(
                content_type=ContentType.objects.get_for_model(module.model), object_id__in=ids):
            item.file.delete(save=False)
            item.delete()
        rows.delete()
