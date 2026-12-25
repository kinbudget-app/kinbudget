import { QueryCache, QueryClient, useMutation, useQuery } from "@tanstack/react-query";
import type { Account, Category } from "./types";

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

export async function api<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  let answer: Response;
  try {
    answer = await fetch(`/api${path}`, {
      method,
      headers: body === undefined || body instanceof FormData ? {} : { "Content-Type": "application/json" },
      body: body === undefined ? null : body instanceof FormData ? body : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, "Kinbudget cannot be reached. Check that you are on the home network.");
  }
  if (answer.ok) return (answer.status === 204 ? undefined : await answer.json()) as T;
  const detail: unknown = await answer.json().then(
    (data: { detail?: unknown }) => data.detail,
    () => null,
  );
  let message = "Something went wrong. Please try again.";
  if (typeof detail === "string") message = detail;
  else if (Array.isArray(detail)) message = "Some values are missing or not valid.";
  throw new ApiError(answer.status, message);
}

export const queryClient = new QueryClient({
  queryCache: new QueryCache({
    // The session has ended: check who is signed in, which brings up the sign-in screen.
    onError: (error, query) => {
      if (error instanceof ApiError && error.status === 401 && query.queryKey[0] !== "/auth/me")
        void queryClient.invalidateQueries({ queryKey: ["/auth/me"] });
    },
  }),
  defaultOptions: {
    queries: {
      staleTime: 30_000,
      retry: (count, error) => count < 2 && !(error instanceof ApiError && error.status >= 400),
    },
  },
});

export const useGet = <T>(path: string, enabled = true) =>
  useQuery({ queryKey: [path], queryFn: () => api<T>(path), enabled });

/** Any change can affect totals and lists elsewhere, so everything on screen is refreshed. */
export function useSave<Input, Output = unknown>(
  save: (input: Input) => Promise<Output>,
  done?: (output: Output) => void,
) {
  return useMutation({
    mutationFn: save,
    onSuccess: (output) => done?.(output),
    onSettled: () => queryClient.invalidateQueries(),
  });
}

export const useCategories = () => useGet<Category[]>("/categories").data ?? [];
export const useAccounts = () => useGet<Account[]>("/accounts").data ?? [];
