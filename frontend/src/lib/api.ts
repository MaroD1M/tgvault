export interface Me {
  onboarded: boolean;
  username: string | null;
}

export interface Tag {
  id: number;
  name: string;
  color: string | null;
}

export interface Folder {
  id: number;
  name: string;
  parent_id: number | null;
  created_at: string | null;
  message_count: number;
}

export interface ListResult<T> {
  items: T[];
}

export interface SourceChat {
  tg_chat_id: number;
  message_count: number;
  last_date: string | null;
  type: string;
  title: string;
  username: string | null;
}

export interface SearchOptions {
  limit?: number;
  offset?: number;
  type?: string;
  chatId?: number;
}

export interface SearchResult<T = any> {
  items: T[];
  query: string;
  next_offset: number | null;
}

export interface ReminderMessage {
  id: number;
  date: string | null;
  text: string | null;
  caption: string | null;
  message_link: string | null;
}

export interface Reminder {
  id: number;
  message_id: number;
  remind_at: string;
  sent_at: string | null;
  created_at: string;
  message: ReminderMessage | null;
}

export type ShareScope = "message" | "folder";

export interface ShareLink {
  token: string;
  scope_type: ShareScope;
  scope_id: number;
  expires_at: string | null;
  created_at?: string | null;
}

export interface MessageEntity {
  type: string;
  offset: number;
  length: number;
  url?: string;
  language?: string;
  custom_emoji_id?: string;
  user_id?: number;
}

export interface PublicMedia {
  id: number;
  kind: string;
  status: string;
  has_spoiler: boolean;
  width: number | null;
  height: number | null;
  duration: number | null;
  mime: string | null;
  has_thumb: boolean;
  url: string;
  thumb_url: string;
}

export interface PublicMessage {
  id: number;
  content_type: string;
  text: string | null;
  caption: string | null;
  date: string | null;
  sender_name: string | null;
  forward_kind: string;
  forward_name: string | null;
  message_link: string | null;
  media: PublicMedia[];
  entities?: MessageEntity[];
  caption_entities?: MessageEntity[];
  media_group_id?: string | null;
  reply_to_message_id?: number | null;
  quote_text?: string | null;
  message_thread_id?: number | null;
  is_topic_message?: boolean;
}

export interface PublicShare {
  scope_type: ShareScope;
  scope_id: number;
  expires_at: string | null;
  messages: PublicMessage[];
}

export interface StorageInfo {
  data_dir: string;
  db_bytes: number;
  media_bytes: number;
  media_count: number;
  backups_count: number;
  backups_bytes: number;
  disk_total?: number;
  disk_free?: number;
  disk?: { total: number; free: number; used?: number } | null;
}

export interface AboutInfo {
  version: string;
  license: string;
  python: string;
  sqlite_version?: string;
  sqlite?: string;
  db_path: string;
}

export interface BackupItem {
  name: string;
  size_bytes?: number;
  size?: number;
  mtime: number | string | null;
}

export interface BackupsResult {
  items: BackupItem[];
}

export interface SettingsExport {
  version?: string | number;
  exported_at?: string;
  settings: Record<string, unknown>;
}

export interface PushConfig {
  public_key: string;
  enabled: boolean;
}

export interface PushSubscribeBody {
  endpoint: string;
  keys: { p256dh: string; auth: string };
  user_agent?: string;
}

export interface PushErrorItem {
  endpoint: string;
  status?: number | null;
  error: string | null;
}

export interface PushTestResult {
  total: number;
  sent: number;
  failed: number;
  errors: PushErrorItem[];
}

const SAFE_METHODS = new Set(["GET", "HEAD", "OPTIONS"]);
const CSRF_COOKIE = "tgv_csrf";
const CSRF_HEADER = "X-CSRF-Token";

function readCookie(name: string): string | null {
  for (const part of document.cookie.split(";")) {
    const item = part.trim();
    const eq = item.indexOf("=");
    if (eq === -1) continue;
    if (item.slice(0, eq) === name) return decodeURIComponent(item.slice(eq + 1));
  }
  return null;
}

