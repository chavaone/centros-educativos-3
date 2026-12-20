"""Persistent, positive-only offer comparisons, executed by the stack worker."""
import logging
from django.db import transaction
from django.db.models import F
from django.utils import timezone
from . import education_sync, general_sync, detail_sync
from .models import AcademicYear, EducationSyncJob

logger = logging.getLogger(__name__)
Status = EducationSyncJob.Status


def is_current_year(year):
    today = timezone.localdate()
    return year.is_current and year.start_year == (today.year if today.month >= 9 else today.year - 1)


@transaction.atomic
def enqueue(year, mode, targets, actor):
    # Serialize identical requests (e.g. double-click) for this academic year.
    year = AcademicYear.objects.select_for_update().get(pk=year.pk)
    if mode not in ('full', 'fp', 'general', 'detail'):
        raise ValueError('Tipo de descarga non recoñecido.')
    if mode == 'full':
        targets = list(general_sync.TARGETS)
    elif mode == 'fp':
        targets = []
    elif mode == 'detail':
        targets = ['deport']
    else:
        targets = sorted(set(targets))
        if not targets or any(t not in general_sync.TARGETS for t in targets):
            raise ValueError('Seleccione ensinanzas válidas.')
    if mode != 'fp' and not is_current_year(year):
        raise ValueError('O buscador só fornece a oferta do curso actual.')
    if mode == 'fp' and year.start_year not in education_sync.FP_SOURCES:
        raise ValueError('Non hai fontes de FP verificadas para este curso.')
    existing = EducationSyncJob.objects.filter(
        year=year, mode=mode, targets=targets, status__in=[Status.QUEUED, Status.RUNNING]
    ).first()
    if existing:
        return existing
    return EducationSyncJob.objects.create(
        year=year, mode=mode, targets=targets, created_by=actor,
        total=len(targets) + int(mode in ('full', 'fp')) + int(mode in ('full','detail')),
    )


@transaction.atomic
def claim():
    job = EducationSyncJob.objects.select_for_update(skip_locked=True).filter(status=Status.QUEUED).order_by('created_at', 'pk').first()
    if job is not None:
        job.status = Status.RUNNING
        job.started_at = timezone.now()
        job.completed = 0
        job.save(update_fields=['status', 'started_at', 'completed'])
    return job


def run_job(job):
    def progress():
        EducationSyncJob.objects.filter(pk=job.pk).update(completed=F('completed') + 1)

    rows, skipped, checksums, discovered = [], [], {}, []
    try:
        job.year.refresh_from_db()
        if job.mode != 'fp' and not is_current_year(job.year):
            raise ValueError('O curso actual cambiou. Prepare unha nova comparación.')
        if job.mode in ('full', 'fp'):
            try:
                found, warnings, hashes = education_sync.fetch_fp(job.year.start_year)
            except (OSError, ValueError):
                if job.mode == 'fp':
                    raise ValueError('Non se puido verificar a oferta de FP para este curso. Revise as fontes e volva comparar.')
                skipped.append({'code': 'FP', 'reason': 'Oferta FP non dispoñible ou non verificada; non se deduce ausencia de ensinanza.'})
            else:
                rows.extend(found); skipped.extend(warnings); checksums.update(hashes)
            progress()
        if job.targets:
            try:
                found, warnings, hashes = general_sync.fetch_general(job.year.start_year, job.targets, progress=progress)
            except (OSError, ValueError) as exc:
                if not checksums and job.mode not in ('full','detail'):
                    raise
                skipped.append({'code': 'Xunta', 'reason': str(exc) if isinstance(exc, ValueError) else 'Fonte temporalmente non dispoñible.'})
            else:
                discovered=found
                if job.mode!='detail':rows.extend(found);checksums.update(hashes)
                skipped.extend(warnings)
        if job.mode in ('full','detail'):
            found,warnings,hashes=detail_sync.fetch_details(job.year.start_year,discovered)
            rows.extend(found);skipped.extend(warnings);checksums.update(hashes)
            progress()
        if not checksums:
            raise ValueError('Non se verificou ningunha fonte.')
        # Commit the comparison and its link together. A process interruption
        # cannot leave an orphaned, duplicated comparison from this job.
        with transaction.atomic():
            if job.mode != 'fp':
                job.year.refresh_from_db()
                if not is_current_year(job.year):
                    raise ValueError('O curso actual cambiou. Prepare unha nova comparación.')
            batch = education_sync.prepare(job.year, rows, skipped, checksums, job.created_by)
            EducationSyncJob.objects.filter(pk=job.pk).update(
                status=Status.DONE, completed=job.total, finished_at=timezone.now(), batch=batch
            )
    except Exception as exc:
        logger.exception('Education comparison %s failed', job.pk)
        EducationSyncJob.objects.filter(pk=job.pk).update(
            status=Status.FAILED, finished_at=timezone.now(),
            error=str(exc) if isinstance(exc, ValueError) else 'Non se puido preparar a comparación. Consulte os rexistros do worker.'
        )
