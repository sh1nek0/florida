import type { Manifest, Player, Profile, Tournament } from "./types";

const base = `${import.meta.env.BASE_URL}data/`;
const cache = new Map<string, Promise<unknown>>();
export function read<T>(path: string): Promise<T> {
  if (!cache.has(path)) {
    cache.set(
      path,
      fetch(base + path)
        .then((response) => {
          if (!response.ok)
            throw new Error(
              `Не удалось загрузить данные (${response.status}). Повторите попытку.`,
            );
          return response.json();
        })
        .catch((error) => {
          cache.delete(path);
          throw error;
        }),
    );
  }
  return cache.get(path) as Promise<T>;
}
export const loadManifest = () => read<Manifest>("manifest.json");
export const loadProfile = (id: string) =>
  read<Profile>(`players/${encodeURIComponent(id)}.json`);
export async function* playerPages(manifest: Manifest) {
  for (const path of manifest.ranking_shards) yield await read<Player[]>(path);
}
export async function loadTournaments(manifest: Manifest) {
  const pages = await Promise.all(
    manifest.tournament_shards.map((path) => read<Tournament[]>(path)),
  );
  return pages.flat();
}
