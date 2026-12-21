import json
import logging

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Count
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import services
from .models import Journal

logger = logging.getLogger(__name__)


def _erreur(message, statut):
    return JsonResponse({"ok": False, "message": message}, status=statut)


@login_required
def liste(request):
    # Django ignore Meta.ordering quand la requête compte les zones : le tri est donc explicite.
    journaux = Journal.objects.annotate(nb_zones=Count("zones")).order_by(*Journal._meta.ordering)
    return render(request, "registre/liste.html", {"journaux": journaux})


@login_required
def formulaire(request, id=None):
    journal = get_object_or_404(Journal, pk=id) if id else None
    return render(
        request,
        "registre/formulaire.html",
        {
            "journal": journal,
            "titre": f"Modifier le journal n° {journal.pk}" if journal else "Nouveau journal de nettoyage",
            "date": journal.date_journal if journal else timezone.localdate(),
            "tableaux": services.tableaux(journal),
        },
    )


@login_required
@require_POST
def enregistrer(request):
    try:
        donnees = json.loads(request.body)
        identifiant = int(donnees.get("id") or 0)
    except (ValueError, TypeError, AttributeError):
        return _erreur("Données invalides", 400)

    journal = Journal()
    if identifiant:
        journal = Journal.objects.filter(pk=identifiant).first()
        if journal is None:
            return _erreur("Ce journal n'existe plus.", 404)
    try:
        services.enregistrer(journal, donnees)
    except ValidationError as erreur:
        return _erreur(" ".join(erreur.messages), 400)
    except Exception:
        # Le détail reste dans les logs du serveur, pas dans le navigateur.
        logger.exception("Échec de l'enregistrement du journal")
        return _erreur("Le serveur n'a pas pu enregistrer le journal. Réessaie.", 500)
    return JsonResponse({"ok": True, "id": journal.pk, "action": "modifié" if identifiant else "ajouté"})


@login_required
@require_POST
def supprimer(request, id):
    Journal.objects.filter(pk=id).delete()
    return JsonResponse({"ok": True})


@login_required
def importer(request):
    """Reprise des données de l'ancienne version PHP (administrateur seulement)."""
    if not request.user.is_superuser:
        raise PermissionDenied
    if request.method == "POST":
        fichier = request.FILES.get("fichier")
        try:
            if fichier is None:
                raise ValidationError("Choisis un fichier.")
            nombre = services.importer(json.loads(fichier.read().decode("utf-8-sig")))
        except ValueError:
            messages.error(request, "Ce fichier n'est pas un fichier JSON valide.")
        except ValidationError as erreur:
            messages.error(request, " ".join(erreur.messages))
        else:
            messages.success(request, f"{nombre} journaux importés.")
            return redirect("liste")
    return render(request, "registre/importer.html")
