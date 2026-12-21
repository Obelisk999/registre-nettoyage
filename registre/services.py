"""Règles du registre : lecture du formulaire, enregistrement et import."""
from django.core.exceptions import ValidationError
from django.core.management.color import no_style
from django.db import connection, transaction
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime, parse_time

from . import parametres
from .models import Journal, ZoneNettoyage

CHAMPS_JOURNAL = ("agent_matin", "agent_apres_midi", "agent_soir", "superviseur")


def texte(valeur):
    return "" if valeur is None else str(valeur).replace("\x00", "").strip()


def _analyser(valeur, fonction, libelle):
    """Texte -> date ou heure ; vide -> None ; invalide -> ValidationError."""
    valeur = texte(valeur)
    if not valeur:
        return None
    try:
        resultat = fonction(valeur)
    except ValueError:
        resultat = None
    if resultat is None:
        raise ValidationError(f"{libelle} invalide : {valeur}")
    return resultat


def _est_remplie(zone):
    """Une ligne laissée telle qu'affichée (zone et horaires par défaut) n'est pas enregistrée."""
    if zone.agent_affecte or zone.taches or zone.observation:
        return True
    if zone.zone and zone.zone not in parametres.ZONES:
        return True
    debut, fin = (parse_time(h) for h in parametres.HORAIRES[zone.equipe])
    return (zone.heure_debut is not None and zone.heure_debut != debut) or (
        zone.heure_fin is not None and zone.heure_fin != fin
    )


def _zone(ligne):
    zone = ZoneNettoyage(
        zone=texte(ligne.get("zone")),
        equipe=texte(ligne.get("equipe")),
        agent_affecte=texte(ligne.get("agent_affecte")),
        taches=texte(ligne.get("taches")),
        heure_debut=_analyser(ligne.get("heure_debut"), parse_time, "Heure de début"),
        heure_fin=_analyser(ligne.get("heure_fin"), parse_time, "Heure de fin"),
        observation=texte(ligne.get("observation")),
    )
    zone.clean_fields(exclude=["journal"])
    return zone


def _remplir_journal(journal, donnees):
    journal.date_journal = _analyser(donnees.get("date_journal"), parse_date, "Date")
    for champ in CHAMPS_JOURNAL:
        setattr(journal, champ, texte(donnees.get(champ)))
    journal.clean_fields()


def _enregistrer_zones(journal, zones):
    for zone in zones:
        zone.journal = journal
    ZoneNettoyage.objects.bulk_create(zones)


@transaction.atomic
def enregistrer(journal, donnees):
    """Ajoute ou modifie un journal et remplace ses zones (tout ou rien)."""
    lignes = donnees.get("zones", [])
    if not isinstance(lignes, list) or not all(isinstance(ligne, dict) for ligne in lignes):
        raise ValidationError("Données invalides")

    _remplir_journal(journal, donnees)
    zones = [zone for zone in map(_zone, lignes) if _est_remplie(zone)]
    journal.save()
    journal.zones.all().delete()
    _enregistrer_zones(journal, zones)
    return journal


@transaction.atomic
def importer(donnees):
    """Importe l'export de l'ancienne base MySQL en gardant les numéros des journaux."""
    if Journal.objects.exists():
        raise ValidationError("Le registre contient déjà des journaux : import annulé.")
    if not isinstance(donnees, dict) or not isinstance(donnees.get("journaux"), list):
        raise ValidationError("Ce fichier n'est pas un export du registre.")

    for entree in donnees["journaux"]:
        try:
            journal = Journal(pk=int(entree["id"]))
            cree_le = parse_datetime(texte(entree.get("created_at")))
            if cree_le:
                journal.created_at = cree_le if timezone.is_aware(cree_le) else timezone.make_aware(cree_le)
            _remplir_journal(journal, entree)
            zones = [_zone(ligne) for ligne in entree["zones"]]
        except (KeyError, TypeError, ValueError, AttributeError) as erreur:
            raise ValidationError("Ce fichier n'est pas un export valide du registre.") from erreur
        except ValidationError as erreur:
            raise ValidationError(f"Journal n° {entree.get('id')} : {' '.join(erreur.messages)}") from erreur
        journal.save(force_insert=True)
        _enregistrer_zones(journal, zones)

    # Les numéros ont été imposés : la prochaine création doit continuer après le dernier.
    with connection.cursor() as curseur:
        for sql in connection.ops.sequence_reset_sql(no_style(), [Journal]):
            curseur.execute(sql)
    return len(donnees["journaux"])


def tableaux(journal=None):
    """Prépare les 3 tableaux du formulaire : zones enregistrées + zones par défaut."""
    enregistrees = list(journal.zones.all()) if journal else []
    resultat = []
    for numero, (equipe, (debut, fin)) in enumerate(parametres.HORAIRES.items()):
        existantes = [z for z in enregistrees if z.equipe == equipe]
        zones = []
        for nom in parametres.ZONES:
            memes = [z for z in existantes if z.zone == nom]
            zones += memes or [ZoneNettoyage(zone=nom, equipe=equipe)]
        zones += [z for z in existantes if z.zone not in parametres.ZONES]
        zones = zones or [ZoneNettoyage(equipe=equipe)]

        lignes = []
        for z in zones:
            cochees = z.liste_taches
            lignes.append(
                {
                    "zone": z.zone,
                    "agent": z.agent_affecte,
                    "taches": z.taches,
                    "resume": ", ".join(cochees),
                    "options": [(t, t in cochees) for t in dict.fromkeys(parametres.TACHES + cochees)],
                    "debut": z.heure_debut.strftime("%H:%M") if z.heure_debut else debut,
                    "fin": z.heure_fin.strftime("%H:%M") if z.heure_fin else fin,
                    "observation": z.observation,
                }
            )
        resultat.append({"id": f"tableau{numero}", "equipe": equipe, "debut": debut, "fin": fin, "lignes": lignes})
    return resultat
