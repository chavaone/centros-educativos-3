import json
from io import StringIO
from tempfile import NamedTemporaryFile
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.contrib.gis.geos import Point
from django.core.management import call_command, CommandError
from django.test import TestCase, SimpleTestCase
from django.urls import reverse
from directory.models import (AcademicYear, Center, CenterChange, CenterEducation,
                              CenterFeature, DirectorySync, EducationLevel, Feature,
                              Municipality, Province, ImportRun, Ownership, CenterType)
from directory.sync import (parse_csv, make_plan, prepare, apply, public_rows, allowed_selection,
                            public_export_link, download_province, teaching_exclusion)

HEADER = 'Código;Nome;Enderezo;Concello;Provincia;Cód. postal;Teléfono;COORDENADA_X;COORDENADA_Y\n'

def csv_rows(*rows):
    return parse_csv((HEADER + '\n'.join(rows) + '\n').encode())

class ParserTests(SimpleTestCase):
    def test_historical_export_columns_and_axes(self):
        rows = csv_rows('27000010;CEIP Test;Rúa Nova;Lugo;Lugo;27001;982000000;43,01;-7,55',
                        '27000011;IES Test;;Lugo;Lugo;;;-7.55;43.01')
        self.assertEqual(rows[0]['location'], [-7.55, 43.01])
        self.assertEqual(rows[1]['location'], [-7.55, 43.01])
        self.assertEqual(rows[0]['center_type'], 'CEIP')
        self.assertNotIn('address', rows[1])
    def test_teaching_scope_types_and_codes(self):
        data = ('Código;Nome;Concello;Provincia;Tipo;Titularidade\n'
                '36019621;ES de Conservación;Pontevedra;Pontevedra;ES;Público\n'
                '27011615;Cen. Pub. Mestre José Rábade Arias;Rábade;Lugo;Cen. Pub.;Público\n'
                '36006511;Cen. Pub. Avelino Montero;Pontevedra;Pontevedra;CP;Público\n'
                '27021037;ESMU Municipal;Friol;Lugo;ESMU;Público\n'
                '36024951;Cen. Pub. Escola Galega do Deporte;Pontevedra;Pontevedra;Cen. Pub.;Público\n'
                '15027812;ESCO Náutico;Ribeira;A Coruña;ESCO;Público\n'
                '27016558;CMUS Profesional Xoán Montes;Lugo;Lugo;CMUS;Público\n'
                '27029999;CMUS Municipal;Lugo;Lugo;CMUS;Público\n'
                '27012024;EFOG de Sarria;Sarria;Lugo;EFOG;Público\n'
                '27029997;EEI Municipal;Lugo;Lugo;EEI;Público\n'
                '27029998;Centro descoñecido;Lugo;Lugo;XYZ;Público\n').encode()
        rows = public_rows(parse_csv(data))
        self.assertEqual([r['code'] for r in rows if teaching_exclusion(r) is None],
                         ['36019621', '27011615', '36006511', '27016558'])
        self.assertEqual(rows[1]['center_type'], 'CP')
        self.assertIn('XYZ', rows[-1]['warnings'][0])

    def test_invalid_export(self):
        for raw in (b'<html>Access denied</html>', b'codigo;nome;provincia;concello\n',
                    (HEADER+'15000010;A;;Lugo;Lugo;;;;\n').encode(),
                    (HEADER+'27000010;A;;Lugo;Lugo;;;;\n27000010;B;;Lugo;Lugo;;;;\n').encode()):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                parse_csv(raw)
    def test_invalid_coordinates_are_not_proposed(self):
        row = csv_rows('27000010;CEIP Test;;Lugo;Lugo;;;400000;4800000')[0]
        self.assertNotIn('location', row)
        self.assertTrue(row['warnings'])
    def test_cp1252_and_comma(self):
        data = 'Código,Nome,Provincia,Concello,Enderezo,Latitude,Lonxitude\n27000010,CEIP Coruña,Lugo,Lugo,"Rúa, 2",43.01,-7.55\n'.encode('cp1252')
        row = parse_csv(data)[0]
        self.assertEqual(row['address'], 'Rúa, 2')
        self.assertEqual(row['location'], [-7.55, 43.01])

def public_csv_rows(*rows):
    return public_rows(csv_rows(*rows), verified_public_export=True)

