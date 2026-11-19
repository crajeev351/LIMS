"""Diagnostic script to test Gmail SMTP connectivity and authentication."""

import smtplib
import sys

EMAIL = "imperiumofficialtest@gmail.com"
APP_PASSWORD = "veayisivqntmqujv"

print(f"Testing SMTP connection to smtp.gmail.com for {EMAIL}...")

# Test 1: Port 587 (STARTTLS)
try:
    print("[1/2] Connecting via Port 587 (STARTTLS)...")
    server = smtplib.SMTP("smtp.gmail.com", 587, timeout=10)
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
    server_ssl = smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=10)
    server_ssl.ehlo()
    server_ssl.login(EMAIL, APP_PASSWORD)
    print("  [SUCCESS] Port 465 SSL authenticated successfully!")
    server_ssl.quit()
    sys.exit(0)
except Exception as e465:
    print(f"  [-] Port 465 failed: {e465}")
    sys.exit(1)
