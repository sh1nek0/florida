import re
from datetime import datetime
from urllib.parse import urljoin

from collector.adapters.base import Adapter, PublicClient, SourceError, next_page, number
from collector.schemas import Batch, PlayerAccount, RatingSnapshot, SourceId, SourceStatistics, Tournament


class MafiaUniverseAdapter(Adapter):
    source = SourceId.MAFIAUNIVERSE
    base_url = 'https://mafiauniverse.org/'

    @staticmethod
    def parse_players(page):
        accounts, ratings = [], []
        for link in page.soup.select('a[href]'):
            if not re.fullmatch(r'/Player/\d+', link['href']):
                continue
            row = link.find_parent('tr')
            if row is None:
                continue
            club_icon = row.select_one('.fa-people-group')
            location_icon = row.select_one('.fa-location-pin')
            value_node = row.select_one('.text-center.text-dark.small')
            rank_node = row.select_one('[class*="text_place"], .text-center.text_')
            account = PlayerAccount(source=SourceId.MAFIAUNIVERSE, external_id=link['href'].rsplit('/', 1)[-1], source_url=urljoin(page.url, link['href']), observed_at=page.observed_at, nickname=link.get_text(' ', strip=True), club=club_icon.parent.get_text(' ', strip=True) if club_icon else None, location=location_icon.parent.get_text(' ', strip=True) if location_icon else None, statistics=SourceStatistics(rank=int(rank_node.get_text(strip=True)) if rank_node else None))
            accounts.append(account)
            if value_node and (value := number(value_node.get_text(strip=True))) is not None:
                ratings.append(RatingSnapshot(source=account.source, external_id=f'{account.external_id}:catalog:{page.observed_at.isoformat()}', source_url=page.url, observed_at=page.observed_at, account_key=account.key, system='MafiaUniverse · показатель каталога', value=value))
        if not accounts:
            raise SourceError('schema_changed', 'Observed /Player/<id> rows not found')
        return accounts, ratings

    async def collect(self, client: PublicClient, kind, since, cursor, max_pages):
        batch = Batch(source=self.source, limitations=['Полные игровые протоколы не подключены; история 12 месяцев не подтверждена.'])
        if kind == 'games':
            from collector.game_results import parse_mu
            path = cursor or '/SerieOfTournament/Games/238'
            batch.limitations = ['Публичный срез игр серии; полный охват источника не подтверждён.']
            for _ in range(max_pages):
                page = await client.get(path)
                observed, _ = parse_mu(page)
                batch.accounts.extend(observed.accounts)
                batch.game_results.extend(observed.game_results)
                batch.next_url = next_page(page.soup, page.url, '/SerieOfTournament/Games/')
                if not batch.next_url:
                    break
                path = batch.next_url
            return batch
        path = cursor or ('/' if kind == 'tournaments' else '/Players')
        for _ in range(max_pages):
            page = await client.get(path)
            if kind == 'tournaments':
                seen = set()
                for link in page.soup.select('a[href]'):
                    if re.fullmatch(r'/Tournament/\d+', link['href']) and link['href'] not in seen:
                        name = link.get_text(' ', strip=True)
                        if not name or name == 'Регистрация открыта':
                            continue
                        seen.add(link['href'])
                        card = link.find_parent(class_='tournament-cart')
                        calendar = card.select_one('.fa-calendar') if card else None
                        dates = re.findall(r'\b\d{2}\.\d{2}\.\d{4}\b', calendar.parent.get_text(' ', strip=True)) if calendar else []
                        club = card.select_one('.fa-people-group') if card else None
                        location = card.select_one('.fa-location-pin') if card else None
                        batch.tournaments.append(Tournament(source=self.source, external_id=link['href'].rsplit('/', 1)[-1], source_url=urljoin(page.url, link['href']), observed_at=page.observed_at, name=name, start_date=datetime.strptime(dates[0], '%d.%m.%Y').date() if dates else None, end_date=datetime.strptime(dates[-1], '%d.%m.%Y').date() if dates else None, club=club.parent.get_text(' ', strip=True) if club else None, location=location.parent.get_text(' ', strip=True) if location else None))
                if not batch.tournaments:
                    raise SourceError('schema_changed', 'Observed tournament links not found')
                batch.next_url = next_page(page.soup, page.url, '/Tournament')
            else:
                accounts, ratings = self.parse_players(page)
                batch.accounts.extend(accounts)
                batch.ratings.extend(ratings)
                batch.next_url = next_page(page.soup, page.url, '/Players')
            if not batch.next_url:
                break
            path = batch.next_url
        return batch
