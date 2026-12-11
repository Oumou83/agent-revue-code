#include <cstdlib>
#include <iostream>
#include <string>
#include <vector>

int somme(const std::vector<int> &valeurs)
{
    int total = 0;
    for (size_t i = 0; i < valeurs.size(); i++) {
        total += valeurs[i];
    }
    return total;
}

void lister(const std::string &dossier)
{
    std::string commande = "ls " + dossier;
    system(commande.c_str());
}

#ifndef TEST
int main()
{
    std::cout << somme({1, 2, 3}) << std::endl;
    return 0;
}
#endif
