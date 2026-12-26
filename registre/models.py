from django.db import models
from django.utils import timezone

SEPARATEUR_TACHES = " | "


class Journal(models.Model):
    """Une journée : la date, les agents des 3 équipes et le superviseur."""

    date_journal = models.DateField("date", null=True, blank=True)
    agent_matin = models.CharField("agent matin", max_length=100, blank=True)
    agent_apres_midi = models.CharField("agent après-midi", max_length=100, blank=True)
    agent_soir = models.CharField("agent soir", max_length=100, blank=True)
    superviseur = models.CharField("superviseur / chef d'équipe", max_length=100, blank=True)
    created_at = models.DateTimeField("créé le", default=timezone.now, editable=False)

    class Meta:
        verbose_name = "journal"
        verbose_name_plural = "journaux"
        ordering = [models.F("date_journal").desc(nulls_last=True), "-id"]

    def __str__(self):
        return f"Journal n° {self.pk} ({self.date_journal or 'sans date'})"


class ZoneNettoyage(models.Model):
    """Une zone nettoyée par une équipe : agent, tâches, horaires, observation."""

    class Equipe(models.TextChoices):
        MATIN = "Matin"
        APRES_MIDI = "Après-midi", "Après-midi"
        SOIR = "Soir"

    journal = models.ForeignKey(Journal, on_delete=models.CASCADE, related_name="zones")
    zone = models.CharField(max_length=100, blank=True)
    equipe = models.CharField("équipe", max_length=20, choices=Equipe.choices)
    agent_affecte = models.CharField("agent affecté", max_length=100, blank=True)
    taches = models.TextField("tâches", blank=True, help_text="Séparées par « | »")
    heure_debut = models.TimeField("début", null=True, blank=True)
    heure_fin = models.TimeField("fin", null=True, blank=True)
    observation = models.TextField(blank=True)

    class Meta:
        verbose_name = "zone nettoyée"
        verbose_name_plural = "zones nettoyées"
        ordering = ["id"]

    def __str__(self):
        return f"{self.zone} ({self.equipe})"

    @property
    def liste_taches(self):
        return self.taches.split(SEPARATEUR_TACHES) if self.taches else []


class EssaiConnexion(models.Model):
    """Mots de passe ratés, gardés 15 minutes pour bloquer ceux qui cherchent à deviner."""
    nom = models.CharField(max_length=150, db_index=True)
    quand = models.DateTimeField(auto_now_add=True)
