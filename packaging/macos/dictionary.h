#pragma once
#include <cstdlib>
#include <string>

inline std::string hlMacDictionary() {
    const char *home = std::getenv("HOME");
    if (!home || !*home) return {};
    return std::string(home) + "/Library/fcitx5/share/hlime/hl_dict.bin";
}
#define HL_DEFAULT_DICT hlMacDictionary()
