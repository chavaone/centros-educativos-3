import json
from datetime import date
from pathlib import Path
from unittest.mock import patch
from threading import Thread
from urllib.parse import urlencode
from html import escape
from django.contrib.auth import get_user_model
from django.db import connection, connections
from django.test import TestCase, SimpleTestCase, TransactionTestCase
from django.urls import reverse
from jsonschema import Draft202012Validator, FormatChecker
from directory import api, education_sync, general_sync, education_jobs
from directory.models import (AcademicYear, Center, CenterType, Ownership, Municipality, Province, AnnualEducationOffer,
    AnnualEducationLevel, AnnualEducationOption, AnnualFPProgram, AnnualFPVariant, DataSource, EducationLevel,
    EducationOption, FPProgram, Feature, CenterFeature, TeachingAttribution, TeachingSpecialty, EducationSync, EducationSyncJob)


def validate(name,data):
    contract=json.loads((Path(__file__).resolve().parents[1]/'data/openapi-v1.json').read_text(encoding='utf-8'))
    schema={'$schema':'https://json-schema.org/draft/2020-12/schema','$ref':'#/components/schemas/'+name,'components':contract['components']}
    Draft202012Validator(schema,format_checker=FormatChecker()).validate(data)


def create_directory():
    year=AcademicYear.objects.create(start_year=2026,is_current=True)
    prov=Province.objects.create(code='27',name='Lugo')
    town=Municipality.objects.create(province=prov,code='27028',name='Lugo')
    typ=CenterType.objects.create(code='IES',name='IES')
    own=Ownership.objects.create(code='public',name='Público')
    center=Center.objects.create(code='27999991',name='IES Exemplo',municipality=town,center_type=typ,ownership=own,private_notes='secret')
    return year,center


class GeneralParserTests(SimpleTestCase):
    filters={'provincia':'','titularidade':'1','plan':'140','rexime':'1','ensinoPrincipal':'22','ensinoModalidade':'','ensinoEspecialidade':'','codAsistencia':'','concello':'','tipoCentro':'','codigo':''}
    def page(self,link=None):
        keys=('rexime','ensinoPrincipal','ensinoModalidade','ensinoEspecialidade','codAsistencia','concello','tipoCentro','codigo')
        return ('''<form><select name="provincia"><option selected value="">Todas</option></select>
        <select name="titularidade"><option selected value="1">Pública</option></select>
        <select name="plan"><option selected value="140">LOMLOE</option></select>'''+
        ''.join(f'<input type="hidden" name="{key}" value="{self.filters[key]}">' for key in keys)+
        f'</form>1 elemento atopado <a href="BuscaCentros.do?{escape(urlencode(link or self.filters))}">CSV</a>').encode()
    def test_singular_filter_and_mismatch(self):
        _,count=general_sync.verified_link(self.page(),general_sync.SEARCH_URL,self.filters)
        self.assertEqual(count,1)
        with self.assertRaises(ValueError):general_sync.verified_link(self.page(dict(self.filters,ensinoPrincipal='25')),general_sync.SEARCH_URL,self.filters)
    def test_reference_failure_no_guesses(self):
        with self.assertRaises(ValueError): general_sync.assert_reference([], '22','140','1','0','Educación infantil')
    def test_independent_failed_section(self):
        def fetch(target,year):
            if target=='eso':raise OSError('secret url?token=123')
            return [{'center':'27999991'}],[],'hash'
        with patch('directory.general_sync.fetch_target',side_effect=fetch):
            rows,skips,checks=general_sync.fetch_general(2026,['inf','eso'])
        self.assertEqual(checks,{'general-inf':'hash'})
        self.assertEqual(len(rows),1);self.assertEqual(skips[0]['code'],'eso')
        self.assertNotIn('secret',str(skips))


