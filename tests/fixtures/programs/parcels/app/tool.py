"""A fictional parcel tracker built with decorators."""
import click

DAYS = 7


@click.group()
@click.option("--region", type=click.Choice(["eu", "us"]), default="eu", show_default=True, help="Where parcels are stored.")
def parcels(region):
    """Track parcels."""


@parcels.command("list")
@click.option("--days", "-d", default=DAYS, envvar="PARCELS_DAYS", type=click.IntRange(1, 90), help="Parcels of the last days.")
@click.option("--late/--on-time", default=False, help="Only late parcels.")
@click.argument("customer", required=False)
def list_parcels(days, late, customer):
    """List parcels."""
    show(days, late, customer)


@parcels.command()
@click.argument("number")
@click.option("--note", multiple=True, help="Text for the driver.")
@click.option("--weight", type=float, required=True, help="Weight in kilograms.")
def ship(number, note, weight):
    """Send a parcel."""
    send(number, note, weight)
