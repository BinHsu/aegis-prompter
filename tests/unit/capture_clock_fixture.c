// Exercise the actual IOProc with planar and interleaved stereo, without a device.
#include "capture_clock.c"
#include <assert.h>

int main(void) {
    float data[960] = {0};
    struct { UInt32 n; AudioBuffer b[2]; } buffers = {
        2, {{1, 480 * sizeof(float), data}, {1, 480 * sizeof(float), data + 480}}
    };
    AudioTimeStamp stamp = {
        .mSampleTime = 12, .mHostTime = 30,
        .mFlags = kAudioTimeStampSampleTimeValid | kAudioTimeStampHostTimeValid
    };
    seconds_per_tick = 0.5;
    observe(0, NULL, (AudioBufferList *)&buffers, &stamp, NULL, NULL, NULL);
    assert(ticks[0].frames == 480 && ticks[0].sample == 12 && ticks[0].host == 15);
    buffers.n = 1;
    buffers.b[0] = (AudioBuffer){2, sizeof(data), data};
    observe(0, NULL, (AudioBufferList *)&buffers, &stamp, NULL, NULL, NULL);
    assert(ticks[1].frames == 480);
}
