import { lazy, Suspense, useEffect, useMemo, useState } from "react";
import GamesPage, { ResultList } from "./Games";
import IdentityLinker from "./IdentityLinker";
import { AnimatePresence, motion, MotionConfig } from "framer-motion";
import {
  Activity,
  Check,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  CircleHelp,
  Database,
  ExternalLink,
  Github,
  Layers3,
  Menu,
  Plus,
  Search,
  ShieldCheck,
  SlidersHorizontal,
  Trophy,
  Users,
  X,
} from "lucide-react";
import {
  loadManifest,
  loadProfile,
  loadTournaments,
  playerPages,
} from "./data";
import type {
  Manifest,
  Player,
  Pool,
  Profile,
  Source,
  SourceId,
  Tournament,
} from "./types";

const Chart = lazy(() => import("./Charts"));
const names: Record<SourceId, string> = {
  mafiauniverse: "MafiaUniverse",
  media_game: "Media Game",
  go_mafia: "Go Mafia",
  wakeup_mafia: "Wake Up Mafia",
  polemica: "Polemica",
};
const short: Record<SourceId, string> = {
  mafiauniverse: "MU",
  media_game: "MG",
  go_mafia: "GO",
  wakeup_mafia: "WU",
  polemica: "PO",
};
const statusNames: Record<string, string> = {
  partial: "Частичные данные",
  ok: "Доступен",
  unavailable: "Недоступен",
  policy_blocked: "Сбор ограничен",
  robots_blocked: "Ограничение robots",
  auth_required: "Требуется доступ",
  schema_changed: "Нужна проверка",
  needs_review: "Исследование",
  not_checked: "Ожидает проверки",
};
const roles: Record<string, string> = {
  citizen: "Мирный",
  sheriff: "Шериф",
  mafia: "Мафия",
  don: "Дон",
};
const fmt = (value: number | null | undefined, digits = 0) =>
  value == null
    ? "—"
    : new Intl.NumberFormat("ru-RU", { maximumFractionDigits: digits }).format(
        value,
      );
const date = (value: string | null | undefined) =>
  value
    ? new Date(value).toLocaleDateString("ru-RU", {
        day: "numeric",
        month: "short",
        year: "numeric",
        timeZone: "Europe/Moscow",
      })
    : "Не проверен";
const local = (value: string) =>
  value.normalize("NFKC").toLocaleLowerCase("ru").replace(/\s+/g, " ").trim();
const hashRoute = () => window.location.hash.slice(1) || "/";

function Brand() {
  return (
    <a className="brand" href="#/" aria-label="Florida — главная">
      <svg viewBox="0 0 42 46" aria-hidden="true">
        <path d="M4 3h35l-5 11H17v7h17l-5 11H17v12H4z" fill="currentColor" />
      </svg>
      <span>
        FLORIDA<small>MAFIA ANALYTICS</small>
      </span>
    </a>
  );
}
function SourceMark({ id, small = false }: { id: SourceId; small?: boolean }) {
  return (
    <span
      className={`source-mark ${id} ${small ? "small" : ""}`}
      title={names[id]}
    >
      {short[id]}
    </span>
  );
}
function Avatar({
  player,
  large = false,
}: {
  player: Player;
  large?: boolean;
}) {
  return (
    <span
      className={`avatar ${large ? "large" : ""} tone-${parseInt(player.id.slice(0, 2), 16) % 4}`}
      aria-hidden="true"
    >
      {Array.from(player.nickname).slice(0, 2).join("").toLocaleUpperCase()}
    </span>
  );
}
function SectionTitle({
  eyebrow,
  title,
  action,
}: {
  eyebrow?: string;
  title: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="section-title">
      <div>
        {eyebrow && <span className="eyebrow">{eyebrow}</span>}
        <h2>{title}</h2>
      </div>
      {action}
    </div>
  );
}
function Empty({
  title,
  text,
  icon = <Database size={26} />,
}: {
  title: string;
  text: string;
  icon?: React.ReactNode;
}) {
  return (
    <div className="empty">
      {icon}
      <h3>{title}</h3>
      <p>{text}</p>
    </div>
  );
}
function SourcePills({ sources }: { sources: SourceId[] }) {
  return (
    <div className="source-pills">
      {sources.map((id) => (
        <SourceMark key={id} id={id} small />
      ))}
    </div>
  );
}

