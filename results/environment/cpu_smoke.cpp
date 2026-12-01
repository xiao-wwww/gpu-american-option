#include <cmath>
#include <iostream>

int main() {
    const double value = std::sqrt(49.0);
    std::cout << "sqrt(49) = " << value << '\n';
    return value == 7.0 ? 0 : 1;
}
