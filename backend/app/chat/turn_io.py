"""Short database phases separated by model I/O, pinned to a single corpus release."""
from contextlib import ExitStack

from app.repo import corpus


class TurnConnection:
    def __init__(self, connect, stack, version):
        self.connect = connect
        self.stack = stack
        self.version = version
        self.current = None

    def execute(self, query, args=None):
        if self.current is None:
            self.current = self.stack.enter_context(self.connect())
            corpus.scope(self.current, self.version)
        return self.current.execute(query, args)

    def release(self):
        self.stack.close()
        self.current = None


class TurnModels:
    def __init__(self, connection, gateway):
        self.connection = connection
        self.gateway = gateway

    def complete(self, *args):
        self.connection.release()
        return self.gateway.complete(*args)

    def __getattr__(self, name):
        if name != "embed":
            raise AttributeError(name)
        embed = self.gateway.embed

        def call(texts):
            self.connection.release()
            return embed(texts)
        return call


def execute_turn(connect, gateway, scope, text, now, **options):
    from app.chat.pipeline import run_multiturn_turn
    with ExitStack() as stack, corpus.pinned(scope.corpus_version):
        connection = TurnConnection(connect, stack, scope.corpus_version)
        return run_multiturn_turn(connection, TurnModels(connection, gateway), scope, text, now, **options)
