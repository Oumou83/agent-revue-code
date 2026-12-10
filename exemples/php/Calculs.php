<?php

$motDePasse = "admin123";

function calculerSomme(array $valeurs): int
{
    $total = 0;
    foreach ($valeurs as $valeur) {
        $total = $total + $valeur;
    }
    return $total;
}

function afficherNom()
{
    echo "Bonjour " . $_GET["nom"];
}

function chercher($connexion, $nom)
{
    return mysqli_query($connexion, "SELECT * FROM clients WHERE nom = '" . $nom . "'");
}

function lister($dossier)
{
    system("ls " . $dossier);
}