class PublicFilterTests(SimpleTestCase):
    def test_explicit_ownership_and_unknown_rejection(self):
        data = ('Código;Nome;Concello;Provincia;Titularidade\n'
                '27000010;CEIP A;Lugo;Lugo;Público\n'
                '27000011;CPR B;Lugo;Lugo;Privado\n'
                '27000012;CPR C;Lugo;Lugo;Concertado\n').encode()
        rows = parse_csv(data)
        self.assertEqual([r['code'] for r in public_rows(rows)], ['27000010'])
        with self.assertRaises(ValueError):
            public_rows(csv_rows('27000010;CEIP A;;Lugo;Lugo;;;;'))
        with self.assertRaises(ValueError):
            public_rows(rows, verified_public_export=True)
    def test_public_export_link_requires_verified_filter(self):
        html = b'<select name="titularidade"><option value="1" selected>Publico</option></select><p>178 elementos atopados</p><a href="BuscaCentros.do?titularidade=1&amp;provincia=27&amp;d-148912-e=1">CSV</a>'
        url, count = public_export_link(html, 'https://www.edu.xunta.gal/centroseducativos/BuscaCentros.do', '27', '1')
        self.assertEqual(count, 178)
        self.assertIn('titularidade=1', url)
        with self.assertRaises(ValueError):
            public_export_link(html.replace(b' selected', b''), 'https://www.edu.xunta.gal/centroseducativos/BuscaCentros.do', '27', '1')
        with self.assertRaises(ValueError):
            public_export_link(html.replace(b'titularidade=1', b'titularidade=2'), 'https://www.edu.xunta.gal/centroseducativos/BuscaCentros.do', '27', '1')
    def test_filtered_download_cross_references_codes(self):
        from unittest.mock import patch, MagicMock
        raw = (HEADER + '27000010;CEIP A;;Lugo;Lugo;;;;\n27000011;CPR B;;Lugo;Lugo;;;;\n').encode()
        response = MagicMock(); response.__enter__.return_value.read.return_value = raw
        with patch('directory.sync.urlopen', return_value=response), patch('directory.sync.download_public_export', return_value=public_csv_rows('27000010;CEIP A;;Lugo;Lugo;;;;')):
            self.assertEqual([r['code'] for r in download_province('27', '003')], ['27000010'])

