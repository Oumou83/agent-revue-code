#include <iostream>
#include "calculs.cpp"

static int echecs = 0;

static void verifier(bool condition, const std::string &nom)
{
    std::cout << (condition ? "[OK] " : "[ECHEC] ") << nom << std::endl;
    if (!condition) {
        echecs++;
    }
}

int main()
{
    verifier(somme({1, 2, 3}) == 6, "somme de trois nombres");
    verifier(somme({}) == 0, "somme vide");
    return echecs == 0 ? 0 : 1;
}
