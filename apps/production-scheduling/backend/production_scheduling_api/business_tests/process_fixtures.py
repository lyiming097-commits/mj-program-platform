"""Explicit sample process data for isolated tests only; never called by migrations."""
from ..workshops.models import Workshop, WorkshopResource
from ..workshops.process_models import ProcessDefinition, MaterialProcessRoute, MaterialProcessStep
from ..workshops.foundation import NAMES

SAMPLES = {
    'sheet_cut': ('sheet','下料'), 'sheet_bend': ('sheet','折弯'),
    'sheet_hardware': ('sheet','五金'), 'sheet_weld': ('sheet','焊接'),
    'sheet_polish': ('sheet','抛光'), 'sheet_coat': ('sheet','喷塑'),
    'wood': ('wood','木作'), 'assembly': ('assembly','装配'), 'electronics': ('electronics','电子装配'),
}


def sample_processes(ledger):
    for code,name in NAMES.items():
        Workshop.objects.get_or_create(ledger=ledger,code=code,defaults={'name':name,'created_by_user_id':'test'})
    for code,(workshop,name) in SAMPLES.items():
        ProcessDefinition.objects.get_or_create(code=code,defaults={
            'workshop':Workshop.objects.get(ledger=ledger,code=workshop),'name':name,'created_by_user_id':'test'})


def sample_groups(ledger):
    workshop=Workshop.objects.get(ledger=ledger,code='assembly')
    for name in ('装配1组','装配2组','装配3组'):
        WorkshopResource.objects.get_or_create(workshop=workshop,name=name,
            defaults={'ledger':ledger,'staff':0,'enabled':False,'created_by_user_id':'test'})


def sample_assembly_route(item):
    route,_=MaterialProcessRoute.objects.get_or_create(item=item,defaults={'unit':item.unit,'created_by_user_id':'test'})
    if not route.steps.exists():
        MaterialProcessStep.objects.create(route=route,position=0,process_code='assembly',created_by_user_id='test')