async function refreshCsrfToken(): Promise<string | null> {
  await fetch("/api/me", { credentials: "include" });
  return readCookie(CSRF_COOKIE);
}

async function send(path: string, init: RequestInit, token: string | null): Promise<Response> {
  const method = (init.method || "GET").toUpperCase();
  const headers = new Headers(init.headers);
  if (!headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  if (!SAFE_METHODS.has(method) && token) headers.set(CSRF_HEADER, token);
  return fetch(`/api${path}`, { credentials: "include", ...init, headers });
}

async function request<T = any>(path: string, init: RequestInit = {}): Promise<T> {
  const method = (init.method || "GET").toUpperCase();
  const isWrite = !SAFE_METHODS.has(method);
  let token = isWrite ? readCookie(CSRF_COOKIE) : null;
  if (isWrite && !token) token = await refreshCsrfToken();

  let res = await send(path, init, token);
  if (isWrite && res.status === 403) {
    const fresh = await refreshCsrfToken();
    if (fresh && fresh !== token) res = await send(path, init, fresh);
  }
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const data = await res.json();
      detail = data.detail || detail;
    } catch {
      /* ignore */
    }
    throw new Error(detail);
  }
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

export const api = {
  me: () => request<Me>("/me"),
  login: (username: string, password: string) =>
    request("/login", { method: "POST", body: JSON.stringify({ username, password }) }),
  logout: () => request("/logout", { method: "POST" }),

  setupStatus: () => request("/setup/status"),
  setupVerify: (token: string) =>
    request("/setup/verify", { method: "POST", body: JSON.stringify({ token }) }),
  setupComplete: (body: Record<string, unknown>) =>
    request("/setup/complete", { method: "POST", body: JSON.stringify(body) }),

  listChats: (limit = 100): Promise<ListResult<SourceChat>> =>
    request(`/chats?limit=${limit}`),

  messages: (limit = 50, cursor?: number | null, chatId?: number | null) => {
    const params = new URLSearchParams({ limit: String(limit) });
    if (cursor != null) params.set("cursor", String(cursor));
    if (chatId != null) params.set("chat_id", String(chatId));
    return request(`/messages?${params.toString()}`);
  },

  search: (q: string, opts: SearchOptions = {}): Promise<SearchResult> => {
    const params = new URLSearchParams({
      q,
      limit: String(opts.limit ?? 50),
    });
    if (opts.offset != null) params.set("offset", String(opts.offset));
    if (opts.type) params.set("type", opts.type);
    if (opts.chatId != null) params.set("chat_id", String(opts.chatId));
    return request(`/search?${params.toString()}`);
  },

  getMessage: (id: number) => request(`/messages/${id}`),
  toggleFavorite: (id: number) =>
    request(`/messages/${id}/favorite`, { method: "POST" }),
  setMessageTags: (id: number, tags: string[]) =>
    request(`/messages/${id}/tags`, {
      method: "POST",
      body: JSON.stringify({ tags }),
    }),
  setNote: (id: number, body: string) =>
    request(`/messages/${id}/note`, {
      method: "PUT",
      body: JSON.stringify({ body }),
    }),

  listTags: () => request("/tags"),
  listFavorites: () => request("/favorites"),
  listFolders: () => request("/folders"),
  updateFolder: (
    folderId: number,
    body: { name?: string; parent_id?: number | null },
  ): Promise<Folder> =>
    request(`/folders/${folderId}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  addToFolder: (folderId: number, ids: number[]) =>
    request(`/folders/${folderId}/messages`, {
      method: "POST",
      body: JSON.stringify({ message_ids: ids }),
    }),
  deleteFolder: (folderId: number): Promise<{ ok: boolean }> =>
    request(`/folders/${folderId}`, { method: "DELETE" }),

  listTagMessages: (tagId: number, limit = 50) =>
    request(`/tags/${tagId}/messages?limit=${limit}`),
  listFolderMessages: (folderId: number, limit = 50) =>
    request(`/folders/${folderId}/messages?limit=${limit}`),

  createReminder: (messageId: number, remindAt: string): Promise<Reminder> =>
    request(`/messages/${messageId}/reminder`, {
      method: "POST",
      body: JSON.stringify({ remind_at: remindAt }),
    }),
  listReminders: (status = "pending", limit = 100): Promise<ListResult<Reminder>> =>
    request(
      `/reminders?status=${encodeURIComponent(status)}&limit=${limit}`,
    ),
  deleteReminder: (id: number) =>
    request(`/reminders/${id}`, { method: "DELETE" }),

  createShare: (
    scopeType: ShareScope,
    scopeId: number,
    expiresIn?: number | null,
  ): Promise<ShareLink> => {
    const body: Record<string, unknown> = {
      scope_type: scopeType,
      scope_id: scopeId,
    };
    if (expiresIn != null) body.expires_in = expiresIn;
    return request("/share", { method: "POST", body: JSON.stringify(body) });
  },
  listShares: (): Promise<ListResult<ShareLink>> => request("/share"),
  revokeShare: (token: string): Promise<{ ok: boolean }> =>
    request(`/share/${encodeURIComponent(token)}`, { method: "DELETE" }),
  publicShare: (token: string): Promise<PublicShare> =>
    request(`/public/share/${encodeURIComponent(token)}`),
  publicShareMediaUrl: (token: string, mediaId: number, thumb = false): string =>
    `/api/public/share/${encodeURIComponent(token)}/media/${mediaId}${
      thumb ? "?thumb=1" : ""
    }`,

  getSettings: () => request("/settings"),
  putSettings: (body: Record<string, unknown>) =>
    request("/settings", { method: "PUT", body: JSON.stringify(body) }),
  exportSettings: (): Promise<SettingsExport> => request("/settings/export"),
  importSettings: (body: Record<string, unknown>) =>
    request<{ applied: number; skipped: number }>("/settings/import", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  getStorage: (): Promise<StorageInfo> => request("/storage"),
  getAbout: (): Promise<AboutInfo> => request("/about"),
  listBackups: (): Promise<BackupsResult> => request("/backups"),
  createBackup: (): Promise<{ path: string; size_bytes?: number; size?: number }> =>
    request("/backup", { method: "POST" }),
  putSecrets: (body: Record<string, unknown>) =>
    request("/settings/secrets", { method: "PUT", body: JSON.stringify(body) }),
  setProxy: (url: string) =>
    request("/settings/proxy", { method: "PUT", body: JSON.stringify({ url }) }),
  clearProxy: () => request("/settings/proxy", { method: "DELETE" }),
  testSettings: () => request("/settings/test", { method: "POST" }),

  pushConfig: (): Promise<PushConfig> => request("/push/config"),
  pushSubscribe: (body: PushSubscribeBody) =>
    request("/push/subscribe", { method: "POST", body: JSON.stringify(body) }),
  pushUnsubscribe: (endpoint: string) =>
    request("/push/unsubscribe", {
      method: "POST",
      body: JSON.stringify({ endpoint }),
    }),
  pushTest: (): Promise<PushTestResult> => request("/push/test", { method: "POST" }),

  getMode: () => request("/access/mode"),
  setMode: (mode: string) =>
    request("/access/mode", { method: "PUT", body: JSON.stringify({ mode }) }),
  getRules: () => request("/access/rules"),
  addRule: (body: Record<string, unknown>) =>
    request("/access/rules", { method: "POST", body: JSON.stringify(body) }),
  delRule: (id: number) => request(`/access/rules/${id}`, { method: "DELETE" }),
  getPending: () => request("/access/pending"),
  approve: (id: number) => request(`/access/pending/${id}/approve`, { method: "POST" }),
  deny: (id: number) => request(`/access/pending/${id}/deny`, { method: "POST" }),
  getAudit: () => request("/access/audit"),

  getJobs: (status?: string) =>
    request(`/jobs${status ? `?status=${encodeURIComponent(status)}` : ""}`),
  retryJob: (id: number) => request(`/jobs/${id}/retry`, { method: "POST" }),
};
