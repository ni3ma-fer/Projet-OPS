"""Le code des règles, testé sur une fixture (tests/fixtures/brut_pollue.jsonl).

Chaque règle a un cas qu'elle doit écarter et, quand on l'a rencontré dans les vraies
données, un cas qu'elle doit laisser passer (pour qu'elle ne devienne pas gourmande).
"""

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from gazette.normalisation import normaliser_article
from gazette.regles import IDS, R09, R10, jaccard, premiere_regle, similitude_extrait, trier

MAINTENANT = datetime(2026, 11, 30, 10, 0, tzinfo=timezone.utc)
FIXTURE = Path(__file__).parent / "fixtures" / "brut_pollue.jsonl"


def article(titre, rubrique=None, lien="https://exemple.fr/a", publie_le="2026-11-30T08:00:00+00:00"):
    return normaliser_article({"id": "x", "source": "Test", "titre": titre, "resume": "",
                               "rubrique": rubrique, "lien": lien, "publie_le": publie_le})


def regle(a):
    motif = premiere_regle(a, MAINTENANT)
    return motif[0] if motif else None


@pytest.fixture(scope="module")
def resultat():
    items = [normaliser_article(json.loads(ligne))
             for ligne in FIXTURE.read_text(encoding="utf-8").splitlines()]
    gardes, rejetes = trier(items, maintenant=MAINTENANT)
    return {a["id"]: a.get("regle") for a in gardes + rejetes}


@pytest.mark.parametrize("id_, attendu", [
    ("fx01", None), ("fx02", "R01_publi"), ("fx03", "R02_horoscope_tv"), ("fx04", "R03_jeux"),
    ("fx05", "R04_format"), ("fx06", "R05_rubrique"), ("fx07", "R06_titre_vide"),
    ("fx08", "R07_date_future"), ("fx09", None),  # encodage réparé -> gardé
    ("fx10", None), ("fx11", R09),                # le plus ancien est gardé, la reprise rejetée
    ("fx12", None), ("fx13", R10),
    ("fx14", None), ("fx15", None), ("fx16", None),  # faux positifs vus dans le brut du 30/11
])
def test_fixture(resultat, id_, attendu):
    assert resultat[id_] == attendu


def test_r01_publi():
    assert regle(article("Publi-reportage : la nouvelle cuisine connectée")) == "R01_publi"
    assert regle(article("Un titre", lien="https://x.fr/contenus-partenaires/y")) == "R01_publi"


def test_r02_horoscope_tv():
    assert regle(article("Horoscope du jour : Bélier")) == "R02_horoscope_tv"
    assert regle(article("Le programme TV de ce soir")) == "R02_horoscope_tv"


def test_r03_jeux_regarde_le_prefixe_pas_le_mot_seul():
    assert regle(article("Jeu-concours : gagnez deux places")) == "R03_jeux"
    assert regle(article("Une cheffe remporte le concours Maestro Chef")) is None


def test_r04_format():
    assert regle(article("PODCAST - Nos premières impressions sur GTA VI")) == "R04_format"
    # ajusté le 30/11 : les reportages photo portent de vrais sujets
    assert regle(article("Photos. Le barrage du Châtelot déborde")) is None
    assert regle(article("En images. Jour de baptême pour 183 Gadzarts")) is None
    assert regle(article("VIDÉO. Le XV de France s'impose")) is None  # décision : on garde


def test_r05_rubrique():
    assert regle(article("Un concert", rubrique="People")) == "R05_rubrique"
    assert regle(article("Insolite. Une poutine dans l'espace")) == "R05_rubrique"
    # ajusté le 30/11 : la rubrique Insolite seule ne suffit plus, c'est le surtitre qui décide
    assert regle(article("Son corps momifié découvert deux ans après", rubrique="Insolite")) is None
    assert regle(article("Heures creuses : ce qui change", rubrique="Magazine Lifestyle")) is None


def test_r06_titre_vide():
    assert regle(article("  <br>  ")) == "R06_titre_vide"


def test_r07_date_future_et_absente():
    assert regle(article("Demain", publie_le="2026-11-30T12:00:00+00:00")) == "R07_date_future"
    assert regle(article("Dans 2 min", publie_le="2026-11-30T10:02:00+00:00")) is None  # tolérance
    assert regle(article("Sans date", publie_le="n'importe quoi")) == "R07_date_future"


def test_r08_encodage_irreparable():
    assert regle(article("Caract�re perdu")) == "R08_encodage"


def test_r09_doublon_exact_contre_les_passages_precedents():
    a = article("Justice. Procès de Nicolas Sarkozy : le début de la fin")
    gardes, rejetes = trier([a], {a["cle_titre"]: "L'Alsace"}, MAINTENANT)
    assert not gardes and rejetes[0]["regle"] == R09


def test_une_reprise_garde_la_cle_de_l_original():
    a = article("Justice. Procès de Nicolas Sarkozy : le début de la fin")
    _, rejetes = trier([a], {a["cle_titre"]: "L'Alsace"}, MAINTENANT)
    assert rejetes[0]["original"] == a["cle_titre"]
    jeu = article("Quiz. Aurez-vous un sans-faute à ce questionnaire de culture générale ?")
    assert trier([jeu], maintenant=MAINTENANT)[1][0]["original"] is None  # pas un doublon


def test_r10_garde_la_cle_de_l_article_proche():
    original = article("Procès du financement libyen : Sarkozy joue gros ce lundi", lien="1")
    reprise = article("Procès du financement libyen : Sarkozy joue gros ce lundi matin", lien="2")
    gardes, rejetes = trier([original, reprise], maintenant=MAINTENANT)
    assert len(gardes) == 1 and rejetes[0]["regle"] == R10
    assert rejetes[0]["original"] == gardes[0]["cle_titre"]


