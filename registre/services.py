"""Règles du registre : journée de service, enregistrement, tableaux, export et import."""
import datetime

from django.core.exceptions import ValidationError
from django.core.management.color import no_style
from django.db import connection, transaction
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime, parse_time

from . import parametres
from .models import SEPARATEUR_TACHES, Journal, ZoneNettoyage

AVANCE = datetime.timedelta(minutes=30)  # saisie juste avant le début de l'équipe
RETARD = datetime.timedelta(hours=4)  # saisie après la fin de l'équipe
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


def journee_de_service(moment=None):
    """Date du registre : la journée va du début de la 1re équipe au lendemain matin.

    À 2 h du matin, l'équipe du soir travaille donc encore sur la journée d'hier.
    """
    moment = timezone.localtime(moment)
    debut = parse_time(next(iter(parametres.HORAIRES.values()))[0])
    return moment.date() - datetime.timedelta(days=moment.time() < debut)


def equipe_en_cours(moment=None):
    heure = timezone.localtime(moment).time()
    for equipe, horaires in parametres.HORAIRES.items():
        debut, fin = map(parse_time, horaires)
        if debut <= heure < fin or (fin <= debut and (heure >= debut or heure < fin)):
            return equipe
    return next(iter(parametres.HORAIRES))


def jour_de_equipe(equipe, moment=None):
    """La journée du registre pour cette équipe, même si la saisie est faite un peu avant ou après son service."""
    moment = timezone.localtime(moment)
    jour = journee_de_service(moment)
    un_jour = datetime.timedelta(days=1)
    debut, fin = map(parse_time, parametres.HORAIRES[equipe])
    premiere = parse_time(next(iter(parametres.HORAIRES.values()))[0])

    def quand(date, heure):  # une heure d'avant la 1re équipe tombe le lendemain matin
        return timezone.make_aware(datetime.datetime.combine(date + un_jour * (heure < premiere), heure))

    if quand(jour + un_jour, debut) - moment <= AVANCE:
        return jour + un_jour
    if quand(jour, debut) - moment <= AVANCE:
        return jour
    fin_hier = quand(jour - un_jour, fin)
    if fin_hier <= quand(jour - un_jour, debut):
        fin_hier += un_jour
    if moment - fin_hier <= RETARD:  # l'équipe du soir qui remplit après 6 h
        return jour - un_jour
    raise ValidationError(f"L'équipe « {equipe} » n'a pas encore commencé. Vérifiez l'équipe.")


def journal_du_jour(jour):
    """Le journal de cette date, créé au besoin. À appeler dans une transaction."""
    if connection.vendor == "postgresql":
        # Deux tablettes qui commencent la journée en même temps ne créent qu'un seul journal.
        with connection.cursor() as curseur:
            curseur.execute("SELECT pg_advisory_xact_lock(%s)", [jour.toordinal()])
    return Journal.objects.filter(date_journal=jour).order_by("pk").first() or Journal.objects.create(date_journal=jour)


@transaction.atomic
def enregistrer_passage(donnees, jour, passage=None):
    """Ajoute ou modifie UNE zone nettoyée, sans toucher à celles des autres tablettes.

    Le formulaire court n'envoie pas tout : ce qui manque garde sa valeur, ou reste vide.
    """
    champs = ("zone", "equipe", "agent_affecte", "taches", "heure_debut", "heure_fin", "observation")
    if passage:
        avant = {champ: getattr(passage, champ) for champ in champs} | {"taches": passage.liste_taches}
        donnees = avant | {champ: donnees[champ] for champ in champs if champ in donnees}
    taches = donnees.get("taches", [])
    if not isinstance(taches, list) or not all(isinstance(t, str) for t in taches):
        raise ValidationError("Données invalides")
    nouveau = _zone({**donnees, "taches": SEPARATEUR_TACHES.join(filter(None, map(texte, taches)))})
    if not nouveau.zone:
        raise ValidationError("Choisissez l'endroit.")
    if not nouveau.agent_affecte:
        raise ValidationError("Choisissez votre nom.")
    if not nouveau.taches and not nouveau.observation:
        raise ValidationError("Cochez le travail fait.")

    valeurs = {champ: getattr(nouveau, champ) for champ in champs}
    if passage:
        for champ, valeur in valeurs.items():
            setattr(passage, champ, valeur)
        passage.save(update_fields=champs)
        return passage
    journal = journal_du_jour(jour)
    # Même envoi reçu deux fois (réseau coupé puis nouvel essai) : on ne garde qu'une ligne.
    if "heure_fin" in donnees:
        return journal.zones.filter(**valeurs).first() or journal.zones.create(**valeurs)
    # Formulaire court : l'heure est celle de l'envoi, le nouvel essai arrive donc un peu plus tard.
    maintenant = timezone.localtime().replace(second=0, microsecond=0)
    recentes = {(maintenant - datetime.timedelta(minutes=m)).time() for m in range(10)}
    valeurs.pop("heure_fin")
    return (journal.zones.filter(**valeurs, heure_fin__in=recentes).first()
            or journal.zones.create(**valeurs, heure_fin=maintenant.time()))


