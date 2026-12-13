"""Requested catalogue period; unknown dates never become invented game dates."""
from datetime import date

SINCE = date(2024, 1, 1)


def result_period(result, tournaments, until=None):
    until = until or date.today()
    if result.played_date:
        return 'dated' if SINCE <= result.played_date <= until else 'outside'
    event = tournaments.get((result.source, result.tournament_external_id))
    if event and event.start_date:
        end = event.end_date or event.start_date
        if end < SINCE or event.start_date > until:
            return 'outside'
        if SINCE <= event.start_date and end <= until:
            return 'event'
    return 'undated'


def empty_activity(until=None):
    return {'since': SINCE.isoformat(), 'until': (until or date.today()).isoformat(), 'dated_records': 0, 'event_records': 0, 'undated_records': 0, 'total_records': 0, 'status': 'profile_only', 'coverage': 'partial'}
