# Headless Minute

Use the existing Minute API through `http://localhost:3001/api/external`.
The frontend relays requests to the backend; it does not validate tokens itself.
The backend requires a bearer token on this entry point, even in local mode.
Browser and API operations use the same user, data, permissions and processing workflows.

## Start locally

Configure `.env` as described in the README, with `ENVIRONMENT=local`. Then run:

```sh
docker compose -f docker-compose.yaml -f docker-compose.headless.yaml up --build
```

The headless overlay publishes the frontend on **3001** and backend on **8082**,
bound to localhost, to avoid existing apps on 3000/8080. To use different ports,
set `MINUTE_FRONTEND_PORT` and `MINUTE_BACKEND_PORT` when running the command.
Container-to-container traffic still uses the original internal ports.

The backend runs Alembic migrations on startup, including the new `api_token` table.
The headless Compose overlay uses MiniStack S3 rather than the default filesystem mock.
The backend/worker access `http://ministack:4566`, while signed URLs use
`http://localhost:4566` so your browser and curl can reach storage directly.
Do not edit the host in a signed URL: that invalidates real S3 signatures.
If you use a private Compose override, include it **before** the headless overlay.
Only do this if its database and Temporal namespace belong to this checkout;
overrides for another branch can cause “Can't locate revision” migration errors.
Both services must use the same storage mode; the overlay changes both together.
Existing filesystem-mock recordings are not copied to S3; switch back to the
default Compose storage mode to access their audio.

