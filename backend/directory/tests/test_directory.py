from django.test import TestCase
from django.urls import reverse
from django.contrib.auth import get_user_model
from django.contrib.gis.geos import Point
from django.core.exceptions import ValidationError
from django.core.management import call_command
from tempfile import NamedTemporaryFile
from directory.models import Province, Municipality, Center, CenterType, Ownership, Feature, CenterFeature, AcademicYear
from directory.legacy import parse_legacy

class DirectoryTests(TestCase):
    def setUp(self):
        p=Province.objects.create(code='27',name='Lugo')
        m=Municipality.objects.create(province=p,name='Lugo')
        self.center=Center.objects.create(code='27000010',name='Centro de proba',municipality=m,ownership=Ownership.objects.create(code='public',name='Público'),center_type=CenterType.objects.create(code='CEIP',name='CEIP'),location=Point(-7.55,43.01,srid=4326),private_notes='secret')
        self.year=AcademicYear.objects.create(start_year=2026,is_current=True)
        self.f=Feature.objects.get(code='edixgal')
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
    def test_radius_not_supported(self):
        for url in ('/api/v1/centers/?lat=43.01&lon=-7.55&radius=1','/api/v1/catalog/?lat=43','/api/v1/centers/?address=example'):
            response=self.client.get(url)
            self.assertEqual(response.status_code,400)
            self.assertEqual(response.json()['error']['code'],'invalid_filter')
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

    def test_legacy_scientific_codes(self):
        rows = parse_legacy('var raw_centers_db=[{cod:27006e3},{cod:32006e3},{cod:15016e3}];')
        self.assertEqual([row['cod'] for row in rows], ['27006000', '32006000', '15016000'])
        self.assertEqual(parse_legacy('[{cod:"27006000"}]')[0]['cod'], '27006000')
        for data in ('[{cod:27006000.5}]', '[{cod:NaN}]', '[{cod:Infinity}]',
                     '[{cod:true}]', '[{cod:2700600}]', '[{}]'):
            with self.subTest(data=data), self.assertRaisesRegex(ValueError, 'Invalid center code'):
                parse_legacy(data)
        with self.assertRaisesRegex(ValueError, 'Duplicate center code'):
            parse_legacy('[{cod:27006e3},{cod:"27006000"}]')

    def test_legacy_import_scientific_code(self):
        data = 'var raw_centers_db=[{cod:27006e3,nome:"CEIP Proba",provincia:"Lugo",concello:"Lugo",coordenadas:{lat:43.01,lon:-7.55},ensinanzas:{prim:{}}}];'
        with NamedTemporaryFile(mode='w', suffix='.js') as f:
            f.write(data)
            f.flush()
            call_command('import_legacy', file=f.name)
            self.assertFalse(Center.objects.filter(code='27006000').exists())
            call_command('import_legacy', file=f.name, apply=True)
            self.assertTrue(Center.objects.filter(code='27006000').exists())

    def test_center_admin_forms(self):
        user = get_user_model().objects.create_superuser(
            username='admin-test', email='admin@example.com', password='test-password'
        )
        self.client.force_login(user)
        CenterFeature.objects.create(center=self.center, feature=self.f, year=self.year, value=False)
        for location in (self.center.location, None):
            self.center.location = location
            self.center.save(update_fields=['location'])
            with self.subTest(location=location):
                response = self.client.get(reverse('admin:directory_center_change', args=[self.center.pk]), secure=True)
                self.assertEqual(response.status_code, 200)
                widget = response.context['adminform'].form.fields['location'].widget
                self.assertEqual(widget.attrs['default_lat'], 42.8)
                self.assertEqual(widget.attrs['default_lon'], -7.9)
                self.assertEqual(widget.attrs['default_zoom'], 7)
        response = self.client.get(reverse('admin:directory_center_add'), secure=True)
        self.assertEqual(response.status_code, 200)
