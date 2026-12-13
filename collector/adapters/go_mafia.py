import re
from datetime import datetime
from urllib.parse import urljoin

from collector.adapters.base import Adapter, SourceError, number
from collector.schemas import Batch, PlayerAccount, RatingSnapshot, SourceId, SourceStatistics, Tournament


class GoMafiaAdapter(Adapter):
    source = SourceId.GO_MAFIA
    base_url = 'https://gomafia.pro/'

    @staticmethod
    def parse_players(page):
        accounts, ratings = [], []
        for table in page.soup.select('table'):
            headers = [node.get_text(' ', strip=True) for node in table.select('thead th')]
            if headers != ['Игрок', '', 'Турниры', 'Баллы', 'ELO']:
                continue
            for rank, row in enumerate(table.select('tbody tr'), 1):
                cells = row.find_all('td', recursive=False)
                link = row.find('a', href=re.compile(r'^/stats/\d+$'))
                if not link or len(cells) != 5:
                    raise SourceError('schema_changed', 'Go Mafia public player row changed')
                club = cells[1].find('span', class_='ws-nowrap')
                account = PlayerAccount(source=SourceId.GO_MAFIA, external_id=link['href'].rsplit('/', 1)[-1], source_url=urljoin(page.url, link['href']), observed_at=page.observed_at, nickname=link.get_text(' ', strip=True), club=club.get_text(' ', strip=True) if club else None, statistics=SourceStatistics(rank=rank, tournaments=int(number(cells[2].get_text(' ', strip=True)))))
                accounts.append(account)
                for system, cell in [('points', cells[3]), ('ELO', cells[4])]:
                    value = number(cell.get_text(' ', strip=True))
                    if value is not None:
                        ratings.append(RatingSnapshot(source=account.source, external_id=f'{account.external_id}:{system}:{page.observed_at.isoformat()}', source_url=page.url, observed_at=page.observed_at, account_key=account.key, system=system, value=value))
        if not accounts:
            raise SourceError('schema_changed', 'Verified public top-10 table not found')
        return accounts, ratings

    async def collect(self, client, kind, since, cursor, max_pages):
        batch = Batch(source=self.source, limitations=['Только публичный топ-10 и анонсы; подробная статистика требует входа. /api/ запрещён robots.txt.'])
        if kind == 'games':
            batch.status = 'auth_required'
            return batch
        page = await client.get('/')
        if kind != 'tournaments':
            batch.accounts, batch.ratings = self.parse_players(page)
        else:
            for row in page.soup.select('table tbody tr'):
                link = row.find('a', href=re.compile(r'^/tournament/\d+$'))
                if not link:
                    continue
                dates = re.findall(r'\b\d{2}\.\d{2}\.\d{4}\b', row.get_text(' ', strip=True))
                title = link.find('b')
                batch.tournaments.append(Tournament(source=self.source, external_id=link['href'].rsplit('/', 1)[-1], source_url=urljoin(page.url, link['href']), observed_at=page.observed_at, name=(title or link).get_text(' ', strip=True), start_date=datetime.strptime(dates[0], '%d.%m.%Y').date() if dates else None, end_date=datetime.strptime(dates[-1], '%d.%m.%Y').date() if dates else None))
        return batch
