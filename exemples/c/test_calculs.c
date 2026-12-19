#include <stdio.h>
#include "calculs.c"

static int echecs = 0;

static void verifier(int condition, const char *nom)
{
    if (condition) {
        printf("[OK] %s\n", nom);
    } else {
        printf("[ECHEC] %s\n", nom);
        echecs++;
    }
}

int main(void)
{
    int valeurs[] = {1, 2, 3};
    verifier(somme(valeurs, 3) == 6, "somme de trois nombres");
    verifier(somme(valeurs, 0) == 0, "somme vide");
    return echecs == 0 ? 0 : 1;
}
