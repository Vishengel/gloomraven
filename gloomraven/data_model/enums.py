from enum import IntEnum

# Mirrors of X-Haven's enums (lib/Resource/enums.dart), which it sends as the index of each value. Keep the order


class RoundState(IntEnum):
    CHOOSE_INITIATIVE = 0
    PLAY_TURNS = 1


class TurnState(IntEnum):
    NOT_DONE = 0
    CURRENT = 1
    DONE = 2


class MonsterType(IntEnum):
    NORMAL = 0
    ELITE = 1
    BOSS = 2
    SUMMON = 3


class Condition(IntEnum):
    STUN = 0
    IMMOBILIZE = 1
    DISARM = 2
    WOUND = 3
    WOUND2 = 4
    MUDDLE = 5
    POISON = 6
    POISON2 = 7
    POISON3 = 8
    POISON4 = 9
    BANE = 10
    BRITTLE = 11
    CHILL = 12
    INFECT = 13
    IMPAIR = 14
    RUPTURE = 15
    PLAGUE = 16
    STRENGTHEN = 17
    INVISIBLE = 18
    REGENERATE = 19
    WARD = 20
    DODGE = 21
    SAFEGUARD = 22
    SHIELD = 23
    RETALIATE = 24
    # Conditions that stand for one of the characters, sorted by class name, e.g. for an escort's target
    CHARACTER1 = 25
    CHARACTER2 = 26
    CHARACTER3 = 27
    CHARACTER4 = 28


class LootType(IntEnum):
    MATERIEL = 0
    OTHER = 1


class LootBaseValue(IntEnum):
    ONE = 0
    ONE_IF_4_TWO_IF_NOT = 1  # 1 coin with 4 characters, else 2
    ONE_IF_3_OR_4_TWO_IF_NOT = 2  # 1 coin with 3 or 4 characters, else 2
