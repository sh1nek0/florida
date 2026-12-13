import { useEffect, useMemo, useState } from "react";
import { ChevronDown, ExternalLink, Search } from "lucide-react";
import { read } from "./data";
import type { Manifest, SourceGameResult } from "./types";

const names = { mafiauniverse: "MafiaUniverse", media_game: "Media Game", go_mafia: "Go Mafia", wakeup_mafia: "Wake Up Mafia", polemica: "Polemica" };
const roles: Record<string, string> = { citizen: "Мирный", sheriff: "Шериф", mafia: "Мафия", don: "Дон" };
const fmt = (n: number | null | undefined) => n == null ? "—" : new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 3 }).format(n);
const normalize = (text: string) => text.normalize("NFKC").toLocaleLowerCase("ru");

export function ResultList({ results }: { results: SourceGameResult[] }) {
  return <div className="result-list">{results.map(game => <details className="result-card" key={game.id}>
    <summary>
      <span className="result-source">{names[game.source]}</span>
      <span className="result-heading"><strong>{game.tournament_name || "Игра из источника"}</strong><small>{game.played_at_text || game.played_date || "Дата не указана"}{game.round && game.round !== game.number && ` · ${game.round}`}{game.number && ` · ${game.source === "media_game" ? "Игра" : "Тур"} ${game.number}`}{game.table && ` · Стол ${game.table}`}</small></span>
      <span className={`result-outcome ${game.winner || ""}`}>{game.winner && game.outcome_text && !game.outcome_text.startsWith("Победа") ? `Победа: ${game.outcome_text}` : game.outcome_text || "Итоги участников"}</span>
      <ChevronDown size={18} className="result-chevron" />
    </summary>
    <div className="result-content">
      <div className="result-meta"><span>{game.judge ? `Ведущий: ${game.judge}` : "Ведущий не указан"}</span><a className="text-link" href={game.source_url} target="_blank" rel="noopener noreferrer">Открыть источник <ExternalLink size={14} /></a></div>
      <div className="table-scroll"><table className="result-table"><thead><tr><th>{game.source === "media_game" ? "Место по очкам" : "Место"}</th><th>Игрок</th><th>Роль</th><th>Очки</th><th>{game.source === "media_game" ? "Баллы судей" : "Доп"}</th><th>{game.source === "media_game" ? "Дисц. штраф" : "Штраф"}</th><th>Расшифровка источника</th></tr></thead><tbody>
        {game.participants.map((p, index) => <tr key={`${p.seat}:${index}`}><td>{p.seat ?? p.result_rank ?? "—"}</td><td>{p.player_id ? <a href={`#/player/${p.player_id}`}>{p.nickname || "Игрок"}</a> : p.nickname || "Не указан"}</td><td>{p.role_text || (p.role && roles[p.role]) || "—"}</td><td className="mono">{fmt(p.score)}</td><td className="mono">{fmt(p.extra)}</td><td className="mono">{fmt(p.penalty)}</td><td className="result-breakdown">{p.score_breakdown || "—"}</td></tr>)}
      </tbody></table></div>
      <p className="panel-note">Результат сохранён из источника. Для FGR ещё не подтверждены все данные. Ники без ссылки на профиль не объединяются с аккаунтами. Время показано как на сайте, без пересчёта часового пояса.</p>
      {game.period_basis === "event" && <p className="panel-note">Период с 2024 года подтверждён датами турнира. Дата отдельной игры не опубликована.</p>}
      {game.period_basis === "undated" && <p className="panel-note">Период этой записи пока не установлен: источник не опубликовал подтверждённую дату.</p>}
    </div>
  </details>)}</div>;
}

export default function GamesPage({ manifest }: { manifest: Manifest }) {
  const [results, setResults] = useState<SourceGameResult[]>([]);
  const [source, setSource] = useState("all");
  const [query, setQuery] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [attempt, setAttempt] = useState(0);
  const [limit, setLimit] = useState(25);
  const paths = manifest.game_result_shards || [];
  useEffect(() => {
    let active = true;
    setLoading(true); setError("");
    (async () => {
      try {
        // Sequential shards show the first results quickly; filters cover all
        // records once loading completes, without fetching on every keystroke.
        for (const path of paths) {
          const rows = await read<SourceGameResult[]>(path);
          if (!active) return;
          setResults(previous => [...new Map([...previous, ...rows].map(row => [row.id, row])).values()]);
        }
      } catch (e) { if (active) setError(e instanceof Error ? e.message : "Ошибка загрузки результатов"); }
      finally { if (active) setLoading(false); }
    })();
    return () => { active = false; };
  }, [manifest, attempt]);
  useEffect(() => setLimit(25), [query, source]);
  const filtered = useMemo(() => results.filter(game => (source === "all" || game.source === source) && normalize([game.tournament_name, ...game.participants.map(p => p.nickname)].join(" ")).includes(normalize(query))), [results, source, query]);
  return <section className="inner-page">
    <div className="page-heading"><span className="eyebrow">EVERY GAME TELLS A STORY</span><h1>Игра завершена.<br /><em>Цифры остаются.</em></h1><p>Опубликованные итоги игр: составы, роли, очки и победители — всё, что удалось получить на страницах источников.</p></div>
    <div className="profile-metrics result-metrics"><div className="metric-card"><span>Записей результатов</span><strong>{fmt(manifest.summary.game_results ?? 0)}</strong><small>Без объединения игр разных источников</small></div><div className="metric-card"><span>Проверенных игр FGR</span><strong>{fmt(manifest.summary.verified_games)}</strong><small>После проверки полноты и дублей</small></div></div>
    <div className="filter-bar"><label className="search-field"><Search size={18} /><input value={query} onChange={event => setQuery(event.target.value)} placeholder="Турнир или ник участника…" aria-label="Поиск по результатам игр" /></label><div className="select-wrap"><select value={source} onChange={event => setSource(event.target.value)} aria-label="Источник результатов игр"><option value="all">Все платформы</option>{manifest.sources.map(s => <option key={s.id} value={s.id}>{s.name} ({s.game_results ?? 0})</option>)}</select><ChevronDown size={14} /></div></div>
    <div className="table-caption"><span>{fmt(filtered.length)} записей {loading && `· загружаем, фильтр по ${fmt(results.length)} полученным`}</span><small>С 01.01.2024 по сегодня · записи без подтверждённой даты отмечены отдельно</small></div>
    {error && <div className="notice"><div><strong>{error}</strong><button className="button secondary" onClick={() => setAttempt(n => n + 1)}>Повторить загрузку</button></div></div>}
    <ResultList results={filtered.slice(0, limit)} />
    {!filtered.length && <div className="empty"><Search size={26} /><h3>{loading ? "Загружаем результаты…" : "Результаты не найдены"}</h3><p>Измените запрос или выберите другую платформу. Каталог пополняется после сбора источников.</p></div>}
    {filtered.length > limit && <div className="results-more"><button className="button secondary" onClick={() => setLimit(n => n + 25)}>Показать ещё 25</button><span className="muted">Показано {fmt(Math.min(limit, filtered.length))} из {fmt(filtered.length)}</span></div>}
  </section>;
}
