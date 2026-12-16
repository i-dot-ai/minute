"""Offline English transcription. Run with the model environment's Python."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

MODEL = "CohereLabs/cohere-transcribe-2.0"
REVISION = "e317dfd3fbb332e2478a9d8f6672a5a73731ce6b"
SPEAKERS = "pyannote/speaker-diarization-community-1"
SPEAKER_REVISION = "3533c8cf8e369892e6b79ff1bf80f7b0286a54ee"
RATE = 16000
WINDOW = 120
OVERLAP = 2
TURN_GAP = 2


def dialogue(words, turns):
    """Assign each word to the nearest exclusive speaker turn and group consecutive words."""
    entries = []
    index = 0
    for text, start, end in words:
        midpoint = (start + end) / 2
        while index + 1 < len(turns) and midpoint >= (turns[index][1] + turns[index + 1][0]) / 2:
            index += 1
        speaker = turns[index][2] if turns else "1"
        if entries and entries[-1]["speaker"] == speaker and start - entries[-1]["end_time"] < TURN_GAP:
            entries[-1]["text"] += " " + text
            entries[-1]["end_time"] = max(entries[-1]["end_time"], end)
        else:
            entries.append({"speaker": speaker, "text": text, "start_time": start, "end_time": end})
    return entries


def restore_missing_words(aligned, duration):
    """Keep untimed words in order. Estimate their span from adjacent timestamps."""
    chunks = list(aligned["chunks"])
    if not chunks and aligned["text"].strip():
        return [{"text": aligned["text"], "timestamp": (0, duration)}]
    for word in aligned.get("unaligned_words", []):
        index = word["index"]
        left = chunks[index - 1]["timestamp"][1] if index else 0
        right = chunks[index]["timestamp"][0] if index < len(chunks) else duration
        chunks.insert(index, {"text": word["text"], "timestamp": (left, max(left, right))})
    return chunks


def timed_words(audio, recognise):
    """Bound accelerator memory. Give both sides of a window context, owning words by midpoint."""
    for first in range(0, len(audio), WINDOW * RATE):
        last = min(first + WINDOW * RATE, len(audio))
        offset = max(0, first - OVERLAP * RATE)
        samples = audio[offset : last + OVERLAP * RATE]
        aligned = recognise(samples)
        for chunk in restore_missing_words(aligned, len(samples) / RATE):
            start, end = chunk["timestamp"]
            midpoint = offset + RATE * (start + end) / 2
            if first <= midpoint < last:
                yield chunk["text"].strip(), offset / RATE + start, min(len(audio) / RATE, offset / RATE + end)


def transcribe(path):
    import numpy as np
    import torch
    from pyannote.audio import Pipeline
    from transformers import AutoModelForSpeechSeq2Seq, AutoProcessor

    device = os.environ.get("COHERE_DEVICE", "cpu")
    dtype = torch.float32 if device == "cpu" else torch.bfloat16
    processor = AutoProcessor.from_pretrained(MODEL, revision=REVISION)
    model = AutoModelForSpeechSeq2Seq.from_pretrained(MODEL, revision=REVISION, dtype=dtype).to(device).eval()
    speakers = Pipeline.from_pretrained(SPEAKERS, revision=SPEAKER_REVISION)
    speakers.to(torch.device(device))

    if path is None:  # Fail startup before polling if weights or the GPU are incompatible.
        return None

    @torch.inference_mode()
    def recognise(samples):
        inputs = processor.apply_transcription_request(samples, language="en").to(device, dtype=dtype)
        outputs = model.generate(**inputs, return_alignment_logits=True)
        texts = processor.decode(outputs.sequences, skip_special_tokens=True)
        return processor.align_word_timestamps(
            texts,
            outputs.alignment_logits,
            inputs["attention_mask"],
            language="en",
            audio_chunk_index=inputs["audio_chunk_index"],
        )[0]

    # One meeting-wide diarization pass keeps speaker identities stable across ASR windows.
    with tempfile.TemporaryFile() as pcm:
        subprocess.run(  # noqa: S603 - fixed command with a local file argument
            [  # noqa: S607 - ffmpeg is installed in the model image
                "ffmpeg",
                "-v",
                "error",
                "-nostdin",
                "-i",
                str(path),
                "-ac",
                "1",
                "-ar",
                str(RATE),
                "-f",
                "f32le",
                "pipe:1",
            ],
            stdout=pcm,
            check=True,
        )
        audio = np.memmap(pcm, dtype="<f4", mode="c")
        result = speakers({"waveform": torch.from_numpy(audio).unsqueeze(0), "sample_rate": RATE})
        labels = {}
        turns = [
            (turn.start, turn.end, labels.setdefault(label, str(len(labels) + 1)))
            for turn, _, label in result.exclusive_speaker_diarization.itertracks(yield_label=True)
        ]
        return dialogue(timed_words(audio, recognise), turns)


if __name__ == "__main__":
    os.environ["PYANNOTE_METRICS_ENABLED"] = "0"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    if sys.argv[1] == "download":
        from huggingface_hub import snapshot_download

        snapshot_download(MODEL, revision=REVISION, allow_patterns=["*.json", "*.jinja", "*.safetensors"])
        snapshot_download(SPEAKERS, revision=SPEAKER_REVISION)
    else:
        os.environ["HF_HUB_OFFLINE"] = "1"
        if sys.argv[1] == "check":
            transcribe(None)
        else:
            Path(sys.argv[2]).write_text(json.dumps(transcribe(Path(sys.argv[1]))))
