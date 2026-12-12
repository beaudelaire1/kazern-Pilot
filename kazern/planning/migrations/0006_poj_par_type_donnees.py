# POJ par type d'engin (décision H3, 2026-12-10) — étape 2 : conversion des objectifs existants.
#
# Les objectifs d'engins d'un même type, d'un même centre et d'un même créneau type sont fusionnés en un
# seul objectif de type, sans rien perdre d'exigence :
# - effectif minimal par engin : le plus élevé des objectifs fusionnés ;
# - engins à armer : le nombre d'engins qui avaient un objectif, ou vide s'ils couvraient tous les engins
#   du type au centre (hors réformés) ;
# - jours : l'union des jours concernés ; actif si l'un des objectifs l'était.
# Retour arrière : un objectif par engin du type (les premiers dans l'ordre du parc, à hauteur des engins à
# armer), avec le même effectif, les mêmes jours et le même état.

from django.db import migrations


def _union_jours(liste):
    return "".join("1" if any(j[i] == "1" for j in liste) else "0" for i in range(7))


def vers_type(apps, schema_editor):
    ObjectifPOJ = apps.get_model("planning", "ObjectifPOJ")
    Engin = apps.get_model("materiel", "Engin")
    groupes = {}
    for o in ObjectifPOJ.objects.select_related("engin").order_by("pk"):
        groupes.setdefault((o.cis_id, o.engin.type_id, o.modele_id), []).append(o)
    for (cis_id, type_id, _modele_id), objectifs in groupes.items():
        gardien, autres = objectifs[0], objectifs[1:]
        au_centre = Engin.objects.filter(cis_id=cis_id, type_id=type_id).exclude(statut="reforme").count()
        engins = len({o.engin_id for o in objectifs})
        gardien.type_engin_id = type_id
        gardien.effectif_min = max(o.effectif_min for o in objectifs)
        gardien.engins_a_armer = None if engins >= au_centre else engins
        gardien.jours = _union_jours([o.jours for o in objectifs])
        gardien.actif = any(o.actif for o in objectifs)
        gardien.engin_id = None
        gardien.save()
        ObjectifPOJ.objects.filter(pk__in=[o.pk for o in autres]).delete()


def vers_engin(apps, schema_editor):
    ObjectifPOJ = apps.get_model("planning", "ObjectifPOJ")
    Engin = apps.get_model("materiel", "Engin")
    for o in list(ObjectifPOJ.objects.all()):
        engins = list(
            Engin.objects.filter(cis_id=o.cis_id, type_id=o.type_engin_id)
            .exclude(statut="reforme")
            .order_by("ordre", "indicatif")
        )
        if o.engins_a_armer:
            engins = engins[: o.engins_a_armer]
        if not engins:
            o.delete()
            continue
        for engin in engins[1:]:
            ObjectifPOJ.objects.create(
                cis_id=o.cis_id,
                engin_id=engin.pk,
                type_engin_id=o.type_engin_id,
                modele_id=o.modele_id,
                effectif_min=o.effectif_min,
                jours=o.jours,
                actif=o.actif,
            )
        o.engin_id = engins[0].pk
        o.engins_a_armer = None
        o.save()


class Migration(migrations.Migration):
    dependencies = [("planning", "0005_poj_par_type_schema")]

    operations = [migrations.RunPython(vers_type, vers_engin)]
