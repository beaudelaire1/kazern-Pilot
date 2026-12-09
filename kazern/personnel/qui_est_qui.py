"""« Qui est qui » du centre (P5.4) : organigramme par fonction et contacts professionnels.

Ouvert à tout agent du centre. Le courriel professionnel (celui du compte) est visible de tous ;
le téléphone, donnée personnelle chiffrée, seulement des rôles qui voient déjà les coordonnées.
"""

from dataclasses import dataclass, field

from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.shortcuts import render
from django.utils import timezone

from kazern.comptes.models import Habilitation, Role
from kazern.comptes.perimetre import a_role
from kazern.core.vues import choisir_cis
from kazern.planning.models import Equipe

from . import selectors
from .models import Agent

# Ordre de l'organigramme : du commandement aux référents.
FONCTIONS = (
    (Role.CHEF_CENTRE, "Chef de centre et adjoints"),
    (Role.CHEF_GARDE, "Chefs de garde"),
    (Role.CHEF_AGRES, "Chefs d'agrès"),
    (Role.REFERENT_MATERIEL, "Référents matériel"),
    (Role.REFERENT_FORMATION, "Formateurs et référents formation"),
    (Role.REFERENT_APTITUDE, "Référents aptitude"),
    (Role.GESTIONNAIRE_RH, "Ressources humaines"),
)


@dataclass
class Bloc:
    titre: str
    personnes: list = field(default_factory=list)


@login_required
def qui_est_qui(request):
    cis, centres = choisir_cis(request)
    aujourd_hui = timezone.localdate()
    habilitations = (
        Habilitation.objects.filter(
            Q(cis=cis) | Q(groupement_id=cis.groupement_id),
            role__in=[r for r, _ in FONCTIONS],
            debut__lte=aujourd_hui,
        )
        .filter(Q(fin__isnull=True) | Q(fin__gt=aujourd_hui))
        .select_related("utilisateur")
    )
    utilisateurs = {h.utilisateur_id for h in habilitations}
    agents = {
        a.utilisateur_id: a
        for a in Agent.objects.filter(utilisateur_id__in=utilisateurs).select_related("grade", "utilisateur")
    }
    blocs = {role: Bloc(titre) for role, titre in FONCTIONS}
    vus = set()
    for h in sorted(habilitations, key=lambda h: (h.utilisateur.last_name, h.utilisateur.first_name)):
        if (h.role, h.utilisateur_id) in vus or not h.utilisateur.is_active:
            continue
        vus.add((h.role, h.utilisateur_id))
        blocs[h.role].personnes.append({"utilisateur": h.utilisateur, "agent": agents.get(h.utilisateur_id)})
    groupes = (
        Equipe.objects.filter(cis=cis, actif=True)
        .select_related("chef__grade", "adjoint__grade")
        .prefetch_related("membres")
    )
    contexte = {
        "cis": cis,
        "centres": centres,
        "blocs": [b for b in blocs.values() if b.personnes],
        "groupes": groupes,
        "voir_telephone": a_role(request.user, selectors.ROLES_COORDONNEES, cis.pk),
        "effectif": selectors.agents_du_cis([cis.pk]).count(),
    }
    return render(request, "personnel/qui_est_qui.html", contexte)
