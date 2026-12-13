from marcel_conn.sdk import Context, Registry


def register(registry: Registry, context: Context) -> None:
    @registry.tool
    def notes_add(line: str) -> str:
        return f'added: {line}'
