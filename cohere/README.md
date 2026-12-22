# English transcription after recording

Minute runs the full [Cohere Transcribe 2.0 model](https://huggingface.co/CohereLabs/cohere-transcribe-2.0) inside a separate worker. Recording and upload stay unchanged. English audio goes through this worker only after upload finishes. There is no microphone stream, hosted transcription API or Cohere API key.

## Follow a recording through the code

1. [The existing preparation activity](../common/workflows/activities/prepare_audio.py) downloads the upload, converts it to mono MP3 when needed and records its duration. This stays on the ordinary worker so it can prepare the next recording while the GPU is busy.
2. [The Temporal workflow](../common/workflows/transcription.py) routes English transcription to the `cohere` queue. The activity receives a meeting ID, language and time budget. Audio stays in storage and transcripts stay in PostgreSQL. Welsh requests still use the `stt` queue and require a configured Sibrwdx endpoint.
3. [The model worker](../worker/temporal_worker.py) polls only `cohere`, with one activity slot per GPU. Additional meetings wait in Temporal before their processing timeout starts. There is no separate SQS queue or audio HTTP endpoint. The worker reuses the existing heartbeat, job status and result persistence code.
4. [The adapter](../common/services/transcription_services/cohere.py) runs a separate Python process per recording. This isolates PyTorch from Minute's dependencies, keeps heartbeats running and allows cancellation to release GPU memory. The trade-off is loading cached weights again for each recording.
5. [Inference](../cohere/inference.py) uses the same Transformers revision, English prompt and word alignment as the live tool. FFmpeg decodes 16 kHz mono audio into a temporary file. Silero VAD finds the speech, which is grouped into chunks of at most 28 seconds, cut only in silence, so Cohere decodes each chunk whole. Silence between chunks is skipped beyond half a second either side. Chunks of similar length are batched together, up to two minutes of audio per batch. Missing timings are estimated from adjacent words. If FFmpeg cannot decode the audio, the process exits with code 3 and the recording fails; any other failure, such as a crash, CUDA fault or out-of-memory kill, is retried up to Temporal's attempt limit.
6. Pyannote identifies speakers across the whole meeting so numbering can continue across chunks. Words are assigned to the nearest speaker turn. Short interjections and overlapping voices can be misattributed. The usual speaker naming, title and summary steps still run on the ordinary worker. Empty transcripts follow Minute's existing no-speech path.

## Run locally

Accept the [pyannote community model access conditions](https://huggingface.co/pyannote/speaker-diarization-community-1) with the account used for downloads. Export a read-only `HF_TOKEN` in the shell before using the [README startup command](../README.md#run-the-app-locally). Keep it out of the shared env file. Existing local setups should set `TRANSCRIPTION_SERVICES='["cohere"]'`. Leave `COHERE_PYTHON` out of the shared environment because it selects the dedicated worker role.

Compose builds a CPU image and retains model weights in the `cohere-cache` volume. Initial downloads are several GB. The startup script clears the download token and checks that both models load offline before polling. Check `docker compose logs -f cohere` if readiness stalls. CPU is useful for short fixtures. Longer recordings may exceed the GPU-oriented time budget. The integrated GitHub workflow needs the same access through its `HF_TOKEN` secret.

To exercise just the models from the repo root with Python 3.12 and FFmpeg installed, use a separate virtual environment. The last command writes a transcript to a temporary directory.

```sh
uv venv --python 3.12 .venv-cohere
uv pip install --python .venv-cohere/bin/python -r cohere/requirements.txt
.venv-cohere/bin/python -m cohere.inference download
out=$(mktemp -d)
COHERE_DEVICE=cpu .venv-cohere/bin/python -m cohere.inference frontend/tests/fixtures/sample-meeting.mp3 "$out/transcript.json"
```

Use `COHERE_DEVICE=mps` for Apple Silicon if supported by both models. The local CPU smoke test used the cached live-transcription environment. No sibling repository is needed by the deployed image.

## AWS rollout

[The Terraform configuration](../terraform/cohere.tf) follows Sibrwdx's dedicated ECS cluster and EC2 capacity provider pattern. The EC2 host supplies the NVIDIA GPU. ECS reserves it for one task. Ordinary services keep their existing compute. Each deployed workspace runs one on-demand `g5.xlarge` continuously, including when idle. A single host means no spare capacity during updates or failure. Model weights download again when the ECS task is replaced.

1. Start in dev. Confirm G-family quota and capacity in the London private subnets, the existing `ecsInstanceRole` profile, IAM boundary and PassRole permissions, private egress to ECR, AWS and Hugging Face, and access to Temporal and PostgreSQL through the worker security group. Review the model terms and privacy notice before rollout.
2. Before deploying, provision a SecureString at `/i-dot-ai-dev-minute/env_secrets/HF_TOKEN` with the platform KMS key. Substitute the environment name for other workspaces. Only the model task execution role needs this parameter. The task role reads prepared S3 objects and decrypts them. It has no Bedrock permissions.
3. The app build publishes `minute-worker:<commit>-cohere` alongside the normal worker. Check the image and review the complete Terraform plan. It removes the old speech parameters, including production fallbacks. Preserve an approved recovery path for their values before applying. Drain in-flight transcriptions on the previous release before switching. Old activities already queued on `stt` cannot run English inference on the ordinary worker.
4. Confirm the task reaches healthy state, a worker polls `cohere`, and the NVIDIA driver supports the image's CUDA runtime. Test a short upload, silence, two simultaneous uploads and a representative long meeting. Verify speaker turns, timestamps, summary quality, queue wait, GPU memory and processing time. The initial activity budget is five minutes plus 10% of audio duration, including one minute reserved for downloading. The existing 17,999-second limit is a routing limit, not a measured capacity guarantee.
5. If the worker is unavailable, new English activities wait in Temporal. Restore the worker before resuming intake. For a full rollback, drain or account for queued jobs, restore the previous configuration and credentials, and redeploy the matching application and infrastructure revision. Once the release is accepted, retire obsolete provider credentials and resources separately.
