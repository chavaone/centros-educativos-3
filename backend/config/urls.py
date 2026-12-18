from django.contrib import admin
from django.urls import include, path
urlpatterns = [path('admin/', admin.site.urls), path('gestion/', include('directory.management_urls')), path('api/v1/', include('directory.urls'))]
