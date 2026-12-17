import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { Plan } from "../plan/types";
import { api } from "./client";
import type {
  ApiToken,
  Billing,
  Build,
  Estimate,
  Me,
  PlanResponse,
  Project,
  PublicShare,
  Share,
  Version,
  Workspace,
} from "./types";

export const keys = {
  me: ["me"] as const,
  projects: ["projects"] as const,
  project: (id: string) => ["project", id] as const,
  plan: (id: string) => ["plan", id] as const,
  versions: (id: string) => ["versions", id] as const,
  builds: (id: string) => ["builds", id] as const,
  build: (id: string) => ["build", id] as const,
  estimate: (id: string) => ["estimate", id] as const,
  share: (token: string) => ["share", token] as const,
};

export const useMe = () =>
  useQuery({ queryKey: keys.me, queryFn: () => api<Me>("/api/me"), retry: false, staleTime: 60_000 });

export function useAuth() {
  const qc = useQueryClient();
  const done = (me: Me) => qc.setQueryData(keys.me, me);
  return {
    login: useMutation({
      mutationFn: (b: { email: string; password: string }) => api<Me>("/api/auth/login", { method: "POST", json: b }),
      onSuccess: done,
    }),
    signup: useMutation({
      mutationFn: (b: { email: string; name: string; password: string; workspace?: string }) =>
        api<Me>("/api/auth/signup", { method: "POST", json: b }),
      onSuccess: done,
    }),
    logout: useMutation({
      mutationFn: () => api<void>("/api/auth/logout", { method: "POST" }),
      onSuccess: () => qc.clear(),
    }),
  };
}

export const useProjects = (archived = false) =>
  useQuery({
    queryKey: [...keys.projects, archived],
    queryFn: () => api<Project[]>(`/api/projects?archived=${archived}`),
  });

export const useProject = (id: string) =>
  useQuery({
    queryKey: keys.project(id),
    queryFn: () => api<Project>(`/api/projects/${id}`),
    refetchInterval: (q) => {
      const s = q.state.data?.latest_build?.status;
      return s === "queued" || s === "running" ? 1200 : false;
    },
  });

export const usePlan = (id: string, enabled = true) =>
  useQuery({
    queryKey: keys.plan(id),
    queryFn: () => api<PlanResponse>(`/api/projects/${id}/plan`),
    enabled,
    retry: false,
    staleTime: Infinity,
  });

export const useVersions = (id: string) =>
  useQuery({ queryKey: keys.versions(id), queryFn: () => api<Version[]>(`/api/projects/${id}/versions`) });
export const useBuilds = (id: string) =>
  useQuery({ queryKey: keys.builds(id), queryFn: () => api<Build[]>(`/api/projects/${id}/builds`) });

export function useCreateProject() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (b: { name: string; client_name?: string; address?: string; plan?: Plan }) =>
      api<Project>("/api/projects", { method: "POST", json: b }),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.projects }),
  });
}

export function useUpdateProject(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (
      b: Partial<Pick<Project, "name" | "client_name" | "address" | "notes" | "archived" | "share_quote">>,
    ) => api<Project>(`/api/projects/${id}`, { method: "PATCH", json: b }),
    onSuccess: (p) => {
      qc.setQueryData(keys.project(id), p);
      qc.invalidateQueries({ queryKey: keys.projects });
      qc.invalidateQueries({ queryKey: keys.estimate(id) });
    },
  });
}

export function useDeleteProject() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api<void>(`/api/projects/${id}`, { method: "DELETE" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.projects }),
  });
}

export function useSavePlan(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (b: { plan: Plan; message?: string }) =>
      api<PlanResponse>(`/api/projects/${id}/plan`, { method: "PUT", json: b }),
    onSuccess: (r) => {
      qc.setQueryData(keys.plan(id), r);
      qc.invalidateQueries({ queryKey: keys.project(id) });
      qc.invalidateQueries({ queryKey: keys.versions(id) });
    },
  });
}

export function useStartBuild(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (b: { version?: number; furniture?: boolean; preset?: string } = {}) =>
      api<Build>(`/api/projects/${id}/builds`, { method: "POST", json: b }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: keys.project(id) });
      qc.invalidateQueries({ queryKey: keys.builds(id) });
    },
  });
}

export function useShareSettings(id: string) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["share-settings", id], queryFn: () => api<Share>(`/api/projects/${id}/share`) });
  const m = useMutation({
    mutationFn: (b: { enabled: boolean; rotate?: boolean }) =>
      api<Share>(`/api/projects/${id}/share?enabled=${b.enabled}&rotate=${!!b.rotate}`, { method: "POST" }),
    onSuccess: (s) => {
      qc.setQueryData(["share-settings", id], s);
      qc.invalidateQueries({ queryKey: keys.project(id) });
    },
  });
  return { query: q, update: m };
}

export const usePublicShare = (token: string) =>
  useQuery({ queryKey: keys.share(token), queryFn: () => api<PublicShare>(`/api/share/${token}`), retry: false });

export const useBilling = () => useQuery({ queryKey: ["billing"], queryFn: () => api<Billing>("/api/billing") });

export function useWorkspace() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (b: Partial<Pick<Workspace, "name" | "brand_name" | "brand_color" | "brand_contact" | "rates">>) =>
      api<Workspace>("/api/workspace", { method: "PATCH", json: b }),
    onSuccess: (ws) => qc.setQueryData<Me>(keys.me, (m) => (m ? { ...m, workspace: ws } : m)),
  });
}

export function useTokens() {
  const qc = useQueryClient();
  const list = useQuery({ queryKey: ["tokens"], queryFn: () => api<ApiToken[]>("/api/tokens") });
  const create = useMutation({
    mutationFn: (name: string) => api<ApiToken & { token: string }>("/api/tokens", { method: "POST", json: { name } }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["tokens"] }),
  });
  const revoke = useMutation({
    mutationFn: (id: string) => api<void>(`/api/tokens/${id}`, { method: "DELETE" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["tokens"] }),
  });
  return { list, create, revoke };
}

export async function uploadUnderlay(projectId: string, file: File) {
  const fd = new FormData();
  fd.append("file", file);
  await api<void>(`/api/projects/${projectId}/underlay`, { method: "PUT", body: fd });
}

export interface ImportResult {
  plan: import("../plan/types").Plan;
  report: { ok: boolean; issues: { severity: string; message: string }[] };
}

/** Read a DXF or vector PDF into a plan on the server; nothing is saved. */
export async function importDrawing(file: File, scale?: number) {
  const fd = new FormData();
  fd.append("file", file);
  if (scale) fd.append("scale", String(scale));
  return api<ImportResult>("/api/plans/import", { method: "POST", body: fd });
}

export const useEstimate = (id: string, version: number | null) =>
  useQuery({
    queryKey: [...keys.estimate(id), version],
    queryFn: () => api<Estimate>(`/api/projects/${id}/estimate`),
    enabled: version != null,
    retry: false,
  });
