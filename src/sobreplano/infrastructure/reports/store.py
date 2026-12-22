"""Keeps the monthly reports on the local disk or in a private S3 bucket (SPEC 16)."""

from pathlib import Path

import boto3

from sobreplano.domain.ports import ReportStore
from sobreplano.infrastructure.scraping.s3_store import S3PutClient

S3_SCHEME = "s3://"


class FileReportStore:
    """ReportStore under a folder of the disk, for runs from a laptop."""

    def __init__(self, root: Path) -> None:
        self._root = root

    def save(self, key: str, content: str, media_type: str) -> str:
        """Write the file, replacing an earlier run's, and return its path."""
        path = self._root / key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8", newline="")
        return str(path)


class S3ReportStore:
    """ReportStore that writes s3://{bucket}/{key}; the bucket encrypts and is private."""

    def __init__(self, bucket: str, client: S3PutClient) -> None:
        self._bucket = bucket
        self._client = client

    def save(self, key: str, content: str, media_type: str) -> str:
        """Upload the file, replacing an earlier run's, and return its s3:// address.

        Raises botocore.exceptions.ClientError (or BotoCoreError) if the upload fails.
        """
        self._client.put_object(
            Bucket=self._bucket,
            Key=key,
            Body=content.encode("utf-8"),
            ContentType=f"{media_type}; charset=utf-8",
        )
        return f"{S3_SCHEME}{self._bucket}/{key}"


def build_report_store(target: str) -> ReportStore:
    """An S3 store for "s3://bucket-name", otherwise a disk store rooted at target.

    Raises:
        ValueError: if an s3:// value has no bucket name or has a path after it.
    """
    if not target.startswith(S3_SCHEME):
        return FileReportStore(Path(target))
    bucket = target.removeprefix(S3_SCHEME)
    if not bucket or "/" in bucket:
        raise ValueError(f"REPORT_STORE must be s3://bucket-name, got {target!r}")
    client: S3PutClient = boto3.client("s3")  # pyright: ignore[reportUnknownMemberType]
    return S3ReportStore(bucket, client)
