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

export interface SavedSearch {
  id: number;
  name: string;
  query: string;
  filters: { type?: string | null; chat_id?: number | null };
  created_at: string | null;
  updated_at: string | null;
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
  password_protected?: boolean;
  view_count?: number;
  last_viewed_at?: string | null;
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
  tg_chat_id: number;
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
    const err = new Error(detail) as Error & { status?: number };
    err.status = res.status;
    throw err;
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

  messages: (
    limit = 50,
    cursor?: number | null,
    chatId?: number | null,
    threadId?: number | null,
  ) => {
    const params = new URLSearchParams({ limit: String(limit) });
    if (cursor != null) params.set("cursor", String(cursor));
    if (chatId != null) params.set("chat_id", String(chatId));
    if (threadId != null) params.set("thread_id", String(threadId));
    return request(`/messages?${params.toString()}`);
  },

  lookupMessage: (chatId: number, tgId: number): Promise<{ id: number }> =>
    request(`/messages/lookup?chat_id=${chatId}&tg_id=${tgId}`),

  deleteMessage: (id: number): Promise<{ ok: boolean; deleted_files: number }> =>
    request(`/messages/${id}`, { method: "DELETE" }),

  bulkFavorite: (ids: number[], favorite = true): Promise<{ changed: number }> =>
    request("/messages/bulk/favorite", {
      method: "POST",
      body: JSON.stringify({ ids, favorite }),
    }),
  bulkTag: (ids: number[], tag: string): Promise<{ added: number }> =>
    request("/messages/bulk/tags", {
      method: "POST",
      body: JSON.stringify({ ids, tag }),
    }),
  bulkFolder: (ids: number[], folderId: number): Promise<{ added: number }> =>
    request("/messages/bulk/folders", {
      method: "POST",
      body: JSON.stringify({ ids, folder_id: folderId }),
    }),
  bulkDelete: (ids: number[]): Promise<{ deleted: number; deleted_files: number }> =>
    request("/messages/bulk/delete", {
      method: "POST",
      body: JSON.stringify({ ids }),
    }),
  bulkExport: async (ids: number[], format: "json" | "html" = "json"): Promise<Blob> => {
    let token = readCookie(CSRF_COOKIE);
    if (!token) token = await refreshCsrfToken();
    const res = await send(
      "/messages/bulk/export",
      { method: "POST", body: JSON.stringify({ ids, format }) },
      token,
    );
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
    return res.blob();
  },

  listSavedSearches: (): Promise<ListResult<SavedSearch>> =>
    request("/saved-searches"),
  createSavedSearch: (name: string, query: string, filters: Record<string, unknown>) =>
    request<SavedSearch>("/saved-searches", {
      method: "POST",
      body: JSON.stringify({ name, query, filters }),
    }),
  updateSavedSearch: (id: number, body: Record<string, unknown>) =>
    request<SavedSearch>(`/saved-searches/${id}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  deleteSavedSearch: (id: number) =>
    request<{ ok: boolean }>(`/saved-searches/${id}`, { method: "DELETE" }),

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
  getMessageRevisions: (id: number): Promise<ListResult<any>> =>
    request(`/messages/${id}/revisions`),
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
    password?: string,
  ): Promise<ShareLink> => {
    const body: Record<string, unknown> = {
      scope_type: scopeType,
      scope_id: scopeId,
    };
    if (expiresIn != null) body.expires_in = expiresIn;
    if (password?.trim()) body.password = password.trim();
    return request("/share", { method: "POST", body: JSON.stringify(body) });
  },
  listShares: (): Promise<ListResult<ShareLink>> => request("/share"),
  revokeShare: (token: string): Promise<{ ok: boolean }> =>
    request(`/share/${encodeURIComponent(token)}`, { method: "DELETE" }),
  publicShare: (token: string, password?: string): Promise<PublicShare> =>
    request(`/public/share/${encodeURIComponent(token)}`, {
      headers: password ? { "X-Share-Password": password } : {},
    }),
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

  getMode: () => request("/access/mode"),
  setMode: (mode: string) =>
    request("/access/mode", { method: "PUT", body: JSON.stringify({ mode }) }),
  getRules: () => request("/access/rules"),
  addRule: (body: Record<string, unknown>) =>
    request("/access/rules", { method: "POST", body: JSON.stringify(body) }),
  allowMessageSource: (messageId: number) =>
    request(`/access/rules/from-message/${messageId}`, { method: "POST" }),
  delRule: (id: number) => request(`/access/rules/${id}`, { method: "DELETE" }),
  getPending: () => request("/access/pending"),
  approve: (id: number) => request(`/access/pending/${id}/approve`, { method: "POST" }),
  deny: (id: number) => request(`/access/pending/${id}/deny`, { method: "POST" }),
  getAudit: () => request("/access/audit"),

  getJobs: (status?: string) =>
    request(`/jobs${status ? `?status=${encodeURIComponent(status)}` : ""}`),
  retryJob: (id: number) => request(`/jobs/${id}/retry`, { method: "POST" }),
};
