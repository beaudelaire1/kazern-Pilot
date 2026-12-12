"""Régressions T14 : contexte de travail et autorisation courante."""

from datetime import timedelta

import pytest
from django.core.exceptions import PermissionDenied
from django.test import RequestFactory
from django.utils import timezone

from kazern.comptes.models import Habilitation, Role
from kazern.comptes.perimetre import a_role, cis_accessibles
from kazern.core.vues import choisir_cis
from kazern.personnel.selectors import agents_visibles

pytestmark = pytest.mark.django_db


def requete(utilisateur, *, methode="get", params=None, session=None):
    request = getattr(RequestFactory(), methode)("/test/", data=params or {})
    request.user = utilisateur
    request.session = {} if session is None else session
    return request


def test_affectation_ne_confere_pas_un_droit(fabrique, org):
    u = fabrique.utilisateur(Role.AGENT, cis=org["a"])
    fabrique.agent(org["b"], utilisateur=u)
    assert choisir_cis(requete(u))[0] == org["a"]
    with pytest.raises(PermissionDenied):
        choisir_cis(requete(u, params={"cis": org["b"].pk}))


@pytest.mark.parametrize("methode", ["get", "post"])
def test_centre_explicite_hors_perimetre_refuse(fabrique, org, methode):
    u = fabrique.utilisateur(Role.CHEF_CENTRE, cis=org["a"])
    session = {"kp_cis": org["a"].pk}
    with pytest.raises(PermissionDenied):
        choisir_cis(requete(u, methode=methode, params={"cis": org["b"].pk}, session=session))
    assert session["kp_cis"] == org["a"].pk


def test_session_revoquee_pas_de_repli_sur_mutation(fabrique, org):
    u = fabrique.utilisateur(Role.CHEF_CENTRE, cis=org["a"])
    h = Habilitation.objects.create(utilisateur=u, role=Role.CHEF_CENTRE, cis=org["b"])
    assert cis_accessibles(u) == {org["a"].pk, org["b"].pk}
    h.delete()
    assert cis_accessibles(u) == {org["a"].pk}
    session = {"kp_cis": org["b"].pk}
    with pytest.raises(PermissionDenied):
        choisir_cis(requete(u, methode="post", session=session))
    assert session["kp_cis"] == org["b"].pk
    assert choisir_cis(requete(u, session=session))[0] == org["a"]


def test_mutation_multicentre_exige_un_contexte(fabrique, org):
    u = fabrique.utilisateur(Role.CHEF_CENTRE, sdis=org["sdis"])
    with pytest.raises(PermissionDenied):
        choisir_cis(requete(u, methode="post"))
    assert choisir_cis(requete(u, methode="post", params={"cis": org["b"].pk}))[0] == org["b"]


@pytest.mark.parametrize("fermer_groupement", [False, True])
def test_centre_inactif_exclu(fabrique, org, fermer_groupement):
    u = fabrique.utilisateur(Role.CHEF_CENTRE, sdis=org["sdis"])
    objet = org["b"].groupement if fermer_groupement else org["b"]
    objet.actif = False
    objet.save(update_fields=["actif"])
    assert cis_accessibles(u) == {org["a"].pk}
    assert not a_role(u, [Role.CHEF_CENTRE], org["b"].pk)


@pytest.mark.parametrize("future", [False, True])
def test_agents_visibles_exclut_affectation_non_courante(fabrique, org, future):
    u = fabrique.utilisateur(Role.CHEF_CENTRE, cis=org["a"])
    agent = fabrique.agent(org["a"])
    jour = timezone.localdate()
    if future:
        agent.affectations.update(debut=jour + timedelta(days=1))
    else:
        agent.affectations.update(fin=jour - timedelta(days=1))
    assert not agents_visibles(u).filter(pk=agent.pk).exists()


def test_superutilisateur_inactif_sans_autorisation(django_user_model, org):
    u = django_user_model.objects.create(username="inactif", is_superuser=True, is_active=False)
    assert not cis_accessibles(u)
    assert not a_role(u, [Role.ADMINISTRATEUR])


def test_habilitations_memoisees_le_temps_d_une_requete(fabrique, org, django_assert_num_queries):
    """ADR-12 : une seule lecture par objet utilisateur, rechargé à chaque requête."""
    from kazern.comptes.perimetre import roles_effectifs

    u = fabrique.utilisateur(Role.CHEF_CENTRE, cis=org["a"])
    roles_effectifs(u)
    with django_assert_num_queries(0):
        roles_effectifs(u)
        a_role(u, [Role.CHEF_CENTRE])


def test_revocation_visible_a_la_requete_suivante(fabrique, org):
    from django.contrib.auth import get_user_model

    u = fabrique.utilisateur(Role.CHEF_CENTRE, cis=org["a"])
    Habilitation.objects.create(utilisateur=u, role=Role.CHEF_CENTRE, cis=org["b"])
    assert cis_accessibles(u) == {org["a"].pk, org["b"].pk}
    # Révocation par un autre acteur, via un autre objet : l'objet de la requête suivante est neuf.
    Habilitation.objects.filter(utilisateur_id=u.pk, cis=org["b"]).update(fin=timezone.localdate() - timedelta(days=1))
    assert cis_accessibles(get_user_model().objects.get(pk=u.pk)) == {org["a"].pk}


def test_memoisation_datee(fabrique, org, monkeypatch):
    """Un objet de longue durée ne resert pas le lendemain une habilitation expirée la veille."""
    u = fabrique.utilisateur(Role.AGENT, cis=org["a"])
    aujourd_hui = timezone.localdate()
    Habilitation.objects.filter(utilisateur=u).update(fin=aujourd_hui)
    u = type(u).objects.get(pk=u.pk)
    assert cis_accessibles(u) == {org["a"].pk}
    monkeypatch.setattr(timezone, "localdate", lambda *a, **k: aujourd_hui + timedelta(days=1))
    assert cis_accessibles(u) == set()
