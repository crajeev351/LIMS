# Storage Security & Encryption Architecture

**Document Reference:** `docs/security/storage.md`
**Level:** L0.9 — S3-Compatible Storage Baseline
**Classification:** Confidential — Imperium LIMS Platform Architecture
**Author:** Staff Security Engineer

---

## 1. Overview & Threat Model

Imperium LIMS handles sensitive, regulated medical records, patient clinical notes, laboratory diagnostic attachments, instrument raw telemetry, and compliance certificates. Because these documents contain Protected Health Information (PHI) subject to HIPAA, GDPR, and ISO 15189 standards, the storage subsystem enforces strict **deny-by-default isolation**, **cryptographic encryption at rest and in transit**, **content inspection**, and **server-authorized pre-signed access**.

### Threat Invariants

1. **Zero Public Access:** Buckets MUST NOT have public read or write access under any circumstances. S3 Block Public Access is applied at the bucket level.
2. **Tenant Isolation:** Every file is strictly partitioned under the prefix `tenants/<tenant_id>/<category>/<uuid4><ext>`. No user or tenant can ever list, read, or mutate another tenant's objects.
3. **No User-Controlled Keys:** User-supplied filenames are NEVER used as S3 object keys. Filenames are sanitized and preserved only as metadata or in Content-Disposition headers to prevent path traversal and object overwrite exploits.
4. **Content-Type Verification by Bytes:** Client-provided `Content-Type` headers and file extensions are NEVER trusted. Raw byte magic signatures are inspected before accepting any upload.
5. **Pre-Storage Malware Scanning:** Untrusted uploads are scanned for malicious content (via ClamAV in production, DevStub in dev/test) before committing to permanent storage.

---

## 2. Encryption In-Transit

All data in transit between client applications, API servers, and object storage providers is encrypted using modern TLS:

- **Protocol Version:** TLS 1.2 minimum, TLS 1.3 preferred.
- **Cipher Suites:** Forward-secret AEAD cipher suites only (e.g. `ECDHE-ECDSA-AES256-GCM-SHA384`, `ECDHE-RSA-AES256-GCM-SHA384`).
- **Endpoint Enforcement:**
  - In Production: `S3_USE_SSL=true` is strictly required. Any attempt to use plaintext HTTP over non-loopback endpoints in production causes startup abortion.
  - In Local Development: MinIO runs on the internal Docker network (`http://minio:9000`), with API port mapping bound to loopback `127.0.0.1:9000`.

---

## 3. Encryption At-Rest

All objects stored within Imperium LIMS are encrypted prior to being written to non-volatile disk.

### 3.1 Server-Side Encryption (SSE-S3 / AES-256)

By default, every `put_object` call enforces Server-Side Encryption with 256-bit Advanced Encryption Standard keys:

```python
put_kwargs["ServerSideEncryption"] = "AES256"
```

The storage provider manages the encryption keys, rotating them automatically according to cryptographic best practices.

### 3.2 Enterprise Customer-Managed Keys (SSE-KMS)

For enterprise multi-tenant tiers requiring tenant-isolated cryptographic boundaries (HIPAA / GxP compliance):

- AWS Key Management Service (KMS) Customer Master Keys (CMKs) can be associated per tenant.
- Objects are encrypted with `ServerSideEncryption="aws:kms"` and `SSEKMSKeyId="arn:aws:kms:<region>:<account>:key/<tenant-key-id>"`.
- If a tenant revokes access or offboards, disabling their specific KMS key cryptographically shreds all historical laboratory reports instantly without needing to delete gigabytes of data files.

### 3.3 MinIO Server Encryption (Dev / Self-Hosted)

In self-hosted MinIO clusters, server-side encryption is integrated with HashiCorp Vault, AWS KMS, or Kes (Key Executive Server) using `MINIO_KMS_KES_ENDPOINT` to enforce at-rest encryption identical to AWS S3.

---

## 4. Bucket Configuration & Public Access Prevention

Storage buckets are bootstrapped with maximum security constraints:

