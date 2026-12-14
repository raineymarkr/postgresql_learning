"""Write a one-time steward bootstrap file into the private config directory."""

import argparse
from getpass import getpass
import json
from pathlib import Path
import re

from werkzeug.security import generate_password_hash


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("username")
    args = parser.parse_args()
    release = Path(__file__).resolve().parents[1]
    output = args.output.resolve()
    if output.is_relative_to(release) or output.name.lower() == "users.json":
        parser.error("Use a new steward-bootstrap.json file in your private production config directory.")
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{2,39}", args.username):
        parser.error("Use a 3–40 character lowercase username.")
    password = getpass("Initial steward password: ")
    if len(password) < 12 or password != getpass("Repeat the steward password: "):
        parser.error("Passwords must match and be at least 12 characters.")
    with output.open("x", encoding="utf-8") as file:
        json.dump({args.username: {"role": "steward", "password_hash": generate_password_hash(password)}}, file)
    print("Bootstrap file created. Remove it after verifying the first steward login.")


if __name__ == "__main__":
    main()
