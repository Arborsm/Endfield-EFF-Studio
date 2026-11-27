#pragma once
#include <string>
#include <algorithm>
#include <cctype>

namespace SwitcherChars {

struct Entry {
    const char* token;       // actor code appearing in target.path / target.asset (lowercase)
    const char* key;         // canonical group key
    const wchar_t* display;  // Chinese display name
};

// Ordered with longer/more-specific tokens first so prefix collisions never mis-classify.
static constexpr Entry kTable[] = {
    { "endminmunmasked", "endminmunmasked", L"管理员(男·无面具)" },
    { "endminfunmasked", "endminfunmasked", L"管理员(女·无面具)" },
    { "endminmink",      "endminmink",      L"管理员(男·墨)" },
    { "endminfink",      "endminfink",      L"管理员(女·墨)" },
    { "endminm",         "endminm",         L"管理员(男)" },
    { "endminf",         "endminf",         L"管理员(女)" },
    { "chenpast",        "chenpast",        L"陈千语(往昔)" },
    { "minghe03",        "minghe03",        L"明河 03" },
    { "minghe02",        "minghe02",        L"明河 02" },
    { "minghe",          "minghe",          L"明河" },
    { "pelica",          "perlica",         L"佩丽卡" },
    { "perlica",         "perlica",         L"佩丽卡" },
    { "chen",            "chen",            L"陈千语" },
    { "wolfgd",          "wulfgard",        L"狼卫" },
    { "ikut",            "arclight",        L"弧光" },
    { "azrila",          "ember",           L"余烬" },
    { "seraph",          "xaihi",           L"赛希" },
    { "avywen",          "avywenna",        L"艾维文娜" },
    { "aglina",          "gilberta",        L"洁尔佩塔" },
    { "aurora",          "snowshine",       L"昼雪" },
    { "lifeng",          "lifeng",          L"黎风" },
    { "laevat",          "laevatain",       L"莱万汀" },
    { "yvonne",          "yvonne",          L"伊冯" },
    { "dapan",           "dapan",           L"大潘" },
    { "karin",           "akekuri",         L"秋栗" },
    { "meurs",           "catcher",         L"卡契尔" },
    { "whiten",          "estella",         L"埃特拉" },
    { "bounda",          "fluorite",        L"萤石" },
    { "antal",           "antal",           L"安塔尔" },
    { "deepfin",         "alesh",           L"阿列什" },
    { "ardelia",         "ardelia",         L"艾尔黛拉" },
    { "lastrite",        "lastrite",        L"别礼" },
    { "tangtang",        "tangtang",        L"汤汤" },
    { "wulfa",           "rossi",           L"洛茜" },
    { "pograni",         "pogranichnik",    L"骏卫" },
    { "zhuangfy",        "zhuangfangyi",    L"庄方宜" },
    { "mifu",            "mifu",            L"弭弗" },
    { "lizhiyan",        "lizhiyan",        L"诀" },
    { "camille",         "camille",         L"卡缪" },
    { "typhoea",         "typhoea",         L"提弗洛斯" },
    { "liino",           "liino",           L"梨诺" },
    { "jsspsi",          "jsspsi",          L"祀" },
    { "purrche",         "purrche",         L"噗切娜" },
    { "mimino",          "mimino",          L"米米诺" },
    { "sweetpie",        "sweetpie",        L"小刻" },
};

inline std::string ToLowerAscii(std::string s) {
    std::transform(s.begin(), s.end(), s.begin(), [](unsigned char c) {
        return static_cast<char>(std::tolower(c));
    });
    return s;
}

inline bool MatchTokenInPath(const std::string& lowerPath, std::string& outKey, std::wstring& outDisplay) {
    for (const auto& e : kTable) {
        std::string tok = e.token;
        // Match "/<tok>/" or "_<tok>_" to avoid false substring hits (e.g. "chen" in "kitchen")
        if (lowerPath.find("/" + tok + "/") != std::string::npos ||
            lowerPath.find("_" + tok + "_") != std::string::npos ||
            lowerPath.find("actor_" + tok + "_") != std::string::npos) {
            outKey = e.key;
            outDisplay = e.display;
            return true;
        }
    }
    return false;
}

} // namespace SwitcherChars
