"use client";

import { useCallback } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";

import { simulatePass } from "@/lib/api/client";
import type { LinkBudgetConfig, SimulatePassResponse } from "@/lib/api/types";
import { missionConfigKey } from "@/lib/mission/config";

export function passAnalysisQueryKey(config: LinkBudgetConfig) {
  return ["simulate-pass", missionConfigKey(config)] as const;
}

export function usePassAnalysis(config: LinkBudgetConfig) {
  const queryClient = useQueryClient();
  const queryKey = passAnalysisQueryKey(config);
  const query = useQuery<SimulatePassResponse>({
    queryKey,
    queryFn: ({ signal }) => simulatePass(config, signal),
    enabled: false,
    staleTime: 1000 * 60 * 10,
    gcTime: 1000 * 60 * 30,
  });

  const run = useCallback(async () => {
    return queryClient.fetchQuery({
      queryKey,
      queryFn: ({ signal }) => simulatePass(config, signal),
      staleTime: 1000 * 60 * 10,
    });
  }, [config, queryClient, queryKey]);

  return { ...query, run, queryKey };
}