class ContractTests(TestCase):
    def setUp(self):
        self.year,self.center=create_directory()
        self.prev=AcademicYear.objects.create(start_year=2025)
        self.level=EducationLevel.objects.get(code='eso')
        self.source=DataSource.objects.create(name='Fonte de proba')
    def get(self,path,params=None):
        return self.client.get('/api/v1/'+path,params or {},secure=True)
    def test_actual_payloads_validate(self):
        offer=AnnualEducationOffer.objects.create(center=self.center,year=self.year)
        AnnualEducationLevel.objects.create(offer=offer,level=self.level,source=self.source)
        f=Feature.objects.get(code='edixgal')
        CenterFeature.objects.create(center=self.center,year=self.year,feature=f,value=False,source=self.source)
        r=self.get('catalog/');self.assertEqual(r.status_code,200);data=r.json();validate('Catalog',data)
        self.assertEqual(data['metadata'],self.get('metadata/').json())
        self.assertEqual(data['attributions'],self.get('attributions/').json())
        row=self.get('centers/27999991/').json();validate('Center',row);self.assertEqual(row,data['centers'][0])
        self.assertEqual(row['features']['edixgal'],False)
        self.assertEqual(row['feature_evidence']['edixgal']['source']['name'],self.source.name)
        self.assertNotIn('private_notes',row)
        self.assertEqual(self.get('centers/',{'feature':'edixgal:false'}).json(),[row])
        self.assertEqual(self.get('centers/',{'feature':'edixgal:true'}).json(),[])
        self.assertEqual(self.get('catalog/',{'year':2025}).json()['centers'][0]['education_offer'],None)
        r2=self.client.get('/api/v1/catalog/',HTTP_IF_NONE_MATCH='W/'+r['ETag'],secure=True)
        self.assertEqual(r2.status_code,304);self.assertEqual(r2.content,b'')
        Feature.objects.create(code='custom-new',name='Nova característica',group='Novo grupo')
        new=self.get('catalog/');self.assertNotEqual(new['ETag'],r['ETag']);validate('Catalog',new.json())
    def test_public_scope_and_errors(self):
        private=Ownership.objects.create(code='private',name='Privado')
        for n,overrides in [(92,{'ownership':private}),(93,{'ownership':None}),(94,{'active':False}),(95,{'center_type':None})]:
            fields={'municipality':self.center.municipality,'center_type':self.center.center_type,'ownership':self.center.ownership}
            fields.update(overrides);Center.objects.create(code=f'279999{n}',name='Non publicable',**fields)
        self.assertEqual([x['code'] for x in self.get('centers/').json()],[self.center.code])
        for path,params,status in [('centers/27999992/',{},404),('catalog/',{'year':2020},404),('centers/',{'lat':'42'},400),('centers/',{'body':'590','specialty':'597031'},400),('centers/',{'year':['2025','2026']},400)]:
            r=self.get(path,params);self.assertEqual(r.status_code,status);validate('Error',r.json())
        r=self.client.post('/api/v1/catalog/',{},secure=True);self.assertEqual(r.status_code,405);validate('Error',r.json())
    def test_same_level_and_option_relation(self):
        offer=AnnualEducationOffer.objects.create(center=self.center,year=self.year)
        AnnualEducationLevel.objects.create(offer=offer,level=self.level)
        AnnualEducationLevel.objects.create(offer=offer,level=EducationLevel.objects.get(code='prim'))
        self.assertEqual(self.get('centers/',{'specialty':'590006','offered_education':'prim'}).json(),[])
        self.assertEqual(len(self.get('centers/',{'specialty':'590006','offered_education':'eso'}).json()),1)
        self.assertEqual(self.get('centers/',{'specialty':'592011','offered_education':'eso'}).json(),[])
    def test_general_prepare_apply_lock_and_previous_year(self):
        row={'center':self.center.code,'kind':'level','code':'eso','center_type':'IES','section':'general-eso','source':{'name':'Xunta test','url':general_sync.SEARCH_URL}}
        past=AnnualEducationOffer.objects.create(center=self.center,year=self.prev)
        b=education_sync.prepare(self.year,[row],[],{'general-eso':'hash'},'editor')
        self.assertEqual(b.plan['changes'][0]['token'],self.center.code+':level:eso')
        education_sync.apply(b.pk,'editor',[b.plan['changes'][0]['token']])
        offer=AnnualEducationOffer.objects.get(center=self.center,year=self.year);self.assertEqual(offer.status,'partial');self.assertEqual(offer.levels.get().level.code,'eso');self.assertFalse(past.levels.exists())
        offer.sync_locked=True;offer.save()
        row['code']='bac';b=education_sync.prepare(self.year,[row],[],{},'editor')
        self.assertEqual(b.plan['changes'],[]);self.assertIn('protexida',b.plan['skipped'][0]['reason'])
    def test_fp_variants_add_to_existing_offer(self):
        offer=AnnualEducationOffer.objects.create(center=self.center,year=self.year)
        program=FPProgram.objects.get(code='D3IFC000200')
        annual=AnnualFPProgram.objects.create(offer=offer,program=program)
        src={'name':'Xunta FP test','url':'https://www.edu.xunta.gal/fp/'}
        row={'center':self.center.code,'kind':'program','code':program.code,'center_type':'IES','section':'ordinary','source':src,'variants':[{'modality':None,'dual':None,'shift':'morning','source':src}]}
        b=education_sync.prepare(self.year,[row],[],{},'editor');self.assertEqual(len(b.plan['changes']),1)
        education_sync.apply(b.pk,'editor',[b.plan['changes'][0]['token']])
        self.assertEqual(annual.variants.get().shift,'morning')
        data=self.get('centers/27999991/').json();validate('Center',data)
        self.assertEqual(data['education_offer']['fp_programs'][0]['variants'][0]['dual'],None)
        self.assertEqual(education_sync.prepare(self.year,[row],[],{},'editor').plan['changes'],[])
    def test_general_form_current_only(self):
        user=get_user_model().objects.create_superuser(username='editor',password='test-password')
        self.client.force_login(user)
        url=reverse('management:offer_sync')
        row={'center':self.center.code,'kind':'level','code':'eso','center_type':'IES','section':'general-eso','source':{'name':'Xunta test','url':general_sync.SEARCH_URL}}
        with patch('django.utils.timezone.localdate',return_value=date(2026,12,19)),patch('directory.general_sync.fetch_general',return_value=([row],[],{'general-eso':'hash'})) as fetch:
            r=self.client.post(url,{'action':'general','year':self.year.pk,'targets':['eso'],'confirmed':'on'},secure=True)
            self.assertEqual(r.status_code,302)
            fetch.assert_not_called()
            self.assertFalse(EducationSync.objects.exists())
            job=education_jobs.claim()
            self.assertContains(self.client.get(r.url,secure=True),'Consultando as fontes')
            education_jobs.run_job(job)
            self.assertEqual(fetch.call_args.args,(2026,['eso']))
        self.assertEqual(EducationSync.objects.count(),1)
        job.refresh_from_db()
        self.assertEqual(job.status,'done')
        self.assertRedirects(self.client.get(r.url,secure=True),reverse('management:offer_sync_detail',args=[job.batch_id]))

    def test_full_form_all_targets_and_partial_failure(self):
        user=get_user_model().objects.create_superuser(username='editor',password='test-password')
        self.client.force_login(user)
        url=reverse('management:offer_sync')
        data={'action':'full','year':self.year.pk,'confirmed':'on'}
        with patch('django.utils.timezone.localdate',return_value=date(2026,12,19)):
            with patch('directory.education_sync.fetch_fp',side_effect=OSError('unavailable')),patch('directory.general_sync.fetch_general') as fetch:
                fetch.return_value=([{'center':self.center.code,'kind':'level','code':'eso','center_type':'IES','section':'general-eso','source':{'name':'Xunta test','url':general_sync.SEARCH_URL}}],[],{'general-eso':'hash'})
                first=self.client.post(url,data,secure=True)
                self.assertEqual(first.status_code,302)
                self.assertEqual(self.client.post(url,data,secure=True).url,first.url)
                self.assertEqual(EducationSyncJob.objects.count(),1)
                job=education_jobs.claim()
                self.assertEqual(job.targets,list(general_sync.TARGETS))
                education_jobs.run_job(job)
                job.refresh_from_db()
                self.assertEqual(job.status,'done')
                self.assertEqual(job.completed,job.total)
                self.assertEqual(job.batch.plan['skipped'][0]['code'],'FP')
                self.assertFalse(AnnualEducationOffer.objects.exists())
                self.assertContains(self.client.get(reverse('management:offer_sync_detail',args=[job.batch_id]),secure=True),'data-review-tab',count=2)
            targets=['inf','prim','eso','bac','idiomas']
            response=self.client.post(url,{'action':'general','year':self.year.pk,'targets':targets,'confirmed':'on'},secure=True)
            self.assertEqual(response.status_code,302)
            self.assertEqual(set(education_jobs.claim().targets),set(targets))

    def test_worker_failure_keeps_database_unchanged(self):
        with patch('django.utils.timezone.localdate',return_value=date(2026,12,19)):
            job=education_jobs.enqueue(self.year,'general',['eso'],'editor')
            with patch('directory.general_sync.fetch_general',side_effect=ValueError('Fonte non verificada')):
                education_jobs.run_job(education_jobs.claim())
            job.refresh_from_db()
            self.assertEqual(job.status,'failed')
            self.assertIn('Fonte non verificada',job.error)
            self.assertFalse(EducationSync.objects.exists())
            self.assertFalse(AnnualEducationOffer.objects.exists())

    def test_attributions_and_categories(self):
        self.assertTrue(TeachingAttribution.objects.filter(specialty__code='590053',level__code='eso').exists())
        self.assertTrue(TeachingAttribution.objects.filter(module__program__grade='basic').exists())
        self.assertTrue(TeachingAttribution.objects.filter(module__program__grade='special_higher',match_kind='conditional').exists())
        self.assertTrue(TeachingAttribution.objects.filter(specialty__code='597036',match_kind='conditional').exists())
        self.assertTrue(Feature.objects.get(code='comedor').category.code=='servizos')
        self.assertFalse(CenterFeature.objects.exists())
    def test_no_current(self):
        self.year.is_current=False;self.year.save()
        data=self.get('catalog/').json();validate('Catalog',data);self.assertIsNone(data['year']);self.assertEqual(data['attributions']['attributions'],[])


class PostgreSQLSnapshotTests(TransactionTestCase):
    def test_catalog_read_is_coherent(self):
        if connection.vendor!='postgresql':self.skipTest('PostgreSQL repeatable-read integration')
        _,center=create_directory()
        old=center.name
        original=api.metadata_data
        failures=[]
        def changed_metadata():
            metadata=original()
            def writer():
                try:Center.objects.filter(pk=center.pk).update(name='Novo nome')
                except Exception as exc:failures.append(exc)
                finally:connections.close_all()
            thread=Thread(target=writer);thread.start();thread.join(10)
            assert not thread.is_alive() and not failures, failures
            return metadata
        with patch('directory.api.metadata_data',side_effect=changed_metadata):
            r=self.client.get('/api/v1/catalog/',secure=True)
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.json()['centers'][0]['name'],old)
        self.assertEqual(Center.objects.get(pk=center.pk).name,'Novo nome')
