from datetime import datetime, timezone

import pytest

from collector.schemas import Game, GameParticipant, PlayerAccount, Role


@pytest.fixture
def account():
    return PlayerAccount(source='go_mafia', external_id='test-1', source_url='https://gomafia.pro/stats/test-1', nickname='Test Player')


@pytest.fixture
def game():
    roles = [Role.CITIZEN] * 6 + [Role.SHERIFF] + [Role.MAFIA] * 2 + [Role.DON]
    return Game(source='mafiauniverse', external_id='test-game', source_url='https://mafiauniverse.org/Tournament/1', tournament_name='Test Cup', tournament_key='mafiauniverse:test', club='Test Club', played_at=datetime(2026, 1, 1, 18, tzinfo=timezone.utc), number='1', table='1', round='final', mode='offline', winner='red', participants=[GameParticipant(account_key=f'mafiauniverse:test-{i}', role=role) for i, role in enumerate(roles)])
