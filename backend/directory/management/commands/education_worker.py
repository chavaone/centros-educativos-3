"""Single PostgreSQL-backed download worker (no broker or extra database)."""
import time
from django.core.management.base import BaseCommand
from django.db import connection
from directory.education_jobs import claim, run_job, Status
from directory.models import EducationSyncJob


class Command(BaseCommand):
    help = 'Process pending education comparisons. Run as the dedicated stack service.'

    def handle(self, *args, **options):
        # A session lock prevents overlapping workers and makes recovering
        # interrupted jobs safe across container restarts.
        with connection.cursor() as cursor:
            cursor.execute('SELECT pg_try_advisory_lock(%s)', [361506049])
            if not cursor.fetchone()[0]:
                self.stdout.write('Another education worker is active.')
                return
        try:
            EducationSyncJob.objects.filter(status=Status.RUNNING).update(
                status=Status.QUEUED, started_at=None, completed=0
            )
            while True:
                job = claim()
                if job is None:
                    time.sleep(2)
                else:
                    self.stdout.write(f'Preparing education comparison {job.pk}.')
                    run_job(job)
        finally:
            connection.close()