### 4.1 S3 Block Public Access

Every bucket is explicitly configured with all four S3 Block Public Access controls enabled:

```json
{
  "BlockPublicAcls": true,
  "IgnorePublicAcls": true,
  "BlockPublicPolicy": true,
  "RestrictPublicBuckets": true
}
```

### 4.2 MinIO Anonymous Access Banned

In development and containerized environments, the initialization script (`infrastructure/docker/minio/create-buckets.sh`) runs:

```sh
mc anonymous set none local/lims-documents
```

This guarantees that unauthenticated `GET /lims-documents/...` requests from browsers or anonymous clients are rejected with HTTP 403 Forbidden.

---

## 5. Upload Policy & Byte Inspection

### 5.1 Maximum File Size Enforcement

- Maximum file size defaults to 25 MB (`S3_MAX_FILE_SIZE_BYTES=26214400`), configurable via environment variables.
- Empty files (0 bytes) are rejected with `StorageInvalidFileTypeError`.
- Oversized payloads are aborted before storage allocation with `StorageFileTooLargeError` (HTTP 413).

### 5.2 Allow-Listed Extensions & MIME Verification

The platform enforces a strict allow-list for diagnostic reports, attachments, instruments, and exports:

| Extension       | Expected MIME Type       | Magic Signature                   |
| :-------------- | :----------------------- | :-------------------------------- |
| `.pdf`          | `application/pdf`        | `b"%PDF-"`                        |
| `.png`          | `image/png`              | `b"\x89PNG\r\n\x1a\n"`            |
| `.jpg`, `.jpeg` | `image/jpeg`             | `b"\xff\xd8\xff"`                 |
| `.csv`, `.txt`  | `text/plain`, `text/csv` | Valid UTF-8, no `\x00` null bytes |
| `.xlsx`         | OpenXML Spreadsheet      | `b"PK\x03\x04"` (ZIP container)   |
| `.docx`         | OpenXML Document         | `b"PK\x03\x04"` (ZIP container)   |

**Dangerous Signature Rejection:** Any file starting with executable headers (`MZ` for PE/Windows executables, `\x7fELF` for Linux binaries, `\xca\xfe\xba\xbe` for Mach-O/Java, `#!` for scripts, `<?php`) is immediately rejected with HTTP 415.

---

## 6. Pre-Signed URL Access Control

Client applications (Next.js web portal and React Native mobile app) never receive raw public S3 URLs:

- **Download URLs:** Short-lived pre-signed `GET` URLs generated via `generate_presigned_download_url(tenant_id, object_key)`.
  - Default TTL: 900 seconds (15 minutes).
  - Maximum TTL: 3600 seconds (1 hour).
  - URL signature includes HMAC-SHA256 authenticated parameters (`X-Amz-Signature`, `X-Amz-Expires`, `X-Amz-Date`).
- **Direct Client Uploads:** Pre-signed `PUT` URLs generated via `generate_presigned_upload_url(tenant_id, category, extension)`.
  - Guarantees that the uploaded object lands only on the server-approved, randomized key for that tenant.

---

## 7. Pluggable Malware Scanning Hook

To protect laboratory personnel from ransomware, weaponized PDFs, or malicious macro-enabled documents:

- **Interface:** `MalwareScannerInterface` defines `scan_bytes(data: bytes, filename: str) -> ScanResult`.
- **ClamAV Integration:** `ClamAVScanner` communicates with the ClamAV daemon over TCP port 3310 using the `zINSTREAM` protocol. Payloads are streamed in 64 KB chunks and scanned against ClamAV daily signatures.
- **Fail-Closed Policy:** In production, if ClamAV daemon connectivity fails, untrusted uploads are rejected with `StorageMalwareDetectedError` (HTTP 422) to prevent uninspected malware ingress.
- **Development Stub:** In development and unit testing, `DevStubScanner` deterministically flags payloads containing the standard EICAR test string (`X5O!P%@AP[4\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*`) while allowing clean payloads without requiring a heavyweight ClamAV background container.
