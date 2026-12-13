from django.test import TestCase
from django.contrib.gis.geos import Point
from django.core.exceptions import ValidationError
from django.core.management import call_command
from tempfile import NamedTemporaryFile
from directory.models import Province, Municipality, Center, Feature, CenterFeature, AcademicYear
from directory.legacy import parse_legacy

class DirectoryTests(TestCase):
    def setUp(self):
        p=Province.objects.create(code='27',name='Lugo')
        m=Municipality.objects.create(province=p,name='Lugo')
        self.center=Center.objects.create(code='27000010',name='Centro de proba',municipality=m,location=Point(-7.55,43.01,srid=4326),private_notes='secret')
        self.year=AcademicYear.objects.create(start_year=2026,is_current=True)
        self.f=Feature.objects.create(code='edixgal',name='E-Dixgal')
    def test_feature_visibility_and_false(self):
        CenterFeature.objects.create(center=self.center,feature=self.f,year=self.year,value=False)
        private=Feature.objects.create(code='private',name='Interna',public=False)
        CenterFeature.objects.create(center=self.center,feature=private,year=self.year,value=True)
        r=self.client.get('/api/v1/catalog/');self.assertEqual(r.status_code,200)
        row=r.json()['centers'][0];self.assertEqual(row['features'],{'edixgal':False});self.assertNotIn('private_notes',row)
        self.assertEqual(self.client.get('/api/v1/catalog/',HTTP_IF_NONE_MATCH=r['ETag']).status_code,304)
    def test_invalid_values(self):
        for year,value in [(None,True),(self.year,'true')]:
            with self.assertRaises(ValidationError): CenterFeature.objects.create(center=self.center,feature=self.f,year=year,value=value)
    def test_radius(self):
        self.assertEqual(len(self.client.get('/api/v1/centers/?lat=43.01&lon=-7.55&radius=1').json()),1)
        self.assertEqual(len(self.client.get('/api/v1/centers/?lat=42&lon=-8&radius=1').json()),0)
        self.assertEqual(self.client.get('/api/v1/centers/?lat=NaN&lon=-8&radius=1').status_code,400)
    def test_inactive_not_public(self):
        self.center.active=False; self.center.save()
        self.assertEqual(self.client.get('/api/v1/centers/27000010/').status_code,404)
    def test_public_read_only(self):
        self.assertEqual(self.client.post('/api/v1/centers/',{}).status_code,405)
    def test_legacy_import(self):
        data='var raw_centers_db=[{cod:27001234,nome:"CEIP Proba",provincia:"Lugo",concello:"Lugo",coordenadas:{lat:43.01,lon:-7.55},ensinanzas:{prim:{}},servizos:["transporte"]}];'
        self.assertEqual(len(parse_legacy(data)),1)
        with NamedTemporaryFile(mode='w',suffix='.js') as f:
            f.write(data);f.flush();call_command('import_legacy',file=f.name)
            self.assertFalse(Center.objects.filter(code='27001234').exists())
            call_command('import_legacy',file=f.name,apply=True)
            c=Center.objects.get(code='27001234');self.assertEqual(c.education.get().level.code,'prim');self.assertFalse(c.features.exists())
            call_command('import_legacy',file=f.name,apply=True)
            self.assertEqual(Center.objects.filter(code='27001234').count(),1)
