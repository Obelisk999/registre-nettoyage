from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import path

from registre import tablettes, views
from registre.acces import FormulaireConnexion

urlpatterns = [
    path("", views.accueil, name="accueil"),
    # Tablettes
    path("saisie/", views.saisie, name="saisie"),
    path("saisie/passage/", views.nouveau_passage, name="nouveau_passage"),
    path("saisie/passage/<int:id>/", views.passage, name="passage"),
    path("saisie/enregistrer/", views.enregistrer, name="enregistrer"),
    # Bureau de l'administratrice
    path("jour/", views.jour, name="aller_au_jour"),
    path("jour/<str:date>/", views.jour, name="jour"),
    path("jour/<str:date>/responsables/", views.responsables, name="responsables"),
    path("journaux/", views.liste, name="liste"),
    path("journaux/<int:id>/supprimer/", views.supprimer, name="supprimer"),
    path("passages/<int:id>/supprimer/", views.supprimer_passage, name="supprimer_passage"),
    path("reglages/", views.reglages, name="reglages"),
    path("donnees/", views.donnees, name="donnees"),
    path("donnees/sauvegarde.json", views.sauvegarde, name="sauvegarde"),
    path("donnees/export.csv", views.export_excel, name="export_excel"),
    path("importer/", views.importer, name="importer"),
    # Accès
    path("tablettes/", tablettes.tablettes, name="tablettes"),
    path("tablettes/<int:id>/qr/", tablettes.qr_tablette, name="qr_tablette"),
    path("tablettes/<int:id>/relier/", tablettes.relier_tablette, name="relier_tablette"),
    path("tablettes/<int:id>/retirer/", tablettes.retirer_tablette, name="retirer_tablette"),
    path("activer/<int:id>/<str:jeton>/", tablettes.activer_tablette, name="activer_tablette"),
    path("connexion/", auth_views.LoginView.as_view(authentication_form=FormulaireConnexion), name="connexion"),
    path("deconnexion/", auth_views.LogoutView.as_view(), name="deconnexion"),
    path("admin/", admin.site.urls),
]
