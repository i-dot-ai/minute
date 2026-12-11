from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from botocore.exceptions import ClientError

from common.services.storage_services import s3
from common.services.storage_services.local import local


@pytest.mark.asyncio
async def test_upload_streams_from_disk(monkeypatch, tmp_path: Path):
    path = tmp_path / "recording.mp3"
    path.write_bytes(b"audio")
    client = AsyncMock()

    @asynccontextmanager
    async def client_context():
        yield client

    monkeypatch.setattr(s3, "_create_boto3_s3_client", client_context)
    monkeypatch.setattr(s3.settings, "DATA_S3_BUCKET", "bucket")

    await s3.S3StorageService.upload("recording.mp3", path)

    client.upload_file.assert_awaited_once_with(str(path), "bucket", "recording.mp3")


@pytest.mark.asyncio
async def test_s3_object_size_matches_uploaded_file_and_missing_objects_fail(monkeypatch, tmp_path):
    """Uses the MiniStack service started by Compose and CI; never connects to AWS."""
    bucket = f"minute-size-test-{uuid4().hex}"
    monkeypatch.setattr(s3.settings, "ENVIRONMENT", "local")
    monkeypatch.setattr(s3.settings, "USE_MINISTACK", True)
    monkeypatch.setattr(s3.settings, "MINISTACK_URL", "http://localhost:4566")
    monkeypatch.setattr(s3.settings, "DATA_S3_BUCKET", bucket)
    monkeypatch.setattr(s3.S3StorageService, "DATA_S3_BUCKET", bucket)
    path = tmp_path / "original.wav"
    path.write_bytes(b"audio" * 247)
    async with s3._create_boto3_s3_client() as client:  # noqa: SLF001 # Use the real configured client for test setup.
        await client.create_bucket(Bucket=bucket, CreateBucketConfiguration={"LocationConstraint": "eu-west-2"})
        try:
            await s3.S3StorageService.upload("original.wav", path)
            assert await s3.S3StorageService.get_object_size("original.wav") == path.stat().st_size
            with pytest.raises(ClientError) as caught:
                await s3.S3StorageService.get_object_size("missing.wav")
            assert caught.value.response["ResponseMetadata"]["HTTPStatusCode"] == 404
        finally:
            await s3.S3StorageService.delete("original.wav")
            await client.delete_bucket(Bucket=bucket)


@pytest.mark.asyncio
async def test_local_object_size_measures_file_and_propagates_missing(monkeypatch, tmp_path):
    monkeypatch.setattr(local.settings, "LOCAL_STORAGE_PATH", str(tmp_path))
    (tmp_path / "original.wav").write_bytes(b"original")
    assert await local.LocalStorageService.get_object_size("original.wav") == len(b"original")
    with pytest.raises(FileNotFoundError):
        await local.LocalStorageService.get_object_size("missing.wav")


@pytest.mark.asyncio
async def test_s3_quarantine_copies_to_quarantine_bucket_then_deletes_source(monkeypatch):
    client = AsyncMock()

    @asynccontextmanager
    async def client_context():
        yield client

    monkeypatch.setattr(s3, "_create_boto3_s3_client", client_context)
    monkeypatch.setattr(s3.settings, "DATA_S3_BUCKET", "data-bucket")
    monkeypatch.setattr(s3.settings, "QUARANTINE_S3_BUCKET", "quarantine-bucket")
    monkeypatch.setattr(s3.S3StorageService, "DATA_S3_BUCKET", "data-bucket")

    await s3.S3StorageService.quarantine_object("restricted/user-uploads/a@b.com/x.wav", "quarantine/t1/x.wav")

    client.copy_object.assert_awaited_once_with(
        Bucket="quarantine-bucket",
        Key="quarantine/t1/x.wav",
        CopySource={"Bucket": "data-bucket", "Key": "restricted/user-uploads/a@b.com/x.wav"},
    )
    client.delete_object.assert_awaited_once_with(Bucket="data-bucket", Key="restricted/user-uploads/a@b.com/x.wav")


@pytest.mark.asyncio
async def test_s3_quarantine_requires_configured_bucket(monkeypatch):
    client = AsyncMock()

    @asynccontextmanager
    async def client_context():
        yield client

    monkeypatch.setattr(s3, "_create_boto3_s3_client", client_context)
    monkeypatch.setattr(s3.settings, "QUARANTINE_S3_BUCKET", None)

    with pytest.raises(RuntimeError, match="QUARANTINE_S3_BUCKET is not configured"):
        await s3.S3StorageService.quarantine_object("k", "quarantine/t1/k")
    client.copy_object.assert_not_awaited()


@pytest.mark.asyncio
async def test_local_quarantine_moves_file_into_quarantine_dir(monkeypatch, tmp_path):
    monkeypatch.setattr(local.settings, "LOCAL_STORAGE_PATH", str(tmp_path))
    monkeypatch.setattr(local.settings, "QUARANTINE_S3_BUCKET", "quarantine")
    source = tmp_path / "upload.wav"
    source.write_bytes(b"infected")

    await local.LocalStorageService.quarantine_object("upload.wav", "quarantine/t1/upload.wav")

    assert not source.exists()  # moved, not copied
    dest = tmp_path / "quarantine" / "quarantine/t1/upload.wav"
    assert dest.read_bytes() == b"infected"