function PlayersTable({
  players,
  selected,
  toggle,
  pool,
  limit = 10,
}: {
  players: Player[];
  selected: string[];
  toggle: (id: string) => void;
  pool: Pool;
  limit?: number;
}) {
  if (!players.length)
    return (
      <Empty
        title="Игроки не найдены"
        text="Измените запрос или выберите другую платформу. В каталоге отображаются только полученные публичные данные."
        icon={<Search size={26} />}
      />
    );
  return (
    <div className="table-scroll">
      <table className="players-table">
        <thead>
          <tr>
            <th>Игрок</th>
            <th>Платформа</th>
            <th>Исходный рейтинг</th>
            <th>
              FGR <span>{pool === "offline" ? "офлайн" : "онлайн"}</span>
            </th>
            <th>Игры FGR</th>
            <th>
              <span className="sr-only">Сравнить</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {players.slice(0, limit).map((player) => {
            const ratings = player.ratings.filter((r) => r.system !== "points");
            return (
              <tr key={player.id}>
                <td>
                  <a className="player-name" href={`#/player/${player.id}`}>
                    <Avatar player={player} />
                    <span>
                      <strong>{player.nickname}</strong>
                      <small>
                        {player.clubs.join(" · ") || "Клуб не указан"}
                      </small>
                      {player.activity?.status === "profile_only" && <small>Профиль есть · игры с 2024 пока не найдены</small>}
                      {player.activity?.status === "undated" && <small>Есть результаты без подтверждённой даты</small>}
                    </span>
                  </a>
                </td>
                <td>
                  <SourcePills sources={player.sources} />
                </td>
                <td>
                  <div className="rating-cell">
                    {ratings.slice(0, 2).map((rating) => (
                      <span key={`${rating.source}:${rating.system}`}>
                        <strong>{fmt(rating.value, 2)}</strong>
                        <small>
                          {rating.system.startsWith("MafiaUniverse")
                            ? "MU · каталог"
                            : rating.system}
                        </small>
                      </span>
                    ))}
                    {!ratings.length && "—"}
                  </div>
                </td>
                <td className={player.fgr[pool] ? "lime mono" : "muted"}>
                  {fmt(player.fgr[pool]?.value)}
                  {player.fgr[pool]?.provisional && (
                    <small className="subtle">предварительный</small>
                  )}
                </td>
                <td className="mono">{fmt(player.fgr[pool]?.games)}</td>
                <td>
                  <button
                    className={`icon-button compare-add ${selected.includes(player.id) ? "selected" : ""}`}
                    onClick={() => toggle(player.id)}
                    disabled={
                      !selected.includes(player.id) && selected.length >= 4
                    }
                    aria-label={`${selected.includes(player.id) ? "Убрать из сравнения" : "Добавить к сравнению"}: ${player.nickname}`}
                  >
                    {selected.includes(player.id) ? (
                      <Check size={16} />
                    ) : (
                      <Plus size={16} />
                    )}
                  </button>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function Hero({
  manifest,
  search,
  setSearch,
}: {
  manifest: Manifest;
  search: string;
  setSearch: (s: string) => void;
}) {
  return (
    <section className="hero">
      <div className="hero-copy">
        <span className="eyebrow">
          <span className="tiny-line" /> ИНТЕЛЛЕКТ. ИГРА. ЦИФРЫ.
        </span>
        <h1>
          За каждой игрой —<br />
          <em>больше, чем победа.</em>
        </h1>
        <p>
          Спортивная мафия в цифрах. Игроки, турниры и рейтинги
          <br className="desktop-break" /> пяти платформ — в одной открытой
          системе.
        </p>
        <form
          className="hero-search"
          onSubmit={(event) => {
            event.preventDefault();
            window.location.hash = "/rating";
          }}
        >
          <Search size={20} />
          <input
            aria-label="Найти игрока"
            placeholder="Найти игрока по никнейму…"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
          />
          <button type="submit">Найти игрока</button>
        </form>
        <div className="hero-footnote">
          <ShieldCheck size={14} />
          <span>Открытые данные. Прозрачная методика. Без подписки.</span>
        </div>
      </div>
      <div className="hero-art" aria-label="One player. All games. One rating.">
        <div className="art-grid" />
        <div className="orbit orbit-one" />
        <div className="orbit orbit-two" />
        <div className="orbit orbit-three" />
        <div className="crosshair horizontal" />
        <div className="crosshair vertical" />
        <div className="art-label label-top">THE GAME HAS A BIGGER PICTURE</div>
        <div className="art-wordmark">
          ONE PLAYER.
          <br />
          ALL GAMES.
          <br />
          <span>ONE RATING.</span>
        </div>
        <span className="orbit-token token-one">♠</span>
        <span className="orbit-token token-two">♦</span>
        <span className="orbit-token token-three">♣</span>
        <div className="art-caption">
          <span>FLORIDA INDEX</span>
          <span>{manifest.rating_version} / OPEN MODEL</span>
        </div>
      </div>
    </section>
  );
}

function Stats({ manifest }: { manifest: Manifest }) {
  const items = [
    {
      icon: <Users size={20} />,
      value: fmt(manifest.summary.players),
      label: "Профилей в каталоге",
      note: "Получены из публичных страниц",
    },
    {
      icon: <Layers3 size={20} />,
      value: `${manifest.summary.sources_with_data} / 5`,
      label: "Источников с данными",
      note: "Покрытие указано для каждой платформы",
    },
    {
      icon: <Trophy size={20} />,
      value: fmt(manifest.summary.tournaments),
      label: "Турниров в каталоге",
      note: "Доступные публичные анонсы",
    },
    {
      icon: <Activity size={20} />,
      value: fmt(manifest.summary.game_results ?? 0),
      label: "Результатов игр",
      note: "Составы и очки — в разделе «Игры»",
    },
  ];
  return (
    <section className="stats-strip" aria-label="Состояние каталога">
      {items.map((item) => (
        <div className="stat" key={item.label}>
          <div className="stat-top">
            {item.icon}
            <span>{item.label}</span>
          </div>
          <strong>{item.value}</strong>
          <small>{item.note}</small>
        </div>
      ))}
    </section>
  );
}

function SourceCard({ source }: { source: Source }) {
  return (
    <div className="source-card">
      <div className="source-card-top">
        <SourceMark id={source.id} />
        <span
          className={`status-tag ${["partial", "ok"].includes(source.status) ? "available" : ""}`}
        >
          {statusNames[source.status] || source.status}
        </span>
      </div>
      <h3>{source.name}</h3>
      <p>
        {source.accounts > 0
          ? `${fmt(source.accounts)} аккаунтов · публичный срез`
          : source.limitations[0]}
      </p>
      <div className="source-card-bottom">
        <small>
          {source.data_observed_at
            ? date(source.data_observed_at)
            : "Нет импортированных данных"}
        </small>
        <a
          href={source.url}
          target="_blank"
          rel="noreferrer"
          aria-label={`Открыть ${source.name}`}
        >
          <ExternalLink size={15} />
        </a>
      </div>
    </div>
  );
}

function Home({
  manifest,
  players,
  selected,
  toggle,
  pool,
  search,
  setSearch,
}: {
  manifest: Manifest;
  players: Player[];
  selected: string[];
  toggle: (id: string) => void;
  pool: Pool;
  search: string;
  setSearch: (s: string) => void;
}) {
  return (
    <>
      <Hero manifest={manifest} search={search} setSearch={setSearch} />
      <Stats manifest={manifest} />
      <a className="text-link result-home-link" href="#/games">
        Смотреть результаты игр <ChevronRight size={17} />
      </a>
      <section className="home-main">
        <div className="catalog-block">
          <SectionTitle
            eyebrow="ЛЮДИ, КОТОРЫЕ ДЕЛАЮТ ИГРУ"
            title="Игроки на радаре"
            action={
              <a className="text-link" href="#/rating">
                Весь каталог <ChevronRight size={16} />
              </a>
            }
          />
          <div className="table-caption">
            <span>
              <span className="live-dot" /> Публичные профили
            </span>
            <small>По алфавиту · исходные рейтинги отдельно</small>
          </div>
          <PlayersTable
            players={players}
            selected={selected}
            toggle={toggle}
            pool={pool}
            limit={6}
          />
          <div className="table-note">
            <CircleHelp size={15} />
            <p>
              Рейтинги платформ используют разные шкалы. Общий FGR появится
              после подключения проверенных протоколов.
            </p>
          </div>
        </div>
        <aside className="method-card">
          <div className="method-card-top">
            <span className="eyebrow">FLORIDA GAME RATING</span>
            <span className="version">v{manifest.rating_version}</span>
          </div>
          <div className="fgr-glyph">
            F<span>GR</span>
            <i>✳</i>
          </div>
          <h3>
            Одна игра.
            <br />
            Объективный взгляд.
          </h3>
          <p>
            Командный ELO, сила соперников и история игр. Открытая формула,
            которую можно проверить.
          </p>
          <div className="method-lines">
            <span>
              Стартовое значение <strong>1 500</strong>
            </span>
            <span>
              Предварительный рейтинг <strong>до 30 игр</strong>
            </span>
            <span>
              Онлайн и офлайн <strong>раздельно</strong>
            </span>
          </div>
          <a className="button secondary" href="#/methodology">
            Как считается рейтинг <CircleHelp size={16} />
          </a>
        </aside>
      </section>
      <section className="sources-section">
        <SectionTitle
          eyebrow="ПЯТЬ ПЛАТФОРМ. ОДНА КАРТИНА."
          title="Откуда берутся данные"
          action={
            <a className="text-link" href="#/methodology">
              Статус и методология <ChevronRight size={16} />
            </a>
          }
        />
        <div className="sources-grid">
          {manifest.sources.map((source) => (
            <SourceCard key={source.id} source={source} />
          ))}
        </div>
      </section>
      <div className="statement">
        <span>ONE PLAYER. ALL GAMES. ONE RATING.</span>
        <p>
          Игра становится понятнее,
          <br />
          когда видишь <em>всю картину.</em>
        </p>
        <span className="statement-asterisk">✳</span>
      </div>
    </>
  );
}

function RatingPage({
  manifest,
  players,
  selected,
  toggle,
  pool,
  setPool,
  search,
  setSearch,
}: {
  manifest: Manifest;
  players: Player[];
  selected: string[];
  toggle: (id: string) => void;
  pool: Pool;
  setPool: (p: Pool) => void;
  search: string;
  setSearch: (s: string) => void;
}) {
  const [source, setSource] = useState("all");
  const [tab, setTab] = useState("catalog");
  const [period, setPeriod] = useState("all");
  const [page, setPage] = useState(0);
  const results = useMemo(() => {
    const cutoff =
      period === "30"
        ? Date.now() - 30 * 86400000
        : period === "365"
          ? Date.now() - 365 * 86400000
          : 0;
    return players
      .filter(
        (p) =>
          (source === "all" || p.sources.includes(source as SourceId)) &&
          (tab !== "fgr" ||
            (p.fgr[pool] &&
              new Date(p.fgr[pool]!.played_at).getTime() >= cutoff)),
      )
      .sort((a, b) =>
        tab === "fgr"
          ? (b.fgr[pool]?.value ?? 0) - (a.fgr[pool]?.value ?? 0)
          : a.nickname.localeCompare(b.nickname, "ru"),
      );
  }, [players, source, tab, pool, period]);
  useEffect(() => setPage(0), [source, tab, pool, search, period]);
  return (
    <section className="inner-page">
      <div className="page-heading">
        <span className="eyebrow">THE BIGGER PICTURE</span>
        <h1>
          Каждый игрок.
          <br />
          <em>Вся дистанция.</em>
        </h1>
        <p>
          Единый каталог и отдельные исходные рейтинги. Подтверждённые связи
          между аккаунтами объединяются в одном профиле.
        </p>
      </div>
      <div className="filter-bar">
        <div className="segmented">
          <button
            className={tab === "catalog" ? "active" : ""}
            onClick={() => setTab("catalog")}
          >
            Каталог игроков
          </button>
          <button
            className={tab === "fgr" ? "active" : ""}
            onClick={() => setTab("fgr")}
          >
            Рейтинг FGR
          </button>
        </div>
        <div className="select-wrap">
          <select
            aria-label="Пул рейтинга"
            value={pool}
            onChange={(e) => setPool(e.target.value as Pool)}
          >
            <option value="offline">Офлайн</option>
            <option value="online">Онлайн</option>
          </select>
          <ChevronDown size={14} />
        </div>
      </div>
      <div className="filters">
        <label className="search-field">
          <Search size={18} />
          <input
            aria-label="Поиск в каталоге"
            placeholder="Никнейм, псевдоним или клуб"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
          {search && (
            <button
              className="icon-button"
              onClick={() => setSearch("")}
              aria-label="Очистить поиск"
            >
              <X size={15} />
            </button>
          )}
        </label>
        <div className="select-wrap">
          <SlidersHorizontal size={15} />
          <select
            aria-label="Фильтр по платформе"
            value={source}
            onChange={(e) => setSource(e.target.value)}
          >
            <option value="all">Все платформы</option>
            {manifest.sources.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name}
              </option>
            ))}
          </select>
          <ChevronDown size={14} />
        </div>
        {tab === "fgr" && (
          <div className="select-wrap">
            <select
              aria-label="Период активности FGR"
              value={period}
              onChange={(e) => setPeriod(e.target.value)}
            >
              <option value="all">Вся история</option>
              <option value="365">Активны за 12 месяцев</option>
              <option value="30">Активны за 30 дней</option>
            </select>
            <ChevronDown size={14} />
          </div>
        )}
      </div>
      <div className="catalog-panel">
        <div className="table-caption">
          <span>{fmt(results.length)} профилей</span>
          <small>
            {tab === "fgr"
              ? "По FGR выбранного пула · период фильтрует дату последней игры"
              : "По алфавиту · рейтинги платформ не суммируются"}
          </small>
        </div>
        {tab === "fgr" && !results.length ? (
          <Empty
            title="Рейтинг начинается с проверенных игр"
            text="Для выбранного пула пока нет подходящих протоколов. Смотрите каталог и исходные рейтинги платформ; начальное ELO 1500 не публикуется как результат игрока."
            icon={<ShieldCheck size={28} />}
          />
        ) : (
          <PlayersTable
            players={results.slice(page * 20)}
            selected={selected}
            toggle={toggle}
            pool={pool}
            limit={20}
          />
        )}
        <div className="pagination">
          <span>
            Страница {page + 1} из {Math.max(1, Math.ceil(results.length / 20))}
          </span>
          <div>
            <button
              className="icon-button"
              disabled={page === 0}
              onClick={() => setPage((p) => p - 1)}
              aria-label="Предыдущая страница"
            >
              <ChevronLeft size={18} />
            </button>
            <button
              className="icon-button"
              disabled={(page + 1) * 20 >= results.length}
              onClick={() => setPage((p) => p + 1)}
              aria-label="Следующая страница"
            >
              <ChevronRight size={18} />
            </button>
          </div>
        </div>
      </div>
    </section>
  );
}

function ObservedStatistics({ profile }: { profile: Profile }) {
  if (!profile.result_statistics?.length) return null;
  return (
    <div className="panel game-history">
      <SectionTitle title="По загруженным результатам" action={<button className="text-link" onClick={() => document.getElementById("profile-source-results")?.scrollIntoView({ behavior: "smooth" })}>Смотреть игры <ChevronDown size={16} /></button>} />
      <div className="account-grid">
        {profile.result_statistics.map(stats => (
          <div className="account-card" key={stats.source}>
            <h3>{names[stats.source]}</h3>
            <dl className="account-stats">
              <div><dt>Записей игр</dt><dd>{fmt(stats.records)}</dd></div>
              <div><dt>Победы</dt><dd>{stats.decided_games ? fmt(stats.wins) : "—"}</dd></div>
              <div><dt>Win Rate среза</dt><dd>{stats.win_rate == null ? "—" : `${fmt(stats.win_rate, 1)}%`}</dd></div>
            </dl>
            <p className="panel-note">По {fmt(stats.decided_games)} играм с известными ролью и победителем. Это загруженный срез источника; его период и режим могут быть неполными.</p>
          </div>
        ))}
      </div>
    </div>
  );
}

function PlayerPage({
  id,
  selected,
  toggle,
  pool,
  setPool,
}: {
  id: string;
  selected: string[];
  toggle: (id: string) => void;
  pool: Pool;
  setPool: (p: Pool) => void;
}) {
  const [profile, setProfile] = useState<Profile | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let live = true;
    setProfile(null);
    setError("");
    loadProfile(id)
      .then((p) => {
        if (live) setProfile(p);
      })
      .catch((e) => {
        if (live) setError(e.message);
      });
    return () => {
      live = false;
    };
  }, [id]);
  if (error) return <Empty title="Профиль недоступен" text={error} />;
  if (!profile) return <div className="loading">Загружаем профиль…</div>;
  const fgr = profile.fgr[pool];
  const ratingHistory = profile.rating_history.filter((r) => r.pool === pool);
  return (
    <section className="inner-page">
      <a className="back-link" href="#/rating">
        <ChevronLeft size={16} /> Каталог игроков
      </a>
      <div className="profile-heading">
        <Avatar player={profile} large />
        <div>
          <span className="eyebrow">FLORIDA PLAYER PROFILE</span>
          <h1>{profile.nickname}</h1>
          <p>{profile.clubs.join(" · ") || "Клуб не указан"}</p>
          <small className="muted">Florida ID · {profile.id}</small>
        </div>
        <button
          className={`button ${selected.includes(id) ? "secondary" : ""}`}
          disabled={!selected.includes(id) && selected.length >= 4}
          onClick={() => toggle(id)}
        >
          {selected.includes(id) ? <Check size={17} /> : <Plus size={17} />}{" "}
          {selected.includes(id) ? "В сравнении" : "Сравнить игрока"}
        </button>
      </div>
      {profile.aliases.length > 1 && (
        <p className="muted">Псевдонимы: {profile.aliases.join(" · ")}</p>
      )}
      <IdentityLinker key={profile.id} profile={profile} />
      <div className="profile-source-links" aria-label="Профили игрока на платформах">{profile.accounts.map(account => <a className="text-link" key={`${account.source}:${account.external_id}`} href={account.source_url} target="_blank" rel="noopener noreferrer"><SourceMark id={account.source} small /> {account.nickname} <ExternalLink size={13} /></a>)}</div>
      {!!profile.pending_profiles?.length && <div className="profile-pending-links">{profile.pending_profiles.map(link => <a key={link.source_url} href={link.source_url} target="_blank" rel="noopener noreferrer" className="text-link">{names[link.source]} · {link.nickname || "Профиль"} <ExternalLink size={13} /><small>Ссылка добавлена вручную · игры ещё не загружены</small></a>)}</div>}
      {profile.activity && <p className="profile-activity panel-note">{profile.activity.status === "profile_only" ? "Профиль существует. С 1 января 2024 года по сегодня игры не найдены в загруженных данных." : profile.activity.status === "undated" ? `Найдено ${profile.activity.undated_records} записей без подтверждённой даты игры или турнира. Принадлежность к периоду с 2024 года ещё не установлена.` : `С 1 января 2024 года: ${profile.activity.dated_records + profile.activity.event_records} записей игр по датам игр или турниров.${profile.activity.undated_records ? ` Ещё ${profile.activity.undated_records} без подтверждённой даты.` : ""}`} Полнота истории пока не подтверждена.</p>}
      <ObservedStatistics profile={profile} />
      <div className="filter-bar">
        <h2>Проверенная статистика</h2>
        <div className="segmented">
          {(["offline", "online"] as Pool[]).map((p) => (
            <button
              key={p}
              className={pool === p ? "active" : ""}
              onClick={() => setPool(p)}
            >
              {p === "offline" ? "Офлайн" : "Онлайн"}
            </button>
          ))}
        </div>
      </div>
      <div className="profile-metrics">
        {[
          {
            label: "Florida Game Rating",
            value: fmt(fgr?.value),
            note: fgr?.provisional
              ? "Предварительный рейтинг"
              : fgr
                ? "v" + fgr.version
                : "Нет проверенных протоколов",
          },
          {
            label: "Игры в пуле FGR",
            value: fmt(fgr?.games),
            note: "После дедупликации",
          },
          {
            label: "Общий Win Rate",
            value:
              profile.statistics.win_rate == null
                ? "—"
                : fmt(profile.statistics.win_rate, 1) + "%",
            note: "По проверенным играм обоих режимов",
          },
          {
            label: "Связанные аккаунты",
            value: fmt(profile.accounts.length),
            note: "Ссылки на первоисточники ниже",
          },
        ].map((item) => (
          <div key={item.label} className="metric-card">
            <span>{item.label}</span>
            <strong>{item.value}</strong>
            <small>{item.note}</small>
          </div>
        ))}
      </div>
      <div className="profile-grid">
        <div className="panel">
          <SectionTitle title="Динамика FGR" />
          {ratingHistory.length ? (
            <Suspense fallback={<div className="loading">График…</div>}>
              <Chart
                label="Динамика Florida Game Rating"
                option={{
                  tooltip: { trigger: "axis" },
                  grid: { left: 55, right: 20, bottom: 40, top: 20 },
                  xAxis: {
                    type: "category",
                    data: ratingHistory.map((r) => date(r.played_at)),
                  },
                  yAxis: {
                    type: "value",
                    scale: true,
                    splitLine: { lineStyle: { color: "#2b3028" } },
                  },
                  series: [
                    {
                      type: "line",
                      data: ratingHistory.map((r) => r.value),
                      smooth: true,
                      symbolSize: 5,
                      areaStyle: { opacity: 0.06 },
                    },
                  ],
                }}
              />
            </Suspense>
          ) : (
            <Empty
              title="История пока недоступна"
              text="Исходный рейтинг платформы не заменяет историю FGR. График появится после импорта полных протоколов."
            />
          )}
        </div>
        <div className="panel">
          <SectionTitle title="Статистика по ролям" />
          {Object.entries(profile.statistics.roles).map(([role, stats]) => (
            <div className="role-row" key={role}>
              <span>
                <i className={`role-icon ${role}`}>
                  {role === "citizen"
                    ? "♣"
                    : role === "sheriff"
                      ? "✳"
                      : role === "mafia"
                        ? "♠"
                        : "♦"}
                </i>
                {roles[role]}
              </span>
              <strong>
                {fmt(stats.win_rate, 1)}
                {stats.win_rate != null && "%"}
              </strong>
              <small>{fmt(stats.games)} игр</small>
            </div>
          ))}
          <p className="panel-note">
            Ролевые показатели вычисляются только по полным проверенным
            протоколам.
          </p>
        </div>
      </div>
      <SectionTitle
        eyebrow="ДАННЫЕ В ОРИГИНАЛЬНОЙ ШКАЛЕ"
        title="Аккаунты и исходные рейтинги"
      />
      <div className="account-grid">
        {profile.accounts.map((account) => (
          <div
            className="panel account-card"
            key={`${account.source}:${account.external_id}`}
          >
            <div className="account-heading">
              <SourceMark id={account.source} />
              <div>
                <h3>{names[account.source]}</h3>
                <small>{account.nickname}</small>
              </div>
              <a
                className="icon-button"
                href={account.source_url}
                target="_blank"
                rel="noreferrer"
                aria-label={`Оригинальный профиль ${names[account.source]}`}
              >
                <ExternalLink size={17} />
              </a>
            </div>
            <div className="original-ratings">
              {profile.ratings
                .filter((r) => r.source === account.source)
                .map((r) => (
                  <div key={r.system}>
                    <span>{r.system}</span>
                    <strong>{fmt(r.value, 2)}</strong>
                    <a href={r.source_url} target="_blank" rel="noreferrer">
                      Первоисточник <ExternalLink size={12} />
                    </a>
                  </div>
                ))}
            </div>
            <dl className="account-stats">
              <div>
                <dt>Игры платформы</dt>
                <dd>{fmt(account.statistics.games)}</dd>
              </div>
              <div>
                <dt>Победы</dt>
                <dd>{fmt(account.statistics.wins)}</dd>
              </div>
              <div>
                <dt>Win Rate</dt>
                <dd>
                  {fmt(account.statistics.win_rate, 2)}
                  {account.statistics.win_rate != null && "%"}
                </dd>
              </div>
              <div>
                <dt>Средний доп. балл</dt>
                <dd>{fmt(account.statistics.average_extra, 3)}</dd>
              </div>
              <div>
                <dt>Турниры</dt>
                <dd>{fmt(account.statistics.tournaments)}</dd>
              </div>
              <div>
                <dt>Число штрафов</dt>
                <dd>{fmt(account.statistics.penalties_count)}</dd>
              </div>
            </dl>
            <small className="muted">
              Наблюдение: {date(account.observed_at)} · Период и режим: не
              подтверждены
            </small>
          </div>
        ))}
      </div>
      <div className="panel game-history">
        <SectionTitle title="Игры для FGR" />
        {!profile.games.length ? (
          <Empty
            title="Нет игр с полными данными для FGR"
            text="Опубликованные итоги доступны в разделе «Игры». В профиль они попадают при наличии подтверждённой ссылки на аккаунт участника."
            icon={<Trophy size={25} />}
          />
        ) : (
          <div className="game-list">
            {profile.games.map((game) => (
              <div className="game-row" key={game.id}>
                <span>{date(game.played_at)}</span>
                <strong>{game.tournament}</strong>
                <span>{roles[game.role]}</span>
                <span>
                  {game.conflicts.length
                    ? "Расхождение"
                    : game.won
                      ? "Победа"
                      : "Поражение"}
                </span>
                {game.sources.map((s) => (
                  <a
                    key={s.source}
                    href={s.url}
                    target="_blank"
                    rel="noreferrer"
                  >
                    {names[s.source]} <ExternalLink size={12} />
                  </a>
                ))}
              </div>
            ))}
          </div>
        )}
      </div>
      {!!profile.game_results?.length && <div className="game-history" id="profile-source-results"><SectionTitle title="Результаты из источников" /><p className="panel-note">Показаны строки этого игрока. Полные составы доступны в <a className="text-link" href="#/games">каталоге игр</a>.</p><ResultList results={profile.game_results} /></div>}
    </section>
  );
}

function ComparePage({
  players,
  selected,
  toggle,
  pool,
}: {
  players: Player[];
  selected: string[];
  toggle: (id: string) => void;
  pool: Pool;
}) {
  const [query, setQuery] = useState("");
  const chosen = selected
    .map((id) => players.find((p) => p.id === id))
    .filter((p): p is Player => !!p);
  const comparable =
    chosen.length >= 2 &&
    chosen.every((p) =>
      Object.values(p.statistics.roles).every((r) => r.win_rate != null),
    );
  return (
    <section className="inner-page">
      <div className="page-heading">
        <span className="eyebrow">SIDE BY SIDE</span>
        <h1>
          Разные игроки.
          <br />
          <em>Единый взгляд.</em>
        </h1>
        <p>
          Сравните до четырёх игроков. Исходные рейтинги сравниваются только
          внутри одной платформы и системы.
        </p>
      </div>
      <label className="search-field compare-search">
        <Search size={18} />
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Добавить игрока по никнейму…"
          aria-label="Поиск игрока для сравнения"
        />
      </label>
      {query && (
        <div className="search-results">
          {players
            .filter(
              (p) =>
                local(p.nickname).includes(local(query)) &&
                !selected.includes(p.id),
            )
            .slice(0, 6)
            .map((p) => (
              <button
                key={p.id}
                disabled={selected.length >= 4}
                onClick={() => {
                  toggle(p.id);
                  setQuery("");
                }}
              >
                <Avatar player={p} />
                <strong>{p.nickname}</strong>
                <Plus size={16} />
              </button>
            ))}
        </div>
      )}
      <div className="comparison-cards">
        {chosen.map((p) => (
          <div className="panel comparison-card" key={p.id}>
            <button
              className="icon-button remove-player"
              onClick={() => toggle(p.id)}
              aria-label={`Убрать ${p.nickname}`}
            >
              <X size={17} />
            </button>
            <Avatar player={p} large />
            <a href={`#/player/${p.id}`}>
              <h2>{p.nickname}</h2>
            </a>
            <SourcePills sources={p.sources} />
            <div className="comparison-metric">
              <span>FGR · {pool === "offline" ? "офлайн" : "онлайн"}</span>
              <strong>{fmt(p.fgr[pool]?.value)}</strong>
            </div>
            <div className="comparison-metric">
              <span>Игры FGR</span>
              <strong>{fmt(p.fgr[pool]?.games)}</strong>
            </div>
            <div className="comparison-metric">
              <span>Win Rate · все режимы</span>
              <strong>
                {fmt(p.statistics.win_rate, 1)}
                {p.statistics.win_rate != null && "%"}
              </strong>
            </div>
            <div className="compare-original">
              {p.ratings
                .filter((r) => r.system !== "points")
                .map((r) => (
                  <span key={`${r.source}:${r.system}`}>
                    <small>
                      {names[r.source]} ·{" "}
                      {r.system.startsWith("MafiaUniverse")
                        ? "каталог"
                        : r.system}
                    </small>
                    <strong>{fmt(r.value, 2)}</strong>
                  </span>
                ))}
            </div>
          </div>
        ))}
        {chosen.length < 4 && (
          <div className="add-player-card">
            <Plus size={28} />
            <h3>{chosen.length ? "Ещё один взгляд" : "Кого сравним?"}</h3>
            <p>Найдите игрока в строке выше или добавьте его из каталога.</p>
            <small>{chosen.length} / 4 игроков</small>
          </div>
        )}
      </div>
      <div className="panel">
        <SectionTitle title="Ролевой профиль" />
        {comparable ? (
          <Suspense fallback={<div className="loading">График…</div>}>
            <Chart
              label="Сравнение Win Rate четырёх ролей"
              option={{
                tooltip: {},
                legend: { bottom: 0, textStyle: { color: "#b7bcb3" } },
                radar: {
                  indicator: Object.values(roles).map((name) => ({
                    name,
                    max: 100,
                  })),
                  splitArea: { show: false },
                  axisLine: { lineStyle: { color: "#353d30" } },
                  splitLine: { lineStyle: { color: "#353d30" } },
                },
                series: [
                  {
                    type: "radar",
                    data: chosen.map((p) => ({
                      name: p.nickname,
                      value: Object.keys(roles).map(
                        (r) => p.statistics.roles[r].win_rate,
                      ),
                    })),
                  },
                ],
              }}
            />
          </Suspense>
        ) : (
          <Empty
            title="Для сравнения нужны игровые протоколы"
            text="Радар появится, когда у двух выбранных игроков будет проверенная статистика всех четырёх ролей. Пропущенные показатели не заменяются нулями."
            icon={<Activity size={26} />}
          />
        )}
      </div>
    </section>
  );
}

function TournamentsPage({ manifest }: { manifest: Manifest }) {
  const [items, setItems] = useState<Tournament[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [error, setError] = useState("");
  const [source, setSource] = useState("all");
  const [query, setQuery] = useState("");
  useEffect(() => {
    let live = true;
    loadTournaments(manifest)
      .then((data) => {
        if (live) {
          setItems(data);
          setLoaded(true);
        }
      })
      .catch((e) => {
        if (live) setError(e.message);
      });
    return () => {
      live = false;
    };
  }, [manifest]);
  const filtered = items.filter(
    (t) =>
      (source === "all" || t.sources.some((s) => s.source === source)) &&
      local(t.name).includes(local(query)),
  );
  return (
    <section className="inner-page">
      <div className="page-heading">
        <span className="eyebrow">WHERE THE GAME HAPPENS</span>
        <h1>
          Большая игра.
          <br />
          <em>Каждый турнир.</em>
        </h1>
        <p>
          Публичные турниры пяти платформ. Результаты, состав и призовые места
          доступны по ссылкам на первоисточники.
        </p>
      </div>
      <div className="filters">
        <label className="search-field">
          <Search size={18} />
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Название турнира"
            aria-label="Поиск турнира"
          />
        </label>
        <div className="select-wrap">
          <select
            value={source}
            onChange={(e) => setSource(e.target.value)}
            aria-label="Платформа турнира"
          >
            <option value="all">Все платформы</option>
            {manifest.sources.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name}
              </option>
            ))}
          </select>
          <ChevronDown size={14} />
        </div>
      </div>
      {error ? (
        <Empty title="Данные недоступны" text={error} />
      ) : !loaded ? (
        <div className="loading">Загружаем турниры…</div>
      ) : filtered.length ? (
        <div className="tournament-grid">
          {filtered.map((t, i) => (
            <a
              className="tournament-card"
              href={t.source_url}
              key={t.id}
              target="_blank"
              rel="noreferrer"
            >
              <div className={`tournament-art art-${i % 3}`}>
                <Trophy size={54} strokeWidth={1} />
                <span>{short[t.source]}</span>
              </div>
              <div className="tournament-body">
                <div className="tournament-meta">
                  <span>{names[t.source]}</span>
                  <ExternalLink size={14} />
                </div>
                <h2>{t.name}</h2>
                <p>
                  {t.start_date
                    ? date(t.start_date) +
                      (t.end_date && t.end_date !== t.start_date
                        ? " — " + date(t.end_date)
                        : "")
                    : "Даты не подтверждены"}
                </p>
                <small>
                  {t.scoring_system || "Результаты и регламент — у источника"}
                </small>
              </div>
            </a>
          ))}
        </div>
      ) : (
        <Empty
          title="Турниры не найдены"
          text="Каталог пополняется только после успешного сбора публичных страниц."
          icon={<Trophy size={26} />}
        />
      )}
    </section>
  );
}