def test_r10_jaccard():
    abcd = frozenset(["a", "b", "c", "d"])
    assert jaccard(abcd, abcd) == 1
    assert jaccard(abcd, frozenset(["e", "f", "g", "h"])) == 0
    assert jaccard(abcd, frozenset(["a", "b", "c", "e"])) == 0.6
    courts = [article("Coupe de France", lien="1"), article("Coupe de France féminine", lien="2")]
    assert len(trier(courts, maintenant=MAINTENANT)[0]) == 2  # titres courts : pas de Jaccard


def avec_extrait(titre, extrait, lien):
    a = article(titre, lien=lien)
    a["resume"] = extrait
    return a


DEPECHE = "L'eurodéputée a été condamnée lundi à six mois de prison avec sursis pour apologie du terrorisme."
AUTRE = "Le tribunal correctionnel de Paris a rendu son verdict dans le procès de la militante franco-palestinienne."


def test_r10_extrait_identique_reste_une_reprise():
    # même dépêche reprise par deux titres du même groupe : extrait identique
    t1 = "Procès pour apologie du terrorisme : Rima Hassan condamnée à six mois de prison avec sursis"
    original = avec_extrait(t1, DEPECHE, "1")
    reprise = avec_extrait(t1 + " ce lundi", DEPECHE, "2")
    gardes, rejetes = trier([original, reprise], maintenant=MAINTENANT)
    assert len(gardes) == 1 and rejetes[0]["regle"] == R10
    assert "extrait 1.00" in rejetes[0]["detail"]


def test_r10_extrait_different_garde_les_deux_redactions():
    # titres proches mais deux rédactions : l'extrait diffère, R10 ne doit pas écarter (cas du 30/11)
    t1 = "Procès pour apologie du terrorisme : Rima Hassan condamnée à six mois de prison avec sursis"
    a = avec_extrait(t1, DEPECHE, "1")
    b = avec_extrait(t1 + " ce lundi", AUTRE, "2")
    gardes, rejetes = trier([a, b], maintenant=MAINTENANT)
    assert len(gardes) == 2 and rejetes == []


def test_r10_sans_extrait_retombe_sur_le_titre_seul():
    t1 = "Procès pour apologie du terrorisme : Rima Hassan condamnée à six mois de prison avec sursis"
    a = avec_extrait(t1, "", "1")
    b = avec_extrait(t1 + " ce lundi", AUTRE, "2")
    gardes, rejetes = trier([a, b], maintenant=MAINTENANT)
    assert len(gardes) == 1 and rejetes[0]["regle"] == R10


def test_r10_extrait_d_un_passage_precedent():
    t1 = "Procès pour apologie du terrorisme : Rima Hassan condamnée à six mois de prison avec sursis"
    ancien = avec_extrait(t1, DEPECHE, "1")
    nouveau = avec_extrait(t1 + " ce lundi", AUTRE, "2")
    cles = {ancien["cle_titre"]: "L'Alsace"}
    extraits = {ancien["cle_titre"]: DEPECHE}
    gardes, rejetes = trier([nouveau], cles, MAINTENANT, extraits)
    assert len(gardes) == 1 and rejetes == []


def test_r09_meme_titre_extraits_differents_garde_les_deux():
    # cas du 30/11 : « Rima Hassan condamnée… » écrit par deux rédactions sous le même titre
    titre = "Rima Hassan condamnée à six mois de prison avec sursis pour apologie du terrorisme"
    a = avec_extrait(titre, DEPECHE, "1")
    b = avec_extrait(titre, AUTRE, "2")
    gardes, rejetes = trier([a, b], maintenant=MAINTENANT)
    assert len(gardes) == 2 and rejetes == []


def test_r09_meme_titre_meme_extrait_reste_un_doublon():
    titre = "Rima Hassan condamnée à six mois de prison avec sursis pour apologie du terrorisme"
    a = avec_extrait(titre, DEPECHE, "1")
    b = avec_extrait(titre, DEPECHE, "2")
    gardes, rejetes = trier([a, b], maintenant=MAINTENANT)
    assert len(gardes) == 1 and rejetes[0]["regle"] == R09


def test_r09_troisieme_copie_comparee_a_tous_les_originaux_gardes():
    titre = "Rima Hassan condamnée à six mois de prison avec sursis pour apologie du terrorisme"
    a = avec_extrait(titre, DEPECHE, "1")
    b = avec_extrait(titre, AUTRE, "2")
    c = avec_extrait(titre, DEPECHE, "3")  # copie de a : doit être écartée même si b est gardé
    for article_, date in ((a, "08:00"), (b, "08:01"), (c, "08:02")):
        article_["publie_le"] = f"2026-11-30T{date}:00+00:00"
    gardes, rejetes = trier([a, b, c], maintenant=MAINTENANT)
    assert len(gardes) == 2 and [x["lien"] for x in rejetes] == ["3"]


def test_similitude_extrait_trop_court():
    court = frozenset(["a", "b"])
    assert similitude_extrait(court, court) is None


def test_identifiants_uniques_et_numerotes():
    assert len(IDS) == len(set(IDS)) == 10
    assert all(i[:1] == "R" and i[1:3].isdigit() for i in IDS)


def test_r06_gabarit_non_rempli():
    # vu le 30/11 dans le flux du Républicain Lorrain
    assert regle(article("Vidéo. $content.TitleNoTags")) == "R06_titre_vide"
    assert regle(article("{{ titre }}")) == "R06_titre_vide"
    assert regle(article("Le prix du gaz baisse de 10 %")) is None  # un % seul n'est pas un gabarit
