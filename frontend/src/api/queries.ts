import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./client.ts";
import type { WatchPayload } from "./types.ts";

export function useHealth() {
  return useQuery({
    queryKey: ["health"],
    queryFn: api.getHealth,
  });
}

export function useWatches() {
  return useQuery({
    queryKey: ["watches"],
    queryFn: api.getWatches,
  });
}

export function useWatch(watchId: number) {
  return useQuery({
    queryKey: ["watches", watchId],
    queryFn: () => api.getWatch(watchId),
  });
}

export function useWatchRevisions(watchId: number) {
  return useQuery({
    queryKey: ["watches", watchId, "revisions"],
    queryFn: () => api.getWatchRevisions(watchId),
  });
}

export function useSources() {
  return useQuery({
    queryKey: ["sources"],
    queryFn: api.getSources,
  });
}

export function useAttributes() {
  return useQuery({
    queryKey: ["attributes"],
    queryFn: api.getAttributes,
  });
}

export function useSubscriptions() {
  return useQuery({
    queryKey: ["subscriptions"],
    queryFn: api.getSubscriptions,
  });
}

export function useScans() {
  return useQuery({
    queryKey: ["scans"],
    queryFn: () => api.getScans(),
  });
}

function useInvalidateWatchData() {
  const queryClient = useQueryClient();
  return () => {
    void queryClient.invalidateQueries({ queryKey: ["watches"] });
    void queryClient.invalidateQueries({ queryKey: ["subscriptions"] });
    void queryClient.invalidateQueries({ queryKey: ["scans"] });
  };
}

export function useCreateWatch() {
  const invalidate = useInvalidateWatchData();
  return useMutation({
    mutationFn: (payload: WatchPayload) => api.createWatch(payload),
    onSuccess: () => invalidate(),
  });
}

export function useUpdateWatch(watchId: number) {
  const invalidate = useInvalidateWatchData();
  return useMutation({
    mutationFn: (payload: WatchPayload) => api.updateWatch(watchId, payload),
    onSuccess: () => invalidate(),
  });
}

export function usePauseWatch() {
  const invalidate = useInvalidateWatchData();
  return useMutation({
    mutationFn: (watchId: number) => api.pauseWatch(watchId),
    onSuccess: () => invalidate(),
  });
}

export function useResumeWatch() {
  const invalidate = useInvalidateWatchData();
  return useMutation({
    mutationFn: (watchId: number) => api.resumeWatch(watchId),
    onSuccess: () => invalidate(),
  });
}

export function useRetireSubscription() {
  const invalidate = useInvalidateWatchData();
  return useMutation({
    mutationFn: (subscriptionId: number) => api.retireSubscription(subscriptionId),
    onSuccess: () => invalidate(),
  });
}

export function useResumeSubscription() {
  const invalidate = useInvalidateWatchData();
  return useMutation({
    mutationFn: (subscriptionId: number) => api.resumeSubscription(subscriptionId),
    onSuccess: () => invalidate(),
  });
}