class ManagementTests(TestCase):
    def setUp(self):
        p = Province.objects.create(code='27', name='Lugo')
        m = Municipality.objects.create(province=p, name='Lugo')
        self.center = Center.objects.create(code='27000010', name='CEIP Proba', municipality=m, location=Point(-7.55,43.01,srid=4326), private_notes='internal', locked_fields=['location'])
        self.user = get_user_model().objects.create_superuser(username='editor', password='test-password')
        self.client.force_login(self.user)
        self.year = AcademicYear.objects.create(start_year=2026, is_current=True)
        self.feature = Feature.objects.get(code='edixgal')
        self.level = EducationLevel.objects.get(code='prim')
    def url(self, tab='general'):
        return reverse('management:center', args=[self.center.code]) + '?tab=' + tab
    def rev(self):
        return str(CenterChange.objects.filter(center_code=self.center.code).first().pk)
    def test_management_pages(self):
        for url in [reverse('management:home'), reverse('management:create'), reverse('management:sync')] + [self.url(tab) for tab in ['general','location','education','features','history']]:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url, secure=True).status_code, 200)
        self.assertContains(self.client.get(reverse('management:centers')+'?q=Proba', secure=True), self.center.name)
        self.assertNotContains(self.client.get(reverse('management:centers')+'?q=Nonexistent', secure=True), self.center.name)
    def test_permission_and_csrf(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.url(), secure=True).status_code, 302)
        viewer = get_user_model().objects.create_user(username='viewer', is_staff=True)
        self.client.force_login(viewer)
        self.assertEqual(self.client.get(self.url(), secure=True).status_code, 403)
        viewer.user_permissions.add(Permission.objects.get(codename='view_center'))
        self.assertEqual(self.client.get(self.url(), secure=True).status_code, 200)
        self.assertEqual(self.client.post(self.url(), {}, secure=True).status_code, 403)
        self.assertEqual(self.client.get(reverse('management:sync'), secure=True).status_code, 403)
        from django.test import Client
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        self.assertEqual(client.post(self.url(), {}, secure=True).status_code, 403)
    def test_feature_tri_state_and_audit(self):
        k = 'f_' + str(self.feature.pk)
        blanks = {'f_' + str(f.pk): '' for f in Feature.objects.all()}
        self.assertEqual(self.client.post(self.url('features'), {**blanks,k:'no','revision':self.rev()}, secure=True).status_code, 302)
        self.assertIs(self.center.features.get().value, False)
        self.assertEqual(CenterChange.objects.filter(center_code=self.center.code, entity='centerfeature').first().actor, 'editor')
        self.assertEqual(self.client.post(self.url('features'), {**blanks,k:'','revision':self.rev()}, secure=True).status_code, 302)
        self.assertFalse(self.center.features.exists())
    def test_education_preserves_details(self):
        CenterEducation.objects.create(center=self.center, level=self.level, details={'existing': True})
        self.assertEqual(self.client.post(self.url('education'), {'levels':[self.level.pk], 'revision':self.rev(), 'year_id': self.year.pk, 'status': 'partial'}, secure=True).status_code, 302)
        self.assertEqual(self.center.education.get().details, {'existing': True})
    def test_stale_edit_refused(self):
        rev = self.rev()
        self.center.name = 'Novo nome'; self.center.save()
        response = self.client.post(self.url('features'), {'f_'+str(self.feature.pk):'yes', 'revision':rev}, secure=True)
        self.assertContains(response, 'Recargue a ficha')
        self.assertFalse(self.center.features.exists())
    def test_numeric_location_and_lock(self):
        response = self.client.post(self.url('location'), {'use_coordinates':'on', 'latitude':'43.02', 'longitude':'-7.56', 'protect':'on', 'revision':self.rev()}, secure=True)
        self.assertEqual(response.status_code, 302)
        self.center.refresh_from_db()
        self.assertAlmostEqual(self.center.location.y, 43.02)
        self.assertIn('location', self.center.locked_fields)
    def test_sync_preview_and_apply(self):
        self.center.phone = 'old'; self.center.save()
        CenterFeature.objects.create(center=self.center, feature=self.feature, year=self.year, value=False)
        rows = public_csv_rows('27000010;CEIP Novo;Rúa Nova;Lugo;Lugo;27001;982000000;43.02;-7.56', '27000011;IES Novo;;Lugo;Lugo;;;;')
        plan = make_plan(rows)
        self.assertEqual(len(plan['modified']), 1)
        self.assertEqual(plan['protected'][0]['field'], 'location')
        batch = prepare(rows, 'editor')
        self.assertEqual(self.center.name, 'CEIP Proba')
        response = self.client.get(reverse('management:sync_detail', args=[batch.pk]), secure=True)
        self.assertContains(response, 'CEIP Novo')
        response = self.client.post(reverse('management:sync_detail', args=[batch.pk]), allowed_selection(batch.plan), secure=True)
        self.assertEqual(response.status_code, 302)
        self.center.refresh_from_db()
        self.assertEqual(self.center.name, 'CEIP Novo')
        self.assertEqual(self.center.ownership.code, 'public')
        self.assertAlmostEqual(self.center.location.x, -7.55)
        self.assertEqual(self.center.private_notes, 'internal')
        self.assertIs(self.center.features.get().value, False)
        self.assertFalse(Center.objects.get(code='27000011').active)
        self.assertEqual(ImportRun.objects.filter(kind='xunta').count(), 1)
        with self.assertRaises(ValueError): apply(batch.pk, 'editor')
    def test_sync_confirms_legacy_ownership_and_public_catalog(self):
        kind, _ = CenterType.objects.get_or_create(code='CEIP', defaults={'name':'CEIP'})
        self.center.center_type = kind
        self.center.save()
        # A legacy center with a valid type but unknown ownership was not public.
        def catalog_codes():
            return {row['code'] for row in self.client.get('/api/v1/catalog/', secure=True).json()['centers']}
        self.assertNotIn(self.center.code, catalog_codes())
        rows = public_csv_rows('27000010;CEIP Proba;;Lugo;Lugo;;;;')
        batch = prepare(rows, 'editor')
        self.assertEqual(batch.plan['modified'][0]['changes'], {'ownership': {'before': None, 'after': 'public'}})
        self.assertContains(self.client.get(reverse('management:sync_detail', args=[batch.pk]), secure=True), 'data-confirm-ownership')
        apply(batch.pk, 'editor', {'new': [], 'modified': [self.center.code + ':ownership']})
        self.center.refresh_from_db()
        self.assertEqual(self.center.ownership.code, 'public')
        self.assertIn(self.center.code, catalog_codes())
        self.assertEqual(make_plan(rows)['modified'], [])
    def test_ownership_only_command_leaves_other_data_unchanged(self):
        private = Ownership.objects.create(code='private', name='Privado')
        fields = {'municipality': self.center.municipality}
        conflict = Center.objects.create(code='27000012', name='CEIP Conflito', ownership=private, **fields)
        missing = Center.objects.create(code='27000013', name='CEIP Ausente', **fields)
        locked = Center.objects.create(code='27000014', name='CEIP Protexido', locked_fields=['ownership'], **fields)
        excluded = Center.objects.create(code='27021037', name='ESMU Municipal', **fields)
        rows = public_csv_rows('27000010;CEIP Novo;Rúa Nova;Lugo;Lugo;;;;',
                               '27000011;CEIP Novo;;Lugo;Lugo;;;;',
                               '27000012;CEIP Conflito;;Lugo;Lugo;;;;',
                               '27000014;CEIP Protexido;;Lugo;Lugo;;;;',
                               '27021037;ESMU Municipal;;Lugo;Lugo;;;;')
        from unittest.mock import patch
        with patch('directory.management.commands.sync_xunta.download_rows', return_value=rows):
            output = StringIO()
            call_command('sync_xunta', download=True, ownership_only=True, stdout=output)
            self.assertIn('Titularidades pendentes confirmadas pola Xunta: 1', output.getvalue())
            self.center.refresh_from_db()
            self.assertIsNone(self.center.ownership)
            call_command('sync_xunta', download=True, ownership_only=True, apply=True, stdout=StringIO())
            call_command('sync_xunta', download=True, ownership_only=True, apply=True, stdout=StringIO())
        self.center.refresh_from_db()
        self.assertEqual(self.center.ownership.code, 'public')
        self.assertEqual(self.center.name, 'CEIP Proba')
        self.assertEqual(self.center.address, '')
        self.assertFalse(Center.objects.filter(code='27000011').exists())
        conflict.refresh_from_db()
        self.assertEqual(conflict.ownership.code, 'private')
        for c in (missing, locked, excluded):
            c.refresh_from_db()
            self.assertIsNone(c.ownership)
        self.assertEqual(DirectorySync.objects.filter(applied_at__isnull=False).count(), 1)
    def test_sync_stale_plan_and_missing(self):
        rows = public_csv_rows('27000011;IES Novo;;Lugo;Lugo;;;;')
        batch = prepare(rows, 'editor')
        self.assertEqual(batch.plan['missing'][0]['code'], self.center.code)
        apply(batch.pk, 'editor')
        self.center.refresh_from_db()
        self.assertTrue(self.center.active)
        batch = prepare(public_csv_rows('27000010;CEIP A;;Lugo;Lugo;;;;'), 'editor')
        self.center.name = 'Manual'; self.center.save()
        with self.assertRaises(ValueError): apply(batch.pk, 'editor')
        self.center.refresh_from_db(); self.assertEqual(self.center.name, 'Manual')
    def test_import_feature_command(self):
        with NamedTemporaryFile(mode='w', suffix='.csv') as f:
            f.write('code,feature,value\n27000010,edixgal,false\n'); f.flush()
            call_command('import_features', f.name, year=2026, stdout=StringIO())
            self.assertFalse(self.center.features.exists())
            call_command('import_features', f.name, year=2026, apply=True, stdout=StringIO())
            self.assertIs(self.center.features.get().value, False)

    def test_selected_changes_only(self):
        self.center.phone = 'old'; self.center.save()
        rows = public_csv_rows('27000010;CEIP Novo;Rúa Nova;Lugo;Lugo;27001;982000000;43.02;-7.56', '27000011;IES Novo;;Lugo;Lugo;;;;', '27000012;CEIP Outro;;Lugo;Lugo;;;;')
        batch = prepare(rows, 'editor')
        url = reverse('management:sync_detail', args=[batch.pk])
        self.assertContains(self.client.get(url, secure=True), 'Marcar todos')
        self.assertContains(self.client.post(url, {}, secure=True), 'Seleccione polo menos un cambio')
        invalid = {'modified': ['27000010:location'], 'new': []}
        self.assertContains(self.client.post(url, invalid, secure=True), 'non pertencen')
        selection = {'modified': ['27000010:phone'], 'new': ['27000011']}
        self.assertEqual(self.client.post(url, selection, secure=True).status_code, 302)
        self.center.refresh_from_db(); batch.refresh_from_db()
        self.assertEqual(self.center.phone, '982000000')
        self.assertEqual(self.center.name, 'CEIP Proba')
        self.assertEqual(self.center.address, '')
        self.assertFalse(Center.objects.filter(code='27000012').exists())
        created = Center.objects.get(code='27000011')
        self.assertEqual(created.ownership.code, 'public')
        self.assertFalse(created.active)
        self.assertEqual(batch.applied_selection, selection)
        self.assertEqual(ImportRun.objects.get(kind='xunta').summary['applied_fields'], 1)
    def test_teaching_scope_excludes_new_and_existing(self):
        excluded = Center.objects.create(code='27021037', name='ESMU anterior', municipality=self.center.municipality)
        rows = public_csv_rows('27000010;CEIP Novo;;Lugo;Lugo;;;;',
                               '27021037;ESMU Municipal de Friol;;Friol;Lugo;;;;',
                               '27012024;EFOG de Sarria;;Sarria;Lugo;;;;',
                               '27011615;Cen. Pub. Mestre José Rábade Arias;;Rábade;Lugo;;;;')
        batch = prepare(rows, 'editor')
        self.assertEqual([item['code'] for item in batch.plan['new']], ['27011615'])
        self.assertEqual([item['code'] for item in batch.plan['modified']], ['27000010'])
        self.assertEqual([item['code'] for item in batch.plan['excluded']], ['27012024', '27021037'])
        self.assertFalse(batch.plan['missing'])
        self.assertContains(self.client.get(reverse('management:sync_detail', args=[batch.pk]), secure=True), 'Centros excluídos')
        old = DirectorySync.objects.create(created_by='editor', checksum='b'*64, rows=batch.rows, plan=dict(batch.plan, scope='public'))
        with self.assertRaisesRegex(ValueError, 'versión anterior'):
            apply(old.pk, 'editor')
        apply(batch.pk, 'editor')
        excluded.refresh_from_db()
        self.assertEqual(excluded.name, 'ESMU anterior')
        self.assertTrue(excluded.active)
        self.assertFalse(Center.objects.filter(code='27012024').exists())
        self.assertEqual(Center.objects.get(code='27011615').center_type.code, 'CP')

    def test_only_public_rows_and_old_batch_rejection(self):
        private = Ownership.objects.create(code='private', name='Privado')
        Center.objects.create(code='27000012', name='CPR Proba', municipality=self.center.municipality, ownership=private)
        rows = public_csv_rows('27000010;CEIP A;;Lugo;Lugo;;;;') + [dict(csv_rows('27000013;CPR B;;Lugo;Lugo;;;;')[0], ownership='private')]
        batch = prepare(rows, 'editor')
        self.assertEqual(len(batch.rows), 1)
        self.assertFalse(batch.plan['missing'])
        self.assertFalse(batch.plan['new'])
        old = DirectorySync.objects.create(created_by='editor', checksum='a'*64, rows=batch.rows, plan={k:v for k,v in batch.plan.items() if k != 'scope'})
        with self.assertRaisesRegex(ValueError, 'versión anterior'):
            apply(old.pk, 'editor')
    def test_feature_definition_management(self):
        url = reverse('management:features')
        self.assertContains(self.client.get(url, secure=True), 'E-Dixgal')
        add = reverse('management:feature_create')
        self.assertContains(self.client.get(add, secure=True), 'Nova característica')
        data = {'code':'quenda','name':'Quenda','name_es':'Jornada','kind':'choice','choices':'Continua\nPartida','per_year':'on','public':'on','order':10}
        self.assertEqual(self.client.post(add, data, secure=True).status_code, 302)
        feature = Feature.objects.get(code='quenda')
        self.assertEqual(feature.choices, ['Continua', 'Partida'])
        edit = reverse('management:feature_edit', args=[feature.pk])
        self.assertContains(self.client.get(edit, secure=True), 'Partida')
        data['name'] = 'Xornada'
        self.assertEqual(self.client.post(edit, data, secure=True).status_code, 302)
        feature.refresh_from_db(); self.assertEqual(feature.name, 'Xornada')
        CenterFeature.objects.create(center=self.center, feature=feature, year=self.year, value='Continua')
        data['choices'] = 'Partida'
        self.assertContains(self.client.post(edit, data, secure=True), 'Non elimine opcións xa utilizadas')
        delete = reverse('management:feature_delete', args=[feature.pk])
        self.assertEqual(self.client.post(delete, {}, secure=True).status_code, 302)
        self.assertTrue(Feature.objects.filter(pk=feature.pk).exists())
    def test_center_form_hides_ownership(self):
        from directory.management_forms import CenterForm, FilterForm
        self.assertNotIn('ownership', CenterForm(instance=self.center).fields)
        self.assertNotIn('ownership', FilterForm().fields)
        data = {'code':'27000015','name':'CEIP Novo','municipality':self.center.municipality_id}
        response = self.client.post(reverse('management:create'), data, secure=True)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Center.objects.get(code='27000015').ownership.code, 'public')
