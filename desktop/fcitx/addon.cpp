#include "runtime.hpp"
#ifdef HL_METRICS_URL
#include "metrics.hpp"
#include <cerrno>
#include <sys/stat.h>
#include <unistd.h>
#include <fcitx-config/configuration.h>
#include <fcitx-config/iniparser.h>
#endif

#include <cstdint>
#include <cstdlib>
#include <exception>
#include <memory>
#include <string>
#include <utility>
#include <vector>

#include <fcitx-utils/log.h>
#include <fcitx/addonfactory.h>
#include <fcitx/addonmanager.h>
#include <fcitx/inputcontextmanager.h>
#include <fcitx/inputcontext.h>
#include <fcitx/inputcontextproperty.h>
#include <fcitx/candidatelist.h>
#include <fcitx/event.h>
#include <fcitx/inputmethodentry.h>
#include <fcitx/inputmethodengine.h>
#include <fcitx/inputpanel.h>
#include <fcitx/instance.h>

#ifndef HL_DEFAULT_DICT
#define HL_DEFAULT_DICT ""
#endif

namespace hl {
namespace {

constexpr size_t kMaxInputLen = MaxInputBytes;
constexpr int kPageSize = 9;
constexpr int kCandidateLimit = 120;

std::string utf16ToUtf8(const Text &u16) {
    std::string out;
    out.reserve(u16.size() * 3);
    for (size_t i = 0; i < u16.size(); ++i) {
        uint32_t cp = u16[i];
        if (cp >= 0xD800 && cp <= 0xDBFF && i + 1 < u16.size() &&
            u16[i + 1] >= 0xDC00 && u16[i + 1] <= 0xDFFF) {
            cp = 0x10000 + (((cp - 0xD800) << 10) | (u16[++i] - 0xDC00));
        } else if (cp >= 0xD800 && cp <= 0xDFFF) {
            cp = 0xFFFD;
        }
        if (cp < 0x80) {
            out.push_back(static_cast<char>(cp));
        } else if (cp < 0x800) {
            out.push_back(static_cast<char>(0xC0 | (cp >> 6)));
            out.push_back(static_cast<char>(0x80 | (cp & 0x3F)));
        } else if (cp < 0x10000) {
            out.push_back(static_cast<char>(0xE0 | (cp >> 12)));
            out.push_back(static_cast<char>(0x80 | ((cp >> 6) & 0x3F)));
            out.push_back(static_cast<char>(0x80 | (cp & 0x3F)));
        } else {
            out.push_back(static_cast<char>(0xF0 | (cp >> 18)));
            out.push_back(static_cast<char>(0x80 | ((cp >> 12) & 0x3F)));
            out.push_back(static_cast<char>(0x80 | ((cp >> 6) & 0x3F)));
            out.push_back(static_cast<char>(0x80 | (cp & 0x3F)));
        }
    }
    return out;
}

const fcitx::KeyList &selectionKeys() {
    static const fcitx::KeyList keys = {
        fcitx::Key(FcitxKey_1), fcitx::Key(FcitxKey_2), fcitx::Key(FcitxKey_3),
        fcitx::Key(FcitxKey_4), fcitx::Key(FcitxKey_5), fcitx::Key(FcitxKey_6),
        fcitx::Key(FcitxKey_7), fcitx::Key(FcitxKey_8), fcitx::Key(FcitxKey_9),
    };
    return keys;
}

int digitKeyIndex(fcitx::KeySym sym) {
    if (sym >= FcitxKey_1 && sym <= FcitxKey_9) return static_cast<int>(sym - FcitxKey_1);
    if (sym >= FcitxKey_KP_1 && sym <= FcitxKey_KP_9) return static_cast<int>(sym - FcitxKey_KP_1);
    return -1;
}

struct HlimeState : public fcitx::InputContextProperty {
    std::string buffer;
    std::string delimiterCommit;
};

#ifdef HL_METRICS_URL
FCITX_CONFIGURATION(Options,
    fcitx::Option<bool> metrics{this, "AnonymousMetrics",
        "匿名统计选词位置和取消次数（每 24 小时最多一次） / Anonymous usage counts", true};);
constexpr char configFile[] = "conf/hlime.conf";

// If writing Fcitx preferences failed, honor a separate opt-out across restarts.
std::string optOutPath() {
    const char *home = std::getenv("HOME");
    return home && *home == '/' ? std::string(home) + "/.hlime-metrics-off" : "";
}
bool optedOut() {
    auto path = optOutPath();
    struct stat st{};
    return path.empty() || lstat(path.c_str(), &st) == 0 || errno != ENOENT;
}
#endif

class HlimeEngine;

class HlimeCandidateWord : public fcitx::CandidateWord {
public:
    HlimeCandidateWord(HlimeEngine *engine, std::string text, size_t consumed)
        : fcitx::CandidateWord(fcitx::Text(text)), engine_(engine), text_(std::move(text)), consumed_(consumed) {}
    void select(fcitx::InputContext *ic) const override;

private:
    HlimeEngine *engine_;
    std::string text_;
    size_t consumed_;
};

class HlimeEngine : public fcitx::InputMethodEngine {
public:
    explicit HlimeEngine(fcitx::Instance *instance) {
#ifdef HL_METRICS_URL
        reloadConfig();
#endif
        if (instance) {
            instance->inputContextManager().registerProperty("hlime-state", &factory_);
        }
        std::string dictPath = HL_DEFAULT_DICT;
        if (const char *env = std::getenv("HL_DICT_PATH"); env && *env) dictPath = env;
        if (dictPath.empty()) {
            FCITX_ERROR() << "hlime: dictionary path is empty";
            return;
        }
        try {
            dict_ = std::make_unique<Dict>(dictPath);
            tables_ = std::make_unique<Tables>(*dict_);
            strategy_ = std::make_unique<Strategy>();
        } catch (const std::exception &e) {
            dict_.reset(); tables_.reset(); strategy_.reset();
            FCITX_ERROR() << "hlime: failed to load dict: " << e.what();
        } catch (...) {
            dict_.reset(); tables_.reset(); strategy_.reset();
            FCITX_ERROR() << "hlime: failed to load dict";
        }
    }

#ifdef HL_METRICS_URL
    void reloadConfig() override {
        fcitx::readAsIni(options_, configFile);
        if (optedOut()) options_.metrics.setValue(false);
        metrics_.enable(options_.metrics.value());
    }
    const fcitx::Configuration *getConfig() const override { return &options_; }
    void setConfig(const fcitx::RawConfig &raw) override {
        options_.load(raw, true);
        const bool requested = options_.metrics.value();
        if (!requested) metrics_.enable(false);
        auto path = optOutPath();
        if (!fcitx::safeSaveAsIni(options_, configFile)) {
            if (!requested && !path.empty()) mkdir(path.c_str(), 0700);
            FCITX_ERROR() << "HL settings save failed, check configuration permissions";
            reloadConfig();
            metrics_.enable(false);
            return;
        }
        if (requested && optedOut() && rmdir(path.c_str()) != 0) {
            FCITX_ERROR() << "Cannot clear HL opt-out";
            options_.metrics.setValue(false);
        }
        metrics_.enable(options_.metrics.value());
    }
#endif
    bool ready() const { return dict_ && tables_ && strategy_; }

