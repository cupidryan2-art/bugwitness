"""Reference script. Must report the bug in the buggy build only. Never shown to the agent."""
import click
from click.testing import CliRunner
from witness import report


@click.command()
def cmd():
    click.confirm(click.style("Hello World!", fg="green"), abort=True)


output = CliRunner().invoke(cmd, input="Y", color=False).output
report(bug_present="\x1b[" in output, expected="Hello World! [y/N]: Y", observed=output)
