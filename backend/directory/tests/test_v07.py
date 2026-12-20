from django.test import SimpleTestCase, TestCase
from django.contrib.auth import get_user_model
from django.urls import reverse
from directory import detail_sync, education_sync, staffing
from directory.models import (AnnualEducationOffer, AnnualEducationAuthorization, EducationOption,
                              StaffingCatalog, TeachingAttribution, ImportRun)
from .test_v05 import create_directory, validate


class DetailParserTests(SimpleTestCase):
    def page(self, code='27999991', year=2026):
        return f'''<h2>Centro: {code} — Conservatorio</h2><p>Curso académico: {year}/{year+1}</p>
        <h2>Listaxe de ensinos autorizados no centro</h2>
        <h3>Ensinanzas de música</h3><table>
        <tr><th>Edificio</th><th>Plan</th><th>Réxime</th><th>Nivel</th><th>Asistencia</th></tr>
        <tr><td rowspan="2">Principal</td><td>Plan LOE</td><td>Réxime especial</td><td>Grao Profesional música - Piano -</td><td>Presencial</td></tr>
        <tr><td>Plan LOE</td><td>Réxime especial</td><td>Grao Profesional música - Guitarra -</td><td>Presencial</td></tr>
        </table><h3>Ensinanzas técnico deportivas</h3><table>
        <tr><th>Edificio</th><th>Plan</th><th>Réxime</th><th>Nivel</th><th>Asistencia</th></tr>
        <tr><td>Principal</td><td>Plan LOE</td><td>Réxime especial</td><td>Ciclo Inicial - Atletismo</td><td>Presencial</td></tr>
        </table>'''.encode()
    def test_exact_options_and_rowspan(self):
        rows,warnings=detail_sync.parse_center(self.page(),'27999991',2026,'IES')
        self.assertEqual(warnings,[])
        self.assertEqual({r['code'] for r in rows},{'mus-prof-piano','mus-prof-guitarra','deport-initial-atletismo'})
        self.assertTrue(all(r['kind']=='authorization' for r in rows))
    def test_year_and_identity_required(self):
        with self.assertRaises(ValueError):detail_sync.parse_center(self.page(year=2025),'27999991',2026,'IES')
        with self.assertRaises(ValueError):detail_sync.parse_center(self.page(),'27999992',2026,'IES')
        with self.assertRaises(ValueError):detail_sync.canonical_option('mus','Música')
    def test_unknown_specific_label_stable_without_attribution(self):
        a=detail_sync.canonical_option('deport','Ciclo Final - Deporte de proba')
        b=detail_sync.canonical_option('deport','Ciclo Final - Deporte de proba')
        self.assertEqual(a,b);self.assertEqual(a['stage'],'final')


class DogParserTests(SimpleTestCase):
    def fixture(self,total=3):
        def row(values):return '<tr>'+''.join(f'<td>{x}</td>' for x in values)+'</tr>'
        def table(annex,values):
            return '<table>'+row(staffing.HEADERS[annex][0])+row(values)+'</table>'
        return ('<h1>ORDE do 27 de xullo de 2026 pola que se modifican as unidades e os postos de traballo docentes</h1>'+
            table('I',['27999991','Centro',8,7,0,15,1,2,0,0,0,0,0,0,0,0,0,0,total])+
            table('II',['27999992','CEE',6,1,1,1,1,0])+
            table('III',['27999993','CRA',3,4,1,2,0,0,0,0,0,0,3])).encode()
    def test_units_are_not_posts_and_unmapped_categories_retained(self):
        data=staffing.parse_dog_2026(self.fixture())
        positions=[x for x in data if x['center_code']=='27999991']
        self.assertEqual(sum(r['count'] for r in positions),3)
        self.assertEqual(next(r for r in positions if r['category_code']=='EI')['count'],1)
        self.assertEqual(next(r for r in data if r['center_code']=='27999992' and r['category_code']=='AL')['specialty_code'],'')
    def test_wrong_total_or_format(self):
        with self.assertRaises(ValueError):staffing.parse_dog_2026(self.fixture(total=4))
        with self.assertRaises(ValueError):staffing.read_csv(b'bad;columns\n1;2')


class AnnualEvidenceTests(TestCase):
    def setUp(self):
        self.year,self.center=create_directory()
    def query(self,**params):
        response=self.client.get('/api/v1/centers/',params,secure=True)
        self.assertEqual(response.status_code,200)
        return response.json()
    def test_authorized_not_actual_and_exact_instrument(self):
        options,warnings=detail_sync.parse_center(DetailParserTests().page(),self.center.code,2026,'IES')
        batch=education_sync.prepare(self.year,options,warnings,{'authorized':'hash'},'editor')
        self.assertEqual(len(batch.plan['changes']),3)
        piano=next(r for r in batch.plan['changes'] if r['code']=='mus-prof-piano')
        education_sync.apply(batch.pk,'editor',[piano['token']])
        self.assertFalse(AnnualEducationOffer.objects.exists())
        self.assertEqual(AnnualEducationAuthorization.objects.count(),1)
        self.assertEqual(self.query(specialty='594423'),[])
        rows=self.query(specialty='594423',include_authorized='true',education_option='mus-prof-piano')
        self.assertEqual(len(rows),1);validate('Center',rows[0])
        self.assertEqual(rows[0]['authorized_education'][0]['option']['code'],'mus-prof-piano')
        self.assertEqual(self.query(specialty='594423',include_authorized='true',education_option='mus-prof-guitarra'),[])
        self.assertEqual(self.query(education_option='mus-prof-piano'),[])
        self.assertEqual(education_sync.prepare(self.year,[piano],[],{},'editor').plan['changes'],[])
        self.assertFalse(TeachingAttribution.objects.filter(specialty__code='594423',level__code='mus').exists())
    def test_catalog_preview_and_documented_posts(self):
        rows=[dict(center_code=self.center.code,category_code='PT',category_name='Pedagoxía terapéutica',specialty_code='597036',count='2')]
        args=(self.year,rows,'Official test','https://example.org/catalog','hash')
        self.assertEqual(staffing.import_catalog(*args)['new'],1)
        self.assertFalse(StaffingCatalog.objects.exists())
        self.assertEqual(staffing.import_catalog(*args,apply=True)['written'],1)
        self.assertEqual(staffing.import_catalog(*args)['unchanged'],1)
        self.assertEqual(self.query(specialty='597036'),[])
        r=self.query(specialty='597036',documented_posts='true')[0]
        self.assertFalse(r['staffing_catalog']['complete']);validate('Center',r)
        self.assertEqual(r['staffing_catalog']['positions'][0]['count'],2)
        self.assertEqual(self.query(specialty='597031',documented_posts='true'),[])
        rows[0]['count']='3'
        self.assertEqual(staffing.import_catalog(*args)['conflicts'],[self.center.code])
        with self.assertRaises(ValueError):staffing.import_catalog(*args,apply=True)
        self.assertEqual(StaffingCatalog.objects.get().positions.get().count,2)
        self.assertEqual(ImportRun.objects.filter(kind='staffing_catalog').count(),1)
        self.client.force_login(get_user_model().objects.create_superuser(username='admin',password='pw'))
        self.assertContains(self.client.get(reverse('management:center',args=[self.center.code])+'?tab=staffing',secure=True),'Pedagoxía terapéutica')
