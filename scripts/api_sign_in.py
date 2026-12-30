"""Sign the check_*_persistence.py scripts in to the running app."""

import os


def sign_in(client):
    """Use the account in FAHEMNI_EMAIL and FAHEMNI_PASSWORD, and create it if it is new."""
    email, password = os.getenv("FAHEMNI_EMAIL"), os.getenv("FAHEMNI_PASSWORD")
    if not email or not password:
        raise ValueError("Set FAHEMNI_EMAIL and FAHEMNI_PASSWORD to an account for this check.")
    credentials = {"email": email, "password": password}
    response = client.post("/auth/login", json=credentials)
    if response.status_code == 401:
        response = client.post("/auth/register", json={**credentials, "name": "Persistence check"})
    response.raise_for_status()
