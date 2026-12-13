from django.urls import path
from . import api
urlpatterns=[path('catalog/',api.catalog),path('centers/',api.centers),path('centers/<str:code>/',api.center_detail),path('metadata/',api.metadata),path('health/',api.health)]
