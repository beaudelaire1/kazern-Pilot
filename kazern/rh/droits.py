"""Qui fait quoi dans le module RH. Le contrôle reste fait par chaque vue, sur le centre."""

from kazern.comptes.models import Role

R = Role
# Gestion RH courante : le gestionnaire RH, le chef de centre et ses adjoints.
ROLES_RH = (R.GESTIONNAIRE_RH, R.CHEF_CENTRE)
# Visites : le référent aptitude y saisit le résultat ; il ne voit pas l'habillement ni les dossiers.
ROLES_VISITES = (*ROLES_RH, R.REFERENT_APTITUDE)
# Formations : le référent formation organise les sessions.
ROLES_FORMATIONS = (*ROLES_RH, R.REFERENT_FORMATION)
ROLES_MODULE = tuple(dict.fromkeys((*ROLES_VISITES, *ROLES_FORMATIONS)))
# Tableau aptitude (P8) : le référent SSSM seul voit restrictions, inaptitudes et historique des décisions.
ROLES_APTITUDE = (R.REFERENT_APTITUDE,)
