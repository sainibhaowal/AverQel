/**
 * AudioWorkletProcessor that captures mono microphone input, resamples to 16 kHz
 * signed 16-bit little-endian PCM (with anti-aliased averaging when sampleRate != 16000),
 * and emits ~64 ms (1024-sample) chunks + RMS level.
 */
class SttPcmProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this._targetRate = 16000;
    this._chunkSamples = 1024;
    this._buffer = new Int16Array(this._chunkSamples);
    this._offset = 0;
    this._paused = false;
    this._acc = 0;
    this._accCount = 0;
    this._stepProgress = 0;

    this.port.onmessage = (event) => {
      const data = event.data;
      if (data && typeof data.paused === "boolean") {
        this._paused = data.paused;
        if (this._paused) {
          this._offset = 0;
          this._acc = 0;
          this._accCount = 0;
          this._stepProgress = 0;
        }
      }
    };
  }

  process(inputs) {
    if (this._paused) return true;
    const input = inputs[0];
    if (!input || !input[0] || input[0].length === 0) return true;

    const channel = input[0];
    const ratio = sampleRate / this._targetRate;

    let sumSquares = 0;
    for (let i = 0; i < channel.length; i += 1) {
      const s = channel[i];
      sumSquares += s * s;
    }
    const rms = Math.sqrt(sumSquares / channel.length);

    if (ratio <= 1.0001 && ratio >= 0.9999) {
      for (let i = 0; i < channel.length; i += 1) {
        this._pushSample(channel[i], rms);
      }
    } else {
      // Boxcar anti-aliasing downsampler for browsers that ignore AudioContext({ sampleRate: 16000 }).
      for (let i = 0; i < channel.length; i += 1) {
        this._acc += channel[i];
        this._accCount += 1;
        this._stepProgress += 1;
        if (this._stepProgress >= ratio) {
          this._pushSample(this._acc / this._accCount, rms);
          this._acc = 0;
          this._accCount = 0;
          this._stepProgress -= ratio;
        }
      }
    }

    return true;
  }

  _pushSample(sample, rms) {
    const clamped = Math.max(-1, Math.min(1, sample));
    this._buffer[this._offset] = clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff;
    this._offset += 1;

    if (this._offset >= this._chunkSamples) {
      const out = this._buffer.slice(0, this._chunkSamples);
      this.port.postMessage(
        {
          pcmBuffer: out.buffer,
          level: Math.min(1, rms * 4.5),
        },
        [out.buffer],
      );
      this._offset = 0;
    }
  }
}

registerProcessor("stt-pcm-processor", SttPcmProcessor);
