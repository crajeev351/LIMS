"""Diagnostic script to test SMTP connectivity and authentication using configured settings."""

import smtplib
import sys

from app.core.config import get_settings

settings = get_settings()
HOST = settings.smtp_host
EMAIL = settings.smtp_user
APP_PASSWORD = settings.smtp_password.get_secret_value()

if not EMAIL or not APP_PASSWORD:
    print("[-] SMTP_USER and SMTP_PASSWORD must be configured in .env or environment variables.")
    sys.exit(1)

print(f"Testing SMTP connection to {HOST} for {EMAIL}...")

# Test 1: Port 587 (STARTTLS)
try:
    print("[1/2] Connecting via Port 587 (STARTTLS)...")
    server = smtplib.SMTP(HOST, 587, timeout=10)
    server.ehlo()
    server.starttls()
    server.ehlo()
    server.login(EMAIL, APP_PASSWORD)
    print("  [SUCCESS] Port 587 STARTTLS authenticated successfully!")
    server.quit()
    sys.exit(0)
except Exception as e587:
    print(f"  [-] Port 587 failed: {e587}")

# Test 2: Port 465 (SSL)
try:
    print("[2/2] Connecting via Port 465 (SSL)...")
    server_ssl = smtplib.SMTP_SSL(HOST, 465, timeout=10)
    server_ssl.ehlo()
    server_ssl.login(EMAIL, APP_PASSWORD)
    print("  [SUCCESS] Port 465 SSL authenticated successfully!")
    server_ssl.quit()
    sys.exit(0)
except Exception as e465:
    print(f"  [-] Port 465 failed: {e465}")
    sys.exit(1)
