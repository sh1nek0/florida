from collector.adapters.base import Adapter
from collector.schemas import Batch, SourceId


class WakeupMafiaAdapter(Adapter):
    source = SourceId.WAKEUP_MAFIA
    base_url = 'https://wakeupmafia.ru/'

    async def collect(self, client, kind, since, cursor, max_pages):
        await client.get('/')
        return Batch(source=self.source, status='needs_review', coverage='unverified', limitations=['Домен ответил; структура статистики ещё не исследована. Данные не импортированы.'])
