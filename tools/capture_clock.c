// Diagnostic second reader on the published aggregate. Only timing metadata
// crosses into Python, after AudioDeviceStop. Never enter Python from this IOProc.
#include <CoreAudio/CoreAudio.h>
#include <mach/mach_time.h>
#include <stdatomic.h>

typedef struct {
    double arrival, sample, host, frames;
} Tick;

static Tick ticks[500000];
static atomic_uint count;
static double seconds_per_tick;
static AudioDeviceID device;
static AudioDeviceIOProcID reader;

static OSStatus observe(AudioDeviceID id, const AudioTimeStamp *now,
                        const AudioBufferList *input, const AudioTimeStamp *stamp,
                        AudioBufferList *out, const AudioTimeStamp *end, void *context) {
    unsigned i = atomic_fetch_add(&count, 1);
    if (i >= sizeof ticks / sizeof *ticks) return noErr;
    Tick *row = &ticks[i];
    *row = (Tick){.arrival = mach_absolute_time() * seconds_per_tick};
    const UInt32 valid = kAudioTimeStampSampleTimeValid | kAudioTimeStampHostTimeValid;
    if ((stamp->mFlags & valid) != valid) return noErr;
    row->sample = stamp->mSampleTime;
    row->host = stamp->mHostTime * seconds_per_tick;
    // HAL client buffers are Float32. Combine interleaved or planar channels once.
    UInt64 bytes = 0, channels = 0;
    for (UInt32 b = 0; b < input->mNumberBuffers; ++b) {
        AudioBuffer buffer = input->mBuffers[b];
        if (!buffer.mData) return noErr;
        bytes += buffer.mDataByteSize;
        channels += buffer.mNumberChannels;
    }
    if (channels && bytes % (channels * sizeof(float)) == 0)
        row->frames = bytes / (channels * sizeof(float));
    return noErr;
}

OSStatus begin_clock(const char *uid, double *rate) {
    mach_timebase_info_data_t scale;
    mach_timebase_info(&scale);
    seconds_per_tick = 1e-9 * scale.numer / scale.denom;
    CFStringRef name = CFStringCreateWithCString(NULL, uid, kCFStringEncodingUTF8);
    AudioObjectPropertyAddress property = {kAudioHardwarePropertyTranslateUIDToDevice,
        kAudioObjectPropertyScopeGlobal, kAudioObjectPropertyElementMain};
    UInt32 size = sizeof device;
    OSStatus err = AudioObjectGetPropertyData(kAudioObjectSystemObject, &property,
                                             sizeof name, &name, &size, &device);
    CFRelease(name);
    if (err || device == kAudioObjectUnknown) return err ? err : -1;
    property.mSelector = kAudioDevicePropertyNominalSampleRate;
    size = sizeof *rate;
    err = AudioObjectGetPropertyData(device, &property, 0, NULL, &size, rate);
    if (err) return err;
    count = 0;
    err = AudioDeviceCreateIOProcID(device, observe, NULL, &reader);
    if (err) return err;
    err = AudioDeviceStart(device, reader);
    if (err) AudioDeviceDestroyIOProcID(device, reader);
    return err;
}

int end_clock(Tick **result) {
    OSStatus err = AudioDeviceStop(device, reader);
    OSStatus destroy = AudioDeviceDestroyIOProcID(device, reader);
    if (err || destroy || count > sizeof ticks / sizeof *ticks) return -1;
    *result = ticks;
    return (int)count;
}

double clock_now(void) {
    return mach_absolute_time() * seconds_per_tick;
}
