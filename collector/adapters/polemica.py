from collector.adapters.base import Adapter
from collector.schemas import Batch, SourceId


class PolemicaAdapter(Adapter):
    source = SourceId.POLEMICA
    base_url = 'https://polemicagame.com/'

    async def collect(self, client, kind, since, cursor, max_pages):
        # Intentionally makes no network requests. There is no bypass flag.
        return Batch(source=self.source, status='policy_blocked', coverage='not_collected', limitations=['Сбор данных игроков запрещён §2.1.2 соглашения Polemica. Требуется разрешение правообладателя: https://polemicagame.com/doc/tos.pdf'])
