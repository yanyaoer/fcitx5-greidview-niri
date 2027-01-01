#include <fcitx/addonfactory.h>
#ifdef HL_TEST_METRICS
#include <fcitx-config/configuration.h>
#include <filesystem>
#endif
#include <fcitx/addonmanager.h>
#include <fcitx/inputcontext.h>
#include <fcitx/inputmethodengine.h>
#include <fcitx/inputmethodentry.h>
#include <fcitx/instance.h>
#include <fcitx/inputpanel.h>
#include <fcitx/candidatelist.h>
#include <fcitx-utils/capabilityflags.h>
#include <dlfcn.h>
#include <iostream>
#include <stdexcept>

class Editor final : public fcitx::InputContext {
public:
    std::string committed;
    explicit Editor(fcitx::Instance &app) : InputContext(app.inputContextManager()) { created(); }
    ~Editor() override { destroy(); }
    const char *frontend() const override { return "test"; }
    void commitStringImpl(const std::string &s) override { committed += s; }
    void deleteSurroundingTextImpl(int, unsigned int) override {}
    void forwardKeyImpl(const fcitx::ForwardKeyEvent &) override {}
    void updatePreeditImpl() override {}
};

static void check(bool ok, const char *what) {
    if (!ok) throw std::runtime_error(what);
}

int main(int argc, char **argv) try {
    check(argc == 3, "module and dictionary required");
    setenv("HL_DICT_PATH", argv[2], 1);
#ifdef HL_TEST_METRICS
    char home[] = "/tmp/hl-fcitx-XXXXXX";
    check(mkdtemp(home), "temporary home");
    setenv("HOME", home, 1);
    setenv("XDG_CONFIG_HOME", home, 1);
    setenv("FCITX_CONFIG_HOME", home, 1);
#endif
    // Keep the module loaded through the lifetime of factories and contexts.
    void *module = dlopen(argv[1], RTLD_NOW | RTLD_LOCAL);
    if (!module) throw std::runtime_error(dlerror());
    auto get = reinterpret_cast<fcitx::AddonFactory *(*)()>(
        dlsym(module, "fcitx_addon_factory_instance"));
    check(get != nullptr, "factory not found");
    fcitx::Instance app(1, argv);
    std::unique_ptr<fcitx::AddonInstance> plugin(get()->create(&app.addonManager()));
    auto *engine = dynamic_cast<fcitx::InputMethodEngine *>(plugin.get());
    check(engine != nullptr, "engine unavailable");
    fcitx::InputMethodEntry entry("hlime", "HL Pinyin", "zh_CN", "hlime");
#ifdef HL_TEST_METRICS
    auto enabled = [&] {
        fcitx::RawConfig saved;
        check(engine->getConfigForInputMethod(entry), "settings unavailable");
        engine->getConfigForInputMethod(entry)->save(saved);
        return saved["AnonymousMetrics"].value() == "True";
    };
    check(enabled(), "metrics should default on");
    fcitx::RawConfig off;
    off["AnonymousMetrics"] = "False";
    engine->setConfig(off);
    check(!enabled(), "metrics opt-out");
    plugin.reset();
    plugin.reset(get()->create(&app.addonManager()));
    engine = dynamic_cast<fcitx::InputMethodEngine *>(plugin.get());
    check(engine && !enabled(), "opt-out persists");
    fcitx::RawConfig on;
    on["AnonymousMetrics"] = "True";
    engine->setConfig(on);
    check(enabled(), "opt back in");
    auto path = std::filesystem::path(home);
    std::filesystem::rename(path / "conf", path / "backup");
    std::filesystem::create_symlink("/dev/null", path / "conf");
    engine->setConfig(off);
    std::filesystem::remove(path / "conf");
    std::filesystem::rename(path / "backup", path / "conf");
    engine->reloadConfig();
    check(!enabled(), "honor opt-out despite unwritable config");
    engine->setConfig(on);
    check(enabled(), "recover settings");
    engine->setConfig(off);
    std::filesystem::remove_all(home);
#endif
    Editor first(app), second(app);
    auto send = [&](Editor &editor, fcitx::Key key, bool release = false) {
        fcitx::KeyEvent event(&editor, key, release);
        engine->keyEvent(entry, event);
        return event.accepted();
    };
    auto type = [&](Editor &editor, const std::string &s) {
        for (char ch : s) check(send(editor, fcitx::Key(static_cast<FcitxKeySym>(ch))), "typing");
    };
    type(first, "nihao");
    check(!send(first, fcitx::Key(FcitxKey_a), true), "release");
    type(second, "ni");
    check(send(first, fcitx::Key(FcitxKey_space)), "space");
    check(first.committed == "\u4f60\u597d", "first context");
    send(second, fcitx::Key(FcitxKey_BackSpace));
    send(second, fcitx::Key(FcitxKey_Return));
    check(second.committed == "n", "second context");
    type(first, "nh");
    check(send(first, fcitx::Key(FcitxKey_Escape)), "escape");
    check(!send(first, fcitx::Key(FcitxKey_space)), "cleared");
    type(first, "nihao");
    check(send(first, fcitx::Key(FcitxKey_1)), "selection");
    check(first.committed == "\u4f60\u597d\u4f60\u597d", "candidate commit");
    first.committed.clear();
    type(first, "nihao");
    check(!send(first, fcitx::Key(FcitxKey_comma)), "forward delimiter");
    check(first.committed == "\u4f60\u597d", "commit before punctuation");
    check(!send(first, fcitx::Key(FcitxKey_space)), "delimiter cleared input");
    type(first, "nihaoqwrtpsdfg");
    check(send(first, fcitx::Key(FcitxKey_space)), "select prefix");
    const auto partial = first.committed;
    check(send(first, fcitx::Key(FcitxKey_Return)), "return remaining input");
    check(first.committed == partial + "dfg", "preserve suffix");
    type(first, "nh");
    const auto stale = first.inputPanel().candidateList();
    check(stale && !stale->empty(), "mouse selection available");
    send(first, fcitx::Key(FcitxKey_Escape));
    stale->candidate(0).select(&first);
    check(first.committed == partial + "dfg", "stale mouse selection");
    type(first, "shi");
    const auto grid = first.inputPanel().candidateList();
    check(grid && grid->toBulk() && grid->toBulk()->totalSize() > 9, "bulk candidates");
    const auto &target = grid->toBulk()->candidateFromAll(9);
    const auto expected = first.committed + target.text().toString();
    target.select(&first);
    check(first.committed == expected, "select beyond page one");
    second.setCapabilityFlags(fcitx::CapabilityFlag::Password);
    check(!send(second, fcitx::Key(FcitxKey_n)), "password");
    return 0;
} catch (const std::exception &e) {
    std::cerr << e.what() << '\n';
    return 1;
}
