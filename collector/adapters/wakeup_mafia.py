from collector.adapters.base import Adapter
from collector.schemas import Batch, SourceId


class WakeupMafiaAdapter(Adapter):
    source = SourceId.WAKEUP_MAFIA
    base_url = 'http://wakeupmafia.ru/'

    async def collect(self, client, kind, since, cursor, max_pages):
        if kind == 'tournaments':
            from collector.wakeup_results import parse_wakeup
            batch, _ = parse_wakeup(await client.get('/api/events'))
            return batch
        return Batch(source=self.source, status='needs_review', coverage='public_games_available', limitations=['Открытые результаты собираются отдельной возобновляемой очередью игр. Отдельная схема рейтинга пока не проверена.'])
