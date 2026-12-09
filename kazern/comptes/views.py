from django.contrib.auth import views as auth_views

from .forms import FormulaireConnexion


class Connexion(auth_views.LoginView):
    template_name = "comptes/connexion.html"
    authentication_form = FormulaireConnexion
    redirect_authenticated_user = True


class Deconnexion(auth_views.LogoutView):
    pass