function MethodologyPage({ manifest }: { manifest: Manifest }) {
  return (
    <section className="inner-page">
      <div className="page-heading">
        <span className="eyebrow">TRUST THE PROCESS. CHECK THE DATA.</span>
        <h1>
          Открытые данные.
          <br />
          <em>Проверяемый рейтинг.</em>
        </h1>
        <p>
          У каждого показателя есть происхождение. У каждого ограничения —
          объяснение. Методика FGR версионируется и доступна для проверки.
        </p>
      </div>
      <div className="notice">
        <ShieldCheck size={22} />
        <div>
          <strong>Текущая стадия: публичные результаты, сводки и каталоги</strong>
          <p>
            Итоги игр сохраняются и доступны даже с неполными данными. Полнота
            последних 12 месяцев не подтверждена; FGR требует подтверждённых
            аккаунтов, режима и остальных обязательных полей.
          </p>
        </div>
      </div>
      <div className="methodology-grid">
        <article className="panel prose">
          <span className="eyebrow">
            FGR v{manifest.rating_version} · ЭКСПЕРИМЕНТАЛЬНЫЙ
          </span>
          <h2>Как считается Florida Game Rating</h2>
          <p>
            Адаптированный командный ELO начинается с 1500. Он учитывает победу
            команды и среднюю силу соперников до игры. Роли определяют команду;
            произвольных премий за роль нет.
          </p>
          <div className="formula">
            E = 1 / (1 + 10
            <sup>
              (R<sub>opponent</sub> − R<sub>team</sub>) / 400
            </sup>
            )<br />
            ΔR = K × (S − E) × 5 / n + bonus
          </div>
          <p>
            K равен 32 до 30 игр и 24 после. Нормализованный дополнительный балл
            влияет максимум на ±2 пункта, только если шкала известна. Показатель
            помечается предварительным до 30 игр.
          </p>
          <h3>Какие игры допускаются</h3>
          <p>
            Десять уникальных участников: 6 мирных, шериф, 2 мафии и дон.
            Известны роли, победитель, дата, турнир, клуб и номер игры.
            Конфликты источников исключают игру из расчёта до проверки.
          </p>
          <h3>Онлайн и офлайн</h3>
          <p>
            Раздельные пулы рейтинга. Объединение режимов требует проверки
            сопоставимости на исторических данных. Рейтинг версии 0.1.0 пока не
            откалиброван.
          </p>
          <h3>Одно событие — один результат</h3>
          <p>
            Дубли ищутся по турниру, дате, клубу, составу, ролям и номеру игры.
            Все исходные ссылки сохраняются. Совпадение никнейма само по себе не
            объединяет игроков.
          </p>
        </article>
        <aside className="panel prose">
          <span className="eyebrow">НАШИ ПРИНЦИПЫ</span>
          <h2>Без лишних допущений</h2>
          <div className="principle">
            <Check size={18} />
            <div>
              <strong>Отсутствие — это «нет данных»</strong>
              <p>
                Пропуски не заменяются нулями. Сводные показатели не
                превращаются в игровые протоколы.
              </p>
            </div>
          </div>
          <div className="principle">
            <Check size={18} />
            <div>
              <strong>Исходные шкалы сохраняются</strong>
              <p>
                MSL, ELO и другие показатели отображаются отдельно. Они не
                суммируются.
              </p>
            </div>
          </div>
          <div className="principle">
            <Check size={18} />
            <div>
              <strong>Публичный доступ и правила</strong>
              <p>
                Сбор учитывает robots.txt, авторизацию и соглашения. Ограничения
                не обходятся.
              </p>
            </div>
          </div>
          <h3>Исправление и исключение</h3>
          <p>
            Ошибочные связи можно разделить через правила сопоставления.
            Запросить коррекцию или исключение профиля можно у сопровождающего
            проекта.
          </p>
          {manifest.repository_url ? (
            <a
              className="button secondary"
              href={manifest.repository_url}
              target="_blank"
              rel="noreferrer"
            >
              <Github size={17} /> Репозиторий проекта
            </a>
          ) : (
            <p className="panel-note">
              Публичный репозиторий ещё не подключён. Не публикуем фиктивную
              ссылку.
            </p>
          )}
        </aside>
      </div>
      <SectionTitle
        eyebrow="КАЧЕСТВО НАЧИНАЕТСЯ С ИСТОЧНИКА"
        title="Статус пяти платформ"
      />
      <div className="source-details">
        {manifest.sources.map((source) => (
          <div className="panel source-detail" key={source.id}>
            <div className="source-detail-title">
              <SourceMark id={source.id} />
              <div>
                <h3>{source.name}</h3>
                <a href={source.url} target="_blank" rel="noreferrer">
                  Оригинальный сайт <ExternalLink size={12} />
                </a>
              </div>
              <span
                className={`status-tag ${source.accounts ? "available" : ""}`}
              >
                {statusNames[source.status] || source.status}
              </span>
            </div>
            <div className="source-detail-meta">
              <span>
                Проверка: <strong>{date(source.checked_at)}</strong>
              </span>
              <span>
                Аккаунты: <strong>{fmt(source.accounts)}</strong>
              </span>
              <span>
                Покрытие:{" "}
                <strong>
                  {source.accounts ? "Публичный срез" : "Нет данных"}
                </strong>
              </span>
            </div>
            {source.limitations.map((text, i) => (
              <p key={i}>{text}</p>
            ))}
          </div>
        ))}
      </div>
    </section>
  );
}

