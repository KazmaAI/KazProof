"""A fictional greeter built with type hints."""
from typing import Annotated

import typer

app = typer.Typer(name="greet")


@app.command()
def hello(name: str, times: Annotated[int, typer.Option(help="How often.")] = 2, loud: bool = False):
    """Say hello."""


@app.command("bye")
def farewell(name: str = typer.Argument("friend"), wait_seconds: int = typer.Option(5, "--wait", envvar="GREET_WAIT")):
    """Say goodbye."""
