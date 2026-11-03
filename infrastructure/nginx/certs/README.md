# TLS Certificates Directory

This directory stores TLS certificates used by Nginx in staging and production environments.

- `tls.crt`: Server certificate bundle (PEM format)
- `tls.key`: Private key (RSA 2048+ or ECDSA P-256+)

## In Production

Do not commit real production keys to version control. Replace the fallback self-signed files with real certificates from Let's Encrypt (Certbot) or your enterprise Certificate Authority (CA) mounted as Docker secrets or volume mounts:

```bash
docker run --rm -v /etc/letsencrypt:/etc/letsencrypt ...
```
