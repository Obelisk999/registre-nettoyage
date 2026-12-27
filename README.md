# Registre de nettoyage

Application web pour suivre le nettoyage de l'Hôpital Al Shifa (Djibouti), assuré par l'entreprise ADP. Les agents touchent la zone terminée sur une tablette ; l'administratrice voit l'avancement des trois équipes depuis son bureau.

![Le suivi du jour](docs/captures/jour.png)

*Les noms et les chiffres visibles sur les captures sont des exemples.*

## Ce que fait l'application

- Voir les zones par étage, faites ou à faire
- Enregistrer une zone : agent, tâches, heures, observation
- Choisir l'équipe en cours automatiquement (matin, après-midi, soir)
- Suivre l'avancement des trois équipes et lire les observations
- Rechercher, corriger, supprimer ou imprimer un journal
- Exporter pour Excel et télécharger une sauvegarde
- Garder une seule ligne si le réseau coupe et que l'envoi part deux fois

## Captures

| **Les zones sur tablette** | **L'enregistrement d'une zone** |
|---|---|
| ![Les zones sur tablette](docs/captures/saisie.png) | ![L'enregistrement d'une zone](docs/captures/fiche.png) |

| **Les journaux enregistrés** | **Les tablettes autorisées** |
|---|---|
| ![Les journaux enregistrés](docs/captures/liste.png) | ![Les tablettes autorisées](docs/captures/tablettes.png) |

Le même écran sur téléphone :

<img src="docs/captures/telephone.png" alt="L'écran de saisie sur téléphone" width="260">

## Règles

- 21 zones sur 3 étages, 3 équipes et 11 tâches sont proposées par défaut.
- La journée va de 6 h à 6 h : à 2 h du matin, l'équipe du soir travaille encore sur la journée de la veille.
- Une zone absente de la liste peut être ajoutée à la main.

## Accès et sécurité

| Qui | Accès | Ce qu'il peut faire |
|---|---|---|
| Agents | Tablette autorisée | Voir les zones, saisir et corriger la journée en cours et la précédente |
| Administratrice | Nom et mot de passe | Tout voir, corriger, supprimer, exporter, sauvegarder et gérer les tablettes |

- **Tablettes sans mot de passe** : l'administratrice autorise chaque appareil une fois, avec un QR code à usage unique valable 15 minutes. Un appareil inconnu ne voit que la page de connexion.
- **Tablette perdue ou volée** : le bouton *Retirer* coupe son accès tout de suite.
- **Mot de passe réservé au bureau** : le compte est bloqué 15 minutes après 10 essais ratés.
- **Aucun secret dans le code** : la clé du site, l'adresse de la base et le compte administrateur viennent des variables d'environnement.

## Technologies

Python 3.13 · Django 5.2 · PostgreSQL (Neon) · Gunicorn · WhiteNoise · Segno pour les QR codes · HTML, CSS et JavaScript sans autre bibliothèque.

| Dossier | Contenu |
|---|---|
| `config/` | Réglages du projet et adresses des pages |
| `registre/` | L'application : données, règles, pages et tests |
| `registre/parametres.py` | **À modifier selon tes besoins** : zones, tâches et horaires |
| `outils/exporter_mysql.php` | Reprise des données de l'ancienne version PHP |
| `render.yaml`, `build.sh` | Mise en ligne sur Render |

## Lancer sur ton ordinateur

Il faut Python 3.13. Dans PowerShell :

```powershell
git clone https://github.com/Obelisk999/registre-nettoyage.git
cd registre-nettoyage
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:DEBUG='1'
.venv\Scripts\python.exe manage.py migrate
.venv\Scripts\python.exe manage.py createsuperuser
.venv\Scripts\python.exe manage.py runserver
```

Le site s'ouvre sur http://127.0.0.1:8000, avec une base SQLite locale. `DEBUG=1` sert uniquement sur ton ordinateur, jamais en ligne.

Lancer les 34 tests automatiques :

```powershell
.venv\Scripts\python.exe manage.py test
```

## Mettre en ligne

### 1. Créer la base sur Neon
1. Crée un compte sur https://neon.com, puis un projet **réservé à ce registre**, région **Europe (Frankfurt)**.
2. Clique sur *Connect* et copie l'adresse qui commence par `postgresql://`.

Cette adresse contient le mot de passe de la base : ne la partage pas et ne la mets jamais dans le code.

### 2. Déployer sur Render
1. Crée un compte sur https://render.com avec ton compte GitHub.
2. *New > Blueprint*, puis choisis le dépôt. Render lit le fichier `render.yaml`.
3. Remplis les valeurs demandées :

   | Variable | Valeur |
   |---|---|
   | `DATABASE_URL` | L'adresse copiée depuis Neon |
   | `ADMIN_USERNAME` | Le nom de l'administratrice |
   | `ADMIN_PASSWORD` | Un mot de passe long et unique, différent du nom. S'il est trop simple, le déploiement s'arrête |

4. Attends la fin du déploiement, puis ouvre l'adresse `https://….onrender.com`.
5. Connecte-toi, puis supprime `ADMIN_PASSWORD` dans *Environment* : il ne sert plus.

Ensuite, chaque changement envoyé sur la branche `main` met le site à jour tout seul.

### 3. Reprendre l'ancien registre (facultatif)
WampServer démarré, lance dans PowerShell, sur une seule ligne, avec tes propres chemins :

```powershell
C:\wamp64\bin\php\php8.3.28\php.exe outils\exporter_mysql.php C:\wamp64\www\registre_nettoyage_modifie2 "$env:USERPROFILE\Desktop\export_registre.json"
```

Sur le site, connecté en administrateur, clique sur **Importer l'ancien registre** et choisis ce fichier. Fais-le **avant** toute saisie : l'import est refusé si le registre n'est pas vide.

### 4. Autoriser les tablettes
Page **Tablettes** : donne un nom à la tablette, puis scanne le QR code avec elle. Tablette remplacée ou cookies effacés : *Nouveau QR code*.

### 5. Sauvegarder
Page **Données** : télécharge la sauvegarde `.json` chaque semaine. Elle se restaure avec *Importer*, dans un registre vide.
Ces fichiers contiennent des noms : ne les mets pas sur GitHub.

### Limites de l'offre gratuite de Render
- Sans visite pendant 15 minutes, le site s'endort. La visite suivante le réveille en 15 à 60 secondes.
- Un site endormi répond « 502 » à UptimeRobot, qui l'affiche alors *Down* : ce n'est pas une panne.
- Les 750 heures gratuites par mois sont partagées entre tous les sites du compte.
