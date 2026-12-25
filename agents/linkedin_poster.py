import mimetypes
import os
from pathlib import Path
from urllib.parse import urlencode

import requests
from dotenv import load_dotenv, set_key

from config import (
    ENV_PATH,
    LINKEDIN_CLIENT_ID,
    LINKEDIN_CLIENT_SECRET,
    LINKEDIN_REDIRECT_URI,
    LINKEDIN_SCOPES,
)

AUTH_URL = "https://www.linkedin.com/oauth/v2/authorization"
TOKEN_URL = "https://www.linkedin.com/oauth/v2/accessToken"
USERINFO_URL = "https://api.linkedin.com/v2/userinfo"
ASSET_URL = "https://api.linkedin.com/v2/assets?action=registerUpload"
POST_URL = "https://api.linkedin.com/v2/ugcPosts"


def get_access_token():
    load_dotenv(ENV_PATH, override=True)
    return os.getenv("LINKEDIN_ACCESS_TOKEN", "").strip()


def build_auth_url(state):
    if not LINKEDIN_CLIENT_ID or not LINKEDIN_CLIENT_SECRET:
        raise RuntimeError("Missing LINKEDIN_CLIENT_ID or LINKEDIN_CLIENT_SECRET in src/.env")

    params = {
        "response_type": "code",
        "client_id": LINKEDIN_CLIENT_ID,
        "redirect_uri": LINKEDIN_REDIRECT_URI,
        "state": state,
        "scope": LINKEDIN_SCOPES,
    }
    return f"{AUTH_URL}?{urlencode(params)}"


def exchange_code_for_token(code):
    if not LINKEDIN_CLIENT_ID or not LINKEDIN_CLIENT_SECRET:
        raise RuntimeError("Missing LINKEDIN_CLIENT_ID or LINKEDIN_CLIENT_SECRET in src/.env")

    response = requests.post(
        TOKEN_URL,
        data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": LINKEDIN_REDIRECT_URI,
            "client_id": LINKEDIN_CLIENT_ID,
            "client_secret": LINKEDIN_CLIENT_SECRET,
        },
        timeout=30,
    )

    if not response.ok:
        raise RuntimeError(f"Token exchange failed: {response.text}")

    access_token = response.json()["access_token"]
    set_key(str(ENV_PATH), "LINKEDIN_ACCESS_TOKEN", access_token)
    os.environ["LINKEDIN_ACCESS_TOKEN"] = access_token
    return access_token


def get_member_urn(access_token):
    response = requests.get(
        USERINFO_URL,
        headers={"Authorization": f"Bearer {access_token}"},
        timeout=30,
    )

    if response.status_code == 401:
        raise RuntimeError("LinkedIn access token expired or invalid. Please reconnect LinkedIn.")

    if not response.ok:
        raise RuntimeError(f"Could not fetch LinkedIn profile: {response.text}")

    member_id = response.json().get("sub")
    if not member_id:
        raise RuntimeError("LinkedIn member ID not found.")

    return f"urn:li:person:{member_id}"


def upload_image(access_token, member_urn, image_path):
    image_path = Path(image_path)
    if not image_path.exists():
        raise FileNotFoundError(f"Image not found: {image_path}")

    mime_type = mimetypes.guess_type(image_path)[0]
    if mime_type not in ("image/png", "image/jpeg", "image/gif"):
        raise ValueError("LinkedIn requires a PNG, JPEG, or GIF image.")

    headers = {
        "Authorization": f"Bearer {access_token}",
        "X-Restli-Protocol-Version": "2.0.0",
        "Content-Type": "application/json",
    }

    registration_payload = {
        "registerUploadRequest": {
            "recipes": ["urn:li:digitalmediaRecipe:feedshare-image"],
            "owner": member_urn,
            "serviceRelationships": [
                {
                    "relationshipType": "OWNER",
                    "identifier": "urn:li:userGeneratedContent",
                }
            ],
        }
    }

    response = requests.post(
        ASSET_URL,
        headers=headers,
        json=registration_payload,
        timeout=30,
    )

    if not response.ok:
        raise RuntimeError(f"Image registration failed: {response.text}")

    value = response.json()["value"]
    upload_url = value["uploadMechanism"][
        "com.linkedin.digitalmedia.uploading.MediaUploadHttpRequest"
    ]["uploadUrl"]
    asset_urn = value["asset"]

    with image_path.open("rb") as image_file:
        upload_response = requests.post(
            upload_url,
            data=image_file,
            headers={
                "Authorization": f"Bearer {access_token}",
                "Content-Type": mime_type,
            },
            timeout=120,
        )

    if not upload_response.ok:
        raise RuntimeError(f"Image upload failed: {upload_response.text}")

    return asset_urn


def publish_to_linkedin(text, image_path="", title="", description=""):
    access_token = get_access_token()
    if not access_token:
        raise RuntimeError("Missing LINKEDIN_ACCESS_TOKEN. Please connect LinkedIn first.")

    member_urn = get_member_urn(access_token)

    has_image = bool(image_path) and Path(image_path).exists()
    share_content = {
        "shareCommentary": {"text": text},
        "shareMediaCategory": "IMAGE" if has_image else "NONE",
    }

    if has_image:
        asset_urn = upload_image(access_token, member_urn, image_path)
        share_content["media"] = [
            {
                "status": "READY",
                "description": {"text": (description or title or "AI news visual")[:200]},
                "media": asset_urn,
                "title": {"text": (title or "AI News Update")[:200]},
            }
        ]

    headers = {
        "Authorization": f"Bearer {access_token}",
        "X-Restli-Protocol-Version": "2.0.0",
        "Content-Type": "application/json",
    }

    payload = {
        "author": member_urn,
        "lifecycleState": "PUBLISHED",
        "specificContent": {
            "com.linkedin.ugc.ShareContent": share_content,
        },
        "visibility": {
            "com.linkedin.ugc.MemberNetworkVisibility": "PUBLIC",
        },
    }

    response = requests.post(
        POST_URL,
        headers=headers,
        json=payload,
        timeout=60,
    )

    if response.status_code == 401:
        raise RuntimeError("LinkedIn access token expired or invalid. Please reconnect LinkedIn.")

    if response.status_code != 201:
        raise RuntimeError(f"LinkedIn publishing failed ({response.status_code}): {response.text}")

    return {
        "post_id": response.headers.get("X-RestLi-Id", ""),
        "with_image": has_image,
    }
