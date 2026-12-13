"""Python beside a runner: two things to run."""

from marcel_conn.sdk import Context, Registry


def register(registry: Registry, context: Context) -> None:
    registry.job(lambda: None)
