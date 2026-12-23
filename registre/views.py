import csv
import datetime
import json
import logging
import os
from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.utils.http import urlencode
from django.views.decorators.http import require_POST

from . import parametres, services
from .models import Journal, ZoneNettoyage

logger = logging.getLogger(__name__)


def reserve_admin(vue):
    """Pages du bureau : comptes avec « Statut équipe » seulement."""
    @wraps(vue)
    @login_required
    def protegee(request, *args, **kwargs):
        if not request.user.is_staff:
            raise PermissionDenied
        return vue(request, *args, **kwargs)
    return protegee


def _erreur(message, statut):
    return JsonResponse({"ok": False, "message": message}, status=statut)


def _date(valeur):
    try:
        return parse_date(valeur or "")
    except ValueError:
        return None


def _date_ou_404(valeur):
    jour = _date(valeur)
    if jour is None:
        raise Http404
    return jour


def _verifier_jour(user, jour):
    """Un agent ne touche qu'à la journée en cours et à la précédente ; l'admin à toutes."""
    if user.is_staff:
        return
    actuel = services.journee_de_service()
    if jour is None or not actuel - datetime.timedelta(days=1) <= jour <= actuel:
        raise PermissionDenied


@login_required
def accueil(request):
    if request.user.is_staff:
        return _page_jour(request, services.journee_de_service())
    return saisie(request)


# ---------- Tablettes ----------

@login_required
def saisie(request):
    equipe = request.GET.get("equipe")
    en_cours = services.equipe_en_cours()
    if equipe not in parametres.HORAIRES:
        equipe = en_cours
    jour = services.journee_de_service()
    grille = services.grille(jour)
    rang = list(parametres.HORAIRES).index(equipe)
    for etage in grille["etages"]:
        for zone in etage["zones"]:
            zone["passages"] = zone["cases"][rang]["passages"]
    return render(request, "registre/saisie.html", {
        **grille, "jour": jour, "equipe": grille["equipes"][rang], "en_cours": en_cours})


@login_required
def passage(request, id=None):
    existant = get_object_or_404(ZoneNettoyage.objects.select_related("journal"), pk=id) if id else None
    if existant:
        jour, equipe, zone = existant.journal.date_journal, existant.equipe, existant.zone
    else:
        jour = _date_ou_404(request.GET.get("date"))
        equipe, zone = request.GET.get("equipe"), request.GET.get("zone", "")[:100]
        if equipe not in parametres.HORAIRES:
            raise Http404
    _verifier_jour(request.user, jour)

    if existant:
        debut, fin = existant.heure_debut, existant.heure_fin
    elif jour == services.journee_de_service() and equipe == services.equipe_en_cours():
        debut, fin = None, timezone.localtime().time()
    else:
        debut = fin = None
    cochees = existant.liste_taches if existant else []
    return render(request, "registre/passage.html", {
        "passage": existant, "jour": jour, "equipe": equipe, "zone": zone,
        "debut": debut, "fin": fin,
        "noms": services.noms_agents(),
        "taches": [(t, t in cochees) for t in dict.fromkeys(parametres.TACHES + cochees)],
        "retour": _retour(request.user, jour, equipe),
    })


def _retour(user, jour, equipe):
    if user.is_staff:
        return reverse("jour", args=[jour]) if jour else reverse("liste")
    return f"{reverse('saisie')}?{urlencode({'equipe': equipe})}"


@login_required
@require_POST
def enregistrer(request):
    try:
        donnees = json.loads(request.body)
        identifiant = int(donnees.get("id") or 0)
    except (ValueError, TypeError, AttributeError):
        return _erreur("Données invalides", 400)

    existant = None
    if identifiant:
        existant = ZoneNettoyage.objects.select_related("journal").filter(pk=identifiant).first()
        if existant is None:
            return _erreur("Cet enregistrement n'existe plus.", 404)
        jour = existant.journal.date_journal
    else:
        jour = _date(services.texte(donnees.get("date")))
        if jour is None:
            return _erreur("Date invalide", 400)
    try:
        _verifier_jour(request.user, jour)
    except PermissionDenied:
        return _erreur("Cette journée est terminée. Demandez à la responsable de la corriger.", 403)
    try:
        resultat = services.enregistrer_passage(donnees, jour, existant)
    except ValidationError as erreur:
        return _erreur(" ".join(erreur.messages), 400)
    except Exception:
        # Le détail reste dans les logs du serveur, pas dans le navigateur.
        logger.exception("Échec de l'enregistrement d'une zone")
        return _erreur("Le serveur n'a pas pu enregistrer. Réessayez.", 500)
    messages.success(request, f"{resultat.zone} : enregistré.")
    return JsonResponse({"ok": True, "id": resultat.pk, "retour": _retour(request.user, jour, resultat.equipe)})


# ---------- Bureau de l'administratrice ----------

def _page_jour(request, jour):
    actuel = services.journee_de_service()
    return render(request, "registre/jour.html", {
        **services.grille(jour), "jour": jour, "aujourdhui": actuel,
        "veille": jour - datetime.timedelta(days=1) if jour > datetime.date.min else None,
        "lendemain": jour + datetime.timedelta(days=1) if jour < actuel else None,
        "journal": Journal.objects.filter(date_journal=jour).order_by("pk").first(),
    })