Visit [API tokens](http://localhost:3001/profile/api-tokens), or follow “Manage API
tokens” from your profile. Create a token and copy it: the plaintext is returned
once and only a SHA-256 digest is stored. Tokens expire after 30 days. Revoke one
on the same page to immediately reject subsequent requests. Token management
requires the browser identity (the existing dummy user locally), not an API token.

These examples require `curl` and `jq`. Run them in one shell; keep the token out
of source control and shared terminal logs. For non-local connections use HTTPS.
The snippets use Bash (`bash` starts it on macOS).

```sh
export MINUTE_API=http://localhost:3001/api/external
read -rs -p 'Minute token: ' MINUTE_TOKEN; echo
export MINUTE_TOKEN

curl --fail-with-body -sS "$MINUTE_API/users/me" \
  -H "Authorization: Bearer $MINUTE_TOKEN" | jq

curl --fail-with-body -sS "$MINUTE_API/templates" \
  -H "Authorization: Bearer $MINUTE_TOKEN" | jq
```

## Upload directly to S3, then start processing

The API exchanges metadata only. The recording bytes go directly to the returned
signed URL, without a Minute token, browser session or AWS credentials.
The upload URL expires after one hour. The example file is already in this repo.

```sh
FILE=frontend/tests/fixtures/sample-meeting.mp3

RECORDING=$(curl --fail-with-body -sS "$MINUTE_API/recordings" \
  -H "Authorization: Bearer $MINUTE_TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"file_extension":"mp3"}')
RECORDING_ID=$(printf '%s' "$RECORDING" | jq -er '.id')
UPLOAD_URL=$(printf '%s' "$RECORDING" | jq -er '.upload_url')

# Storage upload, NOT a Minute API call. Never send the Minute token here.
curl --fail-with-body -sS --upload-file "$FILE" "$UPLOAD_URL"

TRANSCRIPTION=$(curl --fail-with-body -sS "$MINUTE_API/transcriptions" \
  -H "Authorization: Bearer $MINUTE_TOKEN" \
  -H 'Content-Type: application/json' \
  -d "{\"recording_id\":\"$RECORDING_ID\",\"template_name\":\"General\",\"title\":\"Headless meeting\"}")
TRANSCRIPTION_ID=$(printf '%s' "$TRANSCRIPTION" | jq -er '.id')
```

For another format, pass the actual extension without its leading dot. For an
organisation recording, include `org_id` in the recording request; existing
membership permissions apply. English is the default; `language: "cy"` requires
the Welsh service configuration. STT and summary generation still require valid
provider credentials and can incur charges; MiniStack only replaces storage.

## Check progress and read results

Repeat these GET requests until the relevant status is `completed` or `failed`.
Use a few seconds between polls. A completed transcript does **not** mean its
summary is ready; check the minute version separately.

```sh
curl --fail-with-body -sS "$MINUTE_API/transcriptions/$TRANSCRIPTION_ID" \
  -H "Authorization: Bearer $MINUTE_TOKEN" | jq

MINUTES=$(curl --fail-with-body -sS "$MINUTE_API/transcription/$TRANSCRIPTION_ID/minutes" \
  -H "Authorization: Bearer $MINUTE_TOKEN")
MINUTE_ID=$(printf '%s' "$MINUTES" | jq -er '.[0].id')

curl --fail-with-body -sS "$MINUTE_API/minutes/$MINUTE_ID/versions" \
  -H "Authorization: Bearer $MINUTE_TOKEN" | jq

# Once the version is completed, save its HTML.
curl --fail-with-body -sS "$MINUTE_API/minutes/$MINUTE_ID/versions" \
  -H "Authorization: Bearer $MINUTE_TOKEN" | jq -er '.[0].html_content' > minutes.html
```

`no_speech_detected: true` is an expected empty result, not a transcription error.
Read `error` for failed jobs. A summary can fail while the transcript remains usable.

To download the original recording, first obtain its signed storage URL:

```sh
RECORDINGS=$(curl --fail-with-body -sS "$MINUTE_API/transcriptions/$TRANSCRIPTION_ID/recordings" \
  -H "Authorization: Bearer $MINUTE_TOKEN")
DOWNLOAD_URL=$(printf '%s' "$RECORDINGS" | jq -er '.[0].url')
curl --fail-with-body -sS "$DOWNLOAD_URL" --output recording.mp3
```

Again, do not send the Minute token to storage. Signed download URLs expire after
12 hours, or earlier if the signing credentials expire.

## List, search, edit and delete

```sh
curl --fail-with-body -sS "$MINUTE_API/transcriptions?page=1&page_size=20" \
  -H "Authorization: Bearer $MINUTE_TOKEN" | jq

curl --fail-with-body -sS --get "$MINUTE_API/transcriptions/search" \
  -H "Authorization: Bearer $MINUTE_TOKEN" \
  --data-urlencode 'search=budget' | jq

curl --fail-with-body -sS -X PATCH "$MINUTE_API/transcriptions/$TRANSCRIPTION_ID" \
  -H "Authorization: Bearer $MINUTE_TOKEN" \
  -H 'Content-Type: application/json' -d '{"title":"Renamed from curl"}' | jq

# Optional AI edit: creates a new version and incurs a provider call.
VERSION_ID=$(curl --fail-with-body -sS "$MINUTE_API/minutes/$MINUTE_ID/versions" \
  -H "Authorization: Bearer $MINUTE_TOKEN" | jq -er '.[0].id')
curl --fail-with-body -sS "$MINUTE_API/minutes/$MINUTE_ID/versions" \
  -H "Authorization: Bearer $MINUTE_TOKEN" -H 'Content-Type: application/json' \
  -d "{\"content_source\":\"ai_edit\",\"ai_edit_instructions\":{\"source_id\":\"$VERSION_ID\",\"instruction\":\"Make it shorter\"}}" | jq

# Permanently delete this meeting, its minutes and versions.
curl --fail-with-body -sS -X DELETE "$MINUTE_API/transcriptions/$TRANSCRIPTION_ID" \
  -H "Authorization: Bearer $MINUTE_TOKEN"

unset MINUTE_TOKEN
```

The [existing OpenAPI reference](http://localhost:8082/docs) lists request/response
schemas for templates, settings, organisations and the other existing routes.
Prefix those route paths with `$MINUTE_API`. API tokens cannot create, list or
revoke other API tokens. Invalid, expired and revoked credentials return `401`;
inaccessible resources normally return `404`. Do not blindly retry POSTs: some
create additional versions or jobs. Reusing a recording for transcription returns
`409`, rather than creating a second transcription.

## AWS routing

Minute's Terraform uses ECS module `v12.1.0-ecs` for the frontend. Terraform 1.9+
is required. The backend, worker and independently released Temporal service
remain on their existing module versions.

The existing hostname-wide SSO rule has priority **100**. A priority **10** rule
for the same Minute hostnames forwards only `/api/external` and `/api/external/*`
to the existing frontend target group, without an ALB authentication action.
The frontend retains the prefix when relaying to the backend, whose dependency
requires a valid, unexpired API token on every external endpoint. There is no
fallback to SSO identity or local dummy authentication on this entry point.
The profile/token page and `/api/proxy/*` retain the existing browser SSO path.
Uploads still go directly to signed S3 URLs; neither the ALB nor the relay carries
the recording bytes.

No edge/WAF access rules are relaxed. Existing IP/geographic restrictions and
edge header checks still apply. Production uses
`https://minute.i.ai.gov.uk/api/external` after deployment; dev and preprod use
their respective Minute hostnames.

Before deploying, inspect the listener for priority conflicts with **10** and
**100**, and review the Terraform plan for the v11-to-v12 frontend module upgrade.
Backend token enforcement and the relay must be deployed before exposing the API
rule. Also resolve token offboarding before a production rollout: removing SSO
access does not automatically revoke these independent credentials.

After a non-production deployment, check that an external request without a token
returns `401` (not an SSO redirect), a valid token returns the expected account,
revocation causes subsequent requests to return `401`, and an unauthenticated
request to `/profile/api-tokens` still redirects to SSO. A token on a browser path
must not bypass ALB SSO. Run through the direct S3 upload and result retrieval
examples above using that environment's API base URL.

The routing tests use mocked AWS resources and remote state, with no AWS credentials
or infrastructure changes. Use a separate Terraform data directory so an existing
deployment workspace's backend configuration is not loaded:

```sh
export TF_DATA_DIR=$(mktemp -d)
terraform -chdir=terraform init -backend=false -input=false
terraform -chdir=terraform validate
terraform -chdir=terraform test -filter=tests/external_api.tftest.hcl
unset TF_DATA_DIR
```

## Current limits

- The AWS listener changes are configuration only until deployed; Docker Compose
  does not emulate ALB SSO and cannot prove the deployed rule ordering.
- Tokens have the user's full permissions. No additional scopes, OAuth, CLI, SDK,
  webhooks or Word export endpoint are added; HTML/JSON results are available.
- SSO offboarding does not automatically revoke API tokens. Revoke them explicitly;
  an organisation membership removal still takes effect through existing checks.
- Local browser authentication intentionally uses a dummy account. Bind local
  services to trusted interfaces; this is not an internet-ready local deployment.
