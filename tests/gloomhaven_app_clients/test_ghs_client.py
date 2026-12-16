import json
from collections.abc import Iterator
from pathlib import Path
from threading import Event, Thread

import pytest
from websockets.sync.server import Server, ServerConnection, serve

from gloomraven.data_model.ghs_game import GhsGame
from gloomraven.gloomhaven_app_clients.ghs_client.ghs_client import GhsClient

GAME = json.loads((Path(__file__).parents[1] / "fixtures" / "ghs" / "game.json").read_text())


def test_game_message_is_passed_on():
    client = GhsClient("127.0.0.1", 4569, "party-people")
    received: list[GhsGame] = []
    client.add_game_listener(received.append)

    client.process_message(json.dumps({"type": "game-update", "payload": GAME, "serverVersion": "1.3.0"}))

    assert [game.party.name for game in received] == ["Party People"]
    assert client.error is None


@pytest.mark.parametrize("message", ['{"type": "permissions", "payload": null}', '{"type": "requestUpdate"}', "pong"])
def test_other_messages_are_ignored(message: str):
    client = GhsClient("127.0.0.1", 4569, "party-people")

    assert client.process_message(message) is None


def test_error_is_kept():
    client = GhsClient("127.0.0.1", 4569, "wrong")

    client.process_message('{"type": "error", "message": "Invalid game code \'wrong\'"}')

    assert client.error == "Secretariat: Invalid game code 'wrong'"


@pytest.fixture
def fake_ghs_server() -> Iterator[tuple[Server, list[dict]]]:
    requests: list[dict] = []

    def handle(connection: ServerConnection) -> None:
        requests.append(json.loads(connection.recv()))
        connection.send(json.dumps({"type": "game", "payload": GAME}))
        connection.send(json.dumps({"type": "permissions", "payload": None}))
        for _ in connection:
            pass

    with serve(handle, "127.0.0.1", 0) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        yield server, requests
        server.shutdown()


def test_follows_a_game_on_the_server(fake_ghs_server: tuple[Server, list[dict]]):
    server, requests = fake_ghs_server
    port = server.socket.getsockname()[1]
    client = GhsClient("127.0.0.1", port, "party-people")
    received = Event()
    client.add_game_listener(lambda _: received.set())

    client.start()

    assert received.wait(timeout=5)
    assert requests == [{"type": "request-game", "code": "party-people"}]
    assert client.connected is True


def test_not_connected_after_an_error():
    client = GhsClient("127.0.0.1", 4569, "wrong")

    client.process_message('{"type": "error", "message": "Invalid game code \'wrong\'"}')

    assert client.connected is False
