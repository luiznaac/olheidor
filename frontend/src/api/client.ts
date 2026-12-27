import type {
  Attribute,
  HealthCheckResult,
  Scan,
  Source,
  Subscription,
  Watch,
  WatchPayload,
  WatchRevision,
} from "./types.ts";

const BASE = (import.meta.env.VITE_API_BASE ?? "/api").replace(/\/$/, "");

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...init?.headers },
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = body.detail ?? detail;
    } catch {
      /* non-JSON body */
    }
    throw new ApiError(res.status, detail);
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

export const api = {
  getHealth(): Promise<HealthCheckResult[]> {
    return request("/health");
  },
  getWatches(): Promise<Watch[]> {
    return request("/watches");
  },
  getWatch(watchId: number): Promise<Watch> {
    return request(`/watches/${watchId}`);
  },
  createWatch(payload: WatchPayload): Promise<Watch> {
    return request("/watches", { method: "POST", body: JSON.stringify(payload) });
  },
  updateWatch(watchId: number, payload: WatchPayload): Promise<Watch> {
    return request(`/watches/${watchId}`, { method: "PUT", body: JSON.stringify(payload) });
  },
  pauseWatch(watchId: number): Promise<Watch> {
    return request(`/watches/${watchId}/pause`, { method: "POST" });
  },
  resumeWatch(watchId: number): Promise<Watch> {
    return request(`/watches/${watchId}/resume`, { method: "POST" });
  },
  getWatchRevisions(watchId: number): Promise<WatchRevision[]> {
    return request(`/watches/${watchId}/revisions`);
  },
  getSources(): Promise<Source[]> {
    return request("/sources");
  },
  getAttributes(): Promise<Attribute[]> {
    return request("/attributes");
  },
  getSubscriptions(): Promise<Subscription[]> {
    return request("/subscriptions");
  },
  retireSubscription(subscriptionId: number): Promise<Subscription> {
    return request(`/subscriptions/${subscriptionId}/retire`, { method: "POST" });
  },
  resumeSubscription(subscriptionId: number): Promise<Subscription> {
    return request(`/subscriptions/${subscriptionId}/resume`, { method: "POST" });
  },
  getScans(subscriptionId?: number): Promise<Scan[]> {
    const query = subscriptionId === undefined ? "" : `?subscription_id=${subscriptionId}`;
    return request(`/scans${query}`);
  },
};
