from enum import IntEnum

# IntEnums, because X-Haven sends the index of each value


class Element(IntEnum):
    FIRE = 0
    ICE = 1
    AIR = 2
    EARTH = 3
    LIGHT = 4
    DARK = 5

    def __repr__(self):
        return self.name


class ElementLevel(IntEnum):
    FULL = 0
    HALF = 1
    INERT = 2

    def __repr__(self):
        return self.name