    void resetState(fcitx::InputContext *ic) {
        if (!ic || !factory_.registered()) return;
        auto *state = ic->propertyFor(&factory_);
        const bool hadState = (state && !state->buffer.empty()) || !ic->inputPanel().empty();
        if (state) { state->buffer.clear(); state->delimiterCommit.clear(); }
        ic->inputPanel().reset();
        if (hadState) {
            ic->updatePreedit();
            ic->updateUserInterface(fcitx::UserInterfaceComponent::InputPanel);
        }
    }

    void commitAndReset(fcitx::InputContext *ic, std::string text) {
        if (!ic) return;
        ic->commitString(text);
        resetState(ic);
    }

    void select(fcitx::InputContext *ic, std::string text, size_t consumed, [[maybe_unused]] int rank) {
        const auto caps = ic->capabilityFlags();
        auto *state = ic->propertyFor(&factory_);
        if (!state || !consumed || consumed > state->buffer.size()) return;
        if (caps.test(fcitx::CapabilityFlag::Password) || caps.test(fcitx::CapabilityFlag::Disable)) {
            resetState(ic);
            return;
        }
#ifdef HL_METRICS_URL
        metrics_.record(rank, caps.test(fcitx::CapabilityFlag::Sensitive));
#endif
        state->buffer.erase(0, consumed);
        while (!state->buffer.empty() && state->buffer.front() == '\'') state->buffer.erase(0, 1);
        ic->commitString(text);
        updatePanel(ic, *state);
    }

