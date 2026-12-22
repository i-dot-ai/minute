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
CHUNK = 28  # Seconds. Under the 30s the feature extractor decodes whole, so it never splits a chunk blindly.
PAD = 0.5  # Seconds of audio kept either side of speech.
BATCH = 120  # Seconds of padded audio per generate call, bounding accelerator memory.
TURN_GAP = 2
UNREADABLE_AUDIO = 3  # Exit code: the audio cannot be decoded, so another attempt would fail the same way.


class UnreadableAudioError(Exception):
    """FFmpeg could not decode the recording."""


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


def speech_chunks(speech, total):
    """Group Silero's speech segments, in samples, into chunks of at most CHUNK seconds, cut only in silence.

    Pauses inside a chunk are kept. Silence between chunks is skipped beyond PAD, which never reaches into the
    neighbouring chunk's speech.
    """
    pad = round(PAD * RATE)
    groups = []
    for start, end in speech:
        if groups and end - groups[-1][0] <= CHUNK * RATE - 2 * pad:
            groups[-1][1] = end
        else:
            groups.append([start, end])
    chunks = []
    for index, (start, end) in enumerate(groups):
        following = groups[index + 1][0] if index + 1 < len(groups) else total
        chunks.append((max(chunks[-1][1] if chunks else 0, start - pad), min(following, end + pad)))
    return chunks


def batches(chunks):
    """Batch chunks of similar length, so little of a batch is padding, within BATCH seconds of padded audio."""
    grouped = [[]]
    for chunk in sorted(chunks, key=lambda chunk: chunk[1] - chunk[0]):
        if grouped[-1] and (len(grouped[-1]) + 1) * (chunk[1] - chunk[0]) > BATCH * RATE:
            grouped.append([])
        grouped[-1].append(chunk)
    return [batch for batch in grouped if batch]


def timed_words(audio, recognise, chunks):
    """Transcribe each chunk on its own and return its words in spoken order, in seconds from the start."""
    words = {}
    for batch in batches(chunks):
        for (start, end), aligned in zip(batch, recognise([audio[start:end] for start, end in batch]), strict=True):
            words[start] = [
                (
                    chunk["text"].strip(),
                    start / RATE + chunk["timestamp"][0],
                    min(end, start + RATE * chunk["timestamp"][1]) / RATE,
                )
                for chunk in restore_missing_words(aligned, (end - start) / RATE)
            ]
    for start in sorted(words):
        yield from words[start]


def transcribe(path):
    import numpy as np
    import torch
    from pyannote.audio import Pipeline
    from silero_vad import get_speech_timestamps, load_silero_vad
    from transformers import AutoModelForSpeechSeq2Seq, AutoProcessor

    device = os.environ.get("COHERE_DEVICE", "cpu")
    dtype = torch.float32 if device == "cpu" else torch.bfloat16
    processor = AutoProcessor.from_pretrained(MODEL, revision=REVISION)
    model = AutoModelForSpeechSeq2Seq.from_pretrained(MODEL, revision=REVISION, dtype=dtype).to(device).eval()
    speakers = Pipeline.from_pretrained(SPEAKERS, revision=SPEAKER_REVISION)
    speakers.to(torch.device(device))
    voice = load_silero_vad()

    if path is None:  # Fail startup before polling if weights or the GPU are incompatible.
        return None

    @torch.inference_mode()
    def recognise(audios):
        inputs = processor.apply_transcription_request(audios, language="en").to(device, dtype=dtype)
        outputs = model.generate(**inputs, return_alignment_logits=True)
        texts = processor.decode(outputs.sequences, skip_special_tokens=True)
        return processor.align_word_timestamps(
            texts,
            outputs.alignment_logits,
            inputs["attention_mask"],
            language="en",
            audio_chunk_index=inputs["audio_chunk_index"],
        )

    # One meeting-wide diarization pass keeps speaker identities stable across ASR windows.
    with tempfile.TemporaryFile() as pcm:
        try:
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
        except subprocess.CalledProcessError as e:
            raise UnreadableAudioError(path) from e
        audio = np.memmap(pcm, dtype="<f4", mode="c")
        result = speakers({"waveform": torch.from_numpy(audio).unsqueeze(0), "sample_rate": RATE})
        labels = {}
        turns = [
            (turn.start, turn.end, labels.setdefault(label, str(len(labels) + 1)))
            for turn, _, label in result.exclusive_speaker_diarization.itertracks(yield_label=True)
        ]
        waveform = torch.from_numpy(audio)
        speech = get_speech_timestamps(
            waveform, voice, sampling_rate=RATE, speech_pad_ms=0, max_speech_duration_s=CHUNK - 2 * PAD
        )
        chunks = speech_chunks([(segment["start"], segment["end"]) for segment in speech], len(audio))
        return dialogue(timed_words(audio, recognise, chunks), turns)


def main(argv):
    """Run the command line. Returns the process exit code."""
    os.environ["PYANNOTE_METRICS_ENABLED"] = "0"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    if argv[0] == "download":
        from huggingface_hub import snapshot_download

        snapshot_download(MODEL, revision=REVISION, allow_patterns=["*.json", "*.jinja", "*.safetensors"])
        snapshot_download(SPEAKERS, revision=SPEAKER_REVISION)
        return 0
    os.environ["HF_HUB_OFFLINE"] = "1"
    if argv[0] == "check":
        transcribe(None)
        return 0
    try:
        entries = transcribe(Path(argv[0]))
    except UnreadableAudioError:
        return UNREADABLE_AUDIO
    Path(argv[1]).write_text(json.dumps(entries))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
