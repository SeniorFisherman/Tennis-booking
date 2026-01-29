"""
Matchi.se login module.

Authenticates via the Keycloak OAuth2 Authorization Code flow
and returns a requests.Session with a valid JSESSIONID cookie.
"""

import re
import sys

import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv
import os

BASE_URL = "https://www.matchi.se"
LOGIN_URL = f"{BASE_URL}/login/auth"


def create_session(username: str | None = None, password: str | None = None) -> requests.Session:
    """Authenticate with matchi.se and return a session with valid cookies.

    If username/password are not provided, they are read from the
    MATCHI_USERNAME / MATCHI_PASSWORD environment variables (or .env file).
    """
    load_dotenv()

    username = username or os.getenv("MATCHI_USERNAME")
    password = password or os.getenv("MATCHI_PASSWORD")
    if not username or not password:
        raise ValueError("MATCHI_USERNAME and MATCHI_PASSWORD must be set in .env or passed as arguments")

    session = requests.Session()
    session.headers.update({
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                       "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    })

    # Step 1: GET the login entry point – follows redirects to the Keycloak login page
    resp = session.get(LOGIN_URL, params={"returnUrl": "/profile/home"})
    resp.raise_for_status()

    # Step 2: Extract the loginAction URL from the Keycloak JS context
    # This Keycloak instance uses a custom SPA theme (Keycloakify) that renders
    # the form via JavaScript. The login action URL is embedded in window.kcContext.
    match = re.search(r'"loginAction":\s*"([^"]+)"', resp.text)
    if not match:
        raise RuntimeError("Could not find loginAction URL in the Keycloak page")

    action_url = match.group(1)

    payload = {
        "username": username,
        "password": password,
    }

    # Step 3: POST credentials to the Keycloak form action URL
    resp = session.post(action_url, data=payload)
    resp.raise_for_status()

    # Step 4: Verify we ended up back on matchi.se with a valid session
    if "JSESSIONID" not in session.cookies.get_dict():
        # Check across all cookie domains
        jsessionid = None
        for cookie in session.cookies:
            if cookie.name == "JSESSIONID":
                jsessionid = cookie.value
                break
        if jsessionid is None:
            raise RuntimeError(
                "Login failed: no JSESSIONID cookie received. "
                "Check your credentials."
            )

    # Step 5: Verify the session works by fetching the profile page
    profile_resp = session.get(f"{BASE_URL}/profile/home", allow_redirects=False)
    if profile_resp.status_code == 302:
        raise RuntimeError(
            "Login appeared to succeed but /profile/home redirected — session may be invalid"
        )
    profile_resp.raise_for_status()

    # Extract user's name from the profile page title ("Name - MATCHi")
    profile_soup = BeautifulSoup(profile_resp.text, "html.parser")
    title = profile_soup.title.string if profile_soup.title else ""
    user_name = title.split(" - ")[0].strip() if " - " in title else "(name not found)"

    print(f"Logged in successfully as: {user_name}")
    return session


if __name__ == "__main__":
    try:
        sess = create_session()
        # Print session cookie info
        for cookie in sess.cookies:
            if cookie.name == "JSESSIONID":
                print(f"JSESSIONID: {cookie.value[:12]}...")
                break
        print("Session is ready for further requests.")
    except Exception as e:
        print(f"Login failed: {e}", file=sys.stderr)
        sys.exit(1)
