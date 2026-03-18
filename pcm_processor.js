// AudioWorklet 处理器：捕获原始 PCM 音频数据
// 借鉴 RealtimeSTT 的流式音频捕获方案
class PCMProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
  }

  process(inputs) {
    const input = inputs[0];
    if (input && input.length > 0 && input[0].length > 0) {
      // 发送 Float32 PCM 数据到主线程（128 帧/次）
      this.port.postMessage({ pcm: new Float32Array(input[0]) });
    }
    return true;
  }
}

registerProcessor('pcm-processor', PCMProcessor);
