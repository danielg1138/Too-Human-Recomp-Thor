#include <SDL3/SDL.h>
#include <cstdio>
#include <atomic>
#include <thread>
#include <chrono>

std::atomic<int> callback_count{0};

void SDLCALL TestCallback(void* userdata, SDL_AudioStream* stream, int additional_amount, int total_amount) {
    int c = ++callback_count;
    if (c <= 10) {
        printf("TestCallback called: count=%d additional=%d total=%d\n", c, additional_amount, total_amount);
    }
    // Put silence
    if (additional_amount > 0) {
        float buf[512] = {0};
        SDL_PutAudioStreamData(stream, buf, sizeof(buf));
    }
}

int main() {
    if (!SDL_Init(SDL_INIT_AUDIO)) {
        printf("SDL_Init failed: %s\n", SDL_GetError());
        return 1;
    }

    SDL_AudioSpec spec = {};
    spec.freq = 48000;
    spec.format = SDL_AUDIO_F32LE;
    spec.channels = 2;

    SDL_AudioStream* stream = SDL_OpenAudioDeviceStream(SDL_AUDIO_DEVICE_DEFAULT_PLAYBACK, &spec, TestCallback, nullptr);
    if (!stream) {
        printf("SDL_OpenAudioDeviceStream failed: %s\n", SDL_GetError());
        return 1;
    }

    SDL_AudioDeviceID dev = SDL_GetAudioStreamDevice(stream);
    printf("Opened stream, dev=%u, name=%s\n", (unsigned)dev, SDL_GetAudioDeviceName(dev));

    if (!SDL_ResumeAudioStreamDevice(stream)) {
        printf("SDL_ResumeAudioStreamDevice failed: %s\n", SDL_GetError());
    }

    for (int i = 0; i < 5; ++i) {
        std::this_thread::sleep_for(std::chrono::milliseconds(200));
        printf("Elapsed %d ms, callbacks: %d\n", (i + 1) * 200, callback_count.load());
    }

    SDL_DestroyAudioStream(stream);
    SDL_Quit();
    return 0;
}
