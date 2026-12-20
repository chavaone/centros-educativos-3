"""Potential matches based only on annual offer and documented curriculum relationships."""
import re
from django.db.models import Exists, OuterRef, Q
from .models import TeachingAttribution, AnnualEducationLevel, AnnualEducationOption, AnnualFPProgram, AnnualEducationAuthorization


def specialty_code(code):
    # CXT uses three digits; some Xunta opposition lists use four for 598.
    if re.fullmatch(r'5980\d{3}', code): return '598'+code[4:]
    return code


def attributions_for(year, specialty=None, body=None):
    if not year: return TeachingAttribution.objects.none()
    qs = TeachingAttribution.objects.filter(first_year__lte=year.start_year).filter(Q(last_year__isnull=True)|Q(last_year__gte=year.start_year))
    if specialty: qs=qs.filter(specialty__code=specialty_code(specialty))
    if body: qs=qs.filter(specialty__body__code=body)
    return qs


def match_centers(qs, year, specialty=None, body=None, family=None, program=None, grade=None, level=None, option=None, include_authorized=False):
    if not year: return qs.none()
    attrs=attributions_for(year,specialty,body)
    progs=AnnualFPProgram.objects.filter(offer__center=OuterRef('pk'),offer__year=year,
                                        program_id__in=attrs.filter(module__isnull=False).values('module__program_id'))
    if family: progs=progs.filter(program__family__code=family)
    if program: progs=progs.filter(program__code=program)
    if grade: progs=progs.filter(program__grade=grade)
    match=Q(Exists(progs)) if not option and (not level or level=='fp') else Q(pk__in=[])
    if not (family or program or grade) and level!='fp':
        levels=AnnualEducationLevel.objects.filter(offer__center=OuterRef('pk'),offer__year=year,level_id__in=attrs.filter(level__isnull=False).values('level_id'))
        opts=AnnualEducationOption.objects.filter(offer__center=OuterRef('pk'),offer__year=year,option_id__in=attrs.filter(option__isnull=False).values('option_id'))
        if level:
            levels=levels.filter(level__code=level);opts=opts.filter(option__level__code=level)
        if option:
            opts=opts.filter(option__code=option)
            # Stage-wide attribution is also compatible with an offered option of that stage.
            levels=levels.filter(offer__options__option__code=option)
        match |= Q(Exists(levels)) | Q(Exists(opts))
        if include_authorized:
            auth=AnnualEducationAuthorization.objects.filter(center=OuterRef('pk'),year=year).filter(Q(option_id__in=attrs.filter(option__isnull=False).values('option_id'))|Q(option__level_id__in=attrs.filter(level__isnull=False).values('level_id')))
            if level: auth=auth.filter(option__level__code=level)
            if option: auth=auth.filter(option__code=option)
            match |= Q(Exists(auth))
    return qs.filter(match)
