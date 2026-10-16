"""Manage accounts from the command line (there is no sign-up page by design).

  python -m scripts.manage_users list
  python -m scripts.manage_users add  EMAIL ROLE [--name NAME] [--scope PROGRAM]     (asks for the password)
  python -m scripts.manage_users disable EMAIL
  python -m scripts.manage_users enable  EMAIL

Roles: admin, welfare_lead, academic_coordinator (needs --scope, the program they may see), researcher.
Uses the same database as the server (MERIDIAN_DB, default data/meridian.db).
"""
import argparse
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from backend import auth  # noqa: E402


def main(argv=None):
    p = argparse.ArgumentParser(description="Manage Meridian accounts")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    a = sub.add_parser("add")
    a.add_argument("email")
    a.add_argument("role", choices=auth.ROLES)
    a.add_argument("--name")
    a.add_argument("--scope", help="program an academic coordinator may see")
    for c in ("disable", "enable"):
        sub.add_parser(c).add_argument("email")
    args = p.parse_args(argv)
    auth.init()
    if args.cmd == "list":
        for u in auth.list_users():
            flags = [f for f, on in (("DEMO PASSWORD", u["demo_password"]), ("disabled", u["disabled"])) if on]
            print(f"{u['email']:<34} {u['role']:<22} {u['scope'] or '':<28} {' '.join(flags)}")
    elif args.cmd == "add":
        if args.role == "academic_coordinator" and not args.scope:
            p.error("an academic_coordinator needs --scope PROGRAM")
        pw = getpass.getpass("Password (10+ characters): ")
        if pw != getpass.getpass("Repeat: "):
            p.error("the passwords do not match")
        try:
            auth.set_user(args.email, pw, args.role, args.name, args.scope)
        except ValueError as e:
            p.error(str(e))
        print("saved", args.email)
    else:
        if not auth.set_disabled(args.email, args.cmd == "disable"):
            p.error("no such user")
        print(args.cmd + "d", args.email)


if __name__ == "__main__":
    main()
