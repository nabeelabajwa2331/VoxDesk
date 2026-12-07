"""Admin commands. There is no public sign-up yet, so the first owner is created here.

    .venv\\Scripts\\python -m app.cli create-owner --business "Maison Studio" --name "Sara Malik" --email sara@example.com
"""

import argparse
import getpass
import sys
from datetime import time

from sqlalchemy import select

from app.core.security import MIN_PASSWORD_LENGTH, hash_password
from app.db import new_session
from app.db.enums import UserRole
from app.models import Business, BusinessHours, BusinessMembership, User
from app.services.business import default_receptionist_config


def create_owner(args: argparse.Namespace) -> int:
    password = args.password or getpass.getpass("Password for the owner: ")
    if len(password) < MIN_PASSWORD_LENGTH:
        print(f"Password must be at least {MIN_PASSWORD_LENGTH} characters.", file=sys.stderr)
        return 1

    with new_session() as db:
        if db.scalars(select(User).where(User.email == args.email)).first():
            print(f"A user with email {args.email} already exists.", file=sys.stderr)
            return 1

        business = Business(name=args.business, time_zone=args.time_zone, currency=args.currency)
        # Mon-Sat 10:00-20:00 to start; the owner can change it in Settings.
        business.hours = [BusinessHours(weekday=d, opens_at=time(10), closes_at=time(20)) for d in range(1, 7)]
        db.add(business)
        db.flush()

        user = User(email=args.email, name=args.name, phone=args.phone, password_hash=hash_password(password))
        db.add_all([user, default_receptionist_config(business)])
        db.flush()
        db.add(BusinessMembership(business_id=business.id, user_id=user.id, role=UserRole.OWNER))
        db.commit()
        print(f"Created business {business.id} and owner {args.email}.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)

    owner = commands.add_parser("create-owner", help="create a business and its owner account")
    owner.add_argument("--business", required=True, help="business name")
    owner.add_argument("--name", required=True, help="owner's full name")
    owner.add_argument("--email", required=True)
    owner.add_argument("--phone")
    owner.add_argument("--password", help="omit to be prompted (keeps it out of shell history)")
    owner.add_argument("--time-zone", default="Asia/Karachi")
    owner.add_argument("--currency", default="PKR")
    owner.set_defaults(func=create_owner)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