export default function App() {
  const [route, setRoute] = useState(hashRoute);
  const [manifest, setManifest] = useState<Manifest | null>(null);
  const [players, setPlayers] = useState<Player[]>([]);
  const [error, setError] = useState("");
  const [search, setSearch] = useState("");
  const [pool, setPool] = useState<Pool>("offline");
  const [selected, setSelected] = useState<string[]>([]);
  const [menu, setMenu] = useState(false);
  useEffect(() => {
    const change = () => {
      setRoute(hashRoute());
      setMenu(false);
      window.scrollTo({ top: 0, behavior: "instant" });
    };
    window.addEventListener("hashchange", change);
    return () => window.removeEventListener("hashchange", change);
  }, []);
  useEffect(() => {
    let live = true;
    (async () => {
      try {
        const data = await loadManifest();
        if (!live) return;
        if (![1, 2].includes(data.schema_version))
          throw new Error("Версия данных не поддерживается.");
        setManifest(data);
        for await (const page of playerPages(data)) {
          if (!live) return;
          setPlayers((previous) => {
            const index = new Map(previous.map((p) => [p.id, p]));
            page.forEach((p) => index.set(p.id, p));
            return [...index.values()];
          });
        }
      } catch (e) {
        if (live) setError(e instanceof Error ? e.message : "Ошибка загрузки");
      }
    })();
    return () => {
      live = false;
    };
  }, []);
  const filtered = useMemo(
    () =>
      players
        .filter((p) =>
          local([p.nickname, ...p.aliases, ...p.clubs].join(" ")).includes(
            local(search),
          ),
        )
        .sort((a, b) => a.nickname.localeCompare(b.nickname, "ru")),
    [players, search],
  );
  const toggle = (id: string) =>
    setSelected((value) =>
      value.includes(id)
        ? value.filter((v) => v !== id)
        : value.length < 4
          ? [...value, id]
          : value,
    );
  const links = [
    { path: "/rating", label: "Игроки и рейтинг" },
    { path: "/compare", label: "Сравнение" },
    { path: "/tournaments", label: "Турниры" },
    { path: "/games", label: "Игры" },
    { path: "/methodology", label: "Методология" },
  ];
  let content;
  if (error)
    content = (
      <div className="inner-page">
        <Empty title="Не удалось загрузить каталог" text={error} />
        <button className="button" onClick={() => window.location.reload()}>
          Повторить загрузку
        </button>
      </div>
    );
  else if (!manifest)
    content = <div className="loading full">Загружаем Florida…</div>;
  else if (route.startsWith("/player/"))
    content = (
      <PlayerPage
        id={route.slice(8)}
        selected={selected}
        toggle={toggle}
        pool={pool}
        setPool={setPool}
      />
    );
  else if (route === "/rating")
    content = (
      <RatingPage
        manifest={manifest}
        players={filtered}
        selected={selected}
        toggle={toggle}
        pool={pool}
        setPool={setPool}
        search={search}
        setSearch={setSearch}
      />
    );
  else if (route === "/compare")
    content = (
      <ComparePage
        players={players}
        selected={selected}
        toggle={toggle}
        pool={pool}
      />
    );
  else if (route === "/tournaments")
    content = <TournamentsPage manifest={manifest} />;
  else if (route === "/games")
    content = <GamesPage manifest={manifest} />;
  else if (route === "/methodology")
    content = <MethodologyPage manifest={manifest} />;
  else if (route === "/")
    content = (
      <Home
        manifest={manifest}
        players={filtered}
        selected={selected}
        toggle={toggle}
        pool={pool}
        search={search}
        setSearch={setSearch}
      />
    );
  else
    content = (
      <div className="inner-page">
        <Empty
          title="Страница не найдена"
          text="Перейдите в каталог игроков или вернитесь на главную."
        />
        <a className="button" href="#/">
          На главную
        </a>
      </div>
    );
  return (
    <MotionConfig reducedMotion="user">
      <div className="app-shell">
        <header className="site-header">
          <div className="header-inner">
            <Brand />
            <nav className={menu ? "open" : ""} aria-label="Основная навигация">
              {links.map((link) => (
                <a
                  key={link.path}
                  href={`#${link.path}`}
                  className={route === link.path ? "active" : ""}
                  aria-current={route === link.path ? "page" : undefined}
                >
                  {link.label}
                  {link.path === "/compare" && selected.length > 0 && (
                    <span className="nav-count">{selected.length}</span>
                  )}
                </a>
              ))}
            </nav>
            <span className="open-source">
              <span className="open-source-symbol">◉</span> OPEN SOURCE
            </span>
            <button
              className="icon-button mobile-menu"
              onClick={() => setMenu(!menu)}
              aria-label="Открыть меню"
              aria-expanded={menu}
            >
              {menu ? <X size={22} /> : <Menu size={22} />}
            </button>
          </div>
        </header>
        <main className="container">
          <div className="edition-bar">
            <span>НЕЗАВИСИМАЯ АНАЛИТИКА СПОРТИВНОЙ МАФИИ</span>
            <span>
              {manifest
                ? `Данные собраны · ${date(manifest.generated_at)}`
                : "FLORIDA / EARLY ACCESS"}
            </span>
          </div>
          <AnimatePresence mode="wait">
            <motion.div
              key={route.split("/").slice(0, 2).join("/")}
              initial={{ opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0 }}
              transition={{ duration: 0.2 }}
            >
              {content}
            </motion.div>
          </AnimatePresence>
        </main>
        <footer className="site-footer container">
          <Brand />
          <p>
            Статистика, за которой стоит игра.
            <br />
            <span>Бесплатно. Открыто. С уважением к данным.</span>
          </p>
          <a href="#/methodology">
            Источники и методология <ExternalLink size={13} />
          </a>
          <span className="footer-copy">
            © {new Date().getFullYear()} FLORIDA
          </span>
        </footer>
        <AnimatePresence>
          {selected.length > 0 && route !== "/compare" && (
            <motion.div
              className="compare-dock"
              initial={{ y: 80, opacity: 0 }}
              animate={{ y: 0, opacity: 1 }}
              exit={{ y: 80, opacity: 0 }}
            >
              <span>
                <Users size={17} /> Выбрано {selected.length} из 4
              </span>
              <a className="button" href="#/compare">
                Сравнить игроков
              </a>
              <button
                className="icon-button"
                onClick={() => setSelected([])}
                aria-label="Очистить сравнение"
              >
                <X size={18} />
              </button>
            </motion.div>
          )}
        </AnimatePresence>
      </div>
    </MotionConfig>
  );
}
