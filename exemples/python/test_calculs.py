from calculs import calculer_somme


def test_somme():
    assert calculer_somme([1, 2, 3]) == 6


def test_somme_vide():
    assert calculer_somme([]) == 0
