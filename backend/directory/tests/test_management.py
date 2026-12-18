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
                              Municipality, Province, ImportRun)
from directory.sync import parse_csv, make_plan, prepare, apply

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

class ManagementTests(TestCase):
    def setUp(self):
        p = Province.objects.create(code='27', name='Lugo')
        m = Municipality.objects.create(province=p, name='Lugo')
        self.center = Center.objects.create(code='27000010', name='CEIP Proba', municipality=m, location=Point(-7.55,43.01,srid=4326), private_notes='internal', locked_fields=['location'])
        self.user = get_user_model().objects.create_superuser(username='editor', password='test-password')
        self.client.force_login(self.user)
        self.year = AcademicYear.objects.create(start_year=2026, is_current=True)
        self.feature = Feature.objects.create(code='edixgal', name='E-Dixgal')
        self.level = EducationLevel.objects.create(code='prim', name='Primaria')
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
        self.assertEqual(self.client.post(self.url('features'), {k:'no','revision':self.rev()}, secure=True).status_code, 302)
        self.assertIs(self.center.features.get().value, False)
        self.assertEqual(CenterChange.objects.filter(center_code=self.center.code, entity='centerfeature').first().actor, 'editor')
        self.assertEqual(self.client.post(self.url('features'), {k:'','revision':self.rev()}, secure=True).status_code, 302)
        self.assertFalse(self.center.features.exists())
    def test_education_preserves_details(self):
        CenterEducation.objects.create(center=self.center, level=self.level, details={'existing': True})
        self.assertEqual(self.client.post(self.url('education'), {'levels':[self.level.pk], 'revision':self.rev()}, secure=True).status_code, 302)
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
        rows = csv_rows('27000010;CEIP Novo;Rúa Nova;Lugo;Lugo;27001;982000000;43.02;-7.56', '27000011;IES Novo;;Lugo;Lugo;;;;')
        plan = make_plan(rows)
        self.assertEqual(len(plan['modified']), 1)
        self.assertEqual(plan['protected'][0]['field'], 'location')
        batch = prepare(rows, 'editor')
        self.assertEqual(self.center.name, 'CEIP Proba')
        response = self.client.get(reverse('management:sync_detail', args=[batch.pk]), secure=True)
        self.assertContains(response, 'CEIP Novo')
        response = self.client.post(reverse('management:sync_detail', args=[batch.pk]), {}, secure=True)
        self.assertEqual(response.status_code, 302)
        self.center.refresh_from_db()
        self.assertEqual(self.center.name, 'CEIP Novo')
        self.assertAlmostEqual(self.center.location.x, -7.55)
        self.assertEqual(self.center.private_notes, 'internal')
        self.assertIs(self.center.features.get().value, False)
        self.assertFalse(Center.objects.get(code='27000011').active)
        self.assertEqual(ImportRun.objects.filter(kind='xunta').count(), 1)
        with self.assertRaises(ValueError): apply(batch.pk, 'editor')
    def test_sync_stale_plan_and_missing(self):
        rows = csv_rows('27000011;IES Novo;;Lugo;Lugo;;;;')
        batch = prepare(rows, 'editor')
        self.assertEqual(batch.plan['missing'][0]['code'], self.center.code)
        apply(batch.pk, 'editor')
        self.center.refresh_from_db()
        self.assertTrue(self.center.active)
        batch = prepare(csv_rows('27000010;CEIP A;;Lugo;Lugo;;;;'), 'editor')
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
