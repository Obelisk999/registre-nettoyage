from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import path

from registre import views

urlpatterns = [
    path("", views.liste, name="liste"),
    path("journal/nouveau/", views.formulaire, name="nouveau"),
    path("journal/<int:id>/", views.formulaire, name="modifier"),
    path("journal/enregistrer/", views.enregistrer, name="enregistrer"),
    path("journal/<int:id>/supprimer/", views.supprimer, name="supprimer"),
    path("importer/", views.importer, name="importer"),
    path("connexion/", auth_views.LoginView.as_view(), name="connexion"),
    path("deconnexion/", auth_views.LogoutView.as_view(), name="deconnexion"),
    path("admin/", admin.site.urls),
]
