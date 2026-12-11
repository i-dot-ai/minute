"""Ensure a user upload has passed the malware scanner before any step downloads
or processes it.

Outcomes:
  - CLEAN: return; the workflow continues to prepare_audio.
  - THREAT: mark as REJECTED_MALWARE (non-retryable), move the object to the quarantine.
    bucket, repoint the Recording row to its new location.
  - UNSUPPORTED / FAILED / ACCESS_DENIED: mark as FAILED allowing the user to retry.
  - PENDING: raise a retryable error so Temporal re-polls until complete.
"""

from pathlib import Path
from uuid import UUID

from temporalio import activity
from temporalio.exceptions import ApplicationError

from common.services.exceptions import TranscriptionFailedError
from common.services.malware_scanning_services import ScanStatus, get_malware_scanner
from common.services.storage_services import get_storage_service
from common.settings import get_settings, get_structured_logger
from common.workflows.activities import _shared

slogger = get_structured_logger()
settings = get_settings()
storage_service = get_storage_service(settings.STORAGE_SERVICE_NAME)
malware_scanner = get_malware_scanner(settings.MALWARE_SCANNER_NAME)


_RETRYABLE_REJECTIONS = {
    ScanStatus.UNSUPPORTED: "the file could not be scanned (unsupported type or size)",
    ScanStatus.FAILED: "the malware scan did not complete",
    ScanStatus.ACCESS_DENIED: "the malware scanner could not access the file",
}


class _ScanPendingError(Exception):
    """Internal: the verdict is not available yet; retry."""


def _quarantine_key(transcription_id: UUID, original_key: str) -> str:
    """Where a flagged upload is moved to: quarantine/{transcription_id}/{filename}."""
    return f"quarantine/{transcription_id}/{Path(original_key).name}"


async def _await_scan_result(minute_id: UUID) -> None:
    transcription = _shared.load(minute_id)
    upload = transcription.recordings[-1]
    key = upload.s3_file_key
    slogger.set_context_field("s3_file_key", key)

    status = await malware_scanner.get_status(key)
    slogger.info("Malware scan status for {key}: {status}", key=key, status=str(status))

    if status == ScanStatus.CLEAN:
        return

    if status == ScanStatus.PENDING:
        raise _ScanPendingError(key)

    if status == ScanStatus.THREAT:
        quarantine_key = _quarantine_key(transcription.id, key)
        await storage_service.quarantine_object(key, quarantine_key)
        _shared.repoint_recording_key(upload.id, quarantine_key)
        slogger.info("Quarantined malware-flagged upload {name}", name=Path(key).name)
        _shared.mark_rejected_malware(transcription, "malware detected")
        msg = "Upload rejected by malware scan: malware detected"
        raise ApplicationError(msg, non_retryable=True)

    reason = _RETRYABLE_REJECTIONS[status]
    msg = f"Malware scan could not confirm the upload is clean: {reason}"
    raise ApplicationError(msg, non_retryable=True)


@activity.defn(name="await_scan_result")
async def await_scan_result(minute_id: str) -> None:
    """Block the run until the upload is confirmed clean, quarantined, or failed."""
    slogger.refresh_context()
    try:
        await _await_scan_result(UUID(minute_id))
    except _ScanPendingError as e:
        msg = f"Malware scan pending for {e}"
        raise ApplicationError(msg) from e
    except TranscriptionFailedError as e:
        raise ApplicationError(str(e), non_retryable=True) from e
