
import os
import uuid
import boto3

from io import BytesIO


def get_r2_client():
    """Connect to Cloudflare R2."""

    required_settings = [
        "R2_ENDPOINT_URL",
        "R2_ACCESS_KEY_ID",
        "R2_SECRET_ACCESS_KEY",
        "R2_BUCKET_NAME",
    ]

    settings = {
        key: os.getenv(key)
        for key in required_settings
    }

    missing = [
        key for key, value in settings.items()
        if not value
    ]

    if missing:
        raise RuntimeError(
            f"Missing R2 configuration: {', '.join(missing)}"
        )

    client = boto3.client(
        "s3",
        endpoint_url=settings["R2_ENDPOINT_URL"],
        aws_access_key_id=settings["R2_ACCESS_KEY_ID"],
        aws_secret_access_key=settings["R2_SECRET_ACCESS_KEY"],
        region_name="auto",
    )

    return client, settings["R2_BUCKET_NAME"]


def upload_r2_image(image_data, object_key, content_type):
    """Upload image directly to Cloudflare R2."""

    client, bucket_name = get_r2_client()

    client.put_object(
        Bucket=bucket_name,
        Key=object_key,
        Body=BytesIO(image_data),
        ContentType=content_type,
    )

    return object_key


def delete_r2_image(object_key):
    """Delete an image from Cloudflare R2."""

    if not object_key or object_key.startswith("uploads/"):
        return

    client, bucket_name = get_r2_client()

    client.delete_object(
        Bucket=bucket_name,
        Key=object_key,
    )


def get_r2_image_url(object_key, expires_in=3600):
    """Generate a temporary URL for a private R2 image."""

    if not object_key:
        return None

    client, bucket_name = get_r2_client()

    return client.generate_presigned_url(
        "get_object",
        Params={
            "Bucket": bucket_name,
            "Key": object_key,
        },
        ExpiresIn=expires_in,
    )


def create_invoice_image_key(owner_id, image_type, extension):
    """Create a unique R2 object key."""

    return (
        f"invoice_templates/operator_{owner_id}/"
        f"{image_type}_{uuid.uuid4().hex}.{extension}"
    )


def get_r2_object_bytes(object_key):
    """
    Read an image directly from private Cloudflare R2.

    Returns:
        Image file as bytes.
    """

    if not object_key:
        return None

    client, bucket_name = get_r2_client()

    response = client.get_object(
        Bucket=bucket_name,
        Key=object_key,
    )

    try:
        return response["Body"].read()
    finally:
        response["Body"].close()
