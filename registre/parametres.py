# ============================================================
#  FICHIER À MODIFIER SELON TES BESOINS
#  - TACHES   : les tâches proposées dans chaque zone
#  - ZONES    : les zones affichées au départ dans un journal
#  - HORAIRES : les horaires par défaut de chaque équipe
# ============================================================
TACHES = [
    "Nettoyage et entretien",
    "Désinfection des surfaces et du mobilier",
    "Nettoyage avec anoxiyabale (inox)",
    "Nettoyage des filtres",
    "Nettoyage du sol",
    "Parfumer",
    "Vider les corbeilles",
    "Voyance des toilettes",
    "Désinfection des insectes",
    "Deep cleaning",
    "Réapprovisionnement des consommables (papier)",
]

ZONES = [
    # Étage 0
    "Couloir étage 0",
    "Urgence",
    "Pharmacie",
    "Cuisine de l'hôpital",
    "Imagerie",
    "Hall principal d'accueil",
    "Consultation",
    # Étage 1
    "Couloir étage 1",
    "Service pédiatrie",
    "Oncologie",
    "Chambres",
    "Stérilisation",
    "Service cardiologie",
    "Service administration",
    "Oncologie consultation",
    "Laboratoire",
    "Service médico-chirurgie",
    # Étage 2
    "Couloir étage 2",
    "Service chirurgie",
    "Service Bloc opératoire",
    "Service VIP",
]

HORAIRES = {
    "Matin": ("06:00", "14:00"),
    "Après-midi": ("14:00", "22:00"),
    "Soir": ("22:00", "06:00"),
}
