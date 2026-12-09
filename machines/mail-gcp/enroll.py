import os
#!/usr/bin/env python3
"""Enroll credentials for an AWS-to-GCP migration without logging or storing their values."""

import argparse
import base64
import json
import subprocess
import urllib.parse

from configure import google_secret_request


def main(project, profile):
    def gcloud(*args):
        return subprocess.run(["gcloud", *args, "--project", project],
                              stdout=subprocess.PIPE, check=True).stdout

    for name in ("admin", "mailbox", "canary", "resend", "backup", "gcs-hmac"):
        target = f"mail-{name}"
        if gcloud("secrets", "versions", "list", target, "--filter=state=ENABLED",
                  "--limit=1", "--format=value(name)").strip():
            continue
        token = gcloud("auth", "print-access-token").decode().strip()
        if name == "gcs-hmac":
            owner = f"mail-blobs@{project}.iam.gserviceaccount.com"
            url = (f"https://storage.googleapis.com/storage/v1/projects/{project}/hmacKeys?"
                   + urllib.parse.urlencode({"serviceAccountEmail": owner}))
            key = google_secret_request(url, token, post=True)
            access_id = key["metadata"]["accessId"]
            value = json.dumps({"accessId": access_id, "secret": key["secret"]}).encode()
        else:
            value = subprocess.check_output([
                "aws", "--region", "eu-central-1", "--profile", profile, "secretsmanager",
                "get-secret-value", "--secret-id", f"{os.environ.get('MAIL_SECRET_PREFIX', 'homelab')}/stalwart/{name}",
                "--query", "SecretString", "--output", "text"]).strip()
        if not value or value == b"None":
            raise ValueError(f"No credential returned for {name}")
        try:
            url = f"https://secretmanager.googleapis.com/v1/projects/{project}/secrets/{target}:addVersion"
            google_secret_request(url, token, post=True,
                                  payload={"payload": {"data": base64.b64encode(value).decode("ascii")}})
        except subprocess.CalledProcessError:
            if name == "gcs-hmac":
                gcloud("storage", "hmac", "update", access_id, "--deactivate")
            raise
        print("Enrolled", target)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True)
    parser.add_argument("--aws-profile", default="default")
    args = parser.parse_args()
    main(args.project, args.aws_profile)
