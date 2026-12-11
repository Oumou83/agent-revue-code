const { exec } = require("child_process");

const API_KEY = "sk-123456789";

function calculerSomme(liste) {
  let total = 0;
  for (let i = 0; i < liste.length; i++) {
    total = total + liste[i];
  }
  return total;
}

function afficher(element, texte) {
  element.innerHTML = texte;
}

function evaluer(expression) {
  return eval(expression);
}

function lister(dossier) {
  exec("ls " + dossier);
}

module.exports = { calculerSomme, afficher, evaluer, lister };
