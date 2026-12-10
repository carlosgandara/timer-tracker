"""Check Brevo access from the deployment without sending an email."""

import ipaddress
import json
import os
import re
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def main():
    key = os.getenv("BREVO_API_KEY")
    sender = os.getenv("EMAIL_FROM")
    if not key or not sender:
        print(f"Brevo probe: API key set={bool(key)}, sender set={bool(sender)}", flush=True)
        return
    request = Request(
        "https://api.brevo.com/v3/smtp/email",
        data=json.dumps({"sender": {"email": sender}}).encode(),
        headers={"api-key": key, "Content-Type": "application/json"},
    )
    try:
        with urlopen(request, timeout=8) as response:
            print(f"Brevo probe: unexpected HTTP {response.status}", flush=True)
    except HTTPError as error:
        try:
            body = json.loads(error.read(8192))
            code = body.get("code", "")
            message = str(body.get("message", "")).lower()
        except (OSError, ValueError, AttributeError):
            code, message = "", ""
        allowed_codes = {"unauthorized", "permission_denied", "missing_parameter", "invalid_parameter"}
        print(f"Brevo probe: HTTP {error.code}, {code if code in allowed_codes else 'other'}", flush=True)
        for value in re.findall(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", message):
            try:
                print(f"Brevo probe: IP in rejection {ipaddress.ip_address(value)}", flush=True)
            except ValueError:
                continue
    except (URLError, TimeoutError) as error:
        print(f"Brevo probe: connection failed ({type(error).__name__})", flush=True)


if __name__ == "__main__":
    main()
