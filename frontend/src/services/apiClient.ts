const DEFAULT_API_BASE_URL =
  process.env.NEXT_PUBLIC_API_BASE_URL || 'http://127.0.0.1:8009';

const API_URL_STORAGE_KEY = 'crashcare_api_base_url';
const ADMIN_TOKEN_SESSION_KEY = 'crashcare_reviewer_token';

export interface BackendConnectionDiagnostics {
  reachable: boolean;
  baseUrl: string;
  frontendOrigin: string;
  rootStatus: string | null;
  healthStatus: string | null;
  databaseStatus: string | null;
  latencyMs: number | null;
  errorDetail: string | null;
  checkedAt: string;
}

export async function probeBackendConnection(
  overrideBaseUrl?: string
): Promise<BackendConnectionDiagnostics> {
  const baseUrl = (overrideBaseUrl || getApiBaseUrl()).trim().replace(/\/+$/, '');
  const frontendOrigin =
    typeof window !== 'undefined' ? window.location.origin : 'server-side';
  const started = performance.now();

  try {
    const [rootRes, healthRes] = await Promise.all([
      fetch(`${baseUrl}/`, { cache: 'no-store' }),
      fetch(`${baseUrl}/health`, { cache: 'no-store' }),
    ]);
    const latencyMs = Math.round(performance.now() - started);
    const rootJson = (await rootRes.json().catch(() => null)) as { status?: string } | null;
    const healthJson = (await healthRes.json().catch(() => null)) as {
      status?: string;
      database?: string;
    } | null;

    return {
      reachable: rootRes.ok && healthRes.ok,
      baseUrl,
      frontendOrigin,
      rootStatus: rootJson?.status ?? `HTTP ${rootRes.status}`,
      healthStatus: healthJson?.status ?? `HTTP ${healthRes.status}`,
      databaseStatus: healthJson?.database ?? 'unknown',
      latencyMs,
      errorDetail:
        rootRes.ok && healthRes.ok
          ? null
          : `Backend responded with HTTP ${healthRes.status} on /health`,
      checkedAt: new Date().toISOString(),
    };
  } catch (err) {
    return {
      reachable: false,
      baseUrl,
      frontendOrigin,
      rootStatus: null,
      healthStatus: null,
      databaseStatus: null,
      latencyMs: Math.round(performance.now() - started),
      errorDetail:
        err instanceof Error
          ? `${err.message}. Ensure FastAPI is running on ${baseUrl} and CORS allows ${frontendOrigin}.`
          : `Connection refused or CORS blocked at ${baseUrl}.`,
      checkedAt: new Date().toISOString(),
    };
  }
}

export class ApiError extends Error {
  status: number;
  detail: unknown;
  path?: string;

  constructor(message: string, status: number, detail?: unknown, path?: string) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.detail = detail;
    this.path = path;
  }
}

export function getApiBaseUrl(): string {
  if (typeof window !== 'undefined') {
    const queryParam = new URLSearchParams(window.location.search).get('api');
    if (queryParam && /^https?:\/\//i.test(queryParam.trim())) {
      const normalized = queryParam.trim().replace(/\/+$/, '');
      window.localStorage.setItem(API_URL_STORAGE_KEY, normalized);
      return normalized;
    }
    const custom = window.localStorage.getItem(API_URL_STORAGE_KEY);
    if (custom && custom.trim()) {
      return custom.trim().replace(/\/+$/, '');
    }
  }
  return DEFAULT_API_BASE_URL.replace(/\/+$/, '');
}

export function setCustomApiBaseUrl(url: string): void {
  if (typeof window === 'undefined') return;
  const trimmed = url.trim().replace(/\/+$/, '');
  if (!trimmed || trimmed === DEFAULT_API_BASE_URL.replace(/\/+$/, '')) {
    window.localStorage.removeItem(API_URL_STORAGE_KEY);
  } else {
    window.localStorage.setItem(API_URL_STORAGE_KEY, trimmed);
  }
}

export function getDefaultApiBaseUrl(): string {
  return DEFAULT_API_BASE_URL.replace(/\/+$/, '');
}

export function getReviewerToken(): string {
  if (typeof window === 'undefined') return '';
  return window.sessionStorage.getItem(ADMIN_TOKEN_SESSION_KEY) || '';
}

export function setReviewerToken(token: string): void {
  if (typeof window === 'undefined') return;
  const trimmed = token.trim();
  if (!trimmed) {
    window.sessionStorage.removeItem(ADMIN_TOKEN_SESSION_KEY);
  } else {
    window.sessionStorage.setItem(ADMIN_TOKEN_SESSION_KEY, trimmed);
  }
}

interface RequestOptions {
  method?: 'GET' | 'POST' | 'PATCH' | 'PUT' | 'DELETE';
  body?: unknown;
  isFormData?: boolean;
  includeAdminToken?: boolean;
  adminTokenOverride?: string;
  timeoutMs?: number;
  signal?: AbortSignal;
}

export async function apiRequest<T>(
  endpoint: string,
  options: RequestOptions = {}
): Promise<T> {
  const baseUrl = getApiBaseUrl();
  const normalizedEndpoint = endpoint.startsWith('/') ? endpoint : `/${endpoint}`;
  const url = `${baseUrl}${normalizedEndpoint}`;

  const headers: Record<string, string> = {};
  if (!options.isFormData && options.body !== undefined) {
    headers['Content-Type'] = 'application/json';
  }

  const token = options.adminTokenOverride ?? getReviewerToken();
  if ((options.includeAdminToken || options.adminTokenOverride) && token) {
    headers['X-Admin-Token'] = token;
  }

  const controller = new AbortController();
  const timeoutMs = options.timeoutMs ?? 15000;
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  if (options.signal) {
    if (options.signal.aborted) {
      controller.abort();
    } else {
      options.signal.addEventListener('abort', () => controller.abort(), { once: true });
    }
  }

  let response: Response;
  try {
    response = await fetch(url, {
      method: options.method || 'GET',
      headers,
      body: options.isFormData
        ? (options.body as BodyInit)
        : options.body !== undefined
          ? JSON.stringify(options.body)
          : undefined,
      cache: 'no-store',
      signal: controller.signal,
    });
  } catch (networkErr) {
    clearTimeout(timer);
    if (networkErr instanceof DOMException && networkErr.name === 'AbortError') {
      throw new ApiError(
        `Request timed out after ${Math.round(timeoutMs / 1000)}s.`,
        408,
        'AbortError',
        normalizedEndpoint
      );
    }
    throw new ApiError(
      `Unable to reach CrashCare backend at ${baseUrl}. Ensure FastAPI is running and CORS permits this origin.`,
      0,
      networkErr instanceof Error ? networkErr.message : String(networkErr),
      normalizedEndpoint
    );
  }
  clearTimeout(timer);

  const rawText = await response.text();
  let parsed: unknown = null;
  if (rawText) {
    try {
      parsed = JSON.parse(rawText);
    } catch {
      parsed = rawText;
    }
  }

  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    if (parsed && typeof parsed === 'object') {
      const obj = parsed as Record<string, unknown>;
      if (typeof obj.detail === 'string') {
        message = obj.detail;
      } else if (Array.isArray(obj.detail) && obj.detail.length > 0) {
        const first = obj.detail[0] as Record<string, unknown>;
        message = String(first?.msg || JSON.stringify(obj.detail));
      } else if (typeof obj.error === 'string') {
        message = obj.error;
      }
    } else if (typeof parsed === 'string' && parsed.trim()) {
      message = parsed;
    }
    throw new ApiError(message, response.status, parsed, normalizedEndpoint);
  }

  return parsed as T;
}
