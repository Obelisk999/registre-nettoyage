import datetime
import json
import os
from unittest import mock

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import CommandError, call_command
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape

from . import parametres, services
from .models import Journal, ZoneNettoyage


JOUR = datetime.date(2026, 12, 21)


def ligne(**champs):
    base = {"equipe": "Matin", "zone": "Urgence", "agent_affecte": "", "taches": "",
            "heure_debut": "06:00", "heure_fin": "14:00", "observation": ""}
    return base | champs


def moment(jour, heure, minute=0):
    return timezone.make_aware(datetime.datetime(2026, 12, jour, heure, minute))


JOURNEE = services.journee_de_service  # la vraie fonction, avant remplacement dans les tests


class RegistreTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser("chef", password="x")
        cls.agent = User.objects.create_user("agent", password="x")

    def setUp(self):
        self.client.force_login(self.agent)
        horloge = mock.patch("registre.services.journee_de_service", return_value=JOUR)
        horloge.start()
        self.addCleanup(horloge.stop)

    def envoyer(self, **champs):
        donnees = {"id": "0", "date": "2026-12-21", "agent_affecte": "Awa", "equipe": "Matin", "zone": "Urgence",
                   "taches": ["Parfumer"], "heure_debut": "08:00", "heure_fin": "08:30", "observation": ""} | champs
        return self.client.post(reverse("enregistrer"), json.dumps(donnees), content_type="application/json")

    def test_erreur_interne_cachee(self):
        with mock.patch("registre.services._zone", side_effect=RuntimeError("SQL secret")):
            with self.assertLogs("registre.views", "ERROR"):
                rep = self.envoyer()
        self.assertEqual(rep.status_code, 500)
        self.assertNotIn("SQL secret", rep.json()["message"])

    def test_connexion_obligatoire(self):
        identifiant = self.envoyer().json()["id"]
        anonyme = Client()
        for nom, args in [("accueil", []), ("saisie", []), ("nouveau_passage", []), ("passage", [identifiant]),
                          ("jour", ["2026-12-21"]), ("liste", []), ("reglages", []), ("donnees", []),
                          ("sauvegarde", []),
                          ("export_excel", []), ("importer", [])]:
            with self.subTest(nom):
                self.assertRedirects(anonyme.get(reverse(nom, args=args)),
                                     f"{reverse('connexion')}?next={reverse(nom, args=args)}")
        anonyme.post(reverse("supprimer", args=[Journal.objects.get().pk]))
        anonyme.post(reverse("supprimer_passage", args=[identifiant]))
        self.assertEqual(anonyme.post(reverse("enregistrer"), "{}", content_type="application/json").status_code, 302)
        self.assertEqual(ZoneNettoyage.objects.count(), 1)

    def test_bureau_reserve_a_admin(self):
        identifiant = self.envoyer().json()["id"]
        journal = Journal.objects.get().pk
        for nom, args in [("nouveau_passage", []), ("jour", ["2026-12-21"]), ("liste", []), ("reglages", []), ("donnees", []),
                          ("sauvegarde", []),
                          ("export_excel", []), ("importer", [])]:
            with self.subTest(nom):
                self.assertEqual(self.client.get(reverse(nom, args=args)).status_code, 403)
        for nom, args in [("supprimer", [journal]), ("supprimer_passage", [identifiant]),
                          ("responsables", ["2026-12-21"])]:
            with self.subTest(nom):
                self.assertEqual(self.client.post(reverse(nom, args=args)).status_code, 403)
        self.assertEqual(ZoneNettoyage.objects.count(), 1)

    def test_accueil_selon_le_compte(self):
        self.assertTemplateUsed(self.client.get(reverse("accueil")), "registre/formulaire.html")
        self.client.force_login(self.admin)
        self.assertTemplateUsed(self.client.get(reverse("accueil")), "registre/jour.html")

    def test_csrf_exige(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.agent)
        self.assertEqual(client.post(reverse("enregistrer"), "{}", content_type="application/json").status_code, 403)

    def test_tablettes_ne_s_effacent_pas(self):
        self.envoyer(zone="Urgence")
        self.envoyer(zone="Pharmacie", agent_affecte="Omar")
        self.envoyer(zone="Urgence", agent_affecte="Hodan", equipe="Soir")
        self.assertEqual((Journal.objects.count(), ZoneNettoyage.objects.count()), (1, 3))
        equipes = services.avancement(JOUR)["equipes"]
        self.assertEqual([e["faites"] for e in equipes], [2, 0, 1])

    def test_double_envoi(self):
        self.assertEqual(self.envoyer().json()["id"], self.envoyer().json()["id"])
        self.envoyer(heure_debut="10:00", heure_fin="10:20")  # vrai deuxième passage
        self.assertEqual(ZoneNettoyage.objects.count(), 2)

    def test_modification(self):
        identifiant = self.envoyer(taches=["Parfumer", "Tâche ancienne"]).json()["id"]
        page = self.client.get(reverse("passage", args=[identifiant]))
        self.assertContains(page, 'value="Tâche ancienne" checked')
        self.assertNotContains(page, "heure_fin")  # les heures sont pour le bureau
        self.envoyer(id=str(identifiant), agent_affecte="Omar", date="2020-01-01")
        zone = ZoneNettoyage.objects.get()
        self.assertEqual((zone.agent_affecte, zone.journal.date_journal), ("Omar", JOUR))

    def test_jours_ouverts_aux_agents(self):
        self.assertEqual(self.envoyer(date="2026-12-20").status_code, 200)  # saisie finie juste après 6 h
        for date in ("2026-12-19", "2026-12-22"):
            self.assertEqual(self.envoyer(date=date).status_code, 403)
        ancien = Journal.objects.create(date_journal="2026-12-01").zones.create(zone="Urgence", equipe="Matin")
        self.assertEqual(self.client.get(reverse("passage", args=[ancien.pk])).status_code, 403)
        self.assertEqual(self.envoyer(id=ancien.pk).status_code, 403)
        self.client.force_login(self.admin)
        self.assertEqual(self.envoyer(date="2026-12-19").status_code, 200)
        self.assertEqual(self.envoyer(id=ancien.pk).status_code, 200)

    def test_donnees_invalides(self):
        self.assertEqual(self.client.post(reverse("enregistrer"), "[", content_type="application/json").status_code, 400)
        self.assertEqual(self.client.post(reverse("enregistrer"), "[]", content_type="application/json").status_code, 400)
        for champs in ({"date": "2026-13-45"}, {"equipe": "Nuit"}, {"agent_affecte": "x" * 101}, {"agent_affecte": " "},
                       {"zone": ""}, {"taches": []}, {"taches": "Parfumer"}, {"taches": [1]}, {"heure_fin": "25:00"}):
            with self.subTest(champs):
                self.assertEqual(self.envoyer(**champs).status_code, 400)
        self.assertEqual(self.envoyer(id="999").status_code, 404)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("nouveau_passage"), {"date": "x"}).status_code, 404)
        self.assertEqual(Journal.objects.count(), 0)

    def test_texte_echappe(self):
        identifiant = self.envoyer(observation='"><script>alert(1)</script>').json()["id"]
        self.client.force_login(self.admin)
        for url in (reverse("passage", args=[identifiant]), reverse("jour", args=["2026-12-21"]),
                    reverse("liste") + "?q=script"):
            page = self.client.get(url)
            self.assertContains(page, "&lt;script&gt;")
            self.assertNotContains(page, "<script>alert(1)")

    def court(self, quand, **champs):
        """Le formulaire des agents : ni date ni heure, le serveur les ajoute."""
        donnees = {"agent_affecte": "Awa", "equipe": "Matin", "zone": "Urgence", "taches": ["Parfumer"],
                   "observation": ""} | champs
        with mock.patch("django.utils.timezone.now", return_value=quand), \
                mock.patch("registre.services.journee_de_service", JOURNEE):
            return self.client.post(reverse("enregistrer"), json.dumps(donnees), content_type="application/json")

    def test_formulaire_court(self):
        page = self.client.get(reverse("saisie"))
        for zone in parametres.ZONES:
            self.assertContains(page, f"<option>{escape(zone)}</option>")
        for champ in ("heure_debut", "heure_fin", 'name="date"', 'name="id"'):
            self.assertNotContains(page, champ)
        rep = self.court(moment(21, 9, 5))
        self.assertEqual((rep.status_code, rep.json()["retour"]), (200, reverse("saisie")))
        ligne_ = ZoneNettoyage.objects.get()
        self.assertEqual((ligne_.journal.date_journal, str(ligne_.heure_fin), ligne_.heure_debut),
                         (JOUR, "09:05:00", None))
        page = self.client.get(reverse("saisie"))
        self.assertContains(page, "<option>Awa</option>")
        self.assertContains(page, reverse("passage", args=[ligne_.pk]))

    def test_formulaire_court_envoye_deux_fois(self):
        """Wi-Fi coupé : l'agent appuie encore quelques minutes plus tard, il n'y a qu'une ligne."""
        premier = self.court(moment(21, 9, 5)).json()["id"]
        self.assertEqual(self.court(moment(21, 9, 9)).json()["id"], premier)
        self.court(moment(21, 11))  # vrai deuxième passage
        self.assertEqual(ZoneNettoyage.objects.count(), 2)

    def test_correction_courte_garde_les_heures(self):
        identifiant = self.envoyer().json()["id"]
        self.court(moment(21, 11), id=str(identifiant), agent_affecte="Omar")
        ligne_ = ZoneNettoyage.objects.get()
        self.assertEqual((ligne_.agent_affecte, str(ligne_.heure_debut), str(ligne_.heure_fin)),
                         ("Omar", "08:00:00", "08:30:00"))

    def test_date_selon_l_equipe(self):
        for quand, equipe, jour in [
            (moment(22, 7), "Soir", 21),       # l'équipe du soir remplit après 6 h
            (moment(22, 2), "Soir", 21), (moment(22, 1), "Après-midi", 21),
            (moment(22, 5, 45), "Matin", 22),  # arrivée un peu en avance
            (moment(22, 13, 50), "Après-midi", 22), (moment(22, 16), "Matin", 22),
        ]:
            with self.subTest(quand):
                self.assertEqual(services.jour_de_equipe(equipe, quand), datetime.date(2026, 12, jour))
        for quand, equipe in [(moment(22, 15), "Soir"), (moment(22, 9), "Après-midi")]:
            with self.subTest(quand):
                rep = self.court(quand, equipe=equipe)
                self.assertEqual(rep.status_code, 400)
                self.assertIn("pas encore commencé", rep.json()["message"])
        self.assertEqual(self.court(moment(22, 9), equipe="Nuit").status_code, 400)

    def test_ajout_par_le_bureau(self):
        self.client.force_login(self.admin)
        page = self.client.get(reverse("nouveau_passage"), {"date": "2026-12-05"})
        self.assertContains(page, 'name="date" value="2026-12-05"')
        self.assertContains(page, 'name="heure_debut"')
        self.assertEqual(self.envoyer(date="2026-12-05").json()["retour"], reverse("jour", args=["2026-12-05"]))

    def test_autre_endroit(self):
        identifiant = self.envoyer(zone="Parking").json()["id"]
        page = self.client.get(reverse("passage", args=[identifiant]))
        self.assertContains(page, '<option value="+" selected>Autre endroit</option>')
        self.assertContains(page, 'value="Parking"')

    def test_suppression(self):
        identifiant = self.envoyer().json()["id"]
        self.envoyer(zone="Pharmacie")
        self.client.force_login(self.admin)
        self.assertRedirects(self.client.post(reverse("supprimer_passage", args=[identifiant])),
                             reverse("jour", args=["2026-12-21"]))
        self.assertEqual(ZoneNettoyage.objects.get().zone, "Pharmacie")
        self.assertRedirects(self.client.post(reverse("supprimer", args=[Journal.objects.get().pk])), reverse("liste"))
        self.assertEqual((Journal.objects.count(), ZoneNettoyage.objects.count()), (0, 0))

    def test_pages_du_bureau(self):
        self.envoyer(observation="Fuite d'eau")
        Journal.objects.create()  # journal importé sans date
        self.client.force_login(self.admin)
        page = self.client.get(reverse("jour", args=["2026-12-21"]))
        self.assertContains(page, "Awa")
        self.assertContains(page, "Fuite d&#x27;eau")
        self.client.post(reverse("responsables", args=["2026-12-21"]), {"superviseur": "Hodan"})
        self.assertEqual(Journal.objects.get(date_journal=JOUR).superviseur, "Hodan")
        self.assertContains(self.client.get(reverse("liste")), "Sans date")
        self.assertContains(self.client.get(reverse("liste"), {"q": "fuite"}), "Urgence")
        self.assertRedirects(self.client.get(reverse("aller_au_jour"), {"date": "2026-12-05"}),
                             reverse("jour", args=["2026-12-05"]))
        for date in ("0001-01-01", "9999-12-31"):
            self.assertEqual(self.client.get(reverse("jour", args=[date])).status_code, 200)
        self.assertEqual(self.client.get(reverse("jour", args=["hier"])).status_code, 404)

    def test_donnees_sans_secret(self):
        self.client.force_login(self.admin)
        reglages = services.connection.settings_dict
        with mock.patch.dict(reglages, {"HOST": "ep-x.eu-central-1.aws.neon.tech", "USER": "proprio", "PASSWORD": "s3cret"}):
            page = self.client.get(reverse("donnees"))
        self.assertContains(page, "Francfort")
        for secret in ("ep-x", "proprio", "s3cret"):
            self.assertNotContains(page, secret)

    def test_export_excel(self):
        self.envoyer(observation="=1+1")
        self.client.force_login(self.admin)
        texte = self.client.get(reverse("export_excel")).content.decode("utf-8-sig")
        self.assertIn("2026-12-21;Matin;Urgence;Awa;08:00;08:30;Parfumer;'=1+1;", texte)

    def test_sauvegarde_puis_restauration(self):
        self.envoyer(observation="RAS")
        self.client.force_login(self.admin)
        self.client.post(reverse("responsables", args=["2026-12-21"]), {"superviseur": "Hodan"})
        copie = json.loads(self.client.get(reverse("sauvegarde")).content)
        Journal.objects.all().delete()
        self.assertRedirects(self.importer(copie), reverse("liste"))
        self.assertEqual(services.exporter(), copie)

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
        self.envoyer()
        self.assertEqual(Journal.objects.get(date_journal=JOUR).pk, 8)  # la numérotation continue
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


class HoraireTests(TestCase):
    def test_journee_et_equipe(self):
        for instant, jour, equipe in [
            (moment(21, 6), 21, "Matin"), (moment(21, 13, 59), 21, "Matin"), (moment(21, 14), 21, "Après-midi"),
            (moment(21, 22), 21, "Soir"), (moment(22, 2), 21, "Soir"), (moment(22, 5, 59), 21, "Soir"),
            (moment(22, 6), 22, "Matin"),
        ]:
            with self.subTest(instant):
                self.assertEqual(services.journee_de_service(instant), datetime.date(2026, 12, jour))
                self.assertEqual(services.equipe_en_cours(instant), equipe)
