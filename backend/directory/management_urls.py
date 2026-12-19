from django.urls import path
from . import management_views as views
app_name = 'management'
urlpatterns = [
    path('', views.centers, name='home'),
    path('centros/', views.centers, name='centers'),
    path('centros/novo/', views.create_center, name='create'),
    path('centros/<str:code>/', views.center, name='center'),
    path('ensinanzas/', views.education_catalog, name='education_catalog'),
    path('ensinanzas/<str:kind>/novo/', views.education_catalog_edit, name='education_catalog_create'),
    path('ensinanzas/<str:kind>/<int:pk>/', views.education_catalog_edit, name='education_catalog_edit'),
    path('caracteristicas/', views.features, name='features'),
    path('caracteristicas/nova/', views.feature_edit, name='feature_create'),
    path('caracteristicas/<int:pk>/', views.feature_edit, name='feature_edit'),
    path('caracteristicas/<int:pk>/eliminar/', views.feature_delete, name='feature_delete'),
    path('sincronizacion/', views.sync_home, name='sync'),
    path('sincronizacion/<int:pk>/', views.sync_detail, name='sync_detail'),
]
