// Comportements communs. Les pages restent simples : une page = une action.
(function () {
  'use strict';

  // --- Formulaire d'une zone (tablette) ---
  var form = document.getElementById('passage');
  if (form) {
    var agent = form.elements.agent_affecte;
    var erreur = document.getElementById('erreur');
    var modifie = false;

    var majNoms = function () {
      erreur.hidden = true; // l'agent corrige : l'ancien message n'a plus lieu d'être
      form.querySelectorAll('[data-nom]').forEach(function (b) {
        b.setAttribute('aria-pressed', b.dataset.nom === agent.value.trim());
      });
    };
    majNoms();
    form.addEventListener('input', function () { modifie = true; majNoms(); });

    form.addEventListener('click', function (e) {
      var nom = e.target.closest('[data-nom]');
      var duree = e.target.closest('[data-duree]');
      if (nom) { agent.value = nom.dataset.nom; modifie = true; majNoms(); }
      if (duree) {
        var fin = form.elements.heure_fin;
        if (!fin.value) {
          var m = new Date();
          fin.value = deux(m.getHours()) + ':' + deux(m.getMinutes());
        }
        var p = fin.value.split(':');
        var debut = (+p[0] * 60 + +p[1] - duree.dataset.duree + 1440) % 1440;
        form.elements.heure_debut.value = deux(Math.floor(debut / 60)) + ':' + deux(debut % 60);
        modifie = true;
      }
    });

    var montrer = function (texte) {
      erreur.textContent = texte;
      erreur.hidden = false;
    };

    form.addEventListener('submit', function (e) {
      e.preventDefault();
      var champs = new FormData(form);
      var donnees = Object.fromEntries(champs);
      donnees.taches = champs.getAll('taches');
      delete donnees.csrfmiddlewaretoken;
      var bouton = form.querySelector('button[type=submit]');
      bouton.disabled = true;
      bouton.textContent = 'Enregistrement…';
      erreur.hidden = true;

      fetch(form.dataset.url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': champs.get('csrfmiddlewaretoken') },
        body: JSON.stringify(donnees)
      }).then(function (r) {
        var json = (r.headers.get('Content-Type') || '').indexOf('application/json') === 0;
        if (r.redirected || !json) { throw new Error('session'); }
        return r.json();
      }).then(function (rep) {
        if (!rep.ok) { throw new Error('message:' + rep.message); }
        modifie = false;
        window.location.href = rep.retour;
      }).catch(function (err) {
        bouton.disabled = false;
        bouton.textContent = 'Enregistrer';
        if (err.message.indexOf('message:') === 0) {
          montrer(err.message.slice(8));
        } else if (err.message === 'session') {
          montrer('Pas enregistré : cet appareil n’est plus connecté. Notez votre saisie, puis prévenez la responsable.');
        } else {
          montrer('Pas enregistré : vérifiez le Wi-Fi, puis touchez à nouveau « Enregistrer ». Votre saisie est toujours là.');
        }
      });
    });

    // Tablette partagée : une fiche ouverte puis abandonnée sans saisie revient à la liste.
    if (form.elements.id.value === '0') {
      setTimeout(function () {
        if (!modifie) { window.location.href = form.querySelector('.retour').href; }
      }, 3 * 60 * 1000);
    }
  }

  function deux(n) { return (n < 10 ? '0' : '') + n; }

  // --- Confirmation avant suppression ---
  var dialogue = document.getElementById('confirmation');
  document.addEventListener('click', function (e) {
    var b = e.target.closest('[data-supprimer]');
    if (b && dialogue) {
      dialogue.querySelector('form').action = b.dataset.supprimer;
      document.getElementById('question').textContent = b.dataset.question;
      var valider = dialogue.querySelector('[type=submit]');
      valider.textContent = b.dataset.action || 'Supprimer';
      dialogue.showModal();
    }
    if (e.target.closest('[data-fermer]')) { dialogue.close(); }
    if (e.target.closest('[data-imprimer]')) { window.print(); }
  });

  // --- Mise à jour des écrans de suivi ---
  // Volontairement PAS de rechargement régulier : des tablettes allumées jour et nuit
  // empêcheraient la base Neon de se mettre en veille et épuiseraient l'offre gratuite.
  // On recharge au réveil de l'écran, et au premier geste après 5 minutes sans activité.
  if (document.querySelector('[data-actualiser]')) {
    var charge = Date.now();
    var perime = function () { return Date.now() - charge > 5 * 60 * 1000; };
    document.addEventListener('visibilitychange', function () {
      if (!document.hidden && perime()) { window.location.reload(); }
    });
    document.addEventListener('click', function (e) {
      if (perime() && !e.target.closest('a, button, input')) { window.location.reload(); }
    });
    window.addEventListener('pageshow', function (e) {
      if (e.persisted) { window.location.reload(); }
    });
  }
})();
