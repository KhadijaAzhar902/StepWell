/** The team in the address, and requests made on its behalf. */

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useParams } from "react-router";
import { call, type Me, type Role } from "./api";

const ROLES: Role[] = ["viewer", "approver", "admin"];

export function useMe() {
  return useQuery({ queryKey: ["me"], queryFn: () => call<Me>("GET", "/me") });
}

export function useTeam() {
  const { team: id = "" } = useParams();
  const role = useMe().data?.teams.find((t) => t.id === id)?.role ?? "viewer";
  return { id, can: (needed: Role) => ROLES.indexOf(role) >= ROLES.indexOf(needed) };
}

export function useGet<T>(path: string, refetchInterval?: number) {
  const { id } = useTeam();
  return useQuery({
    queryKey: [id, path],
    queryFn: () => call<T>("GET", path, { team: id }),
    refetchInterval,
  });
}

/** Sends a change, then refreshes everything on screen, even if it was refused. */
export function useSend<Body = void, Result = void>(
  method: string,
  path: string | ((body: Body) => string),
  toBody: (body: Body) => unknown = (body) => body,
) {
  const { id } = useTeam();
  const queries = useQueryClient();
  return useMutation({
    mutationFn: (body: Body) =>
      call<Result>(method, typeof path === "string" ? path : path(body), {
        team: id,
        body: toBody(body),
      }),
    onSettled: () => queries.invalidateQueries(),
  });
}