@reserve_admin
def jour(request, date=None):
    if date is None:  # champ « Aller à une date »
        return redirect("jour", date=_date_ou_404(request.GET.get("date")))
    return _page_jour(request, _date_ou_404(date))


@reserve_admin
@require_POST
def responsables(request, date):
    jour = _date_ou_404(date)
    try:
        services.enregistrer_responsables(jour, request.POST)
    except ValidationError as erreur:
        messages.error(request, " ".join(erreur.messages))
    else:
        messages.success(request, "Responsables enregistrés.")
    return redirect("jour", date=jour)


@reserve_admin
def liste(request):
    recherche = request.GET.get("q", "").strip()
    contexte = {"recherche": recherche}
    if recherche:
        contexte["resultats"] = ZoneNettoyage.objects.select_related("journal").filter(
            Q(agent_affecte__icontains=recherche) | Q(zone__icontains=recherche)
            | Q(taches__icontains=recherche) | Q(observation__icontains=recherche)
        ).order_by("-journal__date_journal", "-pk")[:200]
    else:
        comptes = {f"nb_{i}": Count("zones", filter=Q(zones__equipe=e)) for i, e in enumerate(parametres.HORAIRES)}
        journaux = Journal.objects.annotate(nb_zones=Count("zones"), **comptes).order_by(*Journal._meta.ordering)
        page = Paginator(journaux, 31).get_page(request.GET.get("page"))
        for journal in page:
            journal.par_equipe = [getattr(journal, nom) for nom in comptes]
        contexte |= {"page": page, "equipes": list(parametres.HORAIRES)}
    return render(request, "registre/liste.html", contexte)


@reserve_admin
@require_POST
def supprimer(request, id):
    journal = get_object_or_404(Journal, pk=id)
    journal.delete()
    messages.success(request, "Journal supprimé.")
    return redirect("liste")


@reserve_admin
@require_POST
def supprimer_passage(request, id):
    existant = get_object_or_404(ZoneNettoyage.objects.select_related("journal"), pk=id)
    retour = _retour(request.user, existant.journal.date_journal, existant.equipe)
    existant.delete()
    messages.success(request, f"{existant.zone} : enregistrement supprimé.")
    return redirect(retour)


@reserve_admin
def donnees(request):
    return render(request, "registre/donnees.html", {
        "stockage": services.stockage(),
        "en_ligne": bool(os.environ.get("RENDER")),
        "service": os.environ.get("RENDER_SERVICE_NAME", ""),
        "depot": os.environ.get("RENDER_GIT_REPO_SLUG", ""),
        "version": os.environ.get("RENDER_GIT_COMMIT", "")[:7],
    })


def _fichier(contenu, type_mime, extension):
    reponse = HttpResponse(contenu, content_type=type_mime)
    nom = f"registre_nettoyage_{timezone.localdate()}.{extension}"
    reponse["Content-Disposition"] = f'attachment; filename="{nom}"'
    reponse["Cache-Control"] = "no-store"
    return reponse


@reserve_admin
def sauvegarde(request):
    return _fichier(json.dumps(services.exporter(), ensure_ascii=False, indent=1), "application/json", "json")


@reserve_admin
def export_excel(request):
    def cellule(valeur):
        valeur = "" if valeur is None else str(valeur)
        # Excel exécuterait un texte qui commence par ces caractères comme une formule.
        return "'" + valeur if valeur[:1] in ("=", "+", "-", "@", "\t", "\r") else valeur

    reponse = _fichier("\ufeff", "text/csv; charset=utf-8", "csv")
    sortie = csv.writer(reponse, delimiter=";")
    sortie.writerow(["Date", "Équipe", "Zone", "Agent", "Début", "Fin", "Tâches", "Observation", "Superviseur"])
    for z in ZoneNettoyage.objects.select_related("journal").order_by("journal__date_journal", "pk"):
        sortie.writerow(map(cellule, [
            z.journal.date_journal, z.equipe, z.zone, z.agent_affecte,
            z.heure_debut and z.heure_debut.strftime("%H:%M"), z.heure_fin and z.heure_fin.strftime("%H:%M"),
            z.taches, z.observation, z.journal.superviseur]))
    return reponse


@login_required
def importer(request):
    """Reprise des données de l'ancienne version PHP, ou d'une sauvegarde (administrateur seulement)."""
    if not request.user.is_superuser:
        raise PermissionDenied
    if request.method == "POST":
        fichier = request.FILES.get("fichier")
        try:
            if fichier is None:
                raise ValidationError("Choisissez un fichier.")
            nombre = services.importer(json.loads(fichier.read().decode("utf-8-sig")))
        except ValueError:
            messages.error(request, "Ce fichier n'est pas un fichier JSON valide.")
        except ValidationError as erreur:
            messages.error(request, " ".join(erreur.messages))
        else:
            messages.success(request, f"{nombre} journaux importés.")
            return redirect("liste")
    return render(request, "registre/importer.html")
