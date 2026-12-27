"""Les deux comptes. Les mots de passe ne sont pas écrits en clair dans le code."""
import hashlib
import hmac
from functools import wraps
from time import sleep

from django.shortcuts import redirect, render

# nom en minuscules : (rôle, sel, empreinte du mot de passe)
COMPTES = {
    "adp": ("agent", "c826b203b32851a01cfb04d1943e64f2", "8141f6f94c40085b3987d2d288e7704527ad252250d1a252c1380155a8a1be22"),
    "admin adp": ("admin", "404f35e9b92bc41c8fb9224a8222a69d", "706886c49cde3fcbe5bed3401b8b62465d486a07e5fa0f5a6a0cc3ffdaaee08c"),
}


def connexion(request):
    erreur = ""
    if request.method == "POST":
        nom = " ".join(request.POST.get("nom", "").split()).lower()
        compte = COMPTES.get(nom)
        if compte:
            role, sel, attendu = compte
            mdp = request.POST.get("mot_de_passe", "").encode()
            obtenu = hashlib.pbkdf2_hmac("sha256", mdp, bytes.fromhex(sel), 600000).hex()
            if hmac.compare_digest(obtenu, attendu):
                request.session.flush()
                request.session["role"] = role
                if role == "admin":
                    request.session.set_expiry(0)
                return redirect("bureau" if role == "admin" else "saisie")
        sleep(1)
        erreur = "Nom d’utilisateur ou mot de passe incorrect."
    return render(request, "connexion.html", {"erreur": erreur})


def deconnexion(request):
    if request.method == "POST":
        request.session.flush()
    return redirect("connexion")


def reserve(*roles):
    def decorateur(vue):
        @wraps(vue)
        def protegee(request, *args, **kwargs):
            if request.session.get("role") not in roles:
                return redirect("connexion")
            return vue(request, *args, **kwargs)
        return protegee
    return decorateur
