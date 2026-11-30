"""Une fonction pure de normalisation = un test."""

from gazette.normalisation import (
    EXTRAIT_MAX,
    borner,
    cle_titre,
    date_utc,
    decoder_entites,
    encodage_casse,
    nettoyer_texte,
    normaliser_article,
    normaliser_espaces,
    reparer_encodage,
    reparer_encodage_inverse,
    retirer_html,
)


def test_retirer_html():
    assert retirer_html("<p>Bonjour <b>monde</b></p>").split() == ["Bonjour", "monde"]


def test_decoder_entites():
    assert decoder_entites("Tom &amp; Jerry &eacute;t&eacute; &#8217;") == "Tom & Jerry été ’"


def test_reparer_encodage():
    assert reparer_encodage("Ã©tÃ© Ã\xa0 Paris") == "été à Paris"  # « à » cassé = Ã + insécable
    assert reparer_encodage("Ã‰lections") == "Élections"
    assert reparer_encodage("lâ€™Ã©tÃ©") == "l’été"
    assert reparer_encodage("l’Ã©tÃ©") == "l’été"  # sain et cassé mélangés
    assert reparer_encodage("déjà propre, « été » Ô") == "déjà propre, « été » Ô"  # inchangé


def test_encodage_casse():
    assert encodage_casse("Ã©tÃ©")
    assert encodage_casse("caract\ufffdre")
    assert not encodage_casse("été à Noël")


def test_normaliser_espaces():
    assert normaliser_espaces("  Prix\u202f:\xa010\t€\n ") == "Prix : 10 €"


def test_borner():
    court = "Un extrait court."
    assert borner(court) == court
    long = "mot " * 200
    resultat = borner(long)
    assert len(resultat) <= EXTRAIT_MAX
    assert resultat.endswith("…")
    assert not resultat[:-1].endswith(" ")  # coupé sur une fin de mot


def test_date_utc():
    assert date_utc("2026-11-30T10:00:00+01:00") == "2026-11-30T09:00:00+00:00"
    assert date_utc("2026-11-30T09:00:00Z") == "2026-11-30T09:00:00+00:00"
    assert date_utc("2026-11-30T09:00:00") == "2026-11-30T09:00:00+00:00"  # sans fuseau : UTC
    assert date_utc("pas une date") is None
    assert date_utc(None) is None


def test_nettoyer_texte():
    assert nettoyer_texte("<p>L&rsquo;&Atilde;&copy;t&Atilde;&copy;</p>") == "L’été"
    assert nettoyer_texte(None) == ""


def test_cle_titre():
    assert cle_titre("Justice. L'OM gagne !") == cle_titre("l’OM gagne")
    assert cle_titre("Élections : RÉSULTATS") == "elections resultats"


def test_normaliser_article_ne_modifie_pas_l_entree():
    item = {"titre": " <b>Titre</b> ", "resume": "x" * 500, "rubrique": "",
            "publie_le": "2026-11-30T10:00:00+01:00", "lien": "https://x"}
    copie = dict(item)
    propre = normaliser_article(item)
    assert item == copie
    assert propre["titre"] == "Titre"
    assert len(propre["resume"]) <= EXTRAIT_MAX
    assert propre["rubrique"] is None
    assert propre["publie_le"] == "2026-11-30T09:00:00+00:00"
    assert propre["cle_titre"] == "titre"


def test_reparer_encodage_inverse():
    assert reparer_encodage_inverse("C'est la libert頻") == "C'est la liberté »"
    assert reparer_encodage_inverse("déjà propre") == "déjà propre"
    assert nettoyer_texte("« C'est la libert頻") == "« C'est la liberté »"


def test_encodage_casse_voit_un_caractere_asiatique_isole():
    assert encodage_casse("Un titre avec 頻 au milieu")
