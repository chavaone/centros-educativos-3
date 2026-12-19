"""Field-level audit for ordinary ORM saves/deletes, including Django Admin."""
from contextlib import contextmanager
from contextvars import ContextVar
from django.db.models.signals import pre_save, post_save, pre_delete, post_delete
from django.dispatch import receiver
from .models import (Center, CenterEducation, CenterFeature, CenterChange, AnnualEducationOffer,
                     AnnualEducationLevel, AnnualEducationOption, AnnualFPProgram, AnnualFPFamily, AnnualFPVariant)

actor = ContextVar('directory_actor', default='shell')

@contextmanager
def audit_as(label):
    token = actor.set(str(label)[:150])
    try:
        yield
    finally:
        actor.reset(token)

class AuditMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response
    def __call__(self, request):
        with audit_as(request.user.get_username() if request.user.is_authenticated else 'anonymous'):
            return self.get_response(request)


def snapshot(obj):
    data = {}
    for field in obj._meta.concrete_fields:
        if field.name in ('id', 'updated_at', 'legacy_data'):
            continue
        value = getattr(obj, field.attname)
        if field.is_relation and value is not None:
            value = str(getattr(obj, field.name))
        if field.name == 'location' and value is not None:
            value = [value.x, value.y]
        if hasattr(value, 'isoformat'):
            value = value.isoformat()
        data[field.name] = value
    return data


def code_for(instance):
    if isinstance(instance, AnnualFPVariant):
        return instance.program.offer.center.code
    if isinstance(instance, Center):
        return instance.code
    if isinstance(instance, (AnnualEducationLevel, AnnualEducationOption, AnnualFPProgram, AnnualFPFamily, AnnualFPVariant)):
        return instance.offer.center.code
    return instance.center.code


def relevant(sender):
    return sender in (Center, CenterEducation, CenterFeature, AnnualEducationOffer,
                      AnnualEducationLevel, AnnualEducationOption, AnnualFPProgram, AnnualFPFamily, AnnualFPVariant)

@receiver(pre_save)
def remember(sender, instance, raw=False, using=None, **kwargs):
    if raw or not relevant(sender):
        return
    previous = sender.objects.using(using).filter(pk=instance.pk).first() if instance.pk else None
    instance._audit_before = snapshot(previous) if previous else {}

@receiver(post_save)
def record(sender, instance, raw=False, using=None, **kwargs):
    if raw or not relevant(sender):
        return
    persisted = sender.objects.using(using).get(pk=instance.pk)
    before = getattr(instance, '_audit_before', {})
    after = snapshot(persisted)
    changes = {k: {'before': before.get(k), 'after': v} for k, v in after.items() if k not in before or before[k] != v}
    if changes:
        CenterChange.objects.using(using).create(center_code=code_for(persisted), actor=actor.get(), entity=sender._meta.model_name, operation='update' if before else 'create', changes=changes)

@receiver(pre_delete)
def remember_delete(sender, instance, **kwargs):
    if relevant(sender):
        instance._audit_code = code_for(instance)
        instance._audit_before = snapshot(instance)

@receiver(post_delete)
def record_delete(sender, instance, using=None, **kwargs):
    if relevant(sender):
        CenterChange.objects.using(using).create(center_code=instance._audit_code, actor=actor.get(), entity=sender._meta.model_name, operation='delete', changes={k: {'before': v, 'after': None} for k, v in instance._audit_before.items()})
