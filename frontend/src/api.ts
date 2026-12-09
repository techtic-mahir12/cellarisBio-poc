const BASE_URL: string = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

export interface Health {
  status: string;
  app: string;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE_URL}${path}`, init);
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json() as Promise<T>;
}

export const getHealth = () => request<Health>("/api/health");