@transaction.atomic
def enregistrer_responsables(jour, donnees):
    journal = journal_du_jour(jour)
    for champ in CHAMPS_JOURNAL:
        setattr(journal, champ, texte(donnees.get(champ)))
    journal.clean_fields()
    journal.save(update_fields=CHAMPS_JOURNAL)


def passages_du_jour(jour):
    return ZoneNettoyage.objects.filter(journal__date_journal=jour).order_by("pk")


def avancement(jour):
    """Les lignes de la journée et, pour chaque équipe, les zones qui restent à faire."""
    passages = list(passages_du_jour(jour))
    faites = {(p.zone, p.equipe) for p in passages}
    return {
        "passages": passages,
        "equipes": [{"nom": equipe, "total": len(parametres.ZONES),
                     "faites": sum((zone, equipe) in faites for zone in parametres.ZONES),
                     "restantes": [zone for zone in parametres.ZONES if (zone, equipe) not in faites]}
                    for equipe in parametres.HORAIRES],
    }


def noms_agents(limite=60):
    """Derniers noms saisis, rangés de A à Z pour la liste « Votre nom »."""
    recents = ZoneNettoyage.objects.exclude(agent_affecte="").order_by("-pk").values_list("agent_affecte", flat=True)
    return sorted(list(dict.fromkeys(recents[:1000]))[:limite], key=str.casefold)


def exporter():
    """Sauvegarde complète, au format accepté par importer()."""
    def heure(valeur):
        return valeur.isoformat() if valeur else None

    return {"journaux": [
        {"id": j.pk, "date_journal": heure(j.date_journal), "created_at": j.created_at.isoformat(),
         **{champ: getattr(j, champ) for champ in CHAMPS_JOURNAL},
         "zones": [{"zone": z.zone, "equipe": z.equipe, "agent_affecte": z.agent_affecte, "taches": z.taches,
                    "heure_debut": heure(z.heure_debut), "heure_fin": heure(z.heure_fin),
                    "observation": z.observation} for z in j.zones.all()]}
        for j in Journal.objects.order_by("pk").prefetch_related("zones")]}


def stockage():
    """Où sont les données. N'expose ni adresse de connexion, ni utilisateur, ni mot de passe."""
    hote = str(connection.settings_dict.get("HOST") or "")
    with connection.cursor() as curseur:
        if connection.vendor == "postgresql":
            curseur.execute("SELECT pg_database_size(current_database())")
        else:
            curseur.execute("SELECT page_count * page_size FROM pragma_page_count(), pragma_page_size()")
        taille = curseur.fetchone()[0]
    neon = hote.endswith(".neon.tech")
    return {
        "neon": neon,
        "base": "Neon" if neon else "PostgreSQL" if hote else "fichier d'essai",
        "lieu": "Francfort, Allemagne" if "eu-central-1" in hote else "" if hote else "Cet ordinateur",
        "taille": taille,
        "journaux": Journal.objects.count(),
        "passages": ZoneNettoyage.objects.count(),
        "premier": Journal.objects.exclude(date_journal=None).order_by("date_journal").first(),
        "dernier": Journal.objects.exclude(date_journal=None).order_by("-date_journal").first(),
    }
