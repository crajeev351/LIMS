"""Platform Administration Command-Line Interface (CLI).

Provides non-HTTP administrative bootstrap and database initialization commands.
"""

import argparse
import asyncio
import sys

from app.modules.super_admin.cli import bootstrap_super_admin


def main() -> None:
    """CLI entrypoint dispatching commands."""
    parser = argparse.ArgumentParser(
        prog="lims-cli",
        description="Imperium LIMS SaaS Administration CLI",
    )
    subparsers = parser.add_subparsers(dest="subcommand", help="Administrative action to run")

    # bootstrap-super-admin
    bootstrap_parser = subparsers.add_parser(
        "bootstrap-super-admin",
        aliases=["seed-super-admin"],
        help="Creates the initial platform super administrator.",
    )
    bootstrap_parser.add_argument(
        "--email",
        type=str,
        default=None,
        help="Super Admin email address (or SUPER_ADMIN_BOOTSTRAP_EMAIL env var)",
    )
    bootstrap_parser.add_argument(
        "--password",
        type=str,
        default=None,
        help="Super Admin password (or SUPER_ADMIN_BOOTSTRAP_PASSWORD env var)",
    )
    bootstrap_parser.add_argument(
        "--name",
        type=str,
        default=None,
        help="Full name of administrator (default: Initial Super Admin)",
    )

    args = parser.parse_args()

    if args.subcommand in ("bootstrap-super-admin", "seed-super-admin"):
        admin = asyncio.run(
            bootstrap_super_admin(
                email=args.email,
                password=args.password,
                full_name=args.name,
            )
        )
        if admin is None:
            sys.exit(1)
        sys.exit(0)
    else:
        parser.print_help()
        sys.exit(1)


if __name__ == "__main__":
    main()
