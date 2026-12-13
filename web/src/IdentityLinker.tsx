import { useEffect, useState } from "react";
import { ExternalLink, Link2, Search, X } from "lucide-react";
import type { Profile, SourceId } from "./types";

const names: Record<SourceId, string> = { mafiauniverse: "MafiaUniverse", media_game: "Media Game", go_mafia: "Go Mafia", wakeup_mafia: "Wake Up Mafia", polemica: "Polemica" };
type Account = { key: string; source: SourceId; nickname: string; source_url: string; player_id: string };
type Preview = { player_id: string; nickname: string; revision: string; accounts: Account[] };
type GameRow = { row_id: string; source: SourceId; nickname: string; source_url: string; tournament: string | null; date: string | null; seat: number | null };

async function request<T>(path: string, token?: string, body?: unknown): Promise<T> {
  const response = await fetch(`/__local/${path}`, { method: body ? "POST" : "GET", headers: body ? { "Content-Type": "application/json", "X-Florida-Token": token || "" } : {}, body: body ? JSON.stringify(body) : undefined, cache: "no-store" });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "Не удалось обновить связи.");
  return data;
}

export default function IdentityLinker({ profile }: { profile: Profile }) {
  const [token, setToken] = useState("");
  const [open, setOpen] = useState(false);
  const [name, setName] = useState(profile.nickname);
  const [keys, setKeys] = useState(profile.accounts.map(a => `${a.source}:${a.external_id}`));
  const [query, setQuery] = useState("");
  const [found, setFound] = useState<Account[]>([]);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const [rowQuery, setRowQuery] = useState(profile.nickname);
  const [gameRows, setGameRows] = useState<GameRow[]>([]);
  const [rowTotal, setRowTotal] = useState<number | null>(null);
  const [selectedRows, setSelectedRows] = useState<string[]>([]);
  const [rowsLoading, setRowsLoading] = useState(false);
  const [boundCount, setBoundCount] = useState(0);
  useEffect(() => { request<{ token: string }>("session").then(data => setToken(data.token)).catch(() => {}); }, []);
  useEffect(() => {
    if (!open || !token) return;
    request<{ count: number }>(`bound?player_id=${profile.id}`).then(data => setBoundCount(data.count)).catch(() => {});
    setPreview(null);
    let active = true;
    const timer = setTimeout(() => request<Preview>("preview", token, { player_id: profile.id, account_keys: keys, nickname: name }).then(data => { if (active) { setPreview(data); setError(""); } }).catch(e => { if (active) { setPreview(null); setError(e.message); } }), 180);
    return () => { active = false; clearTimeout(timer); };
  }, [open, token, keys, name, profile.id]);
  useEffect(() => {
    if (!open || !token || !query.trim()) { setFound([]); return; }
    let active = true;
    const timer = setTimeout(() => request<{ accounts: Account[] }>(`accounts?q=${encodeURIComponent(query)}`).then(data => { if (active) setFound(data.accounts); }).catch(e => { if (active) setError(e.message); }), 200);
    return () => { active = false; clearTimeout(timer); };
  }, [open, token, query]);
  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => { if (event.key === "Escape" && !saving) setOpen(false); };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open, saving]);
  const save = async (action = "merge", accountKeys = keys) => {
    if (!preview) { setError("Дождитесь проверки списка профилей."); return; }
    setSaving(true); setError("");
    try {
      const result = await request<{ player_id: string }>("identity", token, { action, player_id: profile.id, account_keys: accountKeys, nickname: name, revision: preview.revision });
      for (let attempt = 0; attempt < 180; attempt++) {
        await new Promise(resolve => setTimeout(resolve, 1000));
        const status = await request<{ state: string; message?: string }>("status");
        if (status.state === "error") throw new Error("Связь сохранена, но каталог ещё не обновлён. Повторите сохранение.");
        if (status.state === "done") { window.location.hash = `/player/${result.player_id}`; window.location.reload(); return; }
      }
      throw new Error("Связь сохранена. Обновление каталога занимает больше времени; обновите страницу чуть позже.");
    } catch (e) { setError(e instanceof Error ? e.message : "Не удалось сохранить связь."); setSaving(false); }
  };
  const findRows = async () => {
    setRowsLoading(true); setError(""); setSelectedRows([]);
    try { const data = await request<{ rows: GameRow[]; total: number }>(`unlinked?q=${encodeURIComponent(rowQuery)}`); setGameRows(data.rows); setRowTotal(data.total); }
    catch (e) { setError(e instanceof Error ? e.message : "Поиск недоступен."); }
    finally { setRowsLoading(false); }
  };
  return <>
    <button className="button secondary identity-trigger" onClick={() => setOpen(true)}><Link2 size={17} /> Связать профили</button>
    {open && <div className="identity-backdrop" onClick={() => !saving && setOpen(false)}><div className="identity-dialog panel" role="dialog" aria-modal="true" aria-labelledby="identity-title" onClick={e => e.stopPropagation()}>
      <button className="icon-button identity-close" onClick={() => setOpen(false)} disabled={saving} aria-label="Закрыть связывание профилей"><X size={20} /></button>
      <span className="eyebrow">ONE PLAYER. ALL PROFILES.</span><h2 id="identity-title">Один игрок — все платформы</h2>
      {!token ? <p>Откройте <a className="text-link" href={`http://127.0.0.1:5173/#/player/${profile.id}`}>локальную базу Florida</a>, чтобы сохранить связи профилей.</p> : <>
        <p className="muted">Выберите аккаунты одного человека. Их игры будут доступны в общем профиле с отдельными ссылками на источники.</p>
        <label className="identity-label">Общее имя игрока<input value={name} maxLength={120} onChange={e => setName(e.target.value)} disabled={saving} /></label>
        <label className="search-field"><Search size={18} /><input value={query} onChange={e => setQuery(e.target.value)} placeholder="Ник или ссылка на профиль платформы…" aria-label="Найти профиль для объединения" disabled={saving} /></label>
        {!!query && <div className="identity-search-results">{found.filter(a => !preview?.accounts.some(p => p.key === a.key)).map(account => <div className="identity-account" key={account.key}><div><strong>{account.nickname}</strong><small>{names[account.source]}</small><a className="text-link" href={account.source_url} target="_blank" rel="noopener noreferrer">Проверить профиль <ExternalLink size={12} /></a></div><button className="button secondary" disabled={saving} onClick={() => { setKeys(previous => [...new Set([...previous, account.key])]); setQuery(""); }}>Добавить</button></div>)}{!found.length && <p className="muted">Профиль пока не найден в загруженном каталоге.</p>}{/^https?:\/\//i.test(query.trim()) && !found.length && <button className="button secondary" disabled={saving} onClick={() => save("manual_link", [query.trim()])}>Сохранить ссылку вручную</button>}</div>}
        <h3>В одном профиле: {preview?.accounts.length || profile.accounts.length}</h3>
        {!preview && !error && <p className="panel-note" role="status">Проверяем список профилей…</p>}
        <div className="identity-accounts">{(preview?.accounts || []).map(account => <div className="identity-account" key={account.key}><div><strong>{account.nickname}</strong><small>{names[account.source]}</small><a className="text-link" href={account.source_url} target="_blank" rel="noopener noreferrer">{account.source_url} <ExternalLink size={12} /></a></div>{account.player_id !== profile.id ? <button className="text-link" disabled={saving} onClick={() => { const group = new Set(preview?.accounts.filter(a => a.player_id === account.player_id).map(a => a.key)); setKeys(previous => previous.filter(key => !group.has(key))); }}>Убрать</button> : profile.accounts.length > 1 && <button className="text-link" disabled={saving} onClick={() => save("unlink", [account.key])}>Отвязать</button>}</div>)}</div>
        {error && <p role="alert" className="identity-error">{error}</p>}
        <button className="button identity-save" disabled={saving || !preview || !name.trim()} onClick={() => save()}>{saving ? "Сохраняем связи и обновляем игры…" : "Сохранить единый профиль"}</button>
        {!!profile.pending_profiles?.length && <><h3>Ссылки без загруженного аккаунта</h3>{profile.pending_profiles.map(link => <div className="identity-account" key={link.source_url}><div><strong>{names[link.source]}</strong><a className="text-link" href={link.source_url} target="_blank" rel="noopener noreferrer">{link.source_url}</a><small>Ссылка добавлена вручную; данные профиля ещё не получены.</small></div><button className="text-link" disabled={saving} onClick={() => save("remove_link", [link.source_url])}>Убрать</button></div>)}</>}
        <details className="identity-rows"><summary>Найти свои игры без ссылки на аккаунт</summary><p className="panel-note">MU и Media Game иногда публикуют только ник. Найдите строки, проверьте турнир и состав на сайте, затем выберите свои игры. Одинаковый ник ничего не связывает автоматически.</p><div className="identity-row-search"><input aria-label="Ник в строках игр без аккаунта" value={rowQuery} onChange={e => setRowQuery(e.target.value)} /><button className="button secondary" disabled={saving || rowsLoading || rowQuery.trim().length < 2} onClick={findRows}>{rowsLoading ? "Ищем…" : "Найти игры"}</button></div>{rowTotal != null && <p className="muted">Найдено {rowTotal}. Показаны первые {gameRows.length}.</p>}{!!gameRows.length && <><button className="text-link" disabled={saving} onClick={() => setSelectedRows(selectedRows.length === gameRows.length ? [] : gameRows.map(row => row.row_id))}>{selectedRows.length === gameRows.length ? "Снять выбор" : "Выбрать показанные строки"}</button><div className="identity-game-rows">{gameRows.map(row => <label key={row.row_id}><input type="checkbox" checked={selectedRows.includes(row.row_id)} disabled={saving} onChange={() => setSelectedRows(previous => previous.includes(row.row_id) ? previous.filter(id => id !== row.row_id) : [...previous, row.row_id])} /><span><strong>{row.nickname} · {names[row.source]}</strong><small>{row.tournament || "Турнир не указан"} · {row.date || "Дата не указана"}{row.seat && ` · Место ${row.seat}`}</small><a className="text-link" href={row.source_url} target="_blank" rel="noopener noreferrer">Проверить игру <ExternalLink size={12} /></a></span></label>)}</div><button className="button secondary" disabled={saving || !selectedRows.length} onClick={() => save("bind_rows", selectedRows)}>Связать выбранные строки ({selectedRows.length})</button></>}{boundCount > 0 && <button className="text-link identity-clear-rows" disabled={saving} onClick={() => save("clear_rows", [])}>Снять ручные привязки игр ({boundCount})</button>}</details>
        <p className="panel-note">Совпадение ника само по себе не связывает аккаунты. Сохранённые связи можно разделить кнопкой «Отвязать».</p>
      </>}
    </div></div>}
  </>;
}
