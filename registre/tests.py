import datetime
import json
import os
from unittest import mock

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import CommandError, call_command
from django.test import Client, TestCase
from django.urls import reverse

from . import parametres
from .models import Journal, ZoneNettoyage


def ligne(**champs):
    base = {"equipe": "Matin", "zone": "Urgence", "agent_affecte": "", "taches": "",
            "heure_debut": "06:00", "heure_fin": "14:00", "observation": ""}
    return base | champs


class RegistreTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser("chef", password="x")
        cls.agent = User.objects.create_user("agent", password="x")

    def setUp(self):
        self.client.force_login(self.agent)

    def test_erreur_interne_cachee(self):
        with mock.patch("registre.services._enregistrer_zones", side_effect=RuntimeError("SQL secret")):
            with self.assertLogs("registre.views", "ERROR"):
                rep = self.envoyer([ligne(agent_affecte="Awa")])
        self.assertEqual(rep.status_code, 500)
        self.assertNotIn("SQL secret", rep.json()["message"])
        self.assertEqual(Journal.objects.count(), 0)  # rien n'est enregistré à moitié

    def envoyer(self, zones=(), **champs):
        donnees = {"id": "0", "date_journal": "2026-12-21", "agent_matin": "Ali", "zones": list(zones)} | champs
        return self.client.post(reverse("enregistrer"), json.dumps(donnees), content_type="application/json")

    def test_connexion_obligatoire(self):
        journal = Journal.objects.create()
        anonyme = Client()
        for nom, args in [("liste", []), ("nouveau", []), ("modifier", [journal.pk]), ("importer", [])]:
            self.assertRedirects(anonyme.get(reverse(nom, args=args)),
                                 f"{reverse('connexion')}?next={reverse(nom, args=args)}")
        anonyme.post(reverse("supprimer", args=[journal.pk]))
        anonyme.post(reverse("enregistrer"), "{}", content_type="application/json")
        self.assertEqual(Journal.objects.count(), 1)

    def test_csrf_exige(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.agent)
        self.assertEqual(client.post(reverse("enregistrer"), "{}", content_type="application/json").status_code, 403)

    def test_lignes_non_touchees_ignorees(self):
        zones = [ligne(equipe=e, zone=z, heure_debut=d, heure_fin=f)
                 for e, (d, f) in parametres.HORAIRES.items() for z in parametres.ZONES]
        self.assertTrue(self.envoyer(zones).json()["ok"])
        self.assertEqual(ZoneNettoyage.objects.count(), 0)

    def test_lignes_remplies_gardees(self):
        self.envoyer([ligne(agent_affecte="Awa"), ligne(taches="Parfumer"), ligne(observation="RAS"),
                      ligne(heure_debut="07:15"), ligne(zone="Parking")])
        self.assertEqual(ZoneNettoyage.objects.count(), 5)

    def test_ajout_puis_modification(self):
        identifiant = self.envoyer([ligne(agent_affecte="Awa", taches="Parfumer | Tâche ancienne")]).json()["id"]
        page = self.client.get(reverse("modifier", args=[identifiant]))
        self.assertContains(page, "Awa")
        self.assertContains(page, 'value="Tâche ancienne" checked')
        self.assertContains(page, 'value="Laboratoire"')  # les zones vides restent proposées
        self.assertContains(page, 'value="2026-12-21"')

        rep = self.envoyer([ligne(agent_affecte="Omar")], id=str(identifiant), agent_matin="Hodan").json()
        self.assertEqual(rep["action"], "modifié")
        journal = Journal.objects.get()
        self.assertEqual(journal.agent_matin, "Hodan")
        self.assertEqual([z.agent_affecte for z in journal.zones.all()], ["Omar"])

    def test_donnees_invalides(self):
        self.assertEqual(self.client.post(reverse("enregistrer"), "[", content_type="application/json").status_code, 400)
        self.assertEqual(self.envoyer(date_journal="2026-13-45").status_code, 400)
        self.assertEqual(self.envoyer([ligne(equipe="Nuit")]).status_code, 400)
        self.assertEqual(self.envoyer([ligne(agent_affecte="x" * 101)]).status_code, 400)
        self.assertEqual(self.envoyer(zones=["texte"]).status_code, 400)
        self.assertEqual(self.envoyer(id="999").status_code, 404)
        self.assertEqual(Journal.objects.count(), 0)

    def test_texte_echappe(self):
        identifiant = self.envoyer([ligne(observation='"><script>alert(1)</script>')]).json()["id"]
        self.assertNotContains(self.client.get(reverse("modifier", args=[identifiant])), "<script>alert(1)")

    def test_suppression(self):
        identifiant = self.envoyer([ligne(agent_affecte="Awa")]).json()["id"]
        self.assertTrue(self.client.post(reverse("supprimer", args=[identifiant])).json()["ok"])
        self.assertEqual((Journal.objects.count(), ZoneNettoyage.objects.count()), (0, 0))

    def test_liste_triee(self):
        for date in ("2026-01-01", "2026-03-01", ""):
            self.envoyer(date_journal=date)
        dates = [j.date_journal for j in self.client.get(reverse("liste")).context["journaux"]]
        self.assertEqual(dates, [datetime.date(2026, 3, 1), datetime.date(2026, 1, 1), None])

    def importer(self, donnees):
        fichier = SimpleUploadedFile("export.json", json.dumps(donnees).encode())
        return self.client.post(reverse("importer"), {"fichier": fichier})

    def test_import(self):
        export = {"journaux": [{"id": 7, "date_journal": "2026-12-05", "agent_matin": "Ali", "agent_soir": None,
                                "created_at": "2026-12-05 09:04:00",
                                "zones": [ligne(heure_debut="06:00:00", observation=None)]}]}
        self.assertEqual(self.importer(export).status_code, 403)  # réservé à l'administrateur
        self.client.force_login(self.admin)
        self.assertRedirects(self.importer(export), reverse("liste"))
        journal = Journal.objects.get()
        self.assertEqual((journal.pk, journal.agent_soir, journal.zones.count()), (7, "", 1))
        self.assertEqual(self.envoyer().json()["id"], 8)  # la numérotation continue
        self.importer(export)  # deuxième import refusé
        self.assertEqual(Journal.objects.count(), 2)

    def test_import_invalide_annule_tout(self):
        self.client.force_login(self.admin)
        self.importer({"journaux": [{"id": 1, "zones": []}, {"id": 2, "zones": [ligne(equipe="Nuit")]}]})
        self.assertEqual(Journal.objects.count(), 0)

    def test_creer_admin(self):
        with mock.patch.dict(os.environ, {"ADMIN_USERNAME": "adp", "ADMIN_PASSWORD": "12345"}):
            self.assertRaises(CommandError, call_command, "creer_admin")
        with mock.patch.dict(os.environ, {"ADMIN_USERNAME": "adp", "ADMIN_PASSWORD": "Balai-Vert-Matin-77"}):
            call_command("creer_admin", stdout=mock.Mock())
            call_command("creer_admin", stdout=mock.Mock())
        self.assertTrue(User.objects.get(username="adp").is_superuser)
