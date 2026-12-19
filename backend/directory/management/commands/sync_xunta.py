from pathlib import Path
from django.core.management.base import BaseCommand, CommandError
from django.core.exceptions import ValidationError
from directory.sync import download_rows, parse_csv, public_rows, prepare, make_plan, apply, summarize, ownership_confirmation_selection

class Command(BaseCommand):
    help = 'Compare Xunta CSV exports; dry run by default. New centers are inactive.'
    def add_arguments(self, parser):
        group = parser.add_mutually_exclusive_group(required=True)
        group.add_argument('--download', action='store_true')
        group.add_argument('--file', action='append', help='Repeat for multiple provincial CSVs')
        group.add_argument('--batch', type=int, help='Apply an already reviewed batch')
        parser.add_argument('--public-export', action='store_true', help='Only with --file: confirms that it was exported using the official public ownership filter')
        parser.add_argument('--apply', action='store_true')
        parser.add_argument('--ownership-only', action='store_true', help='Only confirm unknown ownership of existing teaching centers from a fresh verified export; no other changes or new centers.')
    def handle(self, *args, **opts):
        try:
            if opts['public_export'] and not opts['file']:
                raise ValueError('--public-export só se admite con --file.')
            if opts['batch']:
                if opts['ownership_only']:
                    raise ValueError('--ownership-only require unha nova exportación (--download ou --file).')
                if not opts['apply']:
                    raise ValueError('--batch require --apply')
                batch = apply(opts['batch'], 'shell')
                self.stdout.write(str(summarize(batch.plan)))
                return
            rows = download_rows() if opts['download'] else [row for filename in opts['file'] for row in parse_csv(Path(filename).read_bytes())]
            rows = public_rows(rows, verified_public_export=opts['public_export'])
            plan = make_plan(rows)
            self.stdout.write(str(summarize(plan)))
            if opts['ownership_only']:
                selection = ownership_confirmation_selection(plan)
                self.stdout.write(f"Titularidades pendentes confirmadas pola Xunta: {len(selection['modified'])}")
                if not opts['apply']:
                    self.stdout.write('Simulación: non se modificaron datos.')
                elif selection['modified']:
                    batch = prepare(rows, 'shell')
                    apply(batch.pk, 'shell', selection)
                    self.stdout.write(self.style.SUCCESS(f'Aplicada confirmación de titularidade {batch.pk}.'))
                else:
                    self.stdout.write('Non hai titularidades pendentes que confirmar.')
                return
            for item in plan['modified']:
                self.stdout.write(f"{item['code']}: {item['changes']}")
            if opts['apply']:
                batch = prepare(rows, 'shell')
                apply(batch.pk, 'shell')
                self.stdout.write(self.style.SUCCESS(f'Aplicada sincronización {batch.pk}'))
            else:
                self.stdout.write('Simulación: non se modificaron datos.')
        except (ValueError, ValidationError, OSError, LookupError) as exc:
            raise CommandError(str(exc)) from exc
