import re
from urllib.parse import urljoin

from collector.adapters.base import Adapter, SourceError, next_page, number
from collector.schemas import Batch, PlayerAccount, RatingSnapshot, SourceId, SourceStatistics, Tournament


class MediaGameAdapter(Adapter):
    source = SourceId.MEDIA_GAME
    base_url = 'https://mediagame.by/'

    @staticmethod
    def parse_rating(page):
        accounts, ratings = [], []
        for table in page.soup.select('table'):
            headers = [x.get_text(' ', strip=True) for x in table.select('tr:first-child th')]
            if not all(name in headers for name in ['Игрок', 'Рейтинг', 'Игры', 'Победы']):
                continue
            for row in table.select('tbody tr'):
                cells = row.find_all('td', recursive=False)
                link = row.find('a', href=re.compile(r'^(?:https://mediagame\.by)?/player/[^/?#]+/?$'))
                if not link or len(cells) != len(headers):
                    continue
                values = dict(zip(headers, cells))
                def value(name):
                    return number(values[name].get_text(' ', strip=True)) if name in values else None
                def integer(name):
                    result = value(name)
                    return int(result) if result is not None else None
                account = PlayerAccount(source=SourceId.MEDIA_GAME, external_id=link['href'].rstrip('/').rsplit('/', 1)[-1], source_url=urljoin(page.url, link['href']), observed_at=page.observed_at, nickname=link.get_text(' ', strip=True), statistics=SourceStatistics(games=integer('Игры'), wins=integer('Победы'), win_rate=value('Побед, %'), average_extra=value('Ср. доп. балл'), penalties_count=integer('Кол. штрафов'), rank=integer('')))
                accounts.append(account)
                if (rating := value('Рейтинг')) is not None:
                    ratings.append(RatingSnapshot(source=account.source, external_id=f'{account.external_id}:MSL:{page.observed_at.isoformat()}', source_url=page.url, observed_at=page.observed_at, account_key=account.key, system='MSL', value=rating))
        if not accounts:
            raise SourceError('schema_changed', 'MSL table headers or player rows changed')
        return accounts, ratings

    async def collect(self, client, kind, since, cursor, max_pages):
        batch = Batch(source=self.source, limitations=['Данные платформы являются сводкой; протоколы, роли и 12-месячное покрытие не подтверждены.'])
        if kind == 'games':
            batch.status = 'needs_review'
            return batch
        if kind == 'tournaments':
            path = cursor or '/tournaments'
            for _ in range(max_pages):
                page = await client.get(path)
                seen = set()
                for link in page.soup.select('a[href]'):
                    if re.fullmatch(r'(?:https://mediagame\.by)?/tournament/[^/?#]+/?', link['href']) and link['href'] not in seen:
                        seen.add(link['href'])
                        batch.tournaments.append(Tournament(source=self.source, external_id=link['href'].rsplit('/', 1)[-1], source_url=urljoin(page.url, link['href']), observed_at=page.observed_at, name=link.get_text(' ', strip=True)))
                if not seen:
                    raise SourceError('schema_changed', 'Tournament catalogue changed')
                batch.next_url = next_page(page.soup, page.url, '/tournaments')
                if not batch.next_url:
                    break
                path = batch.next_url
        else:
            page = await client.get('/rating')
            batch.accounts, batch.ratings = self.parse_rating(page)
        return batch