    std::vector<fcitx::InputMethodEntry> listInputMethods() override {
        std::vector<fcitx::InputMethodEntry> entries;
        fcitx::InputMethodEntry entry("hlime", "HL IME", "zh_CN", "hlime");
        entry.setNativeName("HL 拼音").setLabel("拼");
        entries.push_back(std::move(entry));
        return entries;
    }

    void activate(const fcitx::InputMethodEntry &, fcitx::InputContextEvent &e) override { resetState(e.inputContext()); }
    void deactivate(const fcitx::InputMethodEntry &, fcitx::InputContextEvent &e) override { resetState(e.inputContext()); }
    void reset(const fcitx::InputMethodEntry &, fcitx::InputContextEvent &e) override { resetState(e.inputContext()); }

    void keyEvent(const fcitx::InputMethodEntry &, fcitx::KeyEvent &keyEvent) override {
        if (keyEvent.isRelease()) return;
        auto *ic = keyEvent.inputContext();
        if (!ic || !factory_.registered()) return;
        auto *state = ic->propertyFor(&factory_);
        if (!state) return;

        const auto caps = ic->capabilityFlags();
        if (!ready() || caps.test(fcitx::CapabilityFlag::Password) ||
            caps.test(fcitx::CapabilityFlag::Disable)) {
            if (!state->buffer.empty()) resetState(ic);
            return;
        }

        const fcitx::Key key = keyEvent.key();
        const fcitx::Key rawKey = keyEvent.rawKey();
        static const fcitx::KeyStates kBlockingMods{
            fcitx::KeyState::Ctrl,  fcitx::KeyState::Alt,   fcitx::KeyState::Super,
            fcitx::KeyState::Super2, fcitx::KeyState::Hyper, fcitx::KeyState::Hyper2,
            fcitx::KeyState::Meta};
        if (key.isModifier() || key.states().testAny(kBlockingMods) ||
            rawKey.states().testAny(kBlockingMods)) {
            return;
        }

        const fcitx::KeySym sym = key.sym();
        const bool shifted = rawKey.states().test(fcitx::KeyState::Shift);
        const auto code = fcitx::Key::keySymToUnicode(sym);
        if (shifted || state->buffer.size() >= kMaxInputLen) {
            if (code >= 0x20 && code != 0x7f &&
                (shifted || (sym >= FcitxKey_a && sym <= FcitxKey_z) || sym == FcitxKey_apostrophe)) {
                if (!state->buffer.empty()) commitAndReset(ic, state->delimiterCommit);
                return;
            }
        }
        if (sym >= FcitxKey_a && sym <= FcitxKey_z) {
            if (state->buffer.size() < kMaxInputLen) {
                state->buffer.push_back(static_cast<char>('a' + (sym - FcitxKey_a)));
                updatePanel(ic, *state);
            }
            keyEvent.filterAndAccept();
            return;
        }
        if (state->buffer.empty()) return;

        if (sym == FcitxKey_apostrophe) {
            if (state->buffer.size() < kMaxInputLen) {
                state->buffer.push_back('\'');
                updatePanel(ic, *state);
            }
            keyEvent.filterAndAccept();
        } else if (sym == FcitxKey_BackSpace) {
            state->buffer.pop_back();
            updatePanel(ic, *state);
            keyEvent.filterAndAccept();
        } else if (sym == FcitxKey_Escape) {
#ifdef HL_METRICS_URL
            metrics_.record(-1, caps.test(fcitx::CapabilityFlag::Sensitive));
#endif
            resetState(ic);
            keyEvent.filterAndAccept();
        } else if (sym == FcitxKey_Return || sym == FcitxKey_KP_Enter) {
            commitAndReset(ic, state->buffer);
            keyEvent.filterAndAccept();
        } else if (sym == FcitxKey_space) {
            auto cl = ic->inputPanel().candidateList();
            if (cl && !cl->empty()) {
                int idx = cl->cursorIndex();
                if (idx < 0 || idx >= cl->size()) idx = 0;
                cl->candidate(idx).select(ic);
            } else {
                commitAndReset(ic, state->buffer);
            }
            keyEvent.filterAndAccept();
        } else if (const int idx = digitKeyIndex(sym); idx >= 0) {
            auto cl = ic->inputPanel().candidateList();
            if (cl && idx < cl->size()) {
                cl->candidate(idx).select(ic);
                keyEvent.filterAndAccept();
            } else {
                commitAndReset(ic, state->delimiterCommit);
            }
        } else if (code >= 0x20 && code != 0x7f) {
            // Commit before the frontend forwards the delimiter to the editor.
            commitAndReset(ic, state->delimiterCommit);
        }
    }

private:
    void updatePanel(fcitx::InputContext *ic, HlimeState &state) {
        if (state.buffer.empty()) {
            resetState(ic);
            return;
        }
        auto &panel = ic->inputPanel();
        panel.reset();
        fcitx::Text preedit(state.buffer, fcitx::TextFormatFlag::Underline);
        preedit.setCursor(static_cast<int>(state.buffer.size()));
        if (ic->capabilityFlags().test(fcitx::CapabilityFlag::Preedit)) {
            panel.setClientPreedit(preedit);
        } else {
            panel.setPreedit(preedit);
        }
        state.delimiterCommit = state.buffer;
        Candidates results;
        try {
            results = strategy_->run(*dict_, *tables_, state.buffer, false, kCandidateLimit);
        } catch (...) {}
        if (!results.empty()) {
            auto list = std::make_unique<fcitx::CommonCandidateList>();
            list->setSelectionKey(selectionKeys());
            list->setPageSize(kPageSize);
            for (const auto &cand : results) {
                std::string text = utf16ToUtf8(cand.text);
                if (text.empty() || !cand.consumedBytes || cand.consumedBytes > state.buffer.size()) continue;
                if (list->empty() && cand.consumedBytes == state.buffer.size()) state.delimiterCommit = text;
                list->append<HlimeCandidateWord>(this, std::move(text), cand.consumedBytes);
            }
            if (!list->empty()) {
                list->setGlobalCursorIndex(0);
                panel.setCandidateList(std::move(list));
            }
        }
        ic->updatePreedit();
        ic->updateUserInterface(fcitx::UserInterfaceComponent::InputPanel);
    }

#ifdef HL_METRICS_URL
    Options options_;
    Metrics metrics_;
#endif
    fcitx::SimpleInputContextPropertyFactory<HlimeState> factory_;
    std::unique_ptr<Dict> dict_;
    std::unique_ptr<Tables> tables_;
    std::unique_ptr<Strategy> strategy_;
};

void HlimeCandidateWord::select(fcitx::InputContext *ic) const {
    if (!ic) return;
    auto *engine = engine_;
    const auto list = ic->inputPanel().candidateList();
    if (!list) return;
    // Classic UI can select beyond the current page. Reject stale lists.
    const auto *bulk = list->toBulk();
    const int count = bulk ? bulk->totalSize() : list->size();
    for (int i = 0; i < count; ++i) {
        const auto &entry = bulk ? bulk->candidateFromAll(i) : list->candidate(i);
        if (&entry == this) {
            engine->select(ic, text_, consumed_, i);
            return;
        }
    }
}

class HlimeFactory : public fcitx::AddonFactory {
public:
    fcitx::AddonInstance *create(fcitx::AddonManager *manager) override {
        return new HlimeEngine(manager ? manager->instance() : nullptr);
    }
};

} // namespace
} // namespace hl

FCITX_ADDON_FACTORY(hl::HlimeFactory)
