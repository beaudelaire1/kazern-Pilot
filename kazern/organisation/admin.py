from django.contrib import admin

from .models import CIS, SDIS, Groupement, Parametre


@admin.register(SDIS)
class SDISAdmin(admin.ModelAdmin):
    list_display = ["code", "nom", "fuseau_horaire"]


@admin.register(Groupement)
class GroupementAdmin(admin.ModelAdmin):
    list_display = ["nom", "sdis"]
    list_filter = ["sdis"]


@admin.register(CIS)
class CISAdmin(admin.ModelAdmin):
    list_display = ["nom", "code", "groupement", "actif"]
    list_filter = ["groupement", "actif"]


@admin.register(Parametre)
class ParametreAdmin(admin.ModelAdmin):
    list_display = ["cle", "valeur", "sdis", "cis", "date_effet"]
    list_filter = ["sdis", "cle"]
