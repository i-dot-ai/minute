import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from aiobotocore.session import get_session
from botocore.config import Config
from botocore.exceptions import ClientError

from common.services.storage_services.base import StorageService
from common.settings import get_settings

settings = get_settings()
logger = logging.getLogger(__name__)
DOWNLOAD_CHUNK_BYTES = 1024 * 1024


@asynccontextmanager
async def _create_boto3_s3_client():
    async_session = get_session()
    if settings.USE_MINISTACK and settings.ENVIRONMENT == "local":
        # MiniStack does not validate credentials, so pass dummies rather than the
        # real session in .env. Path-style addressing keeps presigned
        # URLs as <endpoint>/<bucket>/<key>; the default virtual-host style would
        # produce <bucket>.localhost, which does not resolve.
        client = async_session.create_client(
            "s3",
            aws_access_key_id="YOUR_ACCESS_KEY_ID",
            aws_secret_access_key="YOUR_SECRET_ACCESS_KEY",  # noqa: S106
            region_name="eu-west-2",
            endpoint_url=settings.MINISTACK_URL,
            config=Config(s3={"addressing_style": "path"}),
        )
    else:
        client = async_session.create_client("s3", region_name=settings.AWS_REGION)

    async with client as s3:
        yield s3


class S3StorageService(StorageService):
    name = "s3"
    DATA_S3_BUCKET = settings.DATA_S3_BUCKET

    @classmethod
    async def upload(cls, key: str, path: Path) -> None:
        async with _create_boto3_s3_client() as session:
            with path.open("rb") as body:
                await session.put_object(Bucket=settings.DATA_S3_BUCKET, Key=key, Body=body)

    @classmethod
    async def download(cls, key: str, path: Path) -> None:
        async with _create_boto3_s3_client() as session:
            response = await session.get_object(Bucket=cls.DATA_S3_BUCKET, Key=key)
            file = await asyncio.to_thread(Path(path).open, "wb")
            try:
                async with response["Body"] as stream:
                    async for chunk in stream.iter_chunks(chunk_size=DOWNLOAD_CHUNK_BYTES):
                        await asyncio.to_thread(file.write, chunk)
            finally:
                await asyncio.to_thread(file.close)

    @classmethod
    async def generate_presigned_url_put_object(cls, key: str, expiry_seconds: int) -> str:
        async with _create_boto3_s3_client() as session:
            return await session.generate_presigned_url(
                ClientMethod="put_object",
                Params={
                    "Bucket": settings.DATA_S3_BUCKET,
                    "Key": key,
                },
                ExpiresIn=expiry_seconds,
                HttpMethod="PUT",
            )

    @classmethod
    async def generate_presigned_url_get_object(cls, key: str, filename: str, expiry_seconds: int) -> str:
        async with _create_boto3_s3_client() as session:
            return await session.generate_presigned_url(
                ClientMethod="get_object",
                Params={
                    "Bucket": settings.DATA_S3_BUCKET,
                    "Key": key,
                    "ResponseContentDisposition": f"attachment; filename={filename}",
                },
                ExpiresIn=expiry_seconds,
            )

    @classmethod
    async def check_object_exists(cls, key: str) -> bool:
        async with _create_boto3_s3_client() as session:
            try:
                await session.head_object(Bucket=cls.DATA_S3_BUCKET, Key=key)
            except ClientError:
                return False
            else:
                return True

    @classmethod
    async def get_object_size(cls, key: str) -> int:
        async with _create_boto3_s3_client() as session:
            metadata = await session.head_object(Bucket=cls.DATA_S3_BUCKET, Key=key)
            return metadata["ContentLength"]

    @classmethod
    async def delete(cls, key: str) -> None:
        async with _create_boto3_s3_client() as session:
            await session.delete_object(Bucket=settings.DATA_S3_BUCKET, Key=key)
