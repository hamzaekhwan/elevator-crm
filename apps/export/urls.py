from django.urls import path

from apps.export import views


urlpatterns = [
    path("export/", views.ExportView.as_view(), name="export"),
]
