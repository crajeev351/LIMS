# Secret Rotation Operational Procedures

This document provides standardized, step-by-step procedures for rotating all cryptographic keys, service credentials, and API tokens across the Imperium LIMS platform without service interruption.

---

## 1. Zero-Downtime JWT Key Rotation (`kid`)

Imperium LIMS utilizes JSON Web Tokens (JWT) signed using HMAC-SHA256 with key identifier headers (`kid`). The platform maintains an in-memory Keyring allowing multiple valid keys to coexist simultaneously during rotation windows.

### Rotation Mechanics

- **Active Key (`JWT_ACTIVE_KID`)**: Signs all newly generated access and refresh tokens.
- **Keyring (`JWT_KEYS`)**: Maps each key ID to its corresponding cryptographic secret (`{"k1": "...", "k2": "..."}`).
- **Verification**: The token's JOSE header `kid` determines which key verifies the signature. Older valid tokens continue verifying against the secondary key until they expire.

### Standard Operating Procedure (SOP)

#### Phase 1: Introduce New Key (Dual-Key State)

1. Generate a new high-entropy 256-bit secret (minimum 64 characters hex):
   ```bash
   python -c "import secrets; print(secrets.token_hex(32))"
   ```
2. Update the secret store (AWS Secrets Manager / Vault) to add the new key `k2` alongside existing key `k1`:
   ```json
   {
     "JWT_ACTIVE_KID": "k1",
     "JWT_SECRET_KEY": "<existing_k1_secret>",
     "JWT_KEYS": {
       "k1": "<existing_k1_secret>",
       "k2": "<new_k2_secret>"
     }
   }
   ```
3. Deploy/restart API services with rolling update. At this point, both `k1` and `k2` tokens can be verified.

#### Phase 2: Promote New Key to Active Signer

1. Update `JWT_ACTIVE_KID` to point to `k2`:
   ```json
   {
     "JWT_ACTIVE_KID": "k2",
     "JWT_SECRET_KEY": "<new_k2_secret>",
     "JWT_KEYS": {
       "k1": "<existing_k1_secret>",
       "k2": "<new_k2_secret>"
     }
   }
   ```
2. Deploy/restart API services with rolling update.
3. All new logins and token refreshes are now signed with `k2`. Existing client sessions signed with `k1` continue to authenticate without interruption.

#### Phase 3: Retire Old Key (Decommission)

1. Wait for the maximum token TTL to elapse:
   - Access token TTL: 15 minutes.
   - Refresh token TTL: 7 days.
2. After 7 days + 1 hour buffer, remove `k1` from the keyring:
   ```json
   {
     "JWT_ACTIVE_KID": "k2",
     "JWT_SECRET_KEY": "<new_k2_secret>",
     "JWT_KEYS": {
       "k2": "<new_k2_secret>"
     }
   }
   ```
3. Deploy API services. `k1` is now fully decommissioned.

---

## 2. Versioned HMAC License Pepper Rotation

Lab license keys and tenant activation digests are signed using HMAC-SHA256 with a versioned pepper secret.

### Rotation Mechanics

- License tokens carry a version prefix: `<version>$<hmac_digest>` (e.g. `v1$8f2a...`).
- Verification reads the version prefix from the token and selects the corresponding pepper from `PEPPER_KEYRING`.
- New license keys are minted using `PEPPER_PRIMARY_VERSION`.

### Standard Operating Procedure (SOP)

1. Generate a new high-entropy pepper:
   ```bash
   python -c "import secrets; print(secrets.token_hex(32))"
   ```
2. Add `v2` to `PEPPER_KEYRING` in the secret store, and promote `PEPPER_PRIMARY_VERSION=v2`:
   ```json
   {
     "PEPPER_PRIMARY_VERSION": "v2",
     "LICENSE_KEY_PEPPER": "<new_v2_pepper>",
     "PEPPER_KEYRING": {
       "v1": "<historical_v1_pepper>",
       "v2": "<new_v2_pepper>"
     }
   }
   ```
3. Restart API workers.
4. Existing customer lab licenses signed with `v1` continue to validate successfully.
5. All newly provisioned or renewed licenses are issued with `v2` signatures.

---

## 3. Database Password Rotation (Zero-Downtime Dual-Role)

Imperium LIMS isolates the application role (`lims_app`) from the schema migration role (`lims_migrator`).

### Procedure for `lims_app`

PostgreSQL supports multiple concurrent application roles, enabling zero-downtime rotation without dropping connections.

1. **Create Auxiliary Application Role**:
   ```sql
   CREATE ROLE lims_app_v2 WITH LOGIN PASSWORD '<new_secure_password>';
   GRANT CONNECT ON DATABASE lims_db TO lims_app_v2;
   GRANT USAGE ON SCHEMA public TO lims_app_v2;
   GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO lims_app_v2;
   ALTER DEFAULT PRIVILEGES FOR ROLE lims_migrator IN SCHEMA public
     GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO lims_app_v2;
   ```
2. **Update Secret Store**:
   Update `POSTGRES_APP_USER=lims_app_v2` and `POSTGRES_APP_PASSWORD=<new_secure_password>`.
3. **Rolling Restart**:
   Perform rolling restart of API and Celery worker containers.
4. **Decommission Old Role**:
   After verifying no active connections exist for `lims_app`:
   ```sql
   REVOKE CONNECT ON DATABASE lims_db FROM lims_app;
   DROP ROLE lims_app;
   ```

---

## 4. Redis Authentication Token Rotation

Redis 7 supports Access Control Lists (ACLs), allowing multiple users or temporary dual-password configurations.

1. In Redis ACL, add the new password to the application user:
   ```bash
   ACL SETUSER default on >new_redis_password_token
   ```
2. Update `REDIS_PASSWORD` in the secret manager.
3. Perform rolling restart of API, Celery worker, and Celery beat services.
4. Remove the old password from Redis ACL:
   ```bash
   ACL SETUSER default on <old_redis_password_token
   ```

---

## 5. Object Storage (S3 / MinIO) Key Rotation

AWS IAM and MinIO support multiple access keys per service account.

1. Create a second access key for the IAM user `imperium-lims-storage-app`.
2. Update `S3_ACCESS_KEY_ID` and `S3_SECRET_ACCESS_KEY` in the secret store.
3. Perform a rolling restart of API containers.
4. Verify file uploads and document generation work properly.
5. Deactivate and subsequently delete the older IAM access key in the AWS console / CLI.

---

## 6. External Webhook & 3rd-Party API Secret Rotation

- **WhatsApp System User Access Token**: Rotate via Meta Business Manager; update `WHATSAPP_ACCESS_TOKEN` in secret store; rolling restart.
- **AI Provider API Keys (Gemini/OpenAI)**: Issue new key in developer console; add to secret store; delete revoked key after deployment.
- **Sentry DSN**: Project settings -> Client Keys -> Generate new DSN -> Update `SENTRY_DSN` -> Revoke old DSN.

---

## 7. Emergency Incident Response (Revocation)

If any credential or signing key is suspected of compromise:

1. **Immediate Revocation**: Remove the compromised key immediately from `JWT_KEYS` or `PEPPER_KEYRING`.
2. **Force Session Eviction**: Issue Redis flush for active session tokens (`aioredis.delete("tenant:*:session:*")`) or bump token generation versions.
3. **Rolling Deploy**: Deploy within 5 minutes to immediately invalidate all compromised tokens in-flight.
4. **Audit Trail**: Inspect Postgres and Celery access logs for unauthorized actions associated with the affected token ID or key ID.
