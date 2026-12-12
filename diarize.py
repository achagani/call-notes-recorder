#!/usr/bin/env python3
"""Speaker diarization for one wav file (sherpa-onnx, CPU).

usage: diarize.py <file.wav> [--json]
prints: start\tend\tspeaker-id
"""
import json, os, sys, wave

import sherpa_onnx

BASE = os.path.dirname(os.path.abspath(__file__))
SEG = os.path.join(BASE, "models/sherpa-onnx-pyannote-segmentation-3-0/model.int8.onnx")
EMB = os.path.join(BASE, "models/campplus.onnx")


def read_wav(path):
    with wave.open(path, "rb") as f:
        if f.getnchannels() != 1 or f.getsampwidth() != 2:
            raise SystemExit("need mono 16-bit wav: %s" % path)
        rate = f.getframerate()
        data = f.readframes(f.getnframes())
    import array
    samples = array.array("h")
    samples.frombytes(data)
    return [s / 32768.0 for s in samples], rate


def build(threshold=0.55):
    cfg = sherpa_onnx.OfflineSpeakerDiarizationConfig(
        segmentation=sherpa_onnx.OfflineSpeakerSegmentationModelConfig(
            pyannote=sherpa_onnx.OfflineSpeakerSegmentationPyannoteModelConfig(model=SEG)),
        embedding=sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=EMB),
        clustering=sherpa_onnx.FastClusteringConfig(num_clusters=-1, threshold=threshold),
        min_duration_on=0.25,
        min_duration_off=0.35,
    )
    if not cfg.validate():
        raise SystemExit("diarization config invalid")
    return sherpa_onnx.OfflineSpeakerDiarization(cfg)


def main():
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    samples, rate = read_wav(sys.argv[1])
    sd = build()
    if rate != sd.sample_rate:
        raise SystemExit("wav must be %d Hz, got %d" % (sd.sample_rate, rate))
    result = sd.process(samples).sort_by_start_time()
    rows = [{"start": round(r.start, 2), "end": round(r.end, 2), "speaker": r.speaker}
            for r in result]
    if "--json" in sys.argv:
        print(json.dumps(rows))
    else:
        for r in rows:
            print("%.2f\t%.2f\t%d" % (r["start"], r["end"], r["speaker"]))


if __name__ == "__main__":
    main()
