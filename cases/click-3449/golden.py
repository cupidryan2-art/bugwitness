"""Reference script. Must report the bug in the buggy build only. Never shown to the agent."""
import click
from click.testing import CliRunner
from witness import report


@click.command()
def cli():
    click.echo_via_pager("Hello, Click!")


try:
    got = CliRunner().invoke(cli).output
except ValueError as ex:
    got = ex
report(bug_present=isinstance(got, ValueError) and "closed file" in str(got),
       expected="output 'Hello, Click!'", observed=got)
