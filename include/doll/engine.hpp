#pragma once

#include "doll_engine.h"

#include <string>

namespace doll {

/* Thin C++ face on the C core. The core keeps the state.
   This object owns the engine unless it was handed an existing one. */
class Engine {
public:
    Engine() : engine_(doll_engine_create()), own_(true) {}
    explicit Engine(DollEngine* existing) : engine_(existing), own_(false) {}
    ~Engine() {
        if (own_ && engine_) doll_engine_destroy(engine_);
    }

    Engine(const Engine&) = delete;
    Engine& operator=(const Engine&) = delete;

    DollEngine* get() const { return engine_; }
    bool ok() const { return engine_ != nullptr; }

    int spawn(const std::string& name) { return doll_engine_doll_spawn(engine_, name.c_str()); }
    void despawn(const std::string& name) { doll_engine_doll_despawn(engine_, name.c_str()); }
    int count() const { return doll_engine_doll_count(engine_); }

    int setPos(const std::string& name, float x, float y, float z) {
        return doll_engine_doll_set_pos(engine_, name.c_str(), x, y, z);
    }
    int setRot(const std::string& name, float x, float y, float z) {
        return doll_engine_doll_set_rot(engine_, name.c_str(), x, y, z);
    }
    int setScale(const std::string& name, float x, float y, float z) {
        return doll_engine_doll_set_scale(engine_, name.c_str(), x, y, z);
    }
    int setStance(const std::string& name, const std::string& stance) {
        return doll_engine_doll_set_stance(engine_, name.c_str(), stance.c_str());
    }
    int pos(const std::string& name, float out[3]) const {
        return doll_engine_doll_get(engine_, name.c_str(), out, nullptr, nullptr);
    }
    int place(const std::string& name, float x, float y, float z, float rx, float ry, float rz, float sx, float sy,
              float sz) {
        return doll_engine_doll_place(engine_, name.c_str(), x, y, z, rx, ry, rz, sx, sy, sz);
    }
    int wrote(const std::string& name) const { return doll_engine_doll_wrote(engine_, name.c_str()); }

    int setAnim(const std::string& name, const std::string& clip, int priority) {
        return doll_engine_anim_set(engine_, name.c_str(), clip.c_str(), priority);
    }
    int text2d(const std::string& id, const std::string& text, float x, float y) {
        return doll_engine_text_set(engine_, id.c_str(), text.c_str(), DOLL_TEXT_SCREEN, x, y, 0.f);
    }
    int text3d(const std::string& id, const std::string& text, float x, float y, float z) {
        return doll_engine_text_set(engine_, id.c_str(), text.c_str(), DOLL_TEXT_WORLD, x, y, z);
    }
    void clearText(const std::string& id) { doll_engine_text_clear(engine_, id.c_str()); }

    int setRegion(const std::string& name) { return doll_engine_region_set(engine_, name.c_str()); }
    int loadPack(const std::string& name, const std::string& path) {
        return doll_engine_pack_load(engine_, name.c_str(), path.c_str());
    }
    int say(const std::string& channel, const std::string& who, const std::string& text) {
        return doll_engine_say(engine_, channel.c_str(), who.c_str(), text.c_str());
    }
    int setCamera(float x, float y, float z, float yaw, float pitch) {
        return doll_engine_camera_set(engine_, x, y, z, yaw, pitch);
    }

    int loadWav(const std::string& name, const std::string& path) {
        return doll_engine_load_wav(engine_, name.c_str(), path.c_str());
    }
    int play(const std::string& name, bool loop, float gain) {
        return doll_engine_play(engine_, name.c_str(), loop ? 1 : 0, gain);
    }
    void mix(int16_t* dst, int frames) { doll_engine_mix(engine_, dst, frames); }

private:
    DollEngine* engine_ = nullptr;
    bool own_ = true;
};

}  // namespace doll
