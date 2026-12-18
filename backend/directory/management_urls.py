from django.urls import path
from . import management_views as views
app_name = 'management'
urlpatterns = [
    path('', views.centers, name='home'),
    path('centros/', views.centers, name='centers'),
    path('centros/novo/', views.create_center, name='create'),
    path('centros/<str:code>/', views.center, name='center'),
    path('sincronizacion/', views.sync_home, name='sync'),
    path('sincronizacion/<int:pk>/', views.sync_detail, name='sync_detail'),
]
