from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, SimpleTestCase
from django.urls import reverse
from directory import education_sync as sync
from directory.models import (AcademicYear, Center, CenterType, Ownership, Municipality, Province, AnnualEducationOffer,
                              AnnualEducationLevel, AnnualFPProgram, EducationLevel, EducationOption, FPProgram, FPModule,
                              TeachingBody, TeachingSpecialty, TeachingAttribution, EducationSync, CenterChange, DataSource, Feature, CenterFeature)


class PDFParserTests(SimpleTestCase):
    text = '''Formación profesional do sistema educativo.
Oferta ordinaria. Curso 2026-2027
Clasificada por familia profesional e ensinanza
Ensinanzas autorizadas
D3IFC000200   Desenvolvemento
Oferta
D3IFC000200   Desenvolvemento
Lugo 27006528 CIFP As Mercedes Mañá
Páxina 1 de 2
\f27006528 CIFP As Mercedes Tarde
27012345 CPR Exemplo Mañá
Ensinanzas autorizadas
M19001 Coidados
Oferta
M19001 Coidados
15012345 IES Exemplo Mañá
Páxina 2 de 2'''
    def test_parser_legacy_codes_page_continuation_dedup(self):
        self.assertEqual(sync.parse_fp_text(self.text,2026,'ordinary'), [('15012345','M19001','IES'),('27006528','D3IFC000200','CIFP'),('27012345','D3IFC000200','CPR')])
    def test_reject_wrong_year_truncated_or_unknown_format(self):
        for text,year in [(self.text,2025),(self.text.split('Páxina 2')[0],2026),(self.text.replace('CIFP As Mercedes','??? As Mercedes'),2026)]:
            with self.assertRaises(ValueError): sync.parse_fp_text(text,year,'ordinary')


