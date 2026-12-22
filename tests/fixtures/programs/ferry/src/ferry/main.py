"""Timetables of a fictional ferry line."""
import argparse
import os

from .limits import REGIONS, hours
from .settings import read


def parser():
    root = argparse.ArgumentParser(prog="ferry", description="Plan ferry trips")
    root.add_argument("--config", metavar="FILE", help="settings file")
    root.add_argument("-v", "--verbose", action="count", default=0, help="write more details")
    groups = root.add_subparsers(dest="group", required=True)

    trips = groups.add_parser("trips", help="work with trips")
    actions = trips.add_subparsers(dest="action", required=True)
    find = actions.add_parser("find", help="search for trips")
    find.add_argument("--region", choices=REGIONS, default=os.environ.get("FERRY_REGION", "north"), help="region to search")
    find.add_argument("--within", type=hours, default=6, metavar="HOURS", help="hours from now to search")
    find.add_argument("--stop", action="append", default=[], help="harbour on the way")
    find.add_argument("--night", action=argparse.BooleanOptionalAction, default=False, help="include night trips")
    find.set_defaults(call=find_trips)

    book = actions.add_parser("book", help="reserve seats on a trip")
    book.add_argument("trip", help="number of the trip")
    book.add_argument("--seats", type=int, default=1, help="number of seats")
    book.add_argument("--name", required=True, help="passenger who travels")
    price = book.add_mutually_exclusive_group()
    price.add_argument("--discount", type=int, help="discount in percent")
    price.add_argument("--voucher", help="code of a voucher")
    book.set_defaults(call=book_trip)

    cache = groups.add_parser("cache", help="manage stored timetables")
    cache.add_argument("--minutes", type=int, help="minutes to keep a timetable")
    cache.add_argument("--clear", action="store_true", help="delete stored timetables")
    cache.set_defaults(call=keep_cache)
    return root


def find_trips(args):
    return search(args.region, args.within, args.stop, args.night)


def book_trip(args):
    if args.seats > 9:
        raise SystemExit("at most 9 seats in one booking")
    rate = 100 - (args.discount or 0)
    return reserve(args.trip, args.seats, args.name, rate, args.voucher)


def keep_cache(args):
    settings = read(args.config)
    minutes = args.minutes
    if minutes is None:
        minutes = settings["cache_minutes"]
    return store(minutes, args.clear)


def run():
    args = parser().parse_args()
    level = min(args.verbose, 3)
    return args.call(args), level
