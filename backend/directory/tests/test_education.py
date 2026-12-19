from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import TestCase
from django.urls import reverse
from directory.models import (AcademicYear, Center, CenterChange, CenterEducation, EducationLevel, EducationOption,
                              FPFamily, FPProgram, Province, Municipality, CenterType, Ownership, AnnualEducationOffer, AnnualEducationOption)


class AnnualOfferTests(TestCase):
    def setUp(self):
        province = Province.objects.create(code='27', name='Lugo')
        municipality = Municipality.objects.create(name='Lugo', province=province)
        typ=CenterType.objects.create(code='IES',name='IES')
        pub=Ownership.objects.create(code='public',name='Público')
        self.center = Center.objects.create(code='27000010', name='IES Proba', municipality=municipality,center_type=typ,ownership=pub)
        self.other = Center.objects.create(code='27000011', name='Outro centro', municipality=municipality,center_type=typ,ownership=pub)
        self.year = AcademicYear.objects.create(start_year=2026, is_current=True)
        self.previous = AcademicYear.objects.create(start_year=2025)
        self.user = get_user_model().objects.create_superuser(username='editor', password='test-password')
        self.client.force_login(self.user)
        self.primary = EducationLevel.objects.get(code='prim')
        self.bach = EducationLevel.objects.get(code='bac')
        self.bach_option = EducationOption.objects.get(code='bac-ciencias')
        self.program = FPProgram.objects.get(code='D3IFC000200')
        self.medium = FPProgram.objects.get(code='D2ADG000100')
        self.family = FPFamily.objects.get(code='HOT')
        self.legacy = CenterEducation.objects.create(center=self.center, level=self.primary, details={'historic': True})

    def url(self, year=None):
        return reverse('management:center', args=[self.center.code]) + '?tab=education&year=' + str((year or self.year).start_year)

    def rev(self):
        return str(CenterChange.objects.filter(center_code=self.center.code).first().pk)

    def post(self, year=None, **data):
        year = year or self.year
        values = {'revision': self.rev(), 'year_id': year.pk, 'status': 'partial', **data}
        return self.client.post(self.url(year), values, secure=True)

    def center_data(self, year=None):
        return self.client.get('/api/v1/centers/27000010/', {'year': (year or self.year).start_year}, secure=True).json()

    def test_seed_and_unknown_offer(self):
        self.assertEqual(FPFamily.objects.count(), 27)
        self.assertEqual(FPProgram.objects.count(), 190)
        data = self.center_data()
        self.assertIsNone(data['education_offer'])
        self.assertEqual(data['education'][0]['details'], {})
        page = self.client.get(self.url(), secure=True)
        self.assertContains(page, 'Sen oferta rexistrada')
        self.assertContains(page, 'Información histórica')
        self.assertContains(page, self.program.name)
        self.assertFalse(AnnualEducationOffer.objects.exists())

    def test_save_annual_offer_and_preserve_legacy(self):
        resp = self.post(levels=[self.bach.pk], options=[self.bach_option.pk],
                         programs=[self.program.pk], families=[self.family.pk, self.program.family_id])
        self.assertEqual(resp.status_code, 302)
        offer = AnnualEducationOffer.objects.get(center=self.center, year=self.year)
        self.assertEqual(set(offer.levels.values_list('level__code', flat=True)), {'bac', 'fp'})
        self.assertEqual(list(offer.fp_families_only.values_list('family__code', flat=True)), ['HOT'])
        self.assertEqual(self.center.education.get().details, {'historic': True})
        self.assertTrue(CenterChange.objects.filter(center_code=self.center.code, entity='annualfpprogram', actor='editor').exists())
        data = self.center_data()['education_offer']
        self.assertEqual(data['academic_year'], '2026/2027')
        self.assertEqual(data['fp_programs'][0]['code'], self.program.code)
        families = {x['code']: x['cycles_unknown'] for x in data['fp_families']}
        self.assertEqual(families, {'HOT': True, 'IFC': False})
        self.assertEqual(data['levels'][0]['options'][0]['code'], 'bac-ciencias')
        self.assertIsNone(self.center_data(self.previous)['education_offer'])
        # Editing another year neither clones nor modifies the latest one.
        self.assertEqual(self.post(self.previous, levels=[self.primary.pk], status='complete').status_code, 302)
        self.assertEqual(self.center_data(self.previous)['education_offer']['levels'][0]['code'], 'prim')
        self.assertEqual(self.center_data()['education_offer']['fp_programs'][0]['code'], self.program.code)

    def test_validation_and_stale_review(self):
        resp = self.post(options=[self.bach_option.pk])
        self.assertContains(resp, 'Seleccione tamén a ensinanza')
        self.assertFalse(AnnualEducationOffer.objects.exists())
        self.assertContains(self.post(status='complete', families=[self.family.pk]), 'debe quedar como parcial')
        self.assertContains(self.post(status='complete', levels=[self.bach.pk]), 'ou marque a oferta como parcial')
        self.assertContains(self.post(year_id=self.previous.pk), 'Seleccione o curso e recargue')
        self.assertContains(self.post(programs=['99999999']), '99999999')
        before = self.rev()
        self.assertEqual(self.post(programs=[self.program.pk]).status_code, 302)
        resp = self.post(revision=before, levels=[self.bach.pk])
        self.assertContains(resp, 'Recargue a ficha')
        self.assertEqual(self.center_data()['education_offer']['fp_programs'][0]['code'], self.program.code)
        # Clearing selections only removes rows from the explicitly edited year.
        self.assertEqual(self.post(status='complete').status_code, 302)
        self.assertEqual(self.center_data()['education_offer']['fp_programs'], [])
        self.assertTrue(CenterEducation.objects.filter(pk=self.legacy.pk).exists())

    def test_year_specific_filters_and_same_program(self):
        self.assertEqual(self.post(programs=[self.program.pk, self.medium.pk], families=[self.family.pk]).status_code, 302)
        def codes(**params):
            r = self.client.get('/api/v1/centers/', {'year': 2026, **params}, secure=True)
            self.assertEqual(r.status_code, 200)
            return [x['code'] for x in r.json()]
        self.assertEqual(codes(fp_family='IFC'), [self.center.code])
        self.assertEqual(codes(fp_family='HOT'), [self.center.code])
        self.assertEqual(codes(fp_family='HOT', fp_grade='higher'), [])
        self.assertEqual(codes(fp_family='IFC', fp_grade='medium'), [])
        self.assertEqual(codes(fp_family='IFC', fp_grade='higher'), [self.center.code])
        self.assertEqual(codes(fp_program=self.program.code), [self.center.code])
        self.assertEqual(codes(offered_education='fp'), [self.center.code])
        self.assertEqual(codes(year=2025, fp_family='IFC'), [])
        self.assertEqual(codes(education='prim'), [self.center.code])
        self.assertEqual(self.client.get('/api/v1/centers/', {'fp_grade': 'invalid'}, secure=True).status_code, 400)
        metadata = self.client.get('/api/v1/metadata/', secure=True).json()
        self.assertEqual(len(metadata['fp_programs']), 190)
        self.assertIn('education_options', metadata)
        management = reverse('management:centers')
        fp_filter = self.client.get(management, {'year': self.year.pk, 'fp_family': self.program.family_id}, secure=True)
        self.assertContains(fp_filter, self.center.name)
        self.assertNotContains(fp_filter, self.other.name)
        missing = self.client.get(management, {'year': self.year.pk, 'offer_status': 'missing'}, secure=True)
        self.assertContains(missing, self.other.name)
        self.assertNotContains(missing, self.center.name)

    def test_catalog_crud_and_permissions(self):
        url = reverse('management:education_catalog')
        self.assertContains(self.client.get(url, {'q': self.program.code}, secure=True), self.program.name)
        create = reverse('management:education_catalog_create', args=['familia'])
        self.assertEqual(self.client.post(create, {'code': 'NEW', 'name': 'Familia de proba'}, secure=True).status_code, 302)
        family = FPFamily.objects.get(code='NEW')
        create = reverse('management:education_catalog_create', args=['ciclo'])
        self.assertEqual(self.client.post(create, {'code': 'TEST01', 'name': 'Ciclo de proba', 'family': family.pk, 'grade': 'basic'}, secure=True).status_code, 302)
        prog = FPProgram.objects.get(code='TEST01')
        edit = reverse('management:education_catalog_edit', args=['ciclo', prog.pk])
        self.assertEqual(self.client.post(edit, {'name': 'Nome actualizado', 'code': 'CHANGED', 'family': self.family.pk, 'grade': 'higher'}, secure=True).status_code, 302)
        prog.refresh_from_db(); self.assertEqual((prog.code, prog.family_id, prog.grade), ('TEST01', family.pk, 'basic'))
        viewer = get_user_model().objects.create_user(username='viewer', is_staff=True)
        viewer.user_permissions.add(*Permission.objects.filter(codename__in=['view_center','view_centereducation','view_annualeducationoffer','view_annualeducationlevel','view_annualeducationoption','view_annualfpprogram','view_annualfpfamily','view_fpfamily','view_fpprogram','view_educationoption']))
        self.client.force_login(viewer)
        self.assertEqual(self.client.get(self.url(), secure=True).status_code, 200)
        self.assertEqual(self.post(programs=[self.program.pk]).status_code, 403)
        self.assertEqual(self.client.post(create, {}, secure=True).status_code, 403)
