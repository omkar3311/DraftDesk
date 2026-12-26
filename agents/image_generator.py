import base64
from pathlib import Path

import requests

from config import (
    CLOUDFLARE_ACCOUNT_ID,
    CLOUDFLARE_API_TOKEN,
    IMAGE_MODEL,
    IMAGE_STEPS,
)


def generate_image_bytes(prompt: str) -> bytes:
    """Generate an image via Cloudflare Workers AI and return raw PNG bytes."""
    if not CLOUDFLARE_ACCOUNT_ID or not CLOUDFLARE_API_TOKEN:
        raise RuntimeError("Missing ACCOUNT_ID or API_TOKEN in .env")

    url = (
        f"https://api.cloudflare.com/client/v4/accounts/"
        f"{CLOUDFLARE_ACCOUNT_ID}/ai/run/{IMAGE_MODEL}"
    )

    headers = {
        "Authorization": f"Bearer {CLOUDFLARE_API_TOKEN}",
        "Content-Type": "application/json",
    }

    payload = {
        "prompt": prompt,
        "steps": IMAGE_STEPS,
    }

    response = requests.post(
        url,
        headers=headers,
        json=payload,
        timeout=180,
    )

    if not response.ok:
        raise RuntimeError(f"Image generation failed ({response.status_code}): {response.text}")

    result = response.json()
    if not result.get("success"):
        raise RuntimeError(result.get("errors"))

    return base64.b64decode(result["result"]["image"])


def generate_image(prompt, output_path=None):
    """Generate an image and optionally persist it to output_path (or return raw bytes)."""
    image_data = generate_image_bytes(prompt)
    if output_path is None:
        return image_data

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "wb") as file:
        file.write(image_data)

    return output_path