class VersionFourTests(TestCase):
    def setUp(self):
        self.year=AcademicYear.objects.create(start_year=2026,is_current=True)
        self.past=AcademicYear.objects.create(start_year=2025)
        municipality=Municipality.objects.create(name='Lugo',province=Province.objects.create(code='27',name='Lugo'))
        typ=CenterType.objects.create(code='IES',name='IES')
        pub=Ownership.objects.create(code='public',name='Público')
        priv=Ownership.objects.create(code='private',name='Privado')
        self.center=Center.objects.create(code='27000010',name='IES Alfa',municipality=municipality,ownership=pub,center_type=typ)
        self.other=Center.objects.create(code='27000011',name='IES Beta',municipality=municipality,ownership=pub,center_type=typ)
        self.private=Center.objects.create(code='27000012',name='IES Non público',municipality=municipality,ownership=priv,center_type=typ)
        self.user=get_user_model().objects.create_superuser(username='editor',password='test-password')
        self.client.force_login(self.user)
        self.program=FPProgram.objects.get(code='D3IFC000200')
        self.adg=FPProgram.objects.get(code='D2ADG000100')
        self.level=EducationLevel.objects.get(code='eso')
        self.src={'name':'Xunta FP 2026/2027 — Oferta ordinaria','url':'https://www.edu.xunta.gal/fp/webfm_send/11784'}
    def row(self,c,program=None):
        return {'center':c.code,'kind':'program','code':(program or self.program).code,'center_type':'IES','section':'ordinary','source':self.src}
    def test_catalog_data(self):
        self.assertEqual(TeachingBody.objects.count(),8)
        self.assertEqual(TeachingSpecialty.objects.count(),326)
        self.assertGreater(FPModule.objects.count(),1600)
        self.assertTrue(TeachingAttribution.objects.filter(specialty__code='590227',module__program=self.program,module__code='0483').exists())
        self.assertTrue(TeachingAttribution.objects.filter(specialty__code='598001',module__program__code='D2HOT000100').exists())
    def test_sync_preview_selected_source_and_no_deletes(self):
        offer=AnnualEducationOffer.objects.create(center=self.center,year=self.year,status='complete')
        AnnualEducationLevel.objects.create(offer=offer,level=self.level)
        old=AnnualEducationOffer.objects.create(center=self.center,year=self.past,status='complete')
        batch=sync.prepare(self.year,[self.row(self.center),self.row(self.other),self.row(self.private)],[],{'ordinary':'abc'},'editor')
        self.assertEqual(len(batch.plan['changes']),2)
        self.assertEqual(len(batch.plan['skipped']),1)
        self.assertFalse(offer.fp_programs.exists())
        url=reverse('management:offer_sync_detail',args=[batch.pk])
        self.assertContains(self.client.get(url,secure=True),'Marcar todos')
        token=batch.plan['changes'][0]['token']
        self.assertEqual(self.client.post(url,{'changes':[token]},secure=True).status_code,302)
        offer.refresh_from_db();self.assertEqual(offer.status,'partial')
        self.assertEqual(set(offer.levels.values_list('level__code',flat=True)),{'eso','fp'})
        self.assertEqual(offer.fp_programs.get().source.name,self.src['name'])
        self.assertFalse(self.other.annual_offers.exists());self.assertFalse(self.private.annual_offers.exists())
        self.assertFalse(old.fp_programs.exists())
        self.assertTrue(CenterChange.objects.filter(center_code=self.center.code,entity='annualfpprogram',actor='editor').exists())
        with self.assertRaises(ValueError): sync.apply(batch.pk,'editor',[token])
        again=sync.prepare(self.year,[self.row(self.center)],[],{'ordinary':'abc'},'editor')
        self.assertEqual(again.plan['unchanged'],1);self.assertEqual(again.plan['changes'],[])
    def test_stale_batch_and_forged_token(self):
        batch=sync.prepare(self.year,[self.row(self.center)],[],{},'editor')
        token=batch.plan['changes'][0]['token']
        with self.assertRaises(ValueError): sync.apply(batch.pk,'editor',['fake'])
        AnnualEducationOffer.objects.create(center=self.center,year=self.year)
        with self.assertRaisesRegex(ValueError,'cambiou'): sync.apply(batch.pk,'editor',[token])
        self.assertFalse(AnnualFPProgram.objects.exists())
    def test_csv_confirm_and_permissions(self):
        raw=b'Codigo;Nome;Provincia;Concello;Titularidade;Tipo de centro\n27000010;IES Alfa;Lugo;Lugo;Publico;IES\n'
        self.assertContains(self.client.get(reverse('management:offer_sync'),secure=True),'Descargar e comparar FP')
        url=reverse('management:offer_sync')
        data={'action':'csv','year':self.year.pk,'level':self.level.pk,'confirmed':'on','file':SimpleUploadedFile('offer.csv',raw)}
        self.assertEqual(self.client.post(url,data,secure=True).status_code,302)
        batch=EducationSync.objects.get();self.assertEqual(batch.plan['changes'][0]['code'],'eso')
        viewer=get_user_model().objects.create_user(username='viewer',is_staff=True)
        viewer.user_permissions.add(Permission.objects.get(codename='view_center'))
        self.client.force_login(viewer)
        self.assertEqual(self.client.get(url,secure=True).status_code,403)
        self.assertEqual(self.client.post(reverse('management:offer_sync_detail',args=[batch.pk]),{'changes':[batch.plan['changes'][0]['token']]},secure=True).status_code,403)
    def test_fp_filters_same_program_year_and_unknown(self):
        offer=AnnualEducationOffer.objects.create(center=self.center,year=self.year)
        AnnualFPProgram.objects.create(offer=offer,program=self.program)
        AnnualFPProgram.objects.create(offer=offer,program=self.adg)
        AnnualEducationLevel.objects.create(offer=offer,level=self.level)
        offer2=AnnualEducationOffer.objects.create(center=self.other,year=self.year)
        AnnualFPProgram.objects.create(offer=offer2,program=self.adg)
        def result(**qs):
            r=self.client.get('/api/v1/centers/',qs,secure=True);self.assertEqual(r.status_code,200);return [x['code'] for x in r.json()]
        self.assertEqual(result(specialty='590227'),[self.center.code])
        self.assertEqual(result(specialty='590227',fp_family='ADG'),[])
        self.assertEqual(result(specialty='590006'),[self.center.code])
        self.assertEqual(result(specialty='590227',year=2025),[])
        self.assertEqual(result(body='590',fp_family='IFC'),[self.center.code])
        self.assertEqual(result(offer_status='missing'),[self.private.code])
        metadata=self.client.get('/api/v1/metadata/',secure=True).json();self.assertEqual(len(metadata['teaching_specialties']),326)
        attrs=self.client.get('/api/v1/attributions/',{'specialty':'590227','fp_program':self.program.code},secure=True).json()
        self.assertEqual(attrs['scope'],'potential_only');self.assertFalse(attrs['complete']);self.assertTrue(attrs['attributions'])
        self.assertTrue(all(x['module']['program']==self.program.code for x in attrs['attributions']))
        self.assertContains(self.client.get(reverse('management:centers'),{'specialty':TeachingSpecialty.objects.get(code='590227').pk},secure=True),'IES Alfa')
        self.assertNotContains(self.client.get(reverse('management:centers'),{'specialty':TeachingSpecialty.objects.get(code='590227').pk},secure=True),'IES Beta')
    def test_feature_filter_unknown_false_private_and_openapi(self):
        f=Feature.objects.create(code='test-feature',name='Test')
        CenterFeature.objects.create(center=self.center,feature=f,year=self.year,value=False)
        r=self.client.get('/api/v1/centers/',{'feature':'test-feature:false'},secure=True);self.assertEqual([x['code'] for x in r.json()],[self.center.code])
        self.assertEqual(self.client.get('/api/v1/centers/',{'feature':'test-feature:1'},secure=True).status_code,400)
        f.public=False;f.save();self.assertEqual(self.client.get('/api/v1/centers/',{'feature':'test-feature:false'},secure=True).status_code,400)
        schema=self.client.get('/api/v1/openapi.json',secure=True).json();self.assertEqual(schema['info']['version'],'0.4.0')
    def test_quality_and_specialty_pages(self):
        for name in ['quality','specialties']:
            self.assertEqual(self.client.get(reverse('management:'+name),secure=True).status_code,200)
        url=reverse('management:specialty',args=['590006'])
        self.assertContains(self.client.get(url,secure=True),'Matemáticas')
        self.assertContains(self.client.get(reverse('management:quality'),{'check':'missing_offer'},secure=True),'IES Alfa')
        self.assertContains(self.client.get(reverse('management:attribution_create',args=['590006']),secure=True),'Atribución')
        a=TeachingAttribution(specialty=TeachingSpecialty.objects.get(code='590006'),level=EducationLevel.objects.get(code='fp'),first_year=2026,source=DataSource.objects.first())
        with self.assertRaises(ValidationError): a.full_clean()
