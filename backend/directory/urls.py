from django.urls import path
from . import api, openapi
urlpatterns=[path('attributions/',api.teaching_attributions),path('openapi.json',openapi.schema),path('catalog/',api.catalog),path('centers/',api.centers),path('centers/<str:code>/',api.center_detail),path('metadata/',api.metadata),path('health/',api.health)]
