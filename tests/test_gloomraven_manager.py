from gloomraven.data_model.element_state import Element, ElementLevel
from gloomraven.gloomhaven_app_clients.game_app_client import TableListener
from gloomraven.gloomraven_manager import GloomravenManager
from gloomraven.table_state import TableState


class FakeGameApp:
    def __init__(self, name: str):
        self.name = name
        self.connected = False
        self.error: str | None = None
        self.listeners: list[TableListener] = []

    @property
    def address(self) -> str:
        return "127.0.0.1:1"

    def add_table_listener(self, listener: TableListener) -> None:
        self.listeners.append(listener)

    def start(self) -> None:
        pass

    def send(self, table_state: TableState) -> None:
        for listener in self.listeners:
            listener(table_state)


class FakeElementListener:
    def __init__(self):
        self.received: list[dict[Element, ElementLevel]] = []

    def on_elements(self, elements: dict[Element, ElementLevel]) -> None:
        self.received.append(elements)


def _table(elements: dict[Element, ElementLevel]) -> TableState:
    return TableState(
        scenario="#1 Black Barrow", campaign="Gloomhaven", round=1, choosing_initiative=False, elements=elements
    )


def test_the_newest_table_state_leads_whichever_app_sent_it():
    secretariat, x_haven = FakeGameApp("Secretariat"), FakeGameApp("X-Haven")
    manager = GloomravenManager([secretariat, x_haven], None)
    listener = FakeElementListener()
    manager.add_element_listener(listener)
    air, fire = _table({Element.AIR: ElementLevel.FULL}), _table({Element.FIRE: ElementLevel.HALF})

    secretariat.send(air)
    x_haven.send(fire)

    assert manager.table_state == fire
    assert listener.received == [air.elements, fire.elements]


def test_connected_to_any_game_app():
    secretariat, x_haven = FakeGameApp("Secretariat"), FakeGameApp("X-Haven")
    manager = GloomravenManager([secretariat, x_haven], None)
    before = manager.connected

    secretariat.connected = True

    assert (before, manager.connected) == (False, True)
