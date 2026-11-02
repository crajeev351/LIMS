#!/bin/sh
set -e

echo "Waiting for MinIO storage service to become ready..."
/usr/bin/mc alias set local "http://minio:9000" "${S3_ACCESS_KEY_ID:-minioadmin}" "${S3_SECRET_ACCESS_KEY:-minioadmin}" --api s3v4

echo "Ensuring private storage bucket exists: ${S3_BUCKET_NAME:-lims-documents}"
/usr/bin/mc mb --ignore-existing "local/${S3_BUCKET_NAME:-lims-documents}"

# Ensure bucket is strictly private (no public anonymous access)
/usr/bin/mc anonymous set none "local/${S3_BUCKET_NAME:-lims-documents}"

echo "MinIO storage bucket initialization complete."
