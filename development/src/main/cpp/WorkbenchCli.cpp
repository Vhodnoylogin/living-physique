#include "living_physique/Workbench.hpp"
#include <iostream>
#include <string>

int main() {
    std::string line;
    while (std::getline(std::cin, line)) {
        std::cout << lp::workbenchRequest(line) << '\n';
    }
    return std::cin.bad() || !std::cout ? 1 : 0;
}
