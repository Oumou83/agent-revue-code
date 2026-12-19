#include <stdio.h>
#include <stdlib.h>
#include <string.h>

int somme(const int *valeurs, int taille)
{
    int total = 0;
    for (int i = 0; i < taille; i++) {
        total += valeurs[i];
    }
    return total;
}

void copier_nom(const char *source)
{
    char nom[16];
    strcpy(nom, source);
    printf(nom);
}

void lister(const char *dossier)
{
    char commande[64];
    sprintf(commande, "ls %s", dossier);
    system(commande);
}

#ifndef TEST
int main(void)
{
    int valeurs[] = {1, 2, 3};
    printf("%d\n", somme(valeurs, 3));
    return 0;
}
#endif
